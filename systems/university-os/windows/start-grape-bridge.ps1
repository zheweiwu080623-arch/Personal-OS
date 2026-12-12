param(
  [int]$Port = 3212,
  [string]$HostName = "127.0.0.1"
)

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$runPy = Join-Path $root "run.py"
$extensionDir = Join-Path $root "extensions\grape-bridge"
$dataDir = Join-Path $root "personal"
$resourceDir = Join-Path $dataDir "resources"
$stdoutLog = Join-Path $resourceDir "bridge-serve.log"
$stderrLog = Join-Path $resourceDir "bridge-serve.err.log"
$pidFile = Join-Path $resourceDir "bridge-serve.pid"

New-Item -ItemType Directory -Force -Path $resourceDir | Out-Null

$pythonCandidates = @(
  "$env:USERPROFILE\scoop\apps\python\3.14.7\python.exe",
  "$env:USERPROFILE\scoop\apps\python\current\python.exe",
  "$env:USERPROFILE\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe",
  (Get-Command python -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Source)
) | Where-Object { $_ -and (Test-Path -LiteralPath $_) }
if (-not $pythonCandidates) {
  throw "Python was not found; cannot start the local bridge."
}
$python = $pythonCandidates | Select-Object -First 1

# Generate the local token and extension config without printing the token.
& $python -X utf8 $runPy resource bridge-init --host $HostName --port $Port --extension-dir $extensionDir |
  Out-Null
if ($LASTEXITCODE -ne 0) {
  throw "bridge-init failed with exit code $LASTEXITCODE."
}

$healthUrl = "http://${HostName}:${Port}/health"
try {
  $health = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 2
  if ($health.ok) {
    Write-Output "Cairn grape bridge is already online: $healthUrl"
    exit 0
  }
} catch {
  # Start the service when no healthy listener is present.
}

$listener = Get-NetTCPConnection -LocalAddress $HostName -LocalPort $Port -State Listen `
  -ErrorAction SilentlyContinue | Select-Object -First 1
if ($listener) {
  throw "Port $Port is already used by PID $($listener.OwningProcess)."
}

$argLine = @(
  "-X",
  "utf8",
  ('"' + $runPy + '"'),
  "resource",
  "bridge-serve",
  "--host",
  $HostName,
  "--port",
  "$Port",
  "--extension-dir",
  ('"' + $extensionDir + '"')
) -join " "

$proc = Start-Process -FilePath $python -ArgumentList $argLine -WorkingDirectory $root `
  -WindowStyle Hidden -PassThru `
  -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog
$proc.Id | Set-Content -LiteralPath $pidFile -Encoding ascii

$deadline = (Get-Date).AddSeconds(10)
do {
  Start-Sleep -Milliseconds 300
  try {
    $health = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 1
    if ($health.ok) {
      Write-Output "Cairn grape bridge started: $healthUrl"
      Write-Output "Extension config: $extensionDir\config.local.js"
      exit 0
    }
  } catch {
    # Wait for the child process to start listening.
  }
} while ((Get-Date) -lt $deadline)

throw "The grape bridge did not start within 10 seconds. See $stderrLog"
