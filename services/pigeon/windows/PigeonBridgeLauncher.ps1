# PigeonBridgeLauncher.ps1 —— Pigeon 统一启动器（托盘 + 看护 + 邮件桥）
#
# 解决的问题：
#   1) 以前「后台邮件桥」和「托盘图标」是两个互不相干的程序，必须分别启动；
#      现在由本脚本一个进程同时负责：启动并看护 pigeon.py --loop、显示托盘图标。
#   2) 邮件桥进程挂掉后没人拉起（实测 9/15 17:56 心跳停止、进程消失，一直到 20:11 都没恢复）。
#
# 用法：
#   powershell -NoProfile -ExecutionPolicy Bypass -File PigeonBridgeLauncher.ps1 -Root "[PIGEON_SOURCE_ROOT]"
#   或 -Action start|stop|status|install-autostart|remove-autostart（供安装脚本调用）
param(
  [string]$Root = '',
  [string]$Action = ''
)

$ErrorActionPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

# ---------------------------------------------------------------- 路径与状态文件
if ([string]::IsNullOrWhiteSpace($Root)) {
  $here = Split-Path -Parent $MyInvocation.MyCommand.Path
  $Root = Split-Path -Parent $here
}
try { $Root = (Resolve-Path -LiteralPath $Root -ErrorAction Stop).Path } catch { }

$winDir      = Join-Path $Root 'windows'
$scriptPath  = Join-Path $Root 'pigeon.py'
$configPath  = Join-Path $Root 'pigeon.config.json'
$startVbs    = Join-Path $winDir 'pigeon-start.vbs'
$pidPath     = Join-Path $Root 'pigeon.pid'
$beatPath    = Join-Path $Root 'pigeon.heartbeat'
$logPath     = Join-Path $Root 'launcher.log'
# 看护脚本自己的"我还在"标记：后台进程会反过来看住这个文件，
# 托盘被意外结束（例如由某个会话拉起后被连带杀掉）时自动把它拉回来。
$launcherStatePath = Join-Path $Root 'pigeon.launcher.json'
$launcherBeatPath  = Join-Path $Root 'pigeon.launcher.heartbeat'
$launcherOffPath   = Join-Path $Root 'pigeon.launcher.off'
# 用户在托盘里选「退出并停止邮件桥」时写下的标记：兜底看护（计划任务）看到它
# 就不再自动拉起，直到用户自己再启动一次（启动时会把它删掉）。
$stopPath          = Join-Path $Root 'pigeon.stop'
# 快捷方式文件名必须是纯 ASCII：中文名在本机代码页下会被 WScript.Shell 写成 '??' 并保存失败
$lnkPath     = Join-Path ([Environment]::GetFolderPath('Startup')) 'PigeonBridge.lnk'
$lnkLegacy   = @(
  (Join-Path ([Environment]::GetFolderPath('Startup')) 'Pigeon 邮件桥.lnk'),
  (Join-Path ([Environment]::GetFolderPath('Startup')) 'Pigeon ??.lnk')
)
$runKey      = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$runName     = 'PigeonEmailBridge'
$taskName    = 'PigeonEmailBridgeLauncher'
$beatMaxAge  = 180      # 心跳超过 3 分钟没更新 = 进程僵死（后台每 20 秒写一次心跳）

