param(
  [switch]$InstallStartup,
  [int]$Port = 3212
)

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$extensionDir = Join-Path $root "extensions\grape-bridge"
$startScript = Join-Path $PSScriptRoot "start-grape-bridge.ps1"

& $startScript -Port $Port
if (-not (Test-Path -LiteralPath (Join-Path $extensionDir "config.local.js"))) {
  throw "The extension config was not generated."
}

if ($InstallStartup) {
  $startupDir = [Environment]::GetFolderPath("Startup")
  $shortcutPath = Join-Path $startupDir "Cairn Grape Bridge.lnk"
  $powershell = (Get-Command powershell.exe -ErrorAction Stop).Source
  $shell = New-Object -ComObject WScript.Shell
  $shortcut = $shell.CreateShortcut($shortcutPath)
  $shortcut.TargetPath = $powershell
  $shortcut.Arguments = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$startScript`" -Port $Port"
  $shortcut.WorkingDirectory = $root
  $shortcut.Description = "Start the local Cairn Grape Bridge"
  $shortcut.Save()
  Write-Output "Startup shortcut installed: $shortcutPath"
}

Write-Output ""
Write-Output "Next:"
Write-Output "1. Enable Developer mode on the Edge extensions page."
Write-Output "2. Click Load unpacked."
Write-Output "3. Select: $extensionDir"
Write-Output "4. Open the logged-in pt.sjtu.edu.cn page and click the extension."

Start-Process -FilePath "explorer.exe" -ArgumentList ('"' + $extensionDir + '"')
Start-Process -FilePath "msedge.exe" -ArgumentList "edge://extensions/"
