"""Unit tests for TraceStore."""

from __future__ import annotations

from pathlib import Path

from mcp_trace.models import TraceEvent, utc_now_iso
from mcp_trace.store import TraceStore


def test_store_session_and_events_lifecycle(tmp_path: Path) -> None:
    db_path = tmp_path / "traces.db"
    with TraceStore(db_path) as store:
        session = store.create_session(["python", "server.py"], session_id="sess-001")
        assert session.id == "sess-001"
        assert session.command == ["python", "server.py"]

        ev1 = store.add_event(
            TraceEvent(
                session_id="sess-001",
                seq=1,
                rpc_id="1",
                method="tools/call",
                target="add",
                request_json='{"jsonrpc":"2.0","id":1,"method":"tools/call"}',
                response_json='{"jsonrpc":"2.0","id":1,"result":{"content":[]}}',
                request_bytes=48,
                response_bytes=45,
                estimated_tokens=24,
                latency_ms=3.5,
                offset_ms=10.0,
                is_error=False,
                created_at=utc_now_iso(),
            )
        )
        assert ev1.id is not None

        ev2 = store.add_event(
            TraceEvent(
                session_id="sess-001",
                seq=2,
                rpc_id="2",
                method="resources/read",
                target="memory://greeting",
                request_json='{"jsonrpc":"2.0","id":2,"method":"resources/read"}',
                response_json='{"jsonrpc":"2.0","id":2,"error":{"code":-32002,"message":"missing"}}',
                request_bytes=50,
                response_bytes=70,
                estimated_tokens=30,
                latency_ms=1.2,
                offset_ms=20.0,
                is_error=True,
                error_code=-32002,
                error_message="missing",
                created_at=utc_now_iso(),
            )
        )
        assert ev2.id is not None and ev2.id > ev1.id

        store.finish_session("sess-001", exit_code=0)

        loaded_session = store.get_session("sess-001")
        assert loaded_session is not None
        assert loaded_session.exit_code == 0
        assert loaded_session.ended_at is not None

        latest = store.get_latest_session()
        assert latest is not None and latest.id == "sess-001"

        all_events = store.list_events("sess-001")
        assert len(all_events) == 2
        assert all_events[0].target == "add"
        assert all_events[1].is_error is True
        assert all_events[1].error_code == -32002

        tool_events = store.list_events("sess-001", method="tools/call")
        assert len(tool_events) == 1
        assert tool_events[0].id == ev1.id
