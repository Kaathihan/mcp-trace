"""Data models and token/metadata helpers for mcp-trace."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def estimate_tokens(num_bytes: int) -> int:
    """Estimate LLM token count from UTF-8 byte length (~4 bytes per token)."""
    if num_bytes <= 0:
        return 0
    return max(1, (num_bytes + 3) // 4)


def extract_target(method: str, params: Any) -> str | None:
    """Extract the logical target (tool name or resource URI) from JSON-RPC params."""
    if not isinstance(params, dict):
        return None
    if method == "tools/call":
        name = params.get("name")
        return str(name) if name is not None else None
    if method == "resources/read":
        uri = params.get("uri")
        return str(uri) if uri is not None else None
    return None


@dataclass(slots=True)
class Session:
    """Represents a single proxied MCP server session."""

    id: str
    command: list[str]
    started_at: str
    ended_at: str | None = None
    exit_code: int | None = None


@dataclass(slots=True)
class TraceEvent:
    """Represents a logged JSON-RPC request/response pair in SQLite."""

    session_id: str
    seq: int
    method: str
    request_bytes: int
    response_bytes: int
    estimated_tokens: int
    latency_ms: float
    offset_ms: float
    is_error: bool
    created_at: str
    id: int | None = None
    rpc_id: str | None = None
    target: str | None = None
    request_json: str | None = None
    response_json: str | None = None
    error_code: int | None = None
    error_message: str | None = None


@dataclass(slots=True)
class ReplayStepResult:
    """Result of replaying a single recorded tools/call event."""

    event_id: int
    method: str
    target: str | None
    matched: bool
    latency_ms: float
    recorded_response: dict[str, Any] | None = None
    replayed_response: dict[str, Any] | None = None
    diff_lines: list[str] = field(default_factory=list)
    error: str | None = None