function Write-LauncherLog([string]$message) {
  try {
    if ((Test-Path -LiteralPath $logPath) -and ((Get-Item -LiteralPath $logPath).Length -gt 262144)) {
      Move-Item -LiteralPath $logPath -Destination ($logPath + '.1') -Force
    }
    ("{0}  {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $message) |
      Add-Content -LiteralPath $logPath -Encoding UTF8
  } catch { }
}

function Resolve-Pythonw {
  $candidates = @()
  if ($Root) { $candidates += (Join-Path $Root '.venv\Scripts\pythonw.exe') }
  $candidates += (Join-Path $env:USERPROFILE 'scoop\shims\pythonw.exe')
  $candidates += (Join-Path $env:USERPROFILE 'scoop\apps\python\current\pythonw.exe')
  $candidates += (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\pythonw.exe')
  $candidates += (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\pythonw.exe')
  $candidates += (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\pythonw.exe')
  foreach ($c in $candidates) {
    if ($c -and (Test-Path -LiteralPath $c)) { return $c }
  }
  $cmd = Get-Command pythonw.exe -ErrorAction SilentlyContinue
  if ($cmd) { return $cmd.Source }
  $cmd = Get-Command python.exe -ErrorAction SilentlyContinue
  if ($cmd) { return $cmd.Source }
  return $null
}

function Get-DaemonProcess {
  if (-not (Test-Path -LiteralPath $pidPath)) { return $null }
  $info = $null
  try { $info = (Get-Content -LiteralPath $pidPath -Raw) | ConvertFrom-Json } catch { $info = $null }
  if (-not $info -or -not $info.pid) { return $null }
  return (Get-Process -Id ([int]$info.pid) -ErrorAction SilentlyContinue)
}

function Get-HeartbeatAge {
  if (-not (Test-Path -LiteralPath $beatPath)) { return -1 }
  try {
    $stamp = (Get-Content -LiteralPath $beatPath -Raw).Trim()
    $t = [datetime]::Parse($stamp)
    return [int]((Get-Date) - $t).TotalSeconds
  } catch { return -1 }
}

function Update-LauncherBeat {
  # 告诉后台进程"看护还活着"。后台的 guard_launcher() 靠这个文件反向看护托盘。
  try {
    # 用 .NET 直接写 UTF-8 不带 BOM：Set-Content -Encoding UTF8 在 PowerShell 5.1 下会加 BOM，
    # 别的语言读这个时间戳时会被 BOM 绊一下（这就是"心跳读不出来"的老坑）。
    [IO.File]::WriteAllText($launcherBeatPath, (Get-Date).ToString('o'), (New-Object Text.UTF8Encoding($false)))
  } catch { }
}

function Write-LauncherState {
  try {
    $json = @{
      pid        = $PID
      started_at = (Get-Date).ToString('o')
      script     = $PSCommandPath
    } | ConvertTo-Json -Compress
    [IO.File]::WriteAllText($launcherStatePath, $json, (New-Object Text.UTF8Encoding($false)))
  } catch { }
}

function Stop-Daemon {
  $proc = Get-DaemonProcess
  if ($proc) {
    Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
    Write-LauncherLog ("已停止邮件桥 pid {0}" -f $proc.Id)
    Start-Sleep -Milliseconds 800
    return $true
  }
  return $false
}

function Start-Daemon {
  if (-not (Test-Path -LiteralPath $scriptPath)) { Write-LauncherLog "找不到 $scriptPath"; return $false }
  if (-not (Test-Path -LiteralPath $configPath)) { Write-LauncherLog '还没有 pigeon.config.json，请先跑一次 python pigeon.py --init'; return $false }
  $pythonw = Resolve-Pythonw
  if (-not $pythonw) { Write-LauncherLog '找不到 pythonw.exe，无法启动邮件桥'; return $false }
  Start-Process -FilePath $pythonw -ArgumentList @('pigeon.py', '--loop') -WorkingDirectory $Root -WindowStyle Hidden
  Write-LauncherLog ("已启动邮件桥（{0}）" -f $pythonw)
  Start-Sleep -Milliseconds 1200
  return $true
}

function Restart-Daemon {
  Stop-Daemon | Out-Null
  return (Start-Daemon)
}

# ---------------------------------------------------------------- 开机自启
function Get-AutostartMode {
  if (Test-Path -LiteralPath $lnkPath) { return 'lnk' }
  try {
    $v = (Get-ItemProperty -Path $runKey -Name $runName -ErrorAction Stop).$runName
    if ($v) { return 'run' }
  } catch { }
  if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) { return 'task' }
  return 'none'
}

function Set-AutostartLnk {
  $ws = New-Object -ComObject WScript.Shell
  $s = $ws.CreateShortcut($lnkPath)
  $s.TargetPath = (Join-Path $env:WINDIR 'System32\wscript.exe')
  $s.Arguments = '"' + $startVbs + '"'
  $s.WorkingDirectory = $Root
  $s.WindowStyle = 7
  $s.Description = 'Pigeon 邮件桥（开机后台运行：托盘 + 邮件桥一体）'
  $icon = Join-Path $Root 'app.ico'
  if (Test-Path -LiteralPath $icon) { $s.IconLocation = $icon }
  $s.Save()
  foreach ($p in $lnkLegacy) { if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Force -ErrorAction SilentlyContinue } }
  return (Test-Path -LiteralPath $lnkPath)
}

function Set-AutostartRunKey {
  New-Item -Path $runKey -Force | Out-Null
  $value = 'wscript.exe "' + $startVbs + '"'
  Set-ItemProperty -Path $runKey -Name $runName -Value $value -Force
  $check = (Get-ItemProperty -Path $runKey -Name $runName -ErrorAction SilentlyContinue).$runName
  return [bool]$check
}

function Set-AutostartTask {
  $arg = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + (Join-Path $winDir 'PigeonBridgeLauncher.ps1') + '" -Root "' + $Root + '"'
  $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $arg
  $trigger = New-ScheduledTaskTrigger -AtLogOn
  $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew
  Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Force -ErrorAction Stop | Out-Null
  return [bool](Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue)
}

function Install-GuardTask {
  # 兜底看护：每 5 分钟检查一次邮件桥与托盘。它由计划任务服务启动，
  # 因此不属于任何应用的进程树——应用自动更新连带结束进程时也拉得回来。
  # 计划任务注册不了时 install-scheduled-guard.ps1 会自己退化成登录自启的常驻看护。
  param([switch]$Remove)
  try {
    $installer = Join-Path $winDir 'install-scheduled-guard.ps1'
    if (-not (Test-Path -LiteralPath $installer)) { return }
    $psArgs = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden',
                '-File', $installer, '-Root', $Root, '-NoStart')
    if ($Remove) { $psArgs += '-Remove' }
    & powershell.exe @psArgs | Out-Null
    Write-LauncherLog $(if ($Remove) { '兜底看护：已移除' } else { '兜底看护：已注册计划任务（每 5 分钟）' })
  } catch {
    Write-LauncherLog ('兜底看护处理失败：' + $_.Exception.Message)
  }
}

function Enable-Autostart {
  $ErrorActionPreference = 'SilentlyContinue'
  $mode = 'none'
  try { if (Set-AutostartLnk) { Write-LauncherLog '开机自启：已写入启动文件夹快捷方式'; $mode = 'lnk' } } catch { Write-LauncherLog ('快捷方式失败：' + $_.Exception.Message) }
  if ($mode -eq 'none') {
    try { if (Set-AutostartRunKey) { Write-LauncherLog '开机自启：已写入注册表启动项'; $mode = 'run' } } catch { Write-LauncherLog ('注册表失败：' + $_.Exception.Message) }
  }
  if ($mode -eq 'none') {
    try { if (Set-AutostartTask) { Write-LauncherLog '开机自启：已注册计划任务'; $mode = 'task' } } catch { Write-LauncherLog ('计划任务失败：' + $_.Exception.Message) }
  }
  if ($mode -eq 'none') { Write-LauncherLog '开机自启：三种方式都失败（被安全软件或权限拦截）' }
  Install-GuardTask | Out-Null
  return $mode
}

function Disable-Autostart {
  $ErrorActionPreference = 'SilentlyContinue'
  if (Test-Path -LiteralPath $lnkPath) { Remove-Item -LiteralPath $lnkPath -Force }
  foreach ($p in $lnkLegacy) { if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Force } }
  Remove-ItemProperty -Path $runKey -Name $runName -Force -ErrorAction SilentlyContinue
  Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
  Install-GuardTask -Remove | Out-Null
  Write-LauncherLog '开机自启：已关闭'
  return 'none'
}

