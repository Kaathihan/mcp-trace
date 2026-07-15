"""Deterministic step replay and response diffing for recorded MCP tools/call events."""

from __future__ import annotations

import copy
import difflib
import json
import subprocess
import time
from pathlib import Path
from typing import Any

from mcp_trace.models import ReplayStepResult, TraceEvent
from mcp_trace.store import TraceStore


def _normalize_rpc_payload(raw_json: str | None) -> dict[str, Any] | None:
    """Extract comparable result/error payload from a JSON-RPC response string."""
    if not raw_json:
        return None
    try:
        parsed = json.loads(raw_json)
    except json.JSONDecodeError:
        return {"raw": raw_json}
    if not isinstance(parsed, dict):
        return {"raw": parsed}

    comparable: dict[str, Any] = {}
    if "result" in parsed:
        comparable["result"] = parsed["result"]
    if "error" in parsed:
        comparable["error"] = parsed["error"]
    if not comparable:
        comparable = {k: v for k, v in parsed.items() if k != "id"}
    return comparable


def _compute_json_diff(
    recorded: dict[str, Any] | None, replayed: dict[str, Any] | None
) -> list[str]:
    """Compute a unified diff between two normalized JSON-RPC payloads."""
    rec_lines = json.dumps(recorded, indent=2, sort_keys=True).splitlines()
    rep_lines = json.dumps(replayed, indent=2, sort_keys=True).splitlines()
    return list(
        difflib.unified_diff(
            rec_lines,
            rep_lines,
            fromfile="recorded",
            tofile="replayed",
            lineterm="",
        )
    )


def _apply_override_params(
    params: Any, override_params: dict[str, Any] | None
) -> dict[str, Any]:
    """Merge override_params into tools/call params['arguments']."""
    updated: dict[str, Any] = copy.deepcopy(params) if isinstance(params, dict) else {}
    if not override_params:
        return updated

    existing_args = updated.get("arguments")
    if isinstance(existing_args, dict):
        merged = dict(existing_args)
        merged.update(override_params)
        updated["arguments"] = merged
    else:
        updated["arguments"] = dict(override_params)
    return updated


def _read_response_for_id(
    proc: subprocess.Popen[bytes], expected_id: int
) -> dict[str, Any]:
    """Read newline-delimited JSON-RPC messages until the matching response id arrives."""
    assert proc.stdout is not None
    while True:
        line = proc.stdout.readline()
        if not line:
            raise RuntimeError(
                f"Target MCP server closed stdout before responding to id={expected_id}."
            )
        stripped = line.strip()
        if not stripped:
            continue
        try:
            msg = json.loads(stripped.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(msg, dict) and msg.get("id") == expected_id and "method" not in msg:
            return msg


def _send_json_line(proc: subprocess.Popen[bytes], payload: dict[str, Any]) -> None:
    assert proc.stdin is not None
    encoded = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
    proc.stdin.write(encoded)
    proc.stdin.flush()


def _initialize_server(proc: subprocess.Popen[bytes]) -> None:
    """Perform standard MCP initialize handshake."""
    init_req = {
        "jsonrpc": "2.0",
        "id": 0,
        "method": "initialize",
        "params": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "mcp-trace-replay", "version": "0.1.0"},
        },
    }
    _send_json_line(proc, init_req)
    _read_response_for_id(proc, 0)
    _send_json_line(
        proc,
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
    )


def replay_session(
    db_path: str | Path,
    session_id: str,
    command: list[str],
    step_id: int | None = None,
    override_params: dict[str, Any] | None = None,
) -> list[ReplayStepResult]:
    """Replay recorded tools/call events from SQLite against a target MCP server."""
    if not command:
        raise ValueError("Target MCP server command must not be empty.")

    with TraceStore(db_path) as store:
        session = store.get_session(session_id)
        if session is None:
            raise ValueError(f"Session '{session_id}' not found in {db_path}.")

        events: list[TraceEvent]
        if step_id is not None:
            ev = store.get_event(step_id)
            if ev is None:
                raise ValueError(f"Event step {step_id} not found in {db_path}.")
            if ev.session_id != session_id:
                raise ValueError(
                    f"Event step {step_id} belongs to session '{ev.session_id}', not '{session_id}'."
                )
            if ev.method != "tools/call":
                raise ValueError(
                    f"Event step {step_id} has method '{ev.method}'; only 'tools/call' steps can be replayed."
                )
            events = [ev]
        else:
            events = store.list_events(session_id, method="tools/call")
            if not events:
                raise ValueError(
                    f"Session '{session_id}' has no recorded 'tools/call' events to replay."
                )

    proc = subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
    )

    results: list[ReplayStepResult] = []
    try:
        _initialize_server(proc)
        for idx, ev in enumerate(events, start=1):
            req_obj = json.loads(ev.request_json) if ev.request_json else {}
            params = _apply_override_params(req_obj.get("params"), override_params)
            replay_req = {
                "jsonrpc": "2.0",
                "id": idx,
                "method": "tools/call",
                "params": params,
            }

            start = time.perf_counter()
            _send_json_line(proc, replay_req)
            replayed_msg = _read_response_for_id(proc, idx)
            latency_ms = max(0.0, (time.perf_counter() - start) * 1000.0)

            recorded_payload = _normalize_rpc_payload(ev.response_json)
            replayed_payload = _normalize_rpc_payload(json.dumps(replayed_msg))
            matched = recorded_payload == replayed_payload
            diff_lines = [] if matched else _compute_json_diff(recorded_payload, replayed_payload)

            results.append(
                ReplayStepResult(
                    event_id=ev.id if ev.id is not None else ev.seq,
                    method=ev.method,
                    target=ev.target,
                    matched=matched,
                    latency_ms=latency_ms,
                    recorded_response=recorded_payload,
                    replayed_response=replayed_payload,
                    diff_lines=diff_lines,
                )
            )
    finally:
        if proc.stdin is not None:
            try:
                proc.stdin.close()
            except OSError:
                pass
        try:
            proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

    return results


def format_replay_report(results: list[ReplayStepResult]) -> str:
    """Format replay results and unified JSON diffs for terminal output."""
    lines: list[str] = []
    matched_count = sum(1 for r in results if r.matched)
    diff_count = len(results) - matched_count

    lines.append(
        f"Replay Summary: {len(results)} step(s) | {matched_count} matched | {diff_count} diff(s)"
    )
    lines.append("")

    for res in results:
        status = "MATCH" if res.matched else "DIFF"
        target = res.target or "-"
        lines.append(
            f"[step {res.event_id}] {status} | {res.method}:{target} ({res.latency_ms:.2f} ms)"
        )
        if not res.matched and res.diff_lines:
            for dline in res.diff_lines:
                lines.append(f"  {dline}")
            lines.append("")

    return "\n".join(lines).rstrip()
