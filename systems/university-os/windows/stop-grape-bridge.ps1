param()

$ErrorActionPreference = "SilentlyContinue"
$root = Split-Path $PSScriptRoot -Parent
$pidFile = Join-Path $root "personal\resources\bridge-serve.pid"

if (-not (Test-Path -LiteralPath $pidFile)) {
  Write-Output "No bridge PID file was found."
  exit 0
}

$bridgePid = [int](Get-Content -LiteralPath $pidFile -Raw).Trim()
$proc = Get-CimInstance Win32_Process -Filter "ProcessId=$bridgePid"
if (-not $proc -or $proc.CommandLine -notmatch "resource\s+bridge-serve") {
  Remove-Item -LiteralPath $pidFile -Force
  Write-Output "The stale PID file was cleaned up; no process was stopped."
  exit 0
}

Stop-Process -Id $bridgePid -Force
Remove-Item -LiteralPath $pidFile -Force
Write-Output "The Cairn grape bridge has stopped."