function Show-AutostartText([string]$mode) {
  switch ($mode) {
    'lnk'  { return '已开启（启动文件夹快捷方式）' }
    'run'  { return '已开启（注册表启动项）' }
    'task' { return '已开启（计划任务）' }
    default { return '未开启' }
  }
}

# ---------------------------------------------------------------- 一次性动作模式
if ($Action -ne '') {
  switch ($Action.ToLower()) {
    'start' {
      if (-not (Get-DaemonProcess)) { Start-Daemon | Out-Null } else { Write-LauncherLog '邮件桥已在运行' }
    }
    'stop' {
      Stop-Daemon | Out-Null
    }
    'restart' {
      Restart-Daemon | Out-Null
    }
    'status' {
      $proc = Get-DaemonProcess
      $age = Get-HeartbeatAge
      Write-Host ('邮件桥：{0}' -f $(if ($proc) { "运行中（pid $($proc.Id)）" } else { '未运行' }))
      Write-Host ('心跳：{0}' -f $(if ($age -ge 0) { "$age 秒前" } else { '读不到' }))
      Write-Host ('开机自启：{0}' -f (Show-AutostartText (Get-AutostartMode)))
    }
    'install-autostart' {
      $mode = Enable-Autostart
      Write-Host ('开机自启：{0}' -f (Show-AutostartText $mode))
    }
    'remove-autostart' {
      Disable-Autostart | Out-Null
      Write-Host '开机自启：已关闭'
    }
    default {
      Write-Host '用法：PigeonBridgeLauncher.ps1 [-Root 目录] [-Action start|stop|restart|status|install-autostart|remove-autostart]'
    }
  }
  exit 0
}

