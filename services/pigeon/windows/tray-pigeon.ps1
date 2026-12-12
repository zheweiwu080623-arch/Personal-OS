# Pigeon 托盘图标：一眼看到开关状态，右键即可启停。
# 用 Windows 自带的通知区域 API（和你 planner 里的 tray.ps1 同一套做法），不需要装任何东西。
param([string]$Action = '')

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent $scriptDir
$script = Join-Path $root 'pigeon.py'
$config = Join-Path $root 'pigeon.config.json'
$pidFile = Join-Path $root 'pigeon.pid'
$ensure = Join-Path $scriptDir 'ensure-pigeon.ps1'
$install = Join-Path $scriptDir 'install-autostart.ps1'
$uninstall = Join-Path $scriptDir 'uninstall-autostart.ps1'
$logPath = Join-Path $root 'tray-pigeon.log'

<#
  状态读取：与 Planner 的托盘共用同一份 windows\common.ps1（任务 B，2026-09-20）

  这里只用它的两个"不花钱"的只读工具：Test-ProcessId（查进程）和
  Get-HeartbeatAgeSec（看心跳）。**刻意不在 5 秒一次的刷新里调用
  Get-PigeonAppStatus** —— 那会每 5 秒起一个 Python 进程，太浪费；
  完整状态改成菜单里点一下才读（$itemStatus）。
  启停 / 重启逻辑一行没动。
#>
$script:CommonPs1 = $null
foreach ($cand in @(
    $env:PIGEON_COMMON,
    (Join-Path $scriptDir 'common.ps1'),
    (Join-Path $scriptDir 'common.ps1')
  )) {
    if ($cand -and (Test-Path -LiteralPath $cand)) { $script:CommonPs1 = $cand; break }
}
if ($script:CommonPs1) { . $script:CommonPs1 }
$script:HasCommon = [bool](Get-Command Test-ProcessId -ErrorAction SilentlyContinue)

