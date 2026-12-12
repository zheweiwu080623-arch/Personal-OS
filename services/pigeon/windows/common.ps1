# Pigeon / Planner 脚本公共工具（P1-8）
#
# 三条规矩：
#   1) 进程与健康状态一律"读 JSON / 查进程"，**不解析日志文本**；
#   2) 探测只读：本文件不做任何结束进程、改配置的动作；
#   3) 本文件必须存成 UTF-8 with BOM —— PowerShell 5.1 才能正确读中文。
$ErrorActionPreference = 'SilentlyContinue'

# 2026-10-08：这里原来还写死着一个 Planner 的绝对路径（带用户名，而且那条路径早就没了）。
# Planner 现在只通过它的 HTTP 接口找（下面的 CommonPlannerUrl），所以那个常量一起删了。
$script:CommonPigeonRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$script:CommonPlannerUrl = 'http://127.0.0.1:3210'

function Get-PigeonRoot { return $script:CommonPigeonRoot }

function Test-ProcessId {
    param([int]$ProcessId)
    if (-not $ProcessId) { return $false }
    # 只查询、不操作；Windows 上绝不用 os.kill(pid,0) 之类的写法（那会真的结束进程）
    return [bool](Get-Process -Id $ProcessId -ErrorAction SilentlyContinue)
}

function Get-HeartbeatAgeSec {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { return $null }
    try {
        $stamp = (Get-Content -LiteralPath $Path -Raw).Trim()
        $t = [datetime]::Parse($stamp)
        return [int]((Get-Date) - $t).TotalSeconds
    } catch { return $null }
}

function Invoke-JsonGet {
    param([string]$Url, [int]$TimeoutSec = 8)
    try { return Invoke-RestMethod -Uri $Url -TimeoutSec $TimeoutSec } catch { return $null }
}

function Get-PythonExe {
    # 不同启动方式下 PATH 可能不一样（托盘、计划任务、终端），这里按顺序找一个能用的
    foreach ($name in @('python.exe', 'python', 'py')) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if ($cmd -and $cmd.Source) { return $cmd.Source }
    }
    $candidates = @(
        (Join-Path $env:USERPROFILE 'scoop\shims\python.exe'),
        (Join-Path $env:USERPROFILE 'scoop\apps\python\current\python.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'),
        'C:\Python313\python.exe'
    )
    foreach ($c in $candidates) {
        if ($c -and (Test-Path -LiteralPath $c)) { return $c }
    }
    return $null
}

function Get-PigeonAppStatus {
    # 优先问新包（app-status.v1）；新包不可用时用 pid 文件 + 心跳拼一个降级对象。
    $root = Get-PigeonRoot
    $raw = $null
    $py = Get-PythonExe
    if ($py) {
        # 必须在 pigeon 根目录下执行：`python -m pigeon` 靠当前目录把包加进 sys.path
        Push-Location -LiteralPath $root
        try { $raw = (& $py -X utf8 -m pigeon app-status --root $root 2>$null | Out-String) } catch { $raw = $null } finally { Pop-Location }
    }
    if ($raw) {
        try {
            $obj = $raw | ConvertFrom-Json
            if ($obj -and $obj.schema -eq 'app-status.v1') { return $obj }
        } catch { }
    }
    $pidInfo = $null
    try { $pidInfo = (Get-Content -LiteralPath (Join-Path $root 'pigeon.pid') -Raw) | ConvertFrom-Json } catch { }
    $procId = if ($pidInfo) { [int]$pidInfo.pid } else { 0 }
    $alive = Test-ProcessId -ProcessId $procId
    $age = Get-HeartbeatAgeSec -Path (Join-Path $root 'pigeon.heartbeat')
    $state = if (-not $alive) { 'error' } elseif ($null -eq $age -or $age -gt 180) { 'warn' } else { 'ok' }
    return [pscustomobject]@{
        schema   = 'app-status.v1'
        app      = 'pigeon'
        running  = [bool]$alive
        pid      = $procId
        state    = $state
        sections = @([pscustomobject]@{
            id = 'core'; label = '轮询进程'
            state = $(if ($alive) { 'ok' } else { 'down' })
            detail = $(if ($null -ne $age) { "pid $procId，心跳 $age 秒前（降级读数）" } else { "pid $procId（降级读数）" })
        })
        metrics  = [pscustomobject]@{ degraded = $true }
    }
}

