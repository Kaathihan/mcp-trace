# mcp-trace

[![CI](https://github.com/Kaathihan/mcp-trace/actions/workflows/ci.yml/badge.svg)](https://github.com/Kaathihan/mcp-trace/actions/workflows/ci.yml)
[![CodeQL](https://github.com/Kaathihan/mcp-trace/actions/workflows/codeql.yml/badge.svg)](https://github.com/Kaathihan/mcp-trace/actions/workflows/codeql.yml)

**Local-first "Wireshark for AI Agents & MCP"** — a zero-dependency stdio JSON-RPC 2.0 proxy, token/latency profiler, SQLite trace store, and deterministic step replay debugger for Model Context Protocol (MCP) servers.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/hero-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/hero-light.svg">
  <img alt="mcp-trace waterfall preview" src="assets/hero-dark.svg" width="880">
</picture>

## Features

- **Transparent Stdio Proxy (`mcp-trace proxy`)**: Wraps any stdio MCP server without altering its protocol stream, pairing JSON-RPC `id` requests with responses in real time.
- **Token & Latency Profiling**: Measures per-call latency (`ms`), request/response byte sizes, and estimated token footprint (`~4 bytes/token`).
- **Local SQLite Trace Store**: Persists `sessions` and `events` (`tools/call`, `resources/read`, and any JSON-RPC or `isError` failures) in a local WAL-mode SQLite database.
- **Waterfall Inspector & Markdown Export (`mcp-trace inspect`)**: Renders a terminal latency waterfall with step IDs and error details, or exports a shareable Markdown report with a Mermaid sequence diagram.
- **Deterministic Step Replay (`mcp-trace replay`)**: Replays recorded `tools/call` steps against a target MCP server (with optional `--step` and `--override-params`) and prints a unified JSON diff against the recorded response.

## Architecture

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

## Installation

Requires Python 3.11+. Zero runtime dependencies.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Usage

### 1. Proxy an MCP Server

Wrap your MCP server command with `mcp-trace proxy`:

```bash
mcp-trace proxy --db traces.db -- python my_mcp_server.py
```

Every `tools/call`, `resources/read`, and error is logged to `traces.db` while stdin/stdout traffic flows transparently.

### 2. Inspect a Trace Waterfall

View the latest session waterfall in your terminal:

```bash
mcp-trace inspect --db traces.db
```

Inspect a specific session or export a shareable Markdown report:

```bash
mcp-trace inspect --db traces.db --session <session_id> --md trace.md
```

List all recorded sessions:

```bash
mcp-trace inspect --db traces.db --list-sessions
```

### 3. Deterministically Replay & Diff Tool Calls

Replay all `tools/call` steps from a session against a target MCP server:

```bash
mcp-trace replay --db traces.db --session <session_id> -- python my_mcp_server.py
```

Replay a single step with overridden tool arguments:

```bash
mcp-trace replay --db traces.db --session <session_id> --step 1 --override-params '{"key":"val"}' -- python my_mcp_server.py
```

`mcp-trace replay` exits with `0` if all replayed responses match the recorded responses, or `1` if any diff is detected.

## Field Use Cases

### 1. Profiling Token Bloat & Slow Tool Calls in an Agent Workflow
- **Scenario**: An AI coding agent feels sluggish and burns through context window tokens across multi-step MCP server calls.
- **Command**: `mcp-trace proxy --db traces.db -- python my_mcp_server.py` followed by `mcp-trace inspect --db traces.db`
- **Outcome**: Renders a per-step latency waterfall (`ms`) and estimated token footprint (`~4 bytes/token`) so you can pinpoint the exact `tools/call` or `resources/read` bottleneck.

### 2. Reproducing & Debugging Intermittent `isError` Tool Failures
- **Scenario**: A production agent session failed at step 4 of an MCP tool chain, and you need to test a fix without re-running the entire LLM conversation.
- **Command**: `mcp-trace replay --db traces.db --session <session_id> --step 4 --override-params '{"dry_run":true}' -- python my_mcp_server.py`
- **Outcome**: Replays the exact recorded JSON-RPC payload against your updated MCP server and prints a unified JSON diff against the original response.

### 3. CI Regression Gate & Shareable Incident Postmortems
- **Scenario**: A team wants to verify an MCP server refactor returns identical tool outputs and attach a readable trace to a GitHub issue.
- **Command**: `mcp-trace inspect --db traces.db --session <session_id> --md trace.md` and `mcp-trace replay --db traces.db --session <session_id> -- python my_mcp_server.py`
- **Outcome**: Exports a Markdown report with a Mermaid sequence diagram (`trace.md`) and exits `0` only if every replayed tool response matches the recorded baseline.

## Runnable Examples

Self-contained demo scripts and sample outputs are available in [`examples/`](examples/):

- [`examples/demo.sh`](examples/demo.sh) — macOS/Linux bash script that proxies sample JSON-RPC calls to `tests/dummy_mcp_server.py` and exports a trace report in a temporary directory.
- [`examples/demo.ps1`](examples/demo.ps1) — Windows PowerShell equivalent.
- [`examples/sample-trace-report.md`](examples/sample-trace-report.md) — Sample MCP trace waterfall & Mermaid sequence diagram report.

```bash
./examples/demo.sh
```

## Development & Testing

```bash
.venv/bin/pytest -v
```

## Security

See [SECURITY.md](SECURITY.md) for the threat model, security controls, known limits, and private vulnerability reporting.