# ---------------------------------------------------------------- 单实例
$createdNew = $false
try {
  $mutex = New-Object System.Threading.Mutex($true, 'Global\PigeonLauncher_v1', [ref]$createdNew)
} catch { $createdNew = $true }
if (-not $createdNew) {
  Write-LauncherLog '已有实例在运行，本次退出'
  exit 0
}

# ---------------------------------------------------------------- 启动即拉起邮件桥
# 自己启动了 = 上一次「关闭托盘（后台继续）」的状态结束；顺便留下自己的 pid 与心跳，
# 供后台进程反向看护（后台发现托盘没了会自动把它拉回来）。
if (Test-Path -LiteralPath $launcherOffPath) {
  Remove-Item -LiteralPath $launcherOffPath -Force -ErrorAction SilentlyContinue
}
if (Test-Path -LiteralPath $stopPath) {
  Remove-Item -LiteralPath $stopPath -Force -ErrorAction SilentlyContinue
}
Write-LauncherState
Update-LauncherBeat
try {
  # 记一笔自己是被谁拉起来的：2026-09-19 托盘和邮件桥被 Codex 更新连带杀掉时，
  # 没有任何线索能说明它们当时挂在哪个进程树下，只能靠下次留证据。
  $me = Get-CimInstance Win32_Process -Filter ("ProcessId = " + $PID) -ErrorAction SilentlyContinue
  $parent = if ($me) { Get-CimInstance Win32_Process -Filter ("ProcessId = " + $me.ParentProcessId) -ErrorAction SilentlyContinue } else { $null }
  Write-LauncherLog ("看护进程启动：pid {0}，父进程 {1}（{2}）" -f $PID,
    $(if ($parent) { $parent.ProcessId } else { '?' }),
    $(if ($parent) { $parent.Name } else { '未知' }))
} catch { }
if (-not (Get-DaemonProcess)) { Start-Daemon | Out-Null }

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

