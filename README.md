# mcp-trace

[![CI](https://github.com/Kaathihan/mcp-trace/actions/workflows/ci.yml/badge.svg)](https://github.com/Kaathihan/mcp-trace/actions/workflows/ci.yml)
[![CodeQL](https://github.com/Kaathihan/mcp-trace/actions/workflows/codeql.yml/badge.svg)](https://github.com/Kaathihan/mcp-trace/actions/workflows/codeql.yml)

Stdio JSON-RPC 2.0 proxy, latency/token profiler, SQLite trace store, and step replay debugger for MCP servers. Python 3.11+, zero runtime dependencies.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/hero-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/hero-light.svg">
  <img alt="mcp-trace waterfall preview" src="assets/hero-dark.svg" width="880">
</picture>

`mcp-trace` wraps any stdio MCP server without altering the wire stream. It pairs JSON-RPC `id` requests with responses, logs `tools/call`, `resources/read`, and errors (`isError` or JSON-RPC errors) into a WAL-mode SQLite database with per-call `latency_ms`, byte sizes, and `~4 bytes/token` estimates, and replays recorded steps against updated server builds.

## How it works

```mermaid
sequenceDiagram
    participant Client as MCP Client (IDE / Agent)
    participant Proxy as mcp-trace proxy
    participant DB as SQLite (traces.db)
    participant Server as Target MCP Server

    Client->>Proxy: JSON-RPC request (stdin, id=1)
    Proxy->>Server: Forward request (stdin, id=1)
    Note over Proxy: Start perf_counter & record offset
    Server-->>Proxy: JSON-RPC response (stdout, id=1)
    Proxy-->>Client: Forward response (stdout, id=1)
    Proxy->>DB: Log tools/call / resources/read / error<br/>(latency_ms, bytes, ~tokens)
```

## Install

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Usage

Proxy an MCP server and record calls to `traces.db`:

```bash
.venv/bin/mcp-trace proxy --db traces.db -- python my_mcp_server.py
```

Inspect the latest session waterfall, list sessions, or export a Markdown report with a Mermaid sequence diagram:

```bash
.venv/bin/mcp-trace inspect --db traces.db
.venv/bin/mcp-trace inspect --db traces.db --list-sessions
.venv/bin/mcp-trace inspect --db traces.db --session <session_id> --md trace.md
```

Replay recorded `tools/call` steps (or a single step with `--step` and `--override-params`). Exits `0` if responses match, `1` on any diff:

```bash
.venv/bin/mcp-trace replay --db traces.db --session <session_id> -- python my_mcp_server.py
.venv/bin/mcp-trace replay --db traces.db --session <session_id> --step 1 --override-params '{"key":"val"}' -- python my_mcp_server.py
```

## Examples

Run [`examples/demo.sh`](examples/demo.sh) (or [`examples/demo.ps1`](examples/demo.ps1) on Windows) to proxy sample calls against `tests/dummy_mcp_server.py`. See [`examples/sample-trace-report.md`](examples/sample-trace-report.md) for sample output.

## Tests

```bash
.venv/bin/pytest -q
```

7 tests covering stdio proxying, SQLite storage, waterfall inspection, and step replay diffs.

## Security

See [SECURITY.md](SECURITY.md) for the threat model, controls, known limits, and vulnerability reporting.
