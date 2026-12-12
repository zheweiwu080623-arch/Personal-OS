# install-scheduled-guard.ps1 —— 注册 / 移除 Pigeon 兜底看护计划任务
#
# 这个任务做两件事：
#   1) 登录时跑一次 pigeon-guard.ps1；
#   2) 之后每 5 分钟再跑一次（已经正常时它立刻退出，几乎不耗资源）。
# 关键点：任务由「任务计划程序」启动，父进程是系统服务，
# 因此不属于 Codex 桌面端（或任何应用）的进程树，应用更新杀不到它。
#
# 用法：
#   powershell -NoProfile -ExecutionPolicy Bypass -File install-scheduled-guard.ps1
#   powershell -NoProfile -ExecutionPolicy Bypass -File install-scheduled-guard.ps1 -Remove
param(
    [string]$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path,
    [switch]$Remove,
    [switch]$NoStart,
    [switch]$Status
)

$ErrorActionPreference = 'Stop'
$taskName = 'PigeonBridgeGuard'
$guard = Join-Path $Root 'windows\pigeon-guard.ps1'
$launcher = Join-Path $Root 'windows\pigeon-guard-launch.py'
$loopLauncher = Join-Path $Root 'windows\pigeon-guard-loop-launch.py'
$pythonw = Join-Path (Split-Path -Parent (Get-Command python.exe).Source) 'pythonw.exe'
$guardLog = Join-Path $Root 'pigeon.guard.log'

if (-not (Test-Path -LiteralPath $pythonw)) { throw "Cannot find pythonw.exe: $pythonw" }
if (-not (Test-Path -LiteralPath $launcher)) { throw "Cannot find launcher: $launcher" }

if ($Status) {
    $task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    if (-not $task) { Write-Host "计划任务 {0} 不存在" -f $taskName; exit 1 }
    Write-Host ("任务：{0}  状态：{1}" -f $task.TaskName, $task.State)
    foreach ($t in $task.Triggers) {
        Write-Host ("  触发：{0}  重复：{1}  持续：{2}" -f $t.CimClass.CimClassName,
            $t.Repetition.Interval, $t.Repetition.Duration)
    }
    foreach ($a in $task.Actions) { Write-Host ("  动作：{0} {1}" -f $a.Execute, $a.Arguments) }
    $info = Get-ScheduledTaskInfo -TaskName $taskName
    Write-Host ("  上次运行：{0}  结果：0x{1:X}  下次运行：{2}" -f $info.LastRunTime, $info.LastTaskResult, $info.NextRunTime)
    if (Test-Path -LiteralPath $guardLog) {
        Write-Host '  最近的看护日志：'
        Get-Content -LiteralPath $guardLog -Tail 6 -Encoding UTF8 | ForEach-Object { Write-Host ('    ' + $_) }
    }
    exit 0
}

if ($Remove) {
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "已移除计划任务：$taskName"
    exit 0
}

if (-not (Test-Path -LiteralPath $guard)) { throw "找不到 $guard" }

# pythonw has no console. The launcher starts the PowerShell guard with
# CREATE_NO_WINDOW, so neither the task host nor the child can create a window.
$action = New-ScheduledTaskAction -Execute $pythonw `
    -Argument ('"' + $launcher + '"') -WorkingDirectory $Root
$logon = New-ScheduledTaskTrigger -AtLogOn
$repeat = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes 5) -RepetitionDuration (New-TimeSpan -Days 3650)
$principal = New-ScheduledTaskPrincipal -UserId ($env:USERDOMAIN + '\' + $env:USERNAME) `
    -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -Hidden
$description = 'Pigeon 兜底看护：每 5 分钟检查后台进程与托盘，被外部结束（例如应用更新带走了整棵进程树）时自动拉起'

# 不是每台机器都允许普通用户注册「登录时」触发的计划任务（那需要管理员权限）。
# 逐级退让：登录+定时 → 仅定时 → 仅定时（不带自定义凭据）。
$registered = $false
$attempts = @(
    @{ Label = '登录 + 每 5 分钟'; Triggers = @($logon, $repeat); Principal = $principal },
    @{ Label = '仅每 5 分钟';      Triggers = @($repeat);          Principal = $principal },
    @{ Label = '仅每 5 分钟（默认凭据）'; Triggers = @($repeat);   Principal = $null }
)
foreach ($attempt in $attempts) {
    try {
        if ($attempt.Principal) {
            Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $attempt.Triggers `
                -Principal $attempt.Principal -Settings $settings -Description $description -Force `
                -ErrorAction Stop | Out-Null
        } else {
            Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $attempt.Triggers `
                -Settings $settings -Description $description -Force -ErrorAction Stop | Out-Null
        }
        $registered = $true
        Write-Host ("已注册计划任务 {0}（{1}）" -f $taskName, $attempt.Label) -ForegroundColor Green
        break
    } catch {
        Write-Host ("注册失败（{0}）：{1}" -f $attempt.Label, $_.Exception.Message) -ForegroundColor Yellow
    }
}

if (-not $registered) {
    Write-Host '无法注册计划任务：改用登录自启的常驻看护（效果相同，只是开机后才会生效）' -ForegroundColor Yellow
    $loopLnk = Join-Path ([Environment]::GetFolderPath('Startup')) 'PigeonGuard.lnk'
    if (Test-Path -LiteralPath $loopLauncher) {
        $ws = New-Object -ComObject WScript.Shell
        $s = $ws.CreateShortcut($loopLnk)
        $s.TargetPath = $pythonw
        $s.Arguments = '"' + $loopLauncher + '"'
        $s.WorkingDirectory = $Root
        $s.WindowStyle = 7
        $s.Description = 'Pigeon 兜底看护（每 5 分钟检查一次）'
        $icon = Join-Path $Root 'app.ico'
        if (Test-Path -LiteralPath $icon) { $s.IconLocation = $icon }
        $s.Save()
        Write-Host ("已创建开机自启：{0}" -f $loopLnk)
        Start-Process -FilePath $pythonw -ArgumentList ('"' + $loopLauncher + '"') -WindowStyle Hidden
    } else {
        Write-Host ("缺少 {0}，没有可用的兜底方案" -f $loopLauncher) -ForegroundColor Red
    }
    exit 0
}

if (-not $NoStart) {
    Write-Host '立即执行一次……'
    Start-ScheduledTask -TaskName $taskName
    Start-Sleep -Seconds 10
    if (Test-Path -LiteralPath $guardLog) {
        Get-Content -LiteralPath $guardLog -Tail 5 -Encoding UTF8
    } else {
        Write-Host '（看护日志还没生成：这一次一切正常，无需干预）'
    }
}
