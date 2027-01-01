# Windows wrapper: export the repo to text bundles. Arguments are passed through, e.g.
#   pwsh scripts/export-src-txt.ps1 --limit-kb 200
#   pwsh scripts/export-src-txt.ps1 --restore specrelay-src-part1.txt --dest restored
$py = if (Get-Command py -ErrorAction SilentlyContinue) { @('py', '-3') } else { @('python') }
& $py[0] $py[1..($py.Length - 1)] (Join-Path $PSScriptRoot 'export_src_txt.py') @args
exit $LASTEXITCODE