# ---------------------------------------------------------------- tray icons
# Multi-size .ico assets (coloured rounded badge + white pigeon) live in
# windows\pigeon-tray-green|yellow|grey.ico; app.ico is used by the shortcut.
$script:trayIconCache = @{}
function Get-TrayIcon([string]$state) {
  if ($script:trayIconCache.ContainsKey($state)) { return $script:trayIconCache[$state] }
  $icon = $null
  $file = Join-Path $winDir ('pigeon-tray-{0}.ico' -f $state)
  if (Test-Path -LiteralPath $file) {
    try { $icon = New-Object System.Drawing.Icon -ArgumentList $file } catch { $icon = $null }
  }
  if ($icon) {
    Write-LauncherLog ('tray icon asset -> {0}' -f $file)
  } else {
    $fallbackColor = switch ($state) {
      'green'  { [System.Drawing.Color]::FromArgb(46, 184, 92) }
      'yellow' { [System.Drawing.Color]::FromArgb(240, 180, 40) }
      default  { [System.Drawing.Color]::FromArgb(150, 150, 150) }
    }
    $icon = New-DotIcon $fallbackColor
    Write-LauncherLog ('tray icon asset missing -> fallback dot ({0})' -f $state)
  }
  $script:trayIconCache[$state] = $icon
  return $icon
}

# ---------------------------------------------------------------- 托盘
$notify = New-Object System.Windows.Forms.NotifyIcon
$menu = New-Object System.Windows.Forms.ContextMenuStrip

$miStatus  = $menu.Items.Add('状态：读取中…')
$miStatus.Enabled = $false
[void]$menu.Items.Add('-')
$miOpenPanel = $menu.Items.Add('立即收信一次')
$miBudget    = $menu.Items.Add('查看花费看板')
$miLog       = $menu.Items.Add('查看运行日志')
$miFolder    = $menu.Items.Add('打开 Pigeon 文件夹')
[void]$menu.Items.Add('-')
$miRestart   = $menu.Items.Add('重启邮件桥（改过代码后用）')
$miStop      = $menu.Items.Add('停止邮件桥')
$miStart     = $menu.Items.Add('启动邮件桥')
[void]$menu.Items.Add('-')
$miAuto      = $menu.Items.Add('开机自启：读取中…')
[void]$menu.Items.Add('-')
$miExitKeep  = $menu.Items.Add('关闭托盘（邮件桥继续运行）')
$miExitAll   = $menu.Items.Add('退出并停止邮件桥')

$miOpenPanel.add_Click({
  Start-Process -FilePath 'powershell.exe' -ArgumentList @(
    '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $scriptPath, '--once'
  ) -WorkingDirectory $Root
})
$miBudget.add_Click({
  Start-Process -FilePath 'powershell.exe' -ArgumentList @(
    '-NoExit', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $scriptPath, '--budget'
  ) -WorkingDirectory $Root
})
$miLog.add_Click({
  $p = Join-Path $Root 'pigeon.log'
  if (Test-Path -LiteralPath $p) { Start-Process notepad.exe $p } else { Start-Process explorer.exe $Root }
})
$miFolder.add_Click({ Start-Process explorer.exe $Root })
$miStart.add_Click({
  Start-Daemon | Out-Null
  $notify.ShowBalloonTip(5000, 'Pigeon', '邮件桥已启动', [System.Windows.Forms.ToolTipIcon]::Info)
})
$miStop.add_Click({
  Stop-Daemon | Out-Null
  $notify.ShowBalloonTip(5000, 'Pigeon', '邮件桥已停止（托盘仍在，可再启动）', [System.Windows.Forms.ToolTipIcon]::Warning)
})
$miRestart.add_Click({
  Restart-Daemon | Out-Null
  $notify.ShowBalloonTip(5000, 'Pigeon', '邮件桥已重启', [System.Windows.Forms.ToolTipIcon]::Info)
})
$miAuto.add_Click({
  $mode = Get-AutostartMode
  if ($mode -eq 'none') { $mode = Enable-Autostart } else { $mode = Disable-Autostart }
  $miAuto.Text = '开机自启：' + (Show-AutostartText $mode)
  $notify.ShowBalloonTip(6000, 'Pigeon · 开机自启', (Show-AutostartText $mode), [System.Windows.Forms.ToolTipIcon]::Info)
})
$miExitKeep.add_Click({
  $notify.Visible = $false
  # 告诉后台进程"这次是你自己关的"：它就不会在 3 分钟后把托盘又拉起来。
  try { [IO.File]::WriteAllText($launcherOffPath, (Get-Date).ToString('o'), (New-Object Text.UTF8Encoding($false))) } catch { }
  Write-LauncherLog '关闭托盘（邮件桥继续运行）'
  [System.Windows.Forms.Application]::Exit()
})
$miExitAll.add_Click({
  Stop-Daemon | Out-Null
  $notify.Visible = $false
  # 留标记：这次是用户主动全停，兜底看护（计划任务）不要过 5 分钟又把它拉起来
  try { [IO.File]::WriteAllText($stopPath, (Get-Date).ToString('o'), (New-Object Text.UTF8Encoding($false))) } catch { }
  Write-LauncherLog '退出并停止邮件桥'
  [System.Windows.Forms.Application]::Exit()
})

