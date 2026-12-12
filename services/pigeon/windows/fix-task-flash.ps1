# fix-task-flash.ps1 —— 修复「每隔几分钟闪一下 PowerShell 窗口」（2026-09-25）
#
# 诊断（Cairn 侧做的，有日志证据）：
#   Pigeon 里有两个**每 5 分钟**触发的计划任务：
#     · PigeonBridgeGuard          （install-scheduled-guard.ps1 注册）
#     · PigeonEmailBridgeWatchdog  （install-autostart.ps1 注册）
#   它们的动作都是 `powershell.exe … -WindowStyle Hidden`；而 -WindowStyle Hidden 是
#   "先把控制台建出来、再隐藏" —— 所以每 5 分钟会在你眼前闪一下黑窗口。
#   （pigeon.guard.log 里每 5 分钟一行，能对上这个节奏。）
#
# 修法：把**已存在的**任务的"动作"换成 `wscript.exe "silent-run.vbs" "<脚本名>"`。
#   wscript 本身没有控制台，再用 Run(cmd, 0, False) 启动 PowerShell → 彻底看不见。
#   Pigeon 的托盘与自启本来就是这么做的，所以这是同一个已经在跑的机制。
#   注意：只改**已存在**的任务（不新建），避免和"启动文件夹快捷方式"重复拉起。
#   也不会启动邮件桥 —— 尊重你在托盘里选的"完全退出"。

param(
    [switch]$SkipTest      # -SkipTest：只改任务、不做"试跑一次"的自检（调试/排障时用）
)
$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $PSScriptRoot
$silent = Join-Path $PSScriptRoot 'silent-run.vbs'
$logPath = Join-Path $root 'pigeon.guard.log'

# 任务名 → 它该跑的脚本（silent-run.vbs 会在 windows\ 目录里找这个脚本）
$map = [ordered]@{
    'PigeonBridgeGuard'          = 'pigeon-guard.ps1'
    'PigeonEmailBridgeWatchdog'  = 'ensure-pigeon.ps1'
    'PigeonEmailBridge'          = 'ensure-pigeon.ps1'
    'PigeonEmailBridgeLauncher'  = 'PigeonLauncher.ps1'
}

Write-Host ''
Write-Host '  Pigeon · 修复「计划任务闪窗」' -ForegroundColor Cyan
Write-Host ('  根目录：{0}' -f $root)
if (-not (Test-Path -LiteralPath $silent)) {
    Write-Host ('  ✗ 找不到隐藏启动器：{0}' -f $silent) -ForegroundColor Red
    exit 1
}

$existing = 0
foreach ($name in $map.Keys) {
    $task = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    if (-not $task) { Write-Host ("  · {0,-28} 不存在，跳过" -f $name) -ForegroundColor DarkGray; continue }
    $existing++
    $arg = ('"' + $silent + '" "' + $map[$name] + '"')
    $action = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument $arg
    try {
        Set-ScheduledTask -TaskName $name -Action $action -ErrorAction Stop | Out-Null
        Write-Host ("  ✅ {0,-28} 已改为隐藏启动" -f $name) -ForegroundColor Green
    } catch {
        Write-Host ("  ✗ {0,-28} 改不了：{1}" -f $name, $_.Exception.Message) -ForegroundColor Red
    }
}
if ($existing -eq 0) { Write-Host '  （一个 Pigeon 计划任务都没找到 —— 那闪窗可能不是任务引起的，把这一屏截图发我）' -ForegroundColor Yellow }

Write-Host ''
Write-Host '  现在这些任务的动作（要全是 wscript.exe 才对）：' -ForegroundColor Cyan
foreach ($name in $map.Keys) {
    $t = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    if (-not $t) { continue }
    foreach ($a in $t.Actions) {
        $ok = if ($a.Execute -match 'wscript') { '✅' } else { '⚠️' }
        Write-Host ("    {0} {1,-28} {2} {3}" -f $ok, $name, $a.Execute, $a.Arguments)
    }
}

if (-not $SkipTest) {
    Write-Host ''
    $before = if (Test-Path -LiteralPath $logPath) { (Get-Content -LiteralPath $logPath -Tail 1) } else { '' }
    Write-Host '  试跑一次隐藏启动器（不弹窗）…'
    & wscript.exe $silent 'pigeon-guard.ps1'
    Start-Sleep -Seconds 8
    $after = if (Test-Path -LiteralPath $logPath) { (Get-Content -LiteralPath $logPath -Tail 1) } else { '' }
    if ($after -and ($after -ne $before)) {
        Write-Host '  ✅ 隐藏启动器有效（看护日志出现了新的一行）' -ForegroundColor Green
        Write-Host ('     最新一行：{0}' -f $after)
    } else {
        Write-Host '  ⚠️ 没看到新的日志行 —— 把这一屏截图发我；要回退见下面。' -ForegroundColor Yellow
    }
}

Write-Host ''
Write-Host '  回退：把 windows\ 下这三个 .bak-20260925-silent 覆盖回原文件，' -ForegroundColor DarkGray
Write-Host '        再跑一次 windows\install-autostart.ps1（不加 -NoStart 才会顺带启动邮件桥）。' -ForegroundColor DarkGray
Write-Host ''
