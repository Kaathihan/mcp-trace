$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $ScriptDir

$Cli = Get-Command mcp-trace -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source
if (-not $Cli) {
    $VenvCli = Join-Path $RepoRoot ".venv\Scripts\mcp-trace.exe"
    if (Test-Path $VenvCli) {
        $Cli = $VenvCli
    } else {
        Write-Error "mcp-trace not found in PATH or $VenvCli"
        exit 1
    }
}

$VenvPy = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$Py = if (Test-Path $VenvPy) { ".venv\Scripts\python.exe" } else { "python" }

$TmpDir = Join-Path ([System.IO.Path]::GetTempPath()) ("mcp-trace-demo-" + [System.Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $TmpDir | Out-Null

try {
    Push-Location $RepoRoot
    $DbPath = Join-Path $TmpDir "traces.db"
    $ReportPath = Join-Path $TmpDir "trace-report.md"

    $Requests = @(
        '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"demo","version":"1.0"}}}'
        '{"jsonrpc":"2.0","method":"notifications/initialized"}'
        '{"jsonrpc":"2.0","id":2,"method":"tools/list"}'
        '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"add","arguments":{"a":7,"b":35}}}'
        '{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"echo","arguments":{"message":"hello mcp-trace"}}}'
        '{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"fail_tool","arguments":{}}}'
    )

    $Requests | & $Cli proxy --db $DbPath --session demo-session -- $Py tests/dummy_mcp_server.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & $Cli inspect --db $DbPath --session demo-session --md $ReportPath
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    Write-Host "`nGenerated files in ${TmpDir}:"
    Get-ChildItem $TmpDir | Format-Table Name, Length
}
finally {
    Pop-Location -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force $TmpDir -ErrorAction SilentlyContinue
}