$notify.ContextMenuStrip = $menu
$notify.Visible = $true
$notify.Text = 'Pigeon 邮件桥'

# 界面线程里冒出来的异常不再让看护脚本整个挂掉（2026-09-18）：
# 托盘看护是"唯一还站着的那个"，它自己静默死掉 = 后台进程再没人拉起。
try {
  [System.Windows.Forms.Application]::SetUnhandledExceptionMode('CatchException')
} catch { }
try {
  [System.Windows.Forms.Application]::add_ThreadException({
    param($sender, $e)
    Write-LauncherLog ('界面线程异常（已忽略，看护继续）：' + $e.Exception.Message)
  })
} catch { }

function Update-Tray {
  try {
    $proc = Get-DaemonProcess
    $age = Get-HeartbeatAge
    if ($proc) {
      if ($age -ge 0 -and $age -lt 180) {
        $notify.Icon = Get-TrayIcon 'green'
        $notify.Text = ("Pigeon 正常（pid {0}，心跳 {1} 秒前）" -f $proc.Id, $age)
      } else {
        $notify.Icon = Get-TrayIcon 'yellow'
        $notify.Text = 'Pigeon 进程在，但心跳偏旧（正在确认）'
      }
      $miStatus.Text = ("状态：运行中 pid {0} · 心跳 {1}" -f $proc.Id, $(if ($age -ge 0) { "$age 秒前" } else { '未知' }))
    } else {
      $notify.Icon = Get-TrayIcon 'grey'
      $notify.Text = 'Pigeon 已停止（右键可启动）'
      $miStatus.Text = '状态：未运行'
    }
    $miAuto.Text = '开机自启：' + (Show-AutostartText (Get-AutostartMode))
  } catch {
    Write-LauncherLog ('刷新托盘出错（已忽略）：' + $_.Exception.Message)
  }
}

