#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

if command -v mcp-trace >/dev/null 2>&1; then
  CLI="mcp-trace"
elif [[ -x "$REPO_ROOT/.venv/bin/mcp-trace" ]]; then
  CLI="$REPO_ROOT/.venv/bin/mcp-trace"
else
  echo "Error: mcp-trace not found in PATH or $REPO_ROOT/.venv/bin/mcp-trace" >&2
  exit 1
fi

if [[ -x "$REPO_ROOT/.venv/bin/python" ]]; then
  PY=".venv/bin/python"
else
  PY="python3"
fi

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

cd "$REPO_ROOT"

printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"demo","version":"1.0"}}}' \
  '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
  '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"add","arguments":{"a":7,"b":35}}}' \
  '{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"echo","arguments":{"message":"hello mcp-trace"}}}' \
  '{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"fail_tool","arguments":{}}}' \
| "$CLI" proxy --db "$TMP_DIR/traces.db" --session demo-session -- "$PY" tests/dummy_mcp_server.py

"$CLI" inspect --db "$TMP_DIR/traces.db" --session demo-session --md "$TMP_DIR/trace-report.md"

echo ""
echo "Generated files in $TMP_DIR:"
ls -lh "$TMP_DIR"
