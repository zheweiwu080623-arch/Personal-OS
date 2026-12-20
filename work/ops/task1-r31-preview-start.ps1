param(
  [int]$Port = 38971,
  [int]$BridgePort = 38974,
  [switch]$NoWindow
)

$ErrorActionPreference = 'Stop'
$WorktreeRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$CairnRoot = Join-Path $WorktreeRoot 'apps\cairn'
$DataRoot = Join-Path $WorktreeRoot 'work\tmp\task1-r31-preview'
$CairnData = Join-Path $DataRoot 'cairn-data'
$UosData = Join-Path $DataRoot 'uos-data'
$EmptyMusic = Join-Path $DataRoot 'music-empty'
$EmptyWallpapers = Join-Path $DataRoot 'wallpapers-empty'
$LogDir = Join-Path $DataRoot 'logs'
$RuntimeFile = Join-Path $DataRoot 'preview-runtime.json'
$SessionFile = Join-Path $DataRoot 'companion-session.json'
$TraceFile = Join-Path $DataRoot 'bridge-trace.jsonl'
$HostDir = Join-Path $WorktreeRoot 'work\tmp\companion-host'
$BridgeScript = Join-Path $CairnRoot 'companion\bridge.mjs'
$Python = if ($env:UOS_PYTHON) { $env:UOS_PYTHON } else { (Join-Path ([Environment]::GetFolderPath('UserProfile')) 'scoop\apps\python\3.14.7\python.exe') }
$RunPy = Join-Path $WorktreeRoot 'systems\university-os\run.py'
$Node = (Get-Command node -ErrorAction Stop).Source

$ProtectedPorts = @(3210,3211,35971,35972,36971,36972,37971,37972)
if ($Port -in $ProtectedPorts -or $BridgePort -in $ProtectedPorts) { throw 'R3.1 preview cannot reuse production, R1, R2 or R3 ports.' }
if ($BridgePort -eq $Port -or $BridgePort -eq ($Port + 1)) { throw 'R3.1 bridge port must be separate from Cairn and mobile ports.' }
if (-not (Test-Path -LiteralPath $CairnRoot)) { throw 'Cairn root not found.' }
if (-not (Test-Path -LiteralPath $Python)) { throw 'Python runtime not found.' }
if (-not (Test-Path -LiteralPath $RunPy)) { throw 'University OS run.py not found.' }

$busy = Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue |
  Where-Object { $_.LocalPort -in @($Port, ($Port + 1), $BridgePort) }
if ($busy) { throw "R3.1 Preview ports $Port/$($Port + 1)/$BridgePort are already in use." }

if (Test-Path -LiteralPath $RuntimeFile) {
  $old = Get-Content -LiteralPath $RuntimeFile -Raw | ConvertFrom-Json
  if ($old.cairn_pid -and (Get-Process -Id ([int]$old.cairn_pid) -ErrorAction SilentlyContinue)) {
    throw "R3.1 Preview is already running at $($old.url) with pid $($old.cairn_pid)."
  }
}

$directories = @($DataRoot,$CairnData,(Join-Path $CairnData 'capabilities'),$UosData,(Join-Path $UosData 'store'),$EmptyMusic,$EmptyWallpapers,$LogDir,(Join-Path $DataRoot 'companion-state'),$HostDir)
foreach ($dir in $directories) { if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null } }

$uosConfig = @{ python = $Python; run_py = $RunPy; data_dir = $UosData; flags = @('-X','utf8') } | ConvertTo-Json -Depth 5
[IO.File]::WriteAllText((Join-Path $CairnData 'capabilities\_uos.json'), $uosConfig + [Environment]::NewLine, (New-Object Text.UTF8Encoding($false)))

Get-ChildItem Env: | Where-Object {
  $_.Name -match '^(SCHEDULE_LOOP_|LEARNING_LOOP_|WORKSPACE_|UOS_|PLANNER_WALLPAPER_DIR$|PLANNER_SEND_ROOTS$|CAIRN_SHARE_DIR$|CODEX_CLI$)'
} | ForEach-Object { Remove-Item -LiteralPath ("Env:" + $_.Name) -ErrorAction SilentlyContinue }

$env:PORT = [string]$Port
$env:MOBILE_PORT = [string]($Port + 1)
$env:PLANNER_DATA_DIR = $CairnData
$env:UNIVERSITY_OS_DATA = $UosData
$env:UOS_DATA_DIR = $UosData
$env:UOS_PYTHON = $Python
$env:UOS_RUN_PY = $RunPy
$env:SCHEDULE_LOOP_BRIDGE = 'off'
$env:PLANNER_WALLPAPER_DIR = $EmptyWallpapers
$env:OPEN = '0'

$cairnOut = Join-Path $LogDir 'cairn.out.log'
$cairnErr = Join-Path $LogDir 'cairn.err.log'
$cairn = Start-Process -FilePath $Node -ArgumentList @('server.mjs') -WorkingDirectory $CairnRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput $cairnOut -RedirectStandardError $cairnErr
$url = "http://127.0.0.1:$Port/"
$ready = $false
for ($attempt = 0; $attempt -lt 160; $attempt++) {
  try { $health = Invoke-RestMethod -Uri ($url + 'api/health') -TimeoutSec 2; if ($health.ok -eq $true) { $ready = $true; break } } catch { }
  if ($cairn.HasExited) { break }
  Start-Sleep -Milliseconds 200
}
if (-not $ready) {
  if (-not $cairn.HasExited) { Stop-Process -Id $cairn.Id -Force -ErrorAction SilentlyContinue }
  throw "R3.1 Cairn preview failed to become healthy. See $cairnErr"
}

