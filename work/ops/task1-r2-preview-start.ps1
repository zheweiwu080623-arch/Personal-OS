param(
  [int]$Port = 36971
)

$ErrorActionPreference = 'Stop'
$WorktreeRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$CairnRoot = Join-Path $WorktreeRoot 'apps\cairn'
$DataRoot = Join-Path $WorktreeRoot 'work\tmp\task1-r2-preview'
$CairnData = Join-Path $DataRoot 'cairn-data'
$UosData = Join-Path $DataRoot 'uos-data'
$Ledger = Join-Path $DataRoot 'schedule-ledger'
$Inbox = Join-Path $CairnData 'schedule-loop-inbox'
$Intake = Join-Path $CairnData 'schedule-loop\intake.jsonl'
$Projection = Join-Path $UosData 'schedule_loop\proposal_view.json'
$Trace = Join-Path $UosData 'schedule_loop\runs_trace.json'
$RuntimeFile = Join-Path $DataRoot 'preview-runtime.json'
$LogDir = Join-Path $DataRoot 'logs'
$Wallpapers = Join-Path $DataRoot 'wallpapers'
$EmptyShare = Join-Path $DataRoot 'share'
$EmptySend = Join-Path $DataRoot 'send-roots'
$EmptyMusic = Join-Path $DataRoot 'music-empty'
$Python = if ($env:TASK1_PREVIEW_PYTHON) { $env:TASK1_PREVIEW_PYTHON } else { (Join-Path ([Environment]::GetFolderPath('UserProfile')) 'scoop\apps\python\3.14.7\python.exe') }
$Node = (Get-Command node -ErrorAction Stop).Source
$RunPy = Join-Path $WorktreeRoot 'systems\university-os\run.py'

if ($Port -eq 3210 -or $Port -eq 3211) { throw 'Preview cannot use production Cairn ports 3210/3211.' }
if (-not (Test-Path -LiteralPath $CairnRoot)) { throw "Cairn root not found: $CairnRoot" }
if (-not (Test-Path -LiteralPath $Python)) { throw "Python 3.14 not found: $Python" }
if (-not (Test-Path -LiteralPath $RunPy)) { throw "University OS run.py not found: $RunPy" }

$busy = Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue |
  Where-Object { $_.LocalPort -in @($Port, ($Port + 1)) }
if ($busy) { throw "Preview ports $Port/$($Port + 1) are already in use." }

if (Test-Path -LiteralPath $RuntimeFile) {
  try {
    $old = Get-Content -LiteralPath $RuntimeFile -Raw | ConvertFrom-Json
    if ($old.pid -and (Get-Process -Id ([int]$old.pid) -ErrorAction SilentlyContinue)) {
      throw "Preview is already running at $($old.url) with pid $($old.pid)."
    }
  } catch {
    if ($_.Exception.Message -like 'Preview is already running*') { throw }
  }
}

$directories = @(
  $DataRoot, $CairnData, (Join-Path $CairnData 'capabilities'), $Inbox,
  (Split-Path -Parent $Intake), $UosData, (Join-Path $UosData 'store'),
  (Join-Path $UosData 'events'), (Join-Path $UosData 'schedule_loop'),
  (Join-Path $UosData 'learning_loop'), (Join-Path $UosData 'research_loop\receipts'),
  $Ledger, $LogDir, $Wallpapers, $EmptyShare, $EmptySend, $EmptyMusic
)
foreach ($dir in $directories) {
  if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
}

$uosConfig = @{
  python = $Python
  run_py = $RunPy
  data_dir = $UosData
  flags = @('-X', 'utf8')
} | ConvertTo-Json -Depth 5
[IO.File]::WriteAllText(
  (Join-Path $CairnData 'capabilities\_uos.json'),
  $uosConfig + [Environment]::NewLine,
  (New-Object Text.UTF8Encoding($false))
)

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
$env:SCHEDULE_LOOP_WRITEBACK_DIR = $UosData
$env:SCHEDULE_LOOP_PROJECTION_PATH = $Projection
$env:SCHEDULE_LOOP_RUNS_TRACE_PATH = $Trace
$env:LEARNING_LOOP_INDEX_PATH = Join-Path $UosData 'learning_loop\index.json'
$env:SCHEDULE_LOOP_INTAKE_PATH = $Intake
$env:SCHEDULE_LOOP_INBOX_DIR = $Inbox
$env:SCHEDULE_LOOP_BRIDGE = 'off'
$env:SCHEDULE_LOOP_PYTHON = $Python
$env:PLANNER_WALLPAPER_DIR = $Wallpapers
$env:PLANNER_SEND_ROOTS = $EmptySend
$env:CAIRN_SHARE_DIR = $EmptyShare
$env:CODEX_CLI = Join-Path $DataRoot 'codex-not-connected.exe'
$env:OPEN = '0'

$stdout = Join-Path $LogDir 'preview-stdout.log'
$stderr = Join-Path $LogDir 'preview-stderr.log'
$process = Start-Process -FilePath $Node -ArgumentList @('server.mjs') -WorkingDirectory $CairnRoot `
  -WindowStyle Hidden -PassThru -RedirectStandardOutput $stdout -RedirectStandardError $stderr

$url = "http://127.0.0.1:$Port/"
$healthUri = "$url" + 'api/health'
$ready = $false
for ($attempt = 0; $attempt -lt 120; $attempt++) {
  try {
    $health = Invoke-RestMethod -Uri $healthUri -TimeoutSec 2
    if ($health.ok -eq $true) { $ready = $true; break }
  } catch { }
  if ($process.HasExited) { break }
  Start-Sleep -Milliseconds 250
}
if (-not $ready) {
  if (-not $process.HasExited) { Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue }
  throw "Preview failed to become healthy. See $stderr"
}

# The desktop preview is local-only. Disable Cairn's optional LAN mobile listener
# in the isolated preview database; this does not touch production settings.
$mobileUri = "$url" + 'api/mobile'
try {
  Invoke-RestMethod -Method Post -Uri $mobileUri -ContentType 'application/json' `
    -Body '{"lan_enabled":false}' -TimeoutSec 5 | Out-Null
} catch {
  Write-Warning "Preview started, but the isolated LAN mobile listener could not be disabled: $($_.Exception.Message)"
}

$musicUri = "$url" + 'api/music/scan'
try {
  Invoke-RestMethod -Method Post -Uri $musicUri -ContentType 'application/json' `
    -Body (@{ dir = $EmptyMusic } | ConvertTo-Json) -TimeoutSec 5 | Out-Null
} catch {
  Write-Warning "Preview started, but the isolated music directory could not be selected: $($_.Exception.Message)"
}

$runtime = @{
  schema = 'personal-os.task1.r2-preview-runtime.v1'
  pid = $process.Id
  port = $Port
  url = $url
  entry = "$url#/today"
  worktree = $WorktreeRoot
  data_root = $DataRoot
  cairn_data = $CairnData
  uos_data = $UosData
  ledger = $Ledger
  stdout = $stdout
  stderr = $stderr
  started_at = (Get-Date).ToString('o')
} | ConvertTo-Json -Depth 6
[IO.File]::WriteAllText($RuntimeFile, $runtime + [Environment]::NewLine, (New-Object Text.UTF8Encoding($false)))

Write-Output "PREVIEW_URL=$url"
Write-Output "PREVIEW_ENTRY=$url#/today"
Write-Output "PREVIEW_PID=$($process.Id)"
Write-Output "PREVIEW_DATA=$DataRoot"
