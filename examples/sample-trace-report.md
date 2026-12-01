# MCP Trace Report: `demo-session`

| Metric | Value |
| --- | --- |
| **Command** | `.venv/bin/python tests/dummy_mcp_server.py` |
| **Started** | `2026-12-01T19:44:50.962761+00:00` |
| **Ended** | `2026-12-01T19:44:51.016607+00:00` |
| **Exit Code** | `0` |
| **Events** | 3 (1 errors) |
| **Total Latency** | 136.79 ms |
| **Total Payload** | 574 bytes (~145 tokens) |

## Trace Waterfall

| Step ID | Status | Method | Target | Offset (ms) | Latency (ms) | Bytes | ~Tokens |
| ---: | :---: | --- | --- | ---: | ---: | ---: | ---: |
| 1 | OK | `tools/call` | `add` | 3.07 | 45.22 | 172 | 43 |
| 2 | OK | `tools/call` | `echo` | 3.08 | 45.67 | 201 | 51 |
| 3 | ERR | `tools/call` | `fail_tool` | 3.09 | 45.90 | 201 | 51 |

## Sequence Diagram

```mermaid
sequenceDiagram
    participant Client as MCP Client
    participant Server as MCP Server
    Client->>Server: tools/call (add)
    Server-->>Client: OK (45.2ms, ~43 tok)
    Client->>Server: tools/call (echo)
    Server-->>Client: OK (45.7ms, ~51 tok)
    Client->>Server: tools/call (fail_tool)
    Server-->>Client: ERR (45.9ms)
```

## Errors

- **Step 3** (`tools/call:fail_tool`): simulated tool failure
