# 撤销开机自启与看护任务（不影响你的配置和数据）
foreach ($name in @('PigeonEmailBridge', 'PigeonEmailBridgeWatchdog')) {
    try {
        Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction Stop
        Write-Host "已删除计划任务 $name"
    } catch {
        Write-Host "计划任务 $name 不存在或已删除"
    }
}

