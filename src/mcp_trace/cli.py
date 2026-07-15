"""Command-line interface for mcp-trace."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from mcp_trace import __version__
from mcp_trace.proxy import run_proxy
from mcp_trace.replay import format_replay_report, replay_session
from mcp_trace.report import render_markdown, render_waterfall
from mcp_trace.store import TraceStore


def _strip_double_dash(command: list[str]) -> list[str]:
    if command and command[0] == "--":
        return command[1:]
    return command


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mcp-trace",
        description="Local-first stdio JSON-RPC proxy, profiler, and replay debugger for MCP.",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    # proxy
    proxy_p = subparsers.add_parser(
        "proxy",
        help="Run a transparent stdio JSON-RPC 2.0 proxy around an MCP server.",
    )
    proxy_p.add_argument(
        "--db",
        default="traces.db",
        help="Path to SQLite trace database (default: traces.db).",
    )
    proxy_p.add_argument(
        "--session",
        default=None,
        help="Optional explicit session ID (auto-generated if omitted).",
    )
    proxy_p.add_argument(
        "command",
        nargs=argparse.REMAINDER,
        help="Target MCP server command after '--' (e.g. -- python server.py).",
    )

    # inspect
    inspect_p = subparsers.add_parser(
        "inspect",
        help="Inspect a recorded session waterfall or export a Markdown report.",
    )
    inspect_p.add_argument(
        "--db",
        default="traces.db",
        help="Path to SQLite trace database (default: traces.db).",
    )
    inspect_p.add_argument(
        "--session",
        default=None,
        help="Session ID to inspect (defaults to most recent session).",
    )
    inspect_p.add_argument(
        "--md",
        default=None,
        help="Optional output path to export a Markdown trace report.",
    )
    inspect_p.add_argument(
        "--list-sessions",
        action="store_true",
        help="List recorded sessions in the database.",
    )

    # replay
    replay_p = subparsers.add_parser(
        "replay",
        help="Deterministically replay recorded tools/call events and diff responses.",
    )
    replay_p.add_argument(
        "--db",
        default="traces.db",
        help="Path to SQLite trace database (default: traces.db).",
    )
    replay_p.add_argument(
        "--session",
        required=True,
        help="Session ID containing the recorded tools/call events.",
    )
    replay_p.add_argument(
        "--step",
        type=int,
        default=None,
        help="Specific event ID to replay (replays all tools/call steps if omitted).",
    )
    replay_p.add_argument(
        "--override-params",
        default=None,
        help="JSON object of argument overrides to merge into tools/call params.arguments.",
    )
    replay_p.add_argument(
        "command",
        nargs=argparse.REMAINDER,
        help="Target MCP server command after '--' (e.g. -- python server.py).",
    )

    return parser


def _cmd_proxy(args: argparse.Namespace) -> int:
    command = _strip_double_dash(list(args.command))
    if not command:
        print(
            "Error: target MCP server command is required after '--'.",
            file=sys.stderr,
        )
        return 2

    session_id, exit_code = run_proxy(
        db_path=args.db,
        command=command,
        session_id=args.session,
    )
    print(
        f"[mcp-trace] session={session_id} db={args.db} exit_code={exit_code}",
        file=sys.stderr,
    )
    return exit_code


def _cmd_inspect(args: argparse.Namespace) -> int:
    db_path = Path(args.db)
    if not db_path.exists():
        print(f"Error: trace database not found: {db_path}", file=sys.stderr)
        return 1

    with TraceStore(db_path) as store:
        if args.list_sessions:
            sessions = store.list_sessions()
            if not sessions:
                print("No sessions recorded.")
                return 0
            print(f"{'SESSION ID':<14}  {'STARTED AT':<32}  {'EXIT':>4}  COMMAND")
            print("-" * 80)
            for s in sessions:
                exit_str = str(s.exit_code) if s.exit_code is not None else "-"
                print(f"{s.id:<14}  {s.started_at:<32}  {exit_str:>4}  {' '.join(s.command)}")
            return 0

        session = (
            store.get_session(args.session)
            if args.session
            else store.get_latest_session()
        )
        if session is None:
            msg = (
                f"Session '{args.session}' not found."
                if args.session
                else "No sessions found in database."
            )
            print(f"Error: {msg}", file=sys.stderr)
            return 1

        events = store.list_events(session.id)

    print(render_waterfall(session, events))

    if args.md:
        md_path = Path(args.md)
        md_path.write_text(render_markdown(session, events), encoding="utf-8")
        print(f"\nExported Markdown report to {md_path}")

    return 0


def _cmd_replay(args: argparse.Namespace) -> int:
    command = _strip_double_dash(list(args.command))
    if not command:
        print(
            "Error: target MCP server command is required after '--'.",
            file=sys.stderr,
        )
        return 2

    override_params = None
    if args.override_params is not None:
        try:
            parsed = json.loads(args.override_params)
        except json.JSONDecodeError as exc:
            print(f"Error: invalid JSON for --override-params: {exc}", file=sys.stderr)
            return 2
        if not isinstance(parsed, dict):
            print("Error: --override-params must be a JSON object.", file=sys.stderr)
            return 2
        override_params = parsed

    try:
        results = replay_session(
            db_path=args.db,
            session_id=args.session,
            command=command,
            step_id=args.step,
            override_params=override_params,
        )
    except (ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(format_replay_report(results))
    return 0 if all(r.matched for r in results) else 1


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for mcp-trace."""
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.subcommand == "proxy":
        return _cmd_proxy(args)
    if args.subcommand == "inspect":
        return _cmd_inspect(args)
    if args.subcommand == "replay":
        return _cmd_replay(args)

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
