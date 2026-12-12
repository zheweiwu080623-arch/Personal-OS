# status.ps1 —— 一屏看清 Pigeon 与 Planner 的状态（P1-8 重写版）
#
# 改动要点（2026-09-19）：
#   * 不再解析任何日志文本；两个应用都输出 app-status.v1，这里只读 JSON；
#   * 公共逻辑抽到同目录 common.ps1，两个托盘以后共用；
#   * 新增 -NoPause：自动化/脚本调用时不等人按键。
#
# 用法：
#   powershell -NoProfile -ExecutionPolicy Bypass -File status.ps1
#   powershell -NoProfile -ExecutionPolicy Bypass -File status.ps1 -NoPause
param(
    [switch]$NoPause,
    [switch]$Json,
    [string]$PigeonRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
)
$ErrorActionPreference = 'SilentlyContinue'

# 输出被重定向（管道/文件）时改用 UTF-8，避免中文被控制台代码页降级成 "?"；
# 直接双击/交互运行时不动，保持终端自己的编码。
if ([Console]::IsOutputRedirected) {
    try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
}

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $here 'common.ps1')

Write-Host ''
Write-Host '  Pigeon · Planner 状态（读 app-status.v1，不看日志）' -ForegroundColor Cyan

$pigeon = Get-PigeonAppStatus
$planner = Get-PlannerAppStatus

if ($Json) {
    # 机器可读输出：直接吐两份 app-status.v1，便于测试与其他脚本消费
    [pscustomobject]@{ pigeon = $pigeon; planner = $planner } | ConvertTo-Json -Depth 8
    exit 0
}

Write-AppStatus -Status $pigeon -Title 'Pigeon（邮件桥）'
Write-AppStatus -Status $planner -Title 'Planner（日程管家）'

Write-Host ''
$overall = 'ok'
foreach ($st in @($pigeon, $planner)) {
    if ($st -and ($st.state -eq 'warn' -or $st.state -eq 'error')) { $overall = 'warn' }
    if ($st -and $st.state -eq 'error') { $overall = 'error' }
}
$line = if ($overall -eq 'ok') { '两个应用都正常 ✓' } elseif ($overall -eq 'warn') { '有项目需要注意 !' } else { '有应用不正常 ✗' }
Write-Host ("  总览：$line") -ForegroundColor (Get-StateColor -State $overall)
Write-Host ''

if (-not $NoPause) {
    Read-Host '  按回车退出'
}
