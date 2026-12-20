$ErrorActionPreference = 'Stop'
$WorktreeRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$RuntimeFile = Join-Path $WorktreeRoot 'work\tmp\task1-r31-preview\preview-runtime.json'
if (-not (Test-Path -LiteralPath $RuntimeFile)) { Write-Output 'R3.1 preview is not running.'; exit 0 }
$runtime = Get-Content -LiteralPath $RuntimeFile -Raw | ConvertFrom-Json
if ([int]$runtime.port -in @(3210,3211,35971,36971,37971)) { throw 'Refusing to stop production, R1, R2 or R3 preview.' }

function Get-ListenerPid([int]$port) {
  $row = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($row) { return [int]$row.OwningProcess }
  return 0
}

$expected = @(
  @{ name='host'; pid=[int]$runtime.companion_host_pid; guard='host' },
  @{ name='bridge'; pid=[int]$runtime.bridge_pid; guard='bridge' },
  @{ name='cairn'; pid=[int]$runtime.cairn_pid; guard='cairn' }
)
foreach ($entry in $expected) {
  if (-not $entry.pid) { continue }
  $process = Get-Process -Id $entry.pid -ErrorAction SilentlyContinue
  if (-not $process) { continue }
  $allowed = $false
  if ($entry.guard -eq 'host') {
    try { $allowed = $process.Path.StartsWith((Join-Path $WorktreeRoot 'work\tmp\companion-host'), [StringComparison]::OrdinalIgnoreCase) } catch { }
  } elseif ($entry.guard -eq 'bridge') {
    $allowed = (Get-ListenerPid ([int]$runtime.bridge_port)) -eq $entry.pid
  } elseif ($entry.guard -eq 'cairn') {
    $allowed = (Get-ListenerPid ([int]$runtime.port)) -eq $entry.pid
  }
  if ($allowed) {
    Stop-Process -Id $process.Id
    Write-Output "Stopped R3.1 $($entry.name) pid $($process.Id)"
  } else {
    Write-Warning "Skipped R3.1 $($entry.name) pid $($entry.pid): process identity or listener no longer matches the isolated preview."
  }
}
$liveProfile = Join-Path $WorktreeRoot 'work\tmp\task1-r31-vscode-profile-live'
$liveCode = Get-CimInstance Win32_Process -Filter "Name='Code.exe'" -ErrorAction SilentlyContinue |
  Where-Object { $_.CommandLine -and $_.CommandLine.IndexOf($liveProfile, [StringComparison]::OrdinalIgnoreCase) -ge 0 }
foreach ($process in $liveCode) {
  Stop-Process -Id ([int]$process.ProcessId) -Force -ErrorAction SilentlyContinue
  Write-Output "Stopped isolated R3.1 live VS Code process pid $($process.ProcessId)"
}
Write-Output "R3.1 preview data remains at $($runtime.data_root)"
