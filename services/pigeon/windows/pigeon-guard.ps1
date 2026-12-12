# pigeon-guard.ps1 —— Pigeon 兜底看护（由「任务计划程序」每 5 分钟调用一次）
#
# 为什么需要它（2026-09-19 事故）：
#   Codex 桌面端自动更新时会用 ForceTargetApplicationShutdown 关掉自己那一整棵
#   进程树。Pigeon 的托盘和后台进程如果是从 Codex 里启动的（例如让 Codex 帮忙
#   重启），就会一起被带走：日志里没有任何报错、心跳同时停在同一个时刻。
#   本脚本由计划任务服务直接启动，父进程是 svchost，不属于任何应用，
#   所以应用更新/退出都带不走它，它就负责把 Pigeon 重新拉起来。
#
# 判定与动作：
#   * 托盘里选过「完全退出」→ 写 pigeon.stop，本脚本尊重它，什么都不做；
#   * 后台进程和托盘都健康 → 什么都不做；
#   * 托盘健康、后台进程刚出问题 → 交给托盘自己的看护（它 15 秒一次），
#     只有后台进程超过 10 分钟没心跳才强制重来；
#   * 托盘心跳也停了 → 先结束卡死的托盘，再重新拉起（托盘会顺带拉起后台进程）；
#   * 选过「关闭托盘（后台继续）」→ 只拉后台进程，不打扰用户；
#   * 刚睡醒（本脚本自己两次运行间隔 > 10 分钟）→ 本轮不判断，下一轮再说。
param(
    [string]$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path,
    [switch]$Force
)

$ErrorActionPreference = 'SilentlyContinue'

$winDir        = Join-Path $Root 'windows'
$pidPath       = Join-Path $Root 'pigeon.pid'
$beatPath      = Join-Path $Root 'pigeon.heartbeat'
$launcherJson  = Join-Path $Root 'pigeon.launcher.json'
$launcherBeat  = Join-Path $Root 'pigeon.launcher.heartbeat'
$guardBeat     = Join-Path $Root 'pigeon.guard.heartbeat'
$guardLog      = Join-Path $Root 'pigeon.guard.log'
$stopPath      = Join-Path $Root 'pigeon.stop'
$offPath       = Join-Path $Root 'pigeon.launcher.off'
$startVbs      = Join-Path $winDir 'pigeon-start.vbs'
$runnerVbs     = Join-Path $winDir 'pigeon-runner.vbs'

$daemonStaleSec     = 240    # 后台进程心跳超过这个秒数 = 不健康（它每 20 秒写一次）
$launcherStaleSec   = 90     # 托盘心跳超过这个秒数 = 不健康（它每 5 秒写一次）
$launcherStartGrace = 120    # 托盘刚起来、还没写心跳的宽限期
$daemonGiveUpSec    = 600    # 托盘还在但后台进程这么久没心跳 = 让托盘重来
$wakeGapSec         = 600    # 本脚本两次运行间隔超过它 = 刚睡醒