function Write-Log([string]$m) {
    try { ("{0}  {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m) | Add-Content -LiteralPath $logPath -Encoding UTF8 } catch {}
}

function Get-PigeonProcess {
    if (-not (Test-Path -LiteralPath $pidFile)) { return $null }
    try {
        $info = (Get-Content -LiteralPath $pidFile -Raw) | ConvertFrom-Json
        if (-not $info.pid) { return $null }
        return Get-Process -Id ([int]$info.pid) -ErrorAction SilentlyContinue
    } catch { return $null }
}

function Start-Pigeon {
    # 用 Start-Process -WindowStyle Hidden：直接 & powershell 会先弹出控制台窗口再隐藏
    Start-Process -FilePath 'powershell.exe' -WindowStyle Hidden -Wait -ArgumentList @(
        '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $ensure) | Out-Null
    Write-Log 'start requested'
}

function Stop-Pigeon {
    $proc = Get-PigeonProcess
    if ($proc) { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue; Write-Log "stopped pid $($proc.Id)" }
    else { Write-Log 'stop requested but no running pid' }
}

function Restart-Pigeon {
    Start-Process -FilePath 'powershell.exe' -WindowStyle Hidden -Wait -ArgumentList @(
        '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $ensure, '-Force') | Out-Null
    Write-Log 'restart requested'
}

function New-DotIcon([System.Drawing.Color]$color) {
    $bmp = New-Object System.Drawing.Bitmap 16, 16
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = 'AntiAlias'
    $g.Clear([System.Drawing.Color]::Transparent)
    $brush = New-Object System.Drawing.SolidBrush $color
    $g.FillEllipse($brush, 1, 1, 14, 14)
    $pen = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(60, 60, 60)), 1.5
    $g.DrawEllipse($pen, 1, 1, 13, 13)
    $g.Dispose()
    return [System.Drawing.Icon]::FromHandle($bmp.GetHicon())
}

# ---------- 一次性动作模式（供 .cmd 调用）----------
if ($Action -ne '') {
    switch ($Action.ToLower()) {
        'start' { Start-Pigeon }
        'stop' { Stop-Pigeon }
        'restart' { Restart-Pigeon }
        'status' { if (Get-PigeonProcess) { 'running' } else { 'stopped' } }
    }
    exit 0
}

# ---------- 单实例 ----------
$created = $false
$mutex = New-Object System.Threading.Mutex($true, 'PigeonTrayIconSingleton', [ref]$created)
if (-not $created) { exit 0 }
# ---------- Launcher heartbeat (added 2026-10-16 by ops 36) ----------
# pigeon.py's guard_launcher() and the scheduled pigeon-guard.ps1 both decide whether the
# tray is alive by these three files; the retired unified launcher wrote them until
# 2026-10-14, so this standalone tray has to advertise itself the same way. Formats are
# kept identical on purpose - do not change them without touching both watchers:
#   pigeon.launcher.json      {"script":..., "pid":..., "started_at":"<ISO>"}  (once per start)
#   pigeon.launcher.heartbeat <ISO timestamp>, rewritten every 5 s refresh
#   pigeon.launcher.off       written when the user closes the tray: "do not bring it back"
$launcherJsonPath  = Join-Path $root 'pigeon.launcher.json'
$launcherBeatPath  = Join-Path $root 'pigeon.launcher.heartbeat'
$launcherOffPath   = Join-Path $root 'pigeon.launcher.off'
$launcherStartedAt = (Get-Date).ToString('o')

function Write-LauncherBeat {
    try {
        [IO.File]::WriteAllText($launcherBeatPath, (Get-Date).ToString('o'),
                                (New-Object System.Text.UTF8Encoding($false)))
    } catch { }
}

function Write-LauncherOff {
    try {
        [IO.File]::WriteAllText($launcherOffPath, (Get-Date).ToString('o'),
                                (New-Object System.Text.UTF8Encoding($false)))
        Write-Log 'tray closed by user -> wrote pigeon.launcher.off (watchers will not resurrect it)'
    } catch { }
}

# tray is up => the user wants it: clear an earlier "closed" mark and publish our pid
if (Test-Path -LiteralPath $launcherOffPath) {
    Remove-Item -LiteralPath $launcherOffPath -Force -ErrorAction SilentlyContinue
}
try {
    $launcherState = [ordered]@{
        script     = $PSCommandPath
        pid        = $PID
        started_at = $launcherStartedAt
    } | ConvertTo-Json -Compress
    [IO.File]::WriteAllText($launcherJsonPath, $launcherState, (New-Object System.Text.UTF8Encoding($false)))
} catch { }
Write-LauncherBeat
Write-Log ('launcher state written (pid {0})' -f $PID)


# ---------- 托盘 ----------
# Tray icon: prefer windows\pigeon-tray-<state>.ico (the same badge assets the old
# unified launcher used); fall back to a hand-drawn dot only if an asset is missing.
$script:trayIconCache = @{}
function Get-TrayIcon([string]$state) {
    if ($script:trayIconCache.ContainsKey($state)) { return $script:trayIconCache[$state] }
    $icon = $null
    $asset = Join-Path $scriptDir ('pigeon-tray-{0}.ico' -f $state)
    if (Test-Path -LiteralPath $asset) {
        try { $icon = New-Object System.Drawing.Icon -ArgumentList $asset } catch { $icon = $null }
    }
    if ($icon) {
        Write-Log ('tray icon asset -> ' + $asset)
    } else {
        $fallback = switch ($state) {
            'green'  { [System.Drawing.Color]::FromArgb(46, 184, 92) }
            'yellow' { [System.Drawing.Color]::FromArgb(240, 180, 40) }
            default  { [System.Drawing.Color]::FromArgb(150, 150, 150) }
        }
        $icon = New-DotIcon $fallback
        Write-Log ('tray icon asset missing -> fallback dot (' + $state + ')')
    }
    $script:trayIconCache[$state] = $icon
    return $icon
}
$notify = New-Object System.Windows.Forms.NotifyIcon
$menu = New-Object System.Windows.Forms.ContextMenuStrip

$itemStart = $menu.Items.Add('启动 Pigeon')
$itemStop = $menu.Items.Add('停止 Pigeon')
$itemRestart = $menu.Items.Add('重启 Pigeon（代码更新后用）')
[void]$menu.Items.Add('-')
$itemBudget = $menu.Items.Add('查看花费看板')
$itemStatus = $menu.Items.Add('查看状态（读 app-status）')
$itemLog = $menu.Items.Add('查看运行日志')
$itemFolder = $menu.Items.Add('打开 Pigeon 文件夹')
[void]$menu.Items.Add('-')
$itemAutostart = $menu.Items.Add('安装开机自启')
$itemRemoveAutostart = $menu.Items.Add('取消开机自启')
[void]$menu.Items.Add('-')
$itemExit = $menu.Items.Add('关闭这个托盘图标')

$itemStart.add_Click({ Start-Pigeon })
$itemStop.add_Click({ Stop-Pigeon })
$itemRestart.add_Click({ Restart-Pigeon })
$itemBudget.add_Click({
    Start-Process powershell -ArgumentList @('-NoExit', '-Command', "cd '$root'; python pigeon.py --budget")
})
$itemStatus.add_Click({
    # 点一下才去问新包（会起一个 Python 进程，所以不放在定时刷新里）
    $st = $null
    if ($script:HasCommon) { try { $st = Get-PigeonAppStatus } catch { $st = $null } }
    if ($st) {
        $lines = @($st.sections | ForEach-Object { '{0}：{1}' -f $_.label, $_.detail })
        $body = ($lines -join "`n")
        $body += "`n总状态：$($st.state)"
        if ($st.metrics.degraded) { $body += '（降级读数）' }
        $notify.ShowBalloonTip(8000, 'Pigeon · 状态', $body, [System.Windows.Forms.ToolTipIcon]::Info)
    } else {
        $proc = Get-PigeonProcess
        $age = if ($script:HasCommon) { Get-HeartbeatAgeSec -Path (Join-Path $root 'pigeon.heartbeat') } else { $null }
        $body = if ($proc) { "运行中（pid $($proc.Id)）`n心跳：$(if ($null -ne $age) { "$age 秒前" } else { '读不到' })" } else { '已停止（在菜单里点「启动 Pigeon」）' }
        $notify.ShowBalloonTip(8000, 'Pigeon · 状态', $body, [System.Windows.Forms.ToolTipIcon]::Info)
    }
})
$itemLog.add_Click({ Start-Process notepad -ArgumentList (Join-Path $root 'pigeon.log') })
$itemFolder.add_Click({ Start-Process explorer -ArgumentList $root })
$itemAutostart.add_Click({
    Start-Process powershell -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $install) -Wait
})
$itemRemoveAutostart.add_Click({
    Start-Process powershell -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $uninstall) -Wait
})
$itemExit.add_Click({
    Write-LauncherOff
    $notify.Visible = $false
    [System.Windows.Forms.Application]::Exit()
})

$notify.ContextMenuStrip = $menu
$notify.Visible = $true
$notify.Text = 'Pigeon 邮件桥'

$refresh = {
    Write-LauncherBeat
    # 每 5 秒跑一次，只读 pid 文件 + 心跳文件 + 查进程，不起子进程。
    $info = $null
    if (Test-Path -LiteralPath $pidFile) {
        try { $info = (Get-Content -LiteralPath $pidFile -Raw) | ConvertFrom-Json } catch { $info = $null }
    }
    $procId = if ($info -and $info.pid) { [int]$info.pid } else { 0 }
    $alive = if ($script:HasCommon) { Test-ProcessId -ProcessId $procId } else { [bool](Get-PigeonProcess) }
    $age = if ($script:HasCommon) { Get-HeartbeatAgeSec -Path (Join-Path $root 'pigeon.heartbeat') } else { $null }
    if (-not $alive) {
        $proc = Get-PigeonProcess   # 兼容 common.ps1 读不到的老情况
        $alive = [bool]$proc
    }
    if ($alive) {
        if ($null -ne $age -and $age -gt 180) {
            # 进程还在但心跳停了：以前只看 pid 文件是看不出来的
            $notify.Icon = Get-TrayIcon 'yellow'
            $notify.Text = "Pigeon 运行中但心跳 $age 秒没更新（右键看状态）"
        } else {
            $notify.Icon = Get-TrayIcon 'green'
            $notify.Text = 'Pigeon 运行中（右键可停止/重启）'
        }
    } else {
        $notify.Icon = Get-TrayIcon 'grey'
        $notify.Text = 'Pigeon 已停止（右键可启动）'
    }
}

& $refresh
$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 5000
$timer.add_Tick($refresh)
$timer.Start()
Write-Log 'tray icon started'

[System.Windows.Forms.Application]::Run()
