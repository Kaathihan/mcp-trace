"""SQLite trace store for mcp-trace sessions and JSON-RPC events."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from pathlib import Path

from mcp_trace.models import Session, TraceEvent, utc_now_iso

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    command_json TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    exit_code INTEGER
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    rpc_id TEXT,
    method TEXT NOT NULL,
    target TEXT,
    request_json TEXT,
    response_json TEXT,
    request_bytes INTEGER NOT NULL DEFAULT 0,
    response_bytes INTEGER NOT NULL DEFAULT 0,
    estimated_tokens INTEGER NOT NULL DEFAULT 0,
    latency_ms REAL NOT NULL DEFAULT 0.0,
    offset_ms REAL NOT NULL DEFAULT 0.0,
    is_error INTEGER NOT NULL DEFAULT 0,
    error_code INTEGER,
    error_message TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_events_session_seq ON events(session_id, seq);
"""


class TraceStore:
    """Persistent SQLite storage for MCP proxy sessions and trace events."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        if self.db_path.parent and str(self.db_path.parent) != ".":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA foreign_keys=ON;")
            self._conn.executescript(_SCHEMA_SQL)
            self._conn.commit()

    def __enter__(self) -> TraceStore:
        return self

    def __exit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        with self._lock:
            self._conn.close()

    def create_session(
        self, command: list[str], session_id: str | None = None
    ) -> Session:
        """Create and persist a new proxy session."""
        sid = session_id or uuid.uuid4().hex[:12]
        started_at = utc_now_iso()
        session = Session(id=sid, command=list(command), started_at=started_at)
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO sessions (id, command_json, started_at)
                VALUES (?, ?, ?)
                """,
                (session.id, json.dumps(session.command), session.started_at),
            )
            self._conn.commit()
        return session

    def finish_session(self, session_id: str, exit_code: int | None) -> None:
        """Mark a session as completed with its exit code and end timestamp."""
        ended_at = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                UPDATE sessions
                SET ended_at = ?, exit_code = ?
                WHERE id = ?
                """,
                (ended_at, exit_code, session_id),
            )
            self._conn.commit()

    def add_event(self, event: TraceEvent) -> TraceEvent:
        """Insert a trace event and populate its auto-incremented id."""
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO events (
                    session_id, seq, rpc_id, method, target,
                    request_json, response_json,
                    request_bytes, response_bytes, estimated_tokens,
                    latency_ms, offset_ms,
                    is_error, error_code, error_message, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.session_id,
                    event.seq,
                    event.rpc_id,
                    event.method,
                    event.target,
                    event.request_json,
                    event.response_json,
                    event.request_bytes,
                    event.response_bytes,
                    event.estimated_tokens,
                    event.latency_ms,
                    event.offset_ms,
                    1 if event.is_error else 0,
                    event.error_code,
                    event.error_message,
                    event.created_at,
                ),
            )
            self._conn.commit()
            event.id = cur.lastrowid
        return event

    def get_session(self, session_id: str) -> Session | None:
        """Fetch a session by its ID."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
        return self._row_to_session(row) if row else None

    def get_latest_session(self) -> Session | None:
        """Fetch the most recently started session."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM sessions ORDER BY started_at DESC, rowid DESC LIMIT 1"
            ).fetchone()
        return self._row_to_session(row) if row else None

    def list_sessions(self, limit: int = 20) -> list[Session]:
        """List recent sessions ordered newest-first."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM sessions ORDER BY started_at DESC, rowid DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [self._row_to_session(r) for r in rows]

    def list_events(
        self, session_id: str, method: str | None = None
    ) -> list[TraceEvent]:
        """List all events for a session in chronological order."""
        with self._lock:
            if method is not None:
                rows = self._conn.execute(
                    """
                    SELECT * FROM events
                    WHERE session_id = ? AND method = ?
                    ORDER BY seq ASC, id ASC
                    """,
                    (session_id, method),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT * FROM events
                    WHERE session_id = ?
                    ORDER BY seq ASC, id ASC
                    """,
                    (session_id,),
                ).fetchall()
        return [self._row_to_event(r) for r in rows]

    def get_event(self, event_id: int) -> TraceEvent | None:
        """Fetch a single trace event by its primary key ID."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM events WHERE id = ?", (event_id,)
            ).fetchone()
        return self._row_to_event(row) if row else None

    @staticmethod
    def _row_to_session(row: sqlite3.Row) -> Session:
        return Session(
            id=row["id"],
            command=json.loads(row["command_json"]),
            started_at=row["started_at"],
            ended_at=row["ended_at"],
            exit_code=row["exit_code"],
        )

    @staticmethod
    def _row_to_event(row: sqlite3.Row) -> TraceEvent:
        return TraceEvent(
            id=row["id"],
            session_id=row["session_id"],
            seq=row["seq"],
            rpc_id=row["rpc_id"],
            method=row["method"],
            target=row["target"],
            request_json=row["request_json"],
            response_json=row["response_json"],
            request_bytes=row["request_bytes"],
            response_bytes=row["response_bytes"],
            estimated_tokens=row["estimated_tokens"],
            latency_ms=row["latency_ms"],
            offset_ms=row["offset_ms"],
            is_error=bool(row["is_error"]),
            error_code=row["error_code"],
            error_message=row["error_message"],
            created_at=row["created_at"],
        )