function Get-PlannerAppStatus {
    # 优先 /api/status（app-status.v1）；旧服务还没有这个路由时用 /api/health 现场拼。
    $base = $script:CommonPlannerUrl
    $status = Invoke-JsonGet -Url "$base/api/status"
    if ($status -and $status.schema -eq 'app-status.v1') { return $status }
    $health = Invoke-JsonGet -Url "$base/api/health"
    if (-not $health) { return $null }
    $watch = $health.canvas_watch
    $auto = $health.autostart
    $sections = @(
        [pscustomobject]@{
            id = 'core'; label = '核心服务'; state = 'ok'
            detail = "http 127.0.0.1:$($health.port) · node $($health.node) · 运行 $([int]($health.uptime_sec / 60)) 分钟"
        },
        [pscustomobject]@{
            id = 'canvas_watch'; label = 'Canvas 巡检'
            state = $(if ($watch.last_error) { 'warn' } elseif ($watch.enabled) { 'ok' } else { 'idle' })
            detail = $(if ($watch.last_error) { "上次失败：$($watch.last_error)" } else { "每 $($watch.interval_hours) 小时" })
        },
        [pscustomobject]@{
            id = 'autostart'; label = '开机自启'
            state = $(if ($auto.enabled) { 'ok' } else { 'warn' })
            detail = $(if ($auto.enabled) { '已启用' } else { '未启用' })
        }
    )
    $warn = @($sections | Where-Object { $_.state -eq 'warn' }).Count -gt 0
    return [pscustomobject]@{
        schema = 'app-status.v1'; app = 'planner'; running = [bool]$health.ok
        pid = $health.pid; state = $(if ($warn) { 'warn' } else { 'ok' })
        sections = $sections
        metrics = [pscustomobject]@{ tasks = $health.counts.tasks; notifications = $health.counts.notifications; legacy = $true }
    }
}

function Get-StateMark {
    param([string]$State)
    switch ($State) {
        'ok' { return '✓' }
        'warn' { return '!' }
        'error' { return '✗' }
        'down' { return '✗' }
        'running' { return '▶' }
        'idle' { return '·' }
        default { return '·' }
    }
}

function Get-StateColor {
    param([string]$State)
    switch ($State) {
        'ok' { return 'Green' }
        'running' { return 'Green' }
        'warn' { return 'Yellow' }
        'error' { return 'Red' }
        'down' { return 'Red' }
        default { return 'Gray' }
    }
}

function Write-AppStatus {
    # 把一个 app-status.v1 对象渲染成人能读的几行。
    param([Parameter(Mandatory = $true)]$Status, [string]$Title = '')
    if (-not $Status) {
        Write-Host ("  {0,-10} {1}" -f $Title, '读不到状态（服务可能没在跑）') -ForegroundColor Yellow
        return
    }
    Write-Host ''
    Write-Host ("  $Title") -ForegroundColor White
    foreach ($s in $Status.sections) {
        $mark = Get-StateMark -State $s.state
        $color = Get-StateColor -State $s.state
        Write-Host ("    $mark {0,-12}{1}" -f $s.label, $s.detail) -ForegroundColor $color
    }
    $overall = Get-StateColor -State $Status.state
    $bits = @()
    if ($Status.pid) { $bits += "pid $($Status.pid)" }
    if ($Status.metrics.degraded) { $bits += '降级读数' }
    if ($Status.metrics.legacy) { $bits += '旧健康接口' }
    $note = if ($bits.Count) { '（' + ($bits -join ' · ') + '）' } else { '' }
    Write-Host ("    状态：{0}{1}" -f $Status.state, $note) -ForegroundColor $overall
}