function Write-GuardLog([string]$message) {
    try {
        if ((Test-Path -LiteralPath $guardLog) -and ((Get-Item -LiteralPath $guardLog).Length -gt 262144)) {
            Move-Item -LiteralPath $guardLog -Destination ($guardLog + '.1') -Force
        }
        ("{0}  {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $message) |
            Add-Content -LiteralPath $guardLog -Encoding UTF8
    } catch { }
}

function Write-Stamp([string]$path) {
    try {
        [IO.File]::WriteAllText($path, (Get-Date).ToString('o'), (New-Object Text.UTF8Encoding($false)))
    } catch { }
}

function Get-StampAge([string]$path) {
    if (-not (Test-Path -LiteralPath $path)) { return $null }
    try {
        $stamp = (Get-Content -LiteralPath $path -Raw).Trim()
        return [int]((Get-Date) - [datetime]::Parse($stamp)).TotalSeconds
    } catch { return $null }
}

function Get-ProcSafe([int]$procId) {
    if (-not $procId) { return $null }
    return (Get-Process -Id $procId -ErrorAction SilentlyContinue)
}

function Get-AgeText($value, [string]$empty = '无') {
    if ($null -eq $value) { return $empty }
    return "$value 秒"
}

function Start-Hidden([string]$exe, [string]$arguments) {
    try {
        Start-Process -FilePath $exe -ArgumentList $arguments -WorkingDirectory $Root -WindowStyle Hidden
        return $true
    } catch {
        Write-GuardLog ("拉起失败：{0}" -f $_.Exception.Message)
        return $false
    }
}

# ------------------------------------------------------------------ 现场勘察
$now = Get-Date
$lastRunGap = Get-StampAge $guardBeat
Write-Stamp $guardBeat

if ($Force) { Remove-Item -LiteralPath $stopPath -Force -ErrorAction SilentlyContinue }

$daemonPid = 0
try {
    $info = (Get-Content -LiteralPath $pidPath -Raw) | ConvertFrom-Json
    if ($info -and $info.pid) { $daemonPid = [int]$info.pid }
} catch { }
$daemonProc = Get-ProcSafe $daemonPid
$daemonAge  = Get-StampAge $beatPath

$launcherPid = 0
$launcherStarted = $null
try {
    $lj = (Get-Content -LiteralPath $launcherJson -Raw) | ConvertFrom-Json
    if ($lj -and $lj.pid) { $launcherPid = [int]$lj.pid }
    if ($lj -and $lj.started_at) { $launcherStarted = [datetime]::Parse($lj.started_at) }
} catch { }
$launcherProc = Get-ProcSafe $launcherPid
$launcherAge  = Get-StampAge $launcherBeat

$daemonOk   = ($daemonProc -ne $null) -and ($null -ne $daemonAge) -and ($daemonAge -lt $daemonStaleSec)
$launcherOk = ($launcherProc -ne $null) -and ($null -ne $launcherAge) -and ($launcherAge -lt $launcherStaleSec)

# ------------------------------------------------------------------ 决策
if ($Force) {
    Write-GuardLog '收到 -Force：无条件重启托盘（先结束现有托盘进程）'
    if ($launcherProc) { Stop-Process -Id $launcherPid -Force -ErrorAction SilentlyContinue; Start-Sleep -Milliseconds 600 }
    Start-Hidden 'wscript.exe' ('"' + $startVbs + '"') | Out-Null
return
}

if (Test-Path -LiteralPath $stopPath) {
    Write-GuardLog '用户在托盘里选择了「完全退出」（存在 pigeon.stop），本轮不干预'
return
}

if ($daemonOk -and $launcherOk) { exit 0 }

# 刚睡醒：自己两次运行的间隔被拉长，说明整台机器刚才是挂起的，本轮先不下手
if ($null -ne $lastRunGap -and $lastRunGap -gt $wakeGapSec) {
    Write-GuardLog ("检测到系统刚睡醒（本脚本上次运行是 {0} 秒前），本轮只观察不动作" -f $lastRunGap)
return
}

if (Test-Path -LiteralPath $offPath) {
    # 用户选择「关闭托盘，后台继续」：只保证后台进程活着
    if (-not $daemonOk) {
        Write-GuardLog ("后台进程不健康（pid {0} 存活={1}，心跳 {2}）→ 只拉起后台进程（用户已关托盘）" -f `
            $daemonPid, [bool]$daemonProc, (Get-AgeText $daemonAge))
        Start-Hidden 'wscript.exe' ('"' + $runnerVbs + '"') | Out-Null
    }
return
}

if (-not $launcherOk) {
    if ($launcherProc) {
        Write-GuardLog ("托盘心跳已停 {0}（pid {1}）→ 判定卡死，先结束再重来" -f (Get-AgeText $launcherAge), $launcherPid)
        Stop-Process -Id $launcherPid -Force -ErrorAction SilentlyContinue
        Start-Sleep -Milliseconds 600
    } elseif ($launcherStarted -and (($now - $launcherStarted).TotalSeconds -lt $launcherStartGrace)) {
        Write-GuardLog '托盘进程刚启动，等它自己完成初始化'
return
    }
    Write-GuardLog ("兜底重启：后台进程 存活={0}（心跳 {1}），托盘 存活={2}（心跳 {3}）→ 启动 {4}" -f `
        [bool]$daemonProc, (Get-AgeText $daemonAge), [bool]$launcherProc, (Get-AgeText $launcherAge), $startVbs)
    Start-Hidden 'wscript.exe' ('"' + $startVbs + '"') | Out-Null
return
}

# 托盘还活着，但后台进程不正常：先让托盘自己救，超过 10 分钟才强制重来
if (-not $daemonOk) {
    $age = if ($null -eq $daemonAge) { -1 } else { $daemonAge }
    if ($age -lt 0 -or $age -gt $daemonGiveUpSec) {
        Write-GuardLog ("后台进程心跳异常（{0}）且托盘迟迟没恢复 → 重启托盘（pid {1}）" -f $age, $launcherPid)
        Stop-Process -Id $launcherPid -Force -ErrorAction SilentlyContinue
        Start-Sleep -Milliseconds 600
        Start-Hidden 'wscript.exe' ('"' + $startVbs + '"') | Out-Null
    } else {
        Write-GuardLog ("后台进程心跳 {0}，交给托盘自己的看护处理" -f $age)
    }
}
return
