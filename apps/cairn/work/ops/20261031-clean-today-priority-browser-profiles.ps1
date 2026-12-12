$ErrorActionPreference = 'Stop'

$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$evidence = [IO.Path]::GetFullPath((Join-Path $repo 'work\evidence'))
$prefix = $evidence.TrimEnd('\') + '\'
$processMarker = $prefix + 'today-priority-browser-'

if (-not (Test-Path -LiteralPath $evidence -PathType Container)) {
  Write-Output 'No evidence directory; nothing to clean.'
  exit 0
}

$targetProcessIds = @(Get-CimInstance Win32_Process | Where-Object {
  $_.Name -in @('chrome.exe', 'msedge.exe') -and
  $_.CommandLine -and
  $_.CommandLine.IndexOf($processMarker, [StringComparison]::OrdinalIgnoreCase) -ge 0
} | Select-Object -ExpandProperty ProcessId)
if ($targetProcessIds.Count -gt 0) {
  Stop-Process -Id $targetProcessIds -Force -ErrorAction SilentlyContinue
  Start-Sleep -Milliseconds 800
}
Write-Output "Stopped generated browser processes: $($targetProcessIds.Count)"

$roots = Get-ChildItem -LiteralPath $evidence -Directory -Filter 'today-priority-browser-*'
$removed = 0
foreach ($root in $roots) {
  $resolvedRoot = [IO.Path]::GetFullPath($root.FullName)
  if (-not $resolvedRoot.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Refusing out-of-scope evidence path: $resolvedRoot"
  }
  $profile = [IO.Path]::GetFullPath((Join-Path $resolvedRoot 'profile'))
  $expected = [IO.Path]::GetFullPath((Join-Path $resolvedRoot 'profile'))
  if ($profile -ne $expected -or (Split-Path -Leaf $profile) -ne 'profile') {
    throw "Refusing unexpected profile path: $profile"
  }
  if (Test-Path -LiteralPath $profile -PathType Container) {
    Remove-Item -LiteralPath $profile -Recurse -Force
    $removed += 1
  }
}

Write-Output "Removed generated Chrome profile directories: $removed"

$probe = [IO.Path]::GetFullPath((Join-Path $evidence 'chrome-dom-probe'))
if ($probe.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase) -and
    (Split-Path -Leaf $probe) -eq 'chrome-dom-probe') {
  if (Test-Path -LiteralPath $probe -PathType Container) {
    Remove-Item -LiteralPath $probe -Recurse -Force
    Write-Output 'Removed generated chrome-dom-probe directory.'
  }
}
