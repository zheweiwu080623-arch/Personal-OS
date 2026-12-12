param(
    [string]$Pythonw = ""
)

$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $Here
$RunPy = Join-Path $Root "run.py"
$DataDir = Join-Path $Root "personal"
$TaskName = "PersonalOSObservationGuard"

if (-not $Pythonw) {
    if ($env:UNIVERSITY_OS_PYTHON) {
        $Pythonw = Join-Path (Split-Path -Parent $env:UNIVERSITY_OS_PYTHON) "pythonw.exe"
    }
}
if (-not $Pythonw -and (Get-Command scoop -ErrorAction SilentlyContinue)) {
    $prefix = (& scoop prefix python 2>$null | Select-Object -First 1)
    if ($prefix) { $Pythonw = Join-Path $prefix "pythonw.exe" }
}
if (-not $Pythonw) {
    $cmd = Get-Command pythonw.exe -ErrorAction SilentlyContinue
    if ($cmd) { $Pythonw = $cmd.Source }
}
if (-not $Pythonw -or -not (Test-Path -LiteralPath $Pythonw)) {
    throw "pythonw.exe not found; pass -Pythonw <absolute path>"
}
if (-not (Test-Path -LiteralPath $RunPy)) {
    throw "run.py not found: $RunPy"
}

function Quote([string]$Value) {
    return '"' + $Value.Replace('"', '\"') + '"'
}

$arguments = "-X utf8 $(Quote $RunPy) --data-dir $(Quote $DataDir) " +
             "observe daemon ensure --interval 900 --timeout 900 --quiet"
$action = New-ScheduledTaskAction -Execute $Pythonw -Argument $arguments -WorkingDirectory $Root
$logon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$repeat = New-ScheduledTaskTrigger -Once -At ((Get-Date).AddMinutes(1)) `
    -RepetitionInterval (New-TimeSpan -Minutes 5) `
    -RepetitionDuration (New-TimeSpan -Days 3650)

$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 2) `
    -Hidden

Register-ScheduledTask -TaskName $TaskName `
    -Action $action `
    -Trigger @($logon, $repeat) `
    -Principal $principal `
    -Settings $settings `
    -Description "Keep Personal OS observation daemon alive without a console window." `
    -Force | Out-Null

Start-ScheduledTask -TaskName $TaskName
Write-Output "Installed and started scheduled task: $TaskName"
Write-Output "Pythonw: $Pythonw"
Write-Output "Run: $RunPy"
Write-Output "Data: $DataDir"
