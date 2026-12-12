# 注册过的来源

fs:project-readme  [FILESYSTEM]  enabled
    读写权限：read
    数据范围：paths=['<USER_HOME>\\Documents\\Codex\\2026-10-12\\ru-sh\\outputs\\university-os\\README.md'], emit_modified=True, tasks={'<USER_HOME>\\Documents\\Codex\\2026-10-12\\ru-sh\\outputs\\university-os\\README.md': 'task_eb3169f63b03'}
    保留：30 天   适配器：filesystem
    上次拉取：2026-10-12T00:54:03+00:00  拉取 2：新增 0（重复 2、被取代 0、冲突 0）
git:demo  [GIT]  enabled
    读写权限：read
    数据范围：repo=<USER_HOME>\Documents\Codex\2026-10-12\ru-sh\.scratch\demo16\_demo_repo, commits=5, tasks={'docs: 整理 README 的章节': 'task_eb3169f63b03'}
    保留：90 天   适配器：git
    上次拉取：2026-10-12T00:54:03+00:00  拉取 1：新增 0（重复 1、被取代 0、冲突 0）
device-heartbeats  [DEVICE]  enabled
    读写权限：read
    数据范围：heartbeat_file=<USER_HOME>\Documents\Codex\2026-10-12\ru-sh\.scratch\demo16\inbox\device_heartbeats.jsonl, offline_after_min=30
    保留：90 天   适配器：device
    上次拉取：2026-10-12T00:54:03+00:00  拉取 2：新增 0（重复 2、被取代 0、冲突 0）
ci:synthetic  [AGENT]  enabled
    读写权限：read
    数据范围：fixture=<USER_HOME>\Documents\Codex\2026-10-12\ru-sh\.scratch\demo16\fixtures\checks.json, task=task_eb3169f63b03
    保留：90 天   适配器：synthetic
    上次拉取：2026-10-12T00:54:03+00:00  拉取 2：新增 2（重复 0、被取代 0、冲突 0）

## 设备

- device:tablet  [TABLET]  offline  最后出现：从未  能力：notes, camera
