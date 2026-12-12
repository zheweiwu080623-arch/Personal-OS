# pigeon-guard-loop.ps1 —— 常驻版兜底看护（计划任务注册不了时的退路）
#
# 每 5 分钟调用一次 pigeon-guard.ps1；用全局互斥量保证同时只有一个常驻看护。
# 注意：这个进程是"看着看护的那个看护"，所以启动它的人不要是 Codex 桌面端
# 之类的应用——由登录自启（wscript）拉起最稳妥。
param(
    [string]$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path,
    [int]$IntervalSec = 300
)

$ErrorActionPreference = 'SilentlyContinue'
$guard = Join-Path $Root 'windows\pigeon-guard.ps1'

$createdNew = $false
try {
    $mutex = New-Object System.Threading.Mutex($true, 'Global\PigeonGuardLoop_v1', [ref]$createdNew)
} catch { $createdNew = $true }
if (-not $createdNew) { exit 0 }

while ($true) {
    try {
        & $guard -Root $Root   # 同进程调用，不再新建 PowerShell（2026-09-19 修）
    } catch { }
    Start-Sleep -Seconds $IntervalSec
}
