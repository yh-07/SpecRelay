#!/usr/bin/env pwsh
# SpecRelay launcher: local copy first, then $env:RELAY_TOOL (dir containing relay.py).
$relay = Join-Path $PSScriptRoot "relay.py"
if (-not (Test-Path $relay) -and $env:RELAY_TOOL) { $relay = Join-Path $env:RELAY_TOOL "relay.py" }
if (-not (Test-Path $relay)) {
  Write-Error "relay: set RELAY_TOOL to the shared SpecRelay tools/relay directory, or put it on PATH"
  exit 3
}
$py = Get-Command py -ErrorAction SilentlyContinue
if ($py) { & py -3 $relay @args } else { & python $relay @args }
exit $LASTEXITCODE
