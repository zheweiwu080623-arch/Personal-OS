# 幂等看护：Pigeon 没在跑就把它拉起来（隐藏窗口）；代码更新过就自动重启换新。
# 判断依据是心跳文件与 pid 文件，不依赖进程枚举权限。
param([switch]$Force)
$ErrorActionPreference = 'SilentlyContinue'

$here = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$script = Join-Path $here 'pigeon.py'
$config = Join-Path $here 'pigeon.config.json'
$runner = Join-Path $here 'windows\pigeon-runner.vbs'
$heartbeat = Join-Path $here 'pigeon.heartbeat'
$pidFile = Join-Path $here 'pigeon.pid'
$log = Join-Path $here 'ensure-pigeon.log'

function Write-EnsureLog($message) {
    "$(Get-Date -Format o) $message" | Add-Content -LiteralPath $log -Encoding UTF8
}

if (-not (Test-Path $script)) { Write-EnsureLog "pigeon.py missing: $script"; exit 1 }
if (-not (Test-Path $config)) { Write-EnsureLog "config missing, run --init first"; exit 1 }

# 代码比进程新（或显式要求重启）：先停掉旧进程，否则改了代码也不会生效
if (Test-Path $pidFile) {
    $info = $null
    try { $info = (Get-Content -LiteralPath $pidFile -Raw) | ConvertFrom-Json } catch { $info = $null }
    if ($info -and $info.pid) {
        $alive = Get-Process -Id ([int]$info.pid) -ErrorAction SilentlyContinue
        if ($alive) {
            $staleCode = $false
            if ($Force) { $staleCode = $true }
            else {
                try {
                    $scriptTime = (Get-Item -LiteralPath $script).LastWriteTime
                    $started = [datetime]::Parse($info.started_at)
                    if ($scriptTime -gt $started) { $staleCode = $true }
                } catch { }
            }
            if ($staleCode) {
                Write-EnsureLog "restarting pid $($info.pid) (force=$Force)"
                Stop-Process -Id ([int]$info.pid) -Force -ErrorAction SilentlyContinue
                Start-Sleep -Seconds 2
                $restart = $true
            } else {
                exit 0
            }
        }
    }
}

# 轮询间隔默认 45 秒，留出余量：心跳超过 5 分钟没更新就认为进程已死
$staleAfterSec = 300
if ($restart) {
    Write-EnsureLog 'restart requested -> starting fresh process'
} elseif (Test-Path $heartbeat) {
    $stamp = (Get-Content -LiteralPath $heartbeat -Raw).Trim()
    $beatTime = $null
    try { $beatTime = [datetime]::Parse($stamp) } catch { $beatTime = $null }
    if ($beatTime) {
        $age = [int]((Get-Date) - $beatTime).TotalSeconds
        if ($age -lt $staleAfterSec -and $age -gt -$staleAfterSec) { exit 0 }
        Write-EnsureLog "heartbeat stale ($age sec) -> restarting"
    } else {
        Write-EnsureLog "heartbeat unreadable ('$stamp') -> restarting"
    }
} else {
    Write-EnsureLog 'no heartbeat yet -> starting'
}

if (Test-Path $runner) {
    Start-Process -FilePath 'wscript.exe' -ArgumentList @("`"$runner`"") -WindowStyle Hidden
} else {
    $pythonExe = (Get-Command python).Source
    $pythonw = Join-Path (Split-Path $pythonExe) 'pythonw.exe'
    if (Test-Path $pythonw) { $pythonExe = $pythonw }
    Start-Process -FilePath $pythonExe -ArgumentList @("`"$script`"", '--loop') -WorkingDirectory $here -WindowStyle Hidden
}
exit 0