try { Invoke-RestMethod -Method Post -Uri ($url + 'api/mobile') -ContentType 'application/json' -Body '{"lan_enabled":false}' -TimeoutSec 5 | Out-Null } catch { Write-Warning 'Could not disable isolated mobile listener.' }
try { Invoke-RestMethod -Method Post -Uri ($url + 'api/music/scan') -ContentType 'application/json' -Body (@{ dir = $EmptyMusic } | ConvertTo-Json) -TimeoutSec 5 | Out-Null } catch { Write-Warning 'Could not select isolated music directory.' }

$env:PERSONAL_OS_API_BASE = "http://127.0.0.1:$Port"
$env:COMPANION_BRIDGE_PORT = [string]$BridgePort
$env:COMPANION_SESSION_FILE = $SessionFile
$env:COMPANION_TRACE_FILE = $TraceFile
$bridgeOut = Join-Path $LogDir 'bridge.out.log'
$bridgeErr = Join-Path $LogDir 'bridge.err.log'
$bridge = Start-Process -FilePath $Node -ArgumentList @('"' + $BridgeScript + '"') -WorkingDirectory $CairnRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput $bridgeOut -RedirectStandardError $bridgeErr
for ($attempt = 0; $attempt -lt 80; $attempt++) {
  if (Test-Path -LiteralPath $SessionFile) { break }
  if ($bridge.HasExited) { break }
  Start-Sleep -Milliseconds 150
}
if (-not (Test-Path -LiteralPath $SessionFile)) {
  if (-not $bridge.HasExited) { Stop-Process -Id $bridge.Id -Force -ErrorAction SilentlyContinue }
  if (-not $cairn.HasExited) { Stop-Process -Id $cairn.Id -Force -ErrorAction SilentlyContinue }
  throw "Companion bridge did not create its local session file. See $bridgeErr"
}
$session = Get-Content -LiteralPath $SessionFile -Raw | ConvertFrom-Json
$bridgeUrl = [string]$session.bridge_url
$bridgeHealth = Invoke-RestMethod -Uri ($bridgeUrl + '/v1/health') -TimeoutSec 3
if ($bridgeHealth.ok -ne $true) { throw 'Companion bridge health check failed.' }

$hostExe = Join-Path $HostDir 'PersonalOSCompanion.exe'
$source = Join-Path $CairnRoot 'shell\CompanionShell.cs'
$needsBuild = -not (Test-Path -LiteralPath $hostExe) -or ((Get-Item -LiteralPath $source).LastWriteTimeUtc -gt (Get-Item -LiteralPath $hostExe).LastWriteTimeUtc)
if ($needsBuild) {
  if (-not $env:PERSONAL_OS_WEBVIEW2_SDK_ROOT) {
    $candidates = @(
      (Join-Path $CairnRoot 'shell\sdk'),
      (Join-Path $WorktreeRoot '..\desktop-companion-vscode\apps\cairn\shell\sdk')
    )
    foreach ($candidate in $candidates) {
      if (Test-Path -LiteralPath (Join-Path $candidate 'Microsoft.Web.WebView2.WinForms.dll')) { $env:PERSONAL_OS_WEBVIEW2_SDK_ROOT = [IO.Path]::GetFullPath($candidate); break }
    }
  }
  if (-not $env:PERSONAL_OS_WEBVIEW2_SDK_ROOT) { throw 'WebView2 SDK was not found; set PERSONAL_OS_WEBVIEW2_SDK_ROOT.' }
  $env:OUT = $HostDir
  & cmd.exe /c (Join-Path $CairnRoot 'shell\build-companion.cmd') | Out-Null
  if ($LASTEXITCODE -ne 0) { throw 'Native Companion host build failed.' }
}

$tokenEncoded = [Uri]::EscapeDataString([string]$session.token)
$apiEncoded = [Uri]::EscapeDataString("http://127.0.0.1:$Port")
$companionUrl = "$bridgeUrl/companion.html#token=$tokenEncoded&api=$apiEncoded"
$env:PERSONAL_OS_COMPANION_URL = $companionUrl
$env:PERSONAL_OS_COMPANION_STATE_DIR = Join-Path $DataRoot 'companion-state'
$hostProcess = $null
if (-not $NoWindow) { $hostProcess = Start-Process -FilePath $hostExe -WorkingDirectory $HostDir -PassThru }

$runtime = @{
  schema = 'personal-os.task1.r31-preview-runtime.v1'
  url = $url
  entry = "$url#/projects"
  companion_url = "$bridgeUrl/companion.html"
  companion_bridge_url = $bridgeUrl
  companion_session_file = $SessionFile
  companion_host_pid = if ($hostProcess) { $hostProcess.Id } else { $null }
  bridge_pid = $bridge.Id
  cairn_pid = $cairn.Id
  port = $Port
  bridge_port = $BridgePort
  mobile_port = $Port + 1
  data_root = $DataRoot
  worktree = $WorktreeRoot
  started_at = (Get-Date).ToString('o')
} | ConvertTo-Json -Depth 5
[IO.File]::WriteAllText($RuntimeFile, $runtime + [Environment]::NewLine, (New-Object Text.UTF8Encoding($false)))

Write-Output "R31_PREVIEW_URL=$url"
Write-Output "R31_COMPANION_URL=$bridgeUrl/companion.html"
Write-Output "R31_WORD_BRIDGE_URL=$bridgeUrl/word-companion/taskpane.html"
Write-Output "R31_SESSION_FILE=$SessionFile"
Write-Output "R31_CAIRN_PID=$($cairn.Id)"
Write-Output "R31_BRIDGE_PID=$($bridge.Id)"
Write-Output "R31_HOST_PID=$(if ($hostProcess) { $hostProcess.Id } else { 'not-launched' })"
