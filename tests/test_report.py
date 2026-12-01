"""Unit tests for waterfall and Markdown report rendering."""

from __future__ import annotations

from mcp_trace.models import Session, TraceEvent, utc_now_iso
from mcp_trace.report import render_markdown, render_waterfall


def _sample_data() -> tuple[Session, list[TraceEvent]]:
    session = Session(
        id="demo1234",
        command=["python", "server.py"],
        started_at="2026-12-01T00:00:00+00:00",
        ended_at="2026-12-01T00:00:01+00:00",
        exit_code=0,
    )
    events = [
        TraceEvent(
            id=1,
            session_id="demo1234",
            seq=1,
            rpc_id="1",
            method="tools/call",
            target="add",
            request_bytes=60,
            response_bytes=80,
            estimated_tokens=35,
            latency_ms=12.5,
            offset_ms=5.0,
            is_error=False,
            created_at=utc_now_iso(),
        ),
        TraceEvent(
            id=2,
            session_id="demo1234",
            seq=2,
            rpc_id="2",
            method="resources/read",
            target="memory://missing",
            request_bytes=55,
            response_bytes=75,
            estimated_tokens=33,
            latency_ms=4.0,
            offset_ms=25.0,
            is_error=True,
            error_code=-32002,
            error_message="Resource not found",
            created_at=utc_now_iso(),
        ),
    ]
    return session, events


def test_render_waterfall_contains_metrics_and_errors() -> None:
    session, events = _sample_data()
    output = render_waterfall(session, events)
    assert "Session:   demo1234" in output
    assert "tools/call:add" in output
    assert "resources/read:memory://missing" in output
    assert "ERR" in output
    assert "Resource not found" in output
    assert "~68 tokens" in output


def test_render_markdown_contains_table_and_mermaid() -> None:
    session, events = _sample_data()
    md = render_markdown(session, events)
    assert "# MCP Trace Report: `demo1234`" in md
    assert "| Step ID | Status | Method | Target |" in md
    assert "```mermaid" in md
    assert "sequenceDiagram" in md
    assert "## Errors" in md
    assert "Resource not found" in md
