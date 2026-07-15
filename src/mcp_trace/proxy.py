"""Transparent stdio JSON-RPC 2.0 proxy with latency and token profiling."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

from mcp_trace.models import TraceEvent, estimate_tokens, extract_target, utc_now_iso
from mcp_trace.store import TraceStore

LOGGED_METHODS = frozenset({"tools/call", "resources/read"})


@dataclass(slots=True)
class _PendingRequest:
    rpc_id_key: str
    method: str
    target: str | None
    request_json: str
    request_bytes: int
    started_perf: float
    offset_ms: float


def _rpc_id_key(rpc_id: Any) -> str:
    """Canonicalize a JSON-RPC id so int 1 and str '1' do not collide."""
    return json.dumps(rpc_id, sort_keys=True, separators=(",", ":"))


def _parse_json_line(raw_line: bytes) -> dict[str, Any] | None:
    """Parse a single newline-delimited JSON object, returning None if not a JSON dict."""
    stripped = raw_line.strip()
    if not stripped:
        return None
    try:
        parsed = json.loads(stripped.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _extract_error(
    method: str | None, msg: dict[str, Any]
) -> tuple[bool, int | None, str | None]:
    """Detect JSON-RPC errors and MCP tools/call isError responses."""
    err = msg.get("error")
    if isinstance(err, dict):
        code = err.get("code")
        code_int = int(code) if isinstance(code, int) else None
        message = err.get("message")
        return True, code_int, str(message) if message is not None else None

    if method == "tools/call":
        result = msg.get("result")
        if isinstance(result, dict) and result.get("isError") is True:
            content = result.get("content")
            err_msg = None
            if isinstance(content, list) and content:
                first = content[0]
                if isinstance(first, dict) and "text" in first:
                    err_msg = str(first["text"])
            return True, None, err_msg or "Tool returned isError=true"

    return False, None, None


class StdioProxy:
    """Proxies stdio JSON-RPC 2.0 traffic between an MCP client and server."""

    def __init__(
        self,
        command: list[str],
        store: TraceStore,
        client_in: BinaryIO | None = None,
        client_out: BinaryIO | None = None,
        client_err: BinaryIO | None = None,
        session_id: str | None = None,
    ) -> None:
        if not command:
            raise ValueError("Target MCP server command must not be empty.")
        self.command = command
        self.store = store
        self.client_in = client_in if client_in is not None else sys.stdin.buffer
        self.client_out = client_out if client_out is not None else sys.stdout.buffer
        self.client_err = client_err if client_err is not None else sys.stderr.buffer
        self.session = self.store.create_session(command, session_id=session_id)

        self._session_start_perf = time.perf_counter()
        self._pending_lock = threading.Lock()
        self._pending: dict[str, _PendingRequest] = {}
        self._seq_lock = threading.Lock()
        self._seq = 0

    def _next_seq(self) -> int:
        with self._seq_lock:
            self._seq += 1
            return self._seq

    def _pump_stdin(self, proc: subprocess.Popen[bytes]) -> None:
        assert proc.stdin is not None
        try:
            while True:
                line = self.client_in.readline()
                if not line:
                    break

                msg = _parse_json_line(line)
                if msg is not None and "method" in msg:
                    rpc_id = msg.get("id")
                    if rpc_id is not None:
                        method = str(msg["method"])
                        params = msg.get("params")
                        target = extract_target(method, params)
                        req_bytes = len(line.rstrip(b"\r\n"))
                        now_perf = time.perf_counter()
                        offset_ms = (now_perf - self._session_start_perf) * 1000.0
                        key = _rpc_id_key(rpc_id)
                        req_json = line.rstrip(b"\r\n").decode("utf-8", errors="replace")
                        pending = _PendingRequest(
                            rpc_id_key=key,
                            method=method,
                            target=target,
                            request_json=req_json,
                            request_bytes=req_bytes,
                            started_perf=now_perf,
                            offset_ms=offset_ms,
                        )
                        with self._pending_lock:
                            self._pending[key] = pending

                try:
                    proc.stdin.write(line)
                    proc.stdin.flush()
                except (BrokenPipeError, OSError):
                    break
        finally:
            try:
                proc.stdin.close()
            except OSError:
                pass

    def _pump_stdout(self, proc: subprocess.Popen[bytes]) -> None:
        assert proc.stdout is not None
        while True:
            line = proc.stdout.readline()
            if not line:
                break

            try:
                self.client_out.write(line)
                self.client_out.flush()
            except (BrokenPipeError, OSError):
                break

            msg = _parse_json_line(line)
            if msg is None or "method" in msg:
                continue

            rpc_id = msg.get("id")
            resp_bytes = len(line.rstrip(b"\r\n"))
            resp_json = line.rstrip(b"\r\n").decode("utf-8", errors="replace")
            now_perf = time.perf_counter()

            pending: _PendingRequest | None = None
            if rpc_id is not None:
                key = _rpc_id_key(rpc_id)
                with self._pending_lock:
                    pending = self._pending.pop(key, None)

            if pending is not None:
                latency_ms = max(0.0, (now_perf - pending.started_perf) * 1000.0)
                is_error, err_code, err_msg = _extract_error(pending.method, msg)
                if pending.method in LOGGED_METHODS or is_error:
                    total_bytes = pending.request_bytes + resp_bytes
                    self.store.add_event(
                        TraceEvent(
                            session_id=self.session.id,
                            seq=self._next_seq(),
                            rpc_id=pending.rpc_id_key,
                            method=pending.method,
                            target=pending.target,
                            request_json=pending.request_json,
                            response_json=resp_json,
                            request_bytes=pending.request_bytes,
                            response_bytes=resp_bytes,
                            estimated_tokens=estimate_tokens(total_bytes),
                            latency_ms=latency_ms,
                            offset_ms=pending.offset_ms,
                            is_error=is_error,
                            error_code=err_code,
                            error_message=err_msg,
                            created_at=utc_now_iso(),
                        )
                    )
            else:
                # Unpaired response (e.g., JSON-RPC parse error with id=null)
                is_error, err_code, err_msg = _extract_error(None, msg)
                if is_error:
                    offset_ms = (now_perf - self._session_start_perf) * 1000.0
                    self.store.add_event(
                        TraceEvent(
                            session_id=self.session.id,
                            seq=self._next_seq(),
                            rpc_id=None if rpc_id is None else _rpc_id_key(rpc_id),
                            method="jsonrpc/error",
                            target=None,
                            request_json=None,
                            response_json=resp_json,
                            request_bytes=0,
                            response_bytes=resp_bytes,
                            estimated_tokens=estimate_tokens(resp_bytes),
                            latency_ms=0.0,
                            offset_ms=offset_ms,
                            is_error=True,
                            error_code=err_code,
                            error_message=err_msg,
                            created_at=utc_now_iso(),
                        )
                    )

    def _pump_stderr(self, proc: subprocess.Popen[bytes]) -> None:
        if proc.stderr is None:
            return
        while True:
            chunk = proc.stderr.readline()
            if not chunk:
                break
            try:
                self.client_err.write(chunk)
                self.client_err.flush()
            except (BrokenPipeError, OSError):
                break

    def run(self) -> int:
        """Spawn the target MCP server, proxy stdio until completion, and return exit code."""
        proc = subprocess.Popen(
            self.command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
        )

        t_in = threading.Thread(
            target=self._pump_stdin, args=(proc,), name="mcp-trace-stdin", daemon=True
        )
        t_out = threading.Thread(
            target=self._pump_stdout, args=(proc,), name="mcp-trace-stdout", daemon=True
        )
        t_err = threading.Thread(
            target=self._pump_stderr, args=(proc,), name="mcp-trace-stderr", daemon=True
        )

        t_in.start()
        t_out.start()
        t_err.start()

        exit_code: int | None = None
        try:
            exit_code = proc.wait()
            t_out.join(timeout=2.0)
            t_err.join(timeout=2.0)
            t_in.join(timeout=0.5)
        except KeyboardInterrupt:
            proc.terminate()
            try:
                exit_code = proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                exit_code = proc.wait()
        finally:
            self.store.finish_session(self.session.id, exit_code)

        return exit_code if exit_code is not None else 1


def run_proxy(
    db_path: str | Path,
    command: list[str],
    session_id: str | None = None,
) -> tuple[str, int]:
    """Convenience entrypoint to run a proxy session against a SQLite db."""
    with TraceStore(db_path) as store:
        proxy = StdioProxy(command=command, store=store, session_id=session_id)
        code = proxy.run()
        return proxy.session.id, code
