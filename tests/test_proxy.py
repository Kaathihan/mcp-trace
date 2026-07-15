"""Integration tests for stdio JSON-RPC proxy with a real MCP server subprocess."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from mcp_trace.store import TraceStore

DUMMY_SERVER = Path(__file__).parent / "dummy_mcp_server.py"


def test_proxy_end_to_end_with_dummy_server(tmp_path: Path) -> None:
    db_path = tmp_path / "proxy_test.db"

    requests = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "capabilities": {}},
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "add", "arguments": {"a": 7, "b": 5}},
        },
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "resources/read",
            "params": {"uri": "memory://greeting"},
        },
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "fail_tool", "arguments": {}},
        },
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "unknown/method",
            "params": {},
        },
    ]
    stdin_payload = "".join(json.dumps(r) + "\n" for r in requests)

    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "mcp_trace.cli",
            "proxy",
            "--db",
            str(db_path),
            "--session",
            "test-sess",
            "--",
            sys.executable,
            str(DUMMY_SERVER),
        ],
        input=stdin_payload,
        text=True,
        capture_output=True,
        check=False,
    )

    assert proc.returncode == 0, proc.stderr
    assert "[mcp-trace] session=test-sess" in proc.stderr

    # Verify transparent stdout forwarding for all 6 requests with ids
    out_lines = [line for line in proc.stdout.splitlines() if line.strip()]
    assert len(out_lines) == 6
    responses = {json.loads(line)["id"]: json.loads(line) for line in out_lines}
    assert responses[3]["result"]["content"][0]["text"] == "12"
    assert responses[4]["result"]["contents"][0]["text"] == "hello world"
    assert responses[5]["result"]["isError"] is True
    assert responses[6]["error"]["code"] == -32601

    # Verify SQLite logged tools/call, resources/read, and errors (not initialize or tools/list)
    with TraceStore(db_path) as store:
        session = store.get_session("test-sess")
        assert session is not None
        assert session.exit_code == 0

        events = store.list_events("test-sess")
        assert len(events) == 4
        assert [e.method for e in events] == [
            "tools/call",
            "resources/read",
            "tools/call",
            "unknown/method",
        ]
        assert events[0].target == "add"
        assert events[0].is_error is False
        assert events[0].latency_ms >= 0.0
        assert events[0].estimated_tokens > 0

        assert events[1].target == "memory://greeting"
        assert events[1].is_error is False

        assert events[2].target == "fail_tool"
        assert events[2].is_error is True
        assert "simulated tool failure" in (events[2].error_message or "")

        assert events[3].is_error is True
        assert events[3].error_code == -32601
