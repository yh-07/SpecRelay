#!/usr/bin/env pwsh
$py = Get-Command py -ErrorAction SilentlyContinue
if ($py) {
  & py -3 "$PSScriptRoot/relay.py" @args
} else {
  & python "$PSScriptRoot/relay.py" @args
}
exit $LASTEXITCODE
