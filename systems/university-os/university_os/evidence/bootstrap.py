"""默认登记 —— 只登记"本系统自己的数据"，外部来源一律要人显式注册。

为什么默认这么窄：构建指令 §12 明确"不要自动读全盘"。所以 `init` 只做三件事：

  * 把本机登记为一台设备（PC）；
  * 允许系统读**自己的**审计日志（AGENT 来源，用来回答"agent 做过什么"）；
  * 留两个收件箱来源（USER / DEVICE），给"你亲口说的话"和"设备心跳"用。

文件系统 / Git / GitHub / 邮箱 / 日历**都**不默认打开 ——
它们各自需要一句显式注册（命令写在 SOURCE_REGISTRY.md 里，可直接复制）。
"""
from __future__ import annotations


from . import devices as devices_mod


def bootstrap_defaults(svc) -> list[str]:
    added = []
    if svc.devices and not svc.devices.get("device:pc"):
        svc.devices.register("device:pc", dtype="PC", owner="me",
                             capabilities=["filesystem", "git"], status="online",
                             permission_scope=devices_mod.default_scope("PC"),
                             note="本机（来源：Phase 16 默认登记）")
        svc.devices.heartbeat("device:pc")
        added.append("device:pc")

    defaults = [
        ("agent-actions", "AGENT", "agent-action", {"limit": 50}, 90,
         "读本系统自己的审计日志（agent 自述，置信度固定 LOW）"),
        ("user-input", "USER", "user-input", {"channel": "cli"}, 365,
         "读 personal/inbox/user_input.jsonl —— 你说的话（唯一能到 CONFIRMED 的来源）"),
        ("device-heartbeats", "DEVICE", "device", {"offline_after_min": 30}, 30,
         "读 personal/inbox/device_heartbeats.jsonl —— 平板/手机的心跳"),
    ]
    for sid, stype, adapter, scope, retention, note in defaults:
        if svc.sources.get(sid):
            continue
        svc.sources.register(sid, source_type=stype, adapter=adapter, scope=scope,
                             retention_days=retention, note=note)
        added.append(sid)
    return added

