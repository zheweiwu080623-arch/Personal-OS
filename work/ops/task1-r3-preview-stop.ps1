$ErrorActionPreference = 'Stop'
$WorktreeRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$RuntimeFile = Join-Path $WorktreeRoot 'work\tmp\task1-r3-preview\preview-runtime.json'
if (-not (Test-Path -LiteralPath $RuntimeFile)) { Write-Output 'R3 preview is not running.'; exit 0 }
$runtime = Get-Content -LiteralPath $RuntimeFile -Raw | ConvertFrom-Json
if ([int]$runtime.port -in @(3210,3211,35971,36971)) { throw 'Refusing to stop production, R1, or R2 preview.' }
foreach ($entry in @(@{ name='host'; pid=$runtime.companion_host_pid }, @{ name='bridge'; pid=$runtime.bridge_pid }, @{ name='cairn'; pid=$runtime.cairn_pid })) {
  if ($entry.pid) {
    $process = Get-Process -Id ([int]$entry.pid) -ErrorAction SilentlyContinue
    if ($process) { Stop-Process -Id $process.Id; Write-Output "Stopped R3 $($entry.name) pid $($process.Id)" }
  }
}
Write-Output "R3 preview data remains at $($runtime.data_root)"
