$ErrorActionPreference = 'Stop'
$WorktreeRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$DataRoot = Join-Path $WorktreeRoot 'work\tmp\task1-r1-preview'
$RuntimeFile = Join-Path $DataRoot 'preview-runtime.json'

if (-not (Test-Path -LiteralPath $RuntimeFile)) {
  Write-Output 'Preview is not running: runtime file is absent.'
  exit 0
}

$runtime = Get-Content -LiteralPath $RuntimeFile -Raw | ConvertFrom-Json
if ([int]$runtime.port -eq 3210 -or [int]$runtime.port -eq 3211) {
  throw 'Refusing to stop a production Cairn port.'
}
$process = Get-Process -Id ([int]$runtime.pid) -ErrorAction SilentlyContinue
if (-not $process) {
  Write-Output "Preview process is already stopped (pid $($runtime.pid))."
  exit 0
}

Stop-Process -Id $process.Id
Write-Output "Stopped Task1 preview pid $($process.Id) on port $($runtime.port)."
Write-Output "Preview data remains at $($runtime.data_root)."
