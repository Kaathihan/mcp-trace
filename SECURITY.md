# Security Policy — mcp-trace

## What needs protecting

`mcp-trace` acts as a transparent stdio JSON-RPC 2.0 proxy for MCP servers, recording tool calls, payloads, token/latency metrics, and errors into a local WAL-mode SQLite database, with deterministic step replay.

- **Assets at risk:** Recorded MCP tool-call arguments and responses (which may contain file contents, database rows, or credentials passed to tools), local SQLite trace database, and target MCP server state during `mcp-trace replay`.
- **Threat actors & vectors:** Replay of mutating/destructive `tools/call` steps against a live MCP server; SQL injection via JSON-RPC payloads; oversized JSON-RPC messages; Markdown/Mermaid injection in exported trace reports.

## Security controls

| Control | How it works | Framework mapping |
|---|---|---|
| Parameterized SQLite trace store (`store.py`) | All session and event persistence uses parameterized SQL queries. | OWASP A03 (Injection) |
| Explicit replay invocation (`replay.py`) | Replay only runs when explicitly invoked by the operator and supports single-step targeting (`--step`). | OWASP A01, A08 |
| Zero external runtime dependencies | Python 3.11+ standard library only (`subprocess`, `sqlite3`, `json`). | OWASP A06, SLSA |
| CI/CD & supply-chain hardening | SHA-pinned GitHub Actions, `permissions: {}` default-deny, `persist-credentials: false`, CodeQL (`security-extended`), and Dependabot 7-day cooldown. | SLSA, OWASP A05 / A06 |

## Secrets & credentials handling

MCP tool arguments and responses are recorded verbatim in the local SQLite database. Avoid tracing sessions that pass plaintext secrets, or restrict file permissions on the trace `.db` file and delete traces after debugging.

## Known limits

- `mcp-trace` does not automatically redact secrets from recorded JSON-RPC payloads.
- `mcp-trace replay` executes the configured MCP server command directly; only replay against trusted servers/sandboxes.
- SQLite trace databases are unencrypted at rest.

## Reporting a vulnerability

Please report security vulnerabilities privately via GitHub Security Advisories rather than opening a public issue:

- **Private advisory:** https://github.com/Kaathihan/mcp-trace/security/advisories/new