# ---------------------------------------------------------------- 看护循环
# 2026-09-18 修复「长时间休眠后 Pigeon 自动结束进程」：
#   旧逻辑只看"心跳文件多久没更新"，超过 7 分钟就 Stop-Process + 重新拉起。
#   可电脑一休眠，心跳必然停在上一次写文件的时刻（醒来时可能是几百秒前），
#   于是每次长睡醒来，看护都会先把一个健康的后台进程杀掉再重来；如果这时机器
#   又睡回去、或重启没能起来，结果就是「睡一觉醒来 Pigeon 就没了」。
#   现在改成：
#     ① 后台进程每 20 秒由独立线程写一次心跳，"心跳过期"才真的等于进程卡住；
#        门槛放宽到 180 秒、且要连续 4 次（约 1 分钟）确认才重启；
#     ② 看护自己的计时器出现 >60 秒的长间隔 = 刚睡醒，先给 3 分钟宽限；
#     ③ 整段判断包在 try/catch 里，任何一次出错都不再让看护自己挂着。
$script:staleCount = 0
$script:lastTick   = Get-Date
$script:graceUntil = (Get-Date).AddSeconds(-1)
$watchdog = New-Object System.Windows.Forms.Timer
$watchdog.Interval = 15000
$watchdog.add_Tick({
  try {
    $now = Get-Date
    $gap = ($now - $script:lastTick).TotalSeconds
    $script:lastTick = $now
    if ($gap -gt 60) {
      Write-LauncherLog ("检测到系统休眠 / 挂起约 {0:N0} 秒，恢复后先等 3 分钟再判断" -f $gap)
      $script:graceUntil = $now.AddSeconds(180)
      $script:staleCount = 0
      return
    }
    $proc = Get-DaemonProcess
    if (-not $proc) {
      Write-LauncherLog '发现邮件桥不在运行 -> 自动拉起'
      Start-Daemon | Out-Null
      $script:staleCount = 0
      return
    }
    if ($now -lt $script:graceUntil) { return }
    $age = Get-HeartbeatAge
    if ($age -ge 0 -and $age -gt $beatMaxAge) {
      $script:staleCount++
      Write-LauncherLog ("心跳已 {0} 秒未更新（第 {1} 次确认，进程 pid {2} 仍在）" -f $age, $script:staleCount, $proc.Id)
      if ($script:staleCount -ge 4) {
        Write-LauncherLog ("心跳连续 {0} 秒未更新 -> 重启邮件桥 pid {1}" -f $age, $proc.Id)
        Restart-Daemon | Out-Null
        $script:staleCount = 0
      }
    } elseif ($age -lt 0) {
      # 心跳文件暂时读不到（刚启动、或文件正被改写）：给进程一点时间，不立刻动手
      $script:staleCount++
      if ($script:staleCount -ge 8) {
        Write-LauncherLog '心跳文件始终读不到 -> 重启邮件桥'
        Restart-Daemon | Out-Null
        $script:staleCount = 0
      }
    } else {
      $script:staleCount = 0
    }
  } catch {
    Write-LauncherLog ('看护循环出错（已忽略，继续运行）：' + $_.Exception.Message)
  }
})
$watchdog.Start()
# ---- fix 2026-09-16: repaint the tray icon (the original code painted it only once,
# ---- so the dot was frozen at whatever colour start-up happened to see) ----
$script:trayState = ''
$trayRefreshTimer = New-Object System.Windows.Forms.Timer
$trayRefreshTimer.Interval = 5000
$trayRefreshTimer.add_Tick({
  try {
    Update-LauncherBeat
    $p = Get-DaemonProcess
    $a = Get-HeartbeatAge
    if (-not $p) { $state = 'grey' }
    elseif ($a -ge 0 -and $a -lt 180) { $state = 'green' }
    else { $state = 'yellow' }
    if ($state -ne $script:trayState) {
      $script:trayState = $state
      Write-LauncherLog ("tray state -> {0} (pid={1}, heartbeat={2}s)" -f $state, $(if ($p) { $p.Id } else { 'none' }), $a)
    }
  } catch { }
  try { Update-Tray } catch { }
})
$trayRefreshTimer.Start()

Update-Tray
try {
  $notify.ShowBalloonTip(8000, 'Pigeon', 'Pigeon 邮件桥已启动｜托盘图标：彩色方块 + 白鸽（绿=正常，黄=心跳慢，灰=已停止）', [System.Windows.Forms.ToolTipIcon]::Info)
} catch { }
Write-LauncherLog '启动器已就绪（托盘 + 邮件桥看护，每 15 秒检查一次）'
[System.Windows.Forms.Application]::Run()

