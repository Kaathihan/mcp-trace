"""Waterfall terminal summary and Markdown report generator for mcp-trace."""

from __future__ import annotations

from mcp_trace.models import Session, TraceEvent


def _format_label(ev: TraceEvent, max_len: int = 34) -> str:
    label = f"{ev.method}:{ev.target}" if ev.target else ev.method
    if len(label) <= max_len:
        return label
    return label[: max_len - 3] + "..."


def _waterfall_bar(
    offset_ms: float,
    latency_ms: float,
    total_span_ms: float,
    width: int = 24,
    is_error: bool = False,
) -> str:
    if total_span_ms <= 0:
        bar = [" "] * width
        bar[0] = "!" if is_error else "#"
        return "[" + "".join(bar) + "]"

    start_idx = int((offset_ms / total_span_ms) * width)
    start_idx = max(0, min(width - 1, start_idx))
    span_cols = max(1, int(round((latency_ms / total_span_ms) * width)))
    end_idx = min(width, start_idx + span_cols)

    fill_char = "!" if is_error else "="
    chars = [" "] * width
    for idx in range(start_idx, end_idx):
        chars[idx] = fill_char
    return "[" + "".join(chars) + "]"


def _compute_span_ms(events: list[TraceEvent]) -> float:
    if not events:
        return 0.0
    min_offset = min(e.offset_ms for e in events)
    max_end = max(e.offset_ms + e.latency_ms for e in events)
    return max(0.0, max_end - min_offset)


def render_waterfall(session: Session, events: list[TraceEvent]) -> str:
    """Render a human-readable terminal waterfall summary for a session."""
    total_bytes = sum(e.request_bytes + e.response_bytes for e in events)
    total_tokens = sum(e.estimated_tokens for e in events)
    total_latency = sum(e.latency_ms for e in events)
    error_count = sum(1 for e in events if e.is_error)
    cmd_str = " ".join(session.command)
    exit_str = str(session.exit_code) if session.exit_code is not None else "running"

    lines = [
        f"Session:   {session.id}",
        f"Command:   {cmd_str}",
        f"Started:   {session.started_at}",
        f"Exit Code: {exit_str}",
        (
            f"Summary:   {len(events)} events | {error_count} errors | "
            f"{total_latency:.2f} ms sum | {total_bytes} B | ~{total_tokens} tokens"
        ),
        "",
    ]

    if not events:
        lines.append("No logged tools/call, resources/read, or error events in this session.")
        return "\n".join(lines)

    min_offset = min(e.offset_ms for e in events)
    total_span = _compute_span_ms(events)

    header = (
        f"{'ID':>4}  {'ST':<3}  {'METHOD / TARGET':<34}  "
        f"{'LATENCY':>9}  {'BYTES':>7}  {'~TOK':>5}  {'WATERFALL':<26}"
    )
    lines.append(header)
    lines.append("-" * len(header))

    for ev in events:
        status = "ERR" if ev.is_error else "OK"
        label = _format_label(ev, 34)
        ev_bytes = ev.request_bytes + ev.response_bytes
        bar = _waterfall_bar(
            ev.offset_ms - min_offset,
            ev.latency_ms,
            total_span,
            width=24,
            is_error=ev.is_error,
        )
        ev_id = ev.id if ev.id is not None else ev.seq
        lines.append(
            f"{ev_id:>4}  {status:<3}  {label:<34}  "
            f"{ev.latency_ms:>6.2f} ms  {ev_bytes:>7}  {ev.estimated_tokens:>5}  {bar}"
        )

    errors = [e for e in events if e.is_error]
    if errors:
        lines.append("")
        lines.append("Errors:")
        for ev in errors:
            ev_id = ev.id if ev.id is not None else ev.seq
            code_part = f" (code {ev.error_code})" if ev.error_code is not None else ""
            msg_part = ev.error_message or "Unknown error"
            lines.append(f"  - step {ev_id} [{_format_label(ev, 40)}]{code_part}: {msg_part}")

    return "\n".join(lines)


def render_markdown(session: Session, events: list[TraceEvent]) -> str:
    """Render a shareable Markdown trace report for a session."""
    total_bytes = sum(e.request_bytes + e.response_bytes for e in events)
    total_tokens = sum(e.estimated_tokens for e in events)
    total_latency = sum(e.latency_ms for e in events)
    error_count = sum(1 for e in events if e.is_error)
    cmd_str = " ".join(session.command)
    exit_str = str(session.exit_code) if session.exit_code is not None else "running"

    lines = [
        f"# MCP Trace Report: `{session.id}`",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| **Command** | `{cmd_str}` |",
        f"| **Started** | `{session.started_at}` |",
        f"| **Ended** | `{session.ended_at or 'in-progress'}` |",
        f"| **Exit Code** | `{exit_str}` |",
        f"| **Events** | {len(events)} ({error_count} errors) |",
        f"| **Total Latency** | {total_latency:.2f} ms |",
        f"| **Total Payload** | {total_bytes} bytes (~{total_tokens} tokens) |",
        "",
        "## Trace Waterfall",
        "",
    ]

    if not events:
        lines.append("_No logged `tools/call`, `resources/read`, or error events in this session._")
        return "\n".join(lines) + "\n"

    lines.extend(
        [
            "| Step ID | Status | Method | Target | Offset (ms) | Latency (ms) | Bytes | ~Tokens |",
            "| ---: | :---: | --- | --- | ---: | ---: | ---: | ---: |",
        ]
    )

    for ev in events:
        ev_id = ev.id if ev.id is not None else ev.seq
        status = "ERR" if ev.is_error else "OK"
        target = f"`{ev.target}`" if ev.target else "-"
        ev_bytes = ev.request_bytes + ev.response_bytes
        lines.append(
            f"| {ev_id} | {status} | `{ev.method}` | {target} | "
            f"{ev.offset_ms:.2f} | {ev.latency_ms:.2f} | {ev_bytes} | {ev.estimated_tokens} |"
        )

    lines.extend(
        [
            "",
            "## Sequence Diagram",
            "",
            "```mermaid",
            "sequenceDiagram",
            "    participant Client as MCP Client",
            "    participant Server as MCP Server",
        ]
    )
    for ev in events[:50]:
        target_part = f" ({ev.target})" if ev.target else ""
        lines.append(f"    Client->>Server: {ev.method}{target_part}")
        if ev.is_error:
            lines.append(f"    Server-->>Client: ERR ({ev.latency_ms:.1f}ms)")
        else:
            lines.append(
                f"    Server-->>Client: OK ({ev.latency_ms:.1f}ms, ~{ev.estimated_tokens} tok)"
            )
    if len(events) > 50:
        lines.append(f"    Note over Client,Server: ... {len(events) - 50} more events omitted")
    lines.append("```")

    errors = [e for e in events if e.is_error]
    if errors:
        lines.extend(["", "## Errors", ""])
        for ev in errors:
            ev_id = ev.id if ev.id is not None else ev.seq
            code_part = f" (code `{ev.error_code}`)" if ev.error_code is not None else ""
            msg_part = ev.error_message or "Unknown error"
            lines.append(f"- **Step {ev_id}** (`{_format_label(ev, 60)}`){code_part}: {msg_part}")

    return "\n".join(lines) + "\n"
