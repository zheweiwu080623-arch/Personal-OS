# 注册两个计划任务：登录时启动 + 每 5 分钟看护（进程死了自动拉起）
$ErrorActionPreference = 'Stop'

$here = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$ensure = Join-Path $here 'windows\ensure-pigeon.ps1'
$taskName = 'PigeonEmailBridge'
$watchdogName = 'PigeonEmailBridgeWatchdog'

if (-not (Test-Path $ensure)) { throw "找不到 $ensure" }

$action = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$ensure`""
$logon = New-ScheduledTaskTrigger -AtLogOn
$repeat = New-ScheduledTaskTrigger -Once -At (Get-Date).Date `
    -RepetitionInterval (New-TimeSpan -Minutes 5)

$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $logon `
    -Settings $settings -Description 'Pigeon：登录后启动邮件桥' -Force | Out-Null
Register-ScheduledTask -TaskName $watchdogName -Action $action -Trigger $repeat `
    -Settings $settings -Description 'Pigeon：每 5 分钟看护一次' -Force | Out-Null

Write-Host "已注册计划任务：$taskName（登录启动）+ $watchdogName（每 5 分钟看护）" -ForegroundColor Green
Write-Host "立即启动一次……"
& $ensure
Write-Host "完成。想撤销就运行 windows\uninstall-autostart.ps1" -ForegroundColor Green

