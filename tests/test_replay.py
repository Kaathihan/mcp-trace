"""Integration tests for deterministic step replay and diffing."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from mcp_trace.replay import format_replay_report, replay_session
from mcp_trace.store import TraceStore

DUMMY_SERVER = Path(__file__).parent / "dummy_mcp_server.py"


def _seed_session(db_path: Path, session_id: str = "replay-sess") -> list[int]:
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "add", "arguments": {"a": 10, "b": 20}},
        },
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "echo", "arguments": {"message": "ping"}},
        },
    ]
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "mcp_trace.cli",
            "proxy",
            "--db",
            str(db_path),
            "--session",
            session_id,
            "--",
            sys.executable,
            str(DUMMY_SERVER),
        ],
        input="".join(json.dumps(r) + "\n" for r in requests),
        text=True,
        capture_output=True,
        check=True,
    )
    assert proc.returncode == 0
    with TraceStore(db_path) as store:
        return [e.id for e in store.list_events(session_id) if e.id is not None]


def test_replay_matches_recorded_responses(tmp_path: Path) -> None:
    db_path = tmp_path / "replay_match.db"
    _seed_session(db_path)

    results = replay_session(
        db_path=db_path,
        session_id="replay-sess",
        command=[sys.executable, str(DUMMY_SERVER)],
    )
    assert len(results) == 2
    assert all(r.matched for r in results)
    report = format_replay_report(results)
    assert "2 matched | 0 diff(s)" in report


def test_replay_detects_diff_when_server_behavior_changes(tmp_path: Path) -> None:
    db_path = tmp_path / "replay_diff.db"
    step_ids = _seed_session(db_path)

    results = replay_session(
        db_path=db_path,
        session_id="replay-sess",
        command=[sys.executable, str(DUMMY_SERVER), "--prefix", "v2:"],
        step_id=step_ids[0],
    )
    assert len(results) == 1
    assert results[0].matched is False
    assert any("v2:30" in line for line in results[0].diff_lines)


def test_replay_with_override_params(tmp_path: Path) -> None:
    db_path = tmp_path / "replay_override.db"
    step_ids = _seed_session(db_path)

    results = replay_session(
        db_path=db_path,
        session_id="replay-sess",
        command=[sys.executable, str(DUMMY_SERVER)],
        step_id=step_ids[1],
        override_params={"message": "pong"},
    )
    assert len(results) == 1
    assert results[0].matched is False
    assert results[0].replayed_response == {
        "result": {"content": [{"type": "text", "text": "pong"}]}
    }
