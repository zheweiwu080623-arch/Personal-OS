# 附件归档插件的演示（虚构文件，不是真实课程资料）

## 1 · 预演（什么都不动）

# 附件归档（预演，什么都没动）

- 扫到 5 个文件：归位 0、待确认 1、内容重复跳过 0、越界拒绝 0

## 拿不准（**没有动**，等你一句话）
- 随便一个文件.pdf：没有规则匹配这个文件名

要真的执行：`python run.py attach apply`

## 2 · 执行

# 附件归档（已执行）

- 扫到 5 个文件：归位 3、待确认 1、内容重复跳过 1、越界拒绝 0

## 已归位
- MATH1860J Assignment 2.pdf  →  <USER_HOME>\Documents\Codex\2026-10-12\ru-sh\outputs\university-os\.scratch\attach-demo\FA26课程资料\MATH1860J\作业\FA26_MATH1860J_Week4_Assignment 2.pdf
- Syllabus_26FA_STAT1000J.pdf  →  <USER_HOME>\Documents\Codex\2026-10-12\ru-sh\outputs\university-os\.scratch\attach-demo\FA26课程资料\STAT1000J\大纲\FA26_STAT1000J_Week4_Syllabus.pdf
- MATH1860J lec_1.pdf  →  <USER_HOME>\Documents\Codex\2026-10-12\ru-sh\outputs\university-os\.scratch\attach-demo\FA26课程资料\MATH1860J\讲义\FA26_MATH1860J_Week4_lec_1.pdf

## 已经在目标里（内容一致，跳过）
- MATH1860J Assignment 2.pdf  →  <USER_HOME>\Documents\Codex\2026-10-12\ru-sh\outputs\university-os\.scratch\attach-demo\FA26课程资料\MATH1860J\作业\FA26_MATH1860J_Week4_Assignment 2.pdf

## 拿不准（**没有动**，等你一句话）
- 随便一个文件.pdf：没有规则匹配这个文件名

## 3 · 再跑一次（幂等：同样内容不会归第二份）

# 附件归档（已执行）

- 扫到 5 个文件：归位 0、待确认 1、内容重复跳过 4、越界拒绝 0

## 已经在目标里（内容一致，跳过）
- MATH1860J Assignment 2.pdf  →  <USER_HOME>\Documents\Codex\2026-10-12\ru-sh\outputs\university-os\.scratch\attach-demo\FA26课程资料\MATH1860J\作业\FA26_MATH1860J_Week4_Assignment 2.pdf
- Syllabus_26FA_STAT1000J.pdf  →  <USER_HOME>\Documents\Codex\2026-10-12\ru-sh\outputs\university-os\.scratch\attach-demo\FA26课程资料\STAT1000J\大纲\FA26_STAT1000J_Week4_Syllabus.pdf
- MATH1860J lec_1.pdf  →  <USER_HOME>\Documents\Codex\2026-10-12\ru-sh\outputs\university-os\.scratch\attach-demo\FA26课程资料\MATH1860J\讲义\FA26_MATH1860J_Week4_lec_1.pdf
- MATH1860J Assignment 2.pdf  →  <USER_HOME>\Documents\Codex\2026-10-12\ru-sh\outputs\university-os\.scratch\attach-demo\FA26课程资料\MATH1860J\作业\FA26_MATH1860J_Week4_Assignment 2.pdf

## 拿不准（**没有动**，等你一句话）
- 随便一个文件.pdf：没有规则匹配这个文件名

## 4 · 归档台账（ledger.jsonl）

```json
{"at": "2026-10-12T04:09:25+00:00", "action": "filed", "mode": "copy", "src": "<USER_HOME>\\Documents\\Codex\\2026-10-12\\ru-sh\\outputs\\university-os\\.scratch\\attach-demo\\inbox_files\\20261008\\1789374110_MATH1860J Assignment 2.pdf", "dest": "<USER_HOME>\\Documents\\Codex\\2026-10-12\\ru-sh\\outputs\\university-os\\.scratch\\attach-demo\\FA26课程资料\\MATH1860J\\作业\\FA26_MATH1860J_Week4_Assignment 2.pdf", "sha256": "5f3f339a0dc2a34c65f7e43dfd1c4e237f2ed9fb10d0d3625d948eab3dfd2896", "rule": "fa26-course", "renamed": false, "week": 4, "course": "MATH1860J"}
{"at": "2026-10-12T04:09:25+00:00", "action": "filed", "mode": "copy", "src": "<USER_HOME>\\Documents\\Codex\\2026-10-12\\ru-sh\\outputs\\university-os\\.scratch\\attach-demo\\inbox_files\\20261008\\1789374111_Syllabus_26FA_STAT1000J.pdf", "dest": "<USER_HOME>\\Documents\\Codex\\2026-10-12\\ru-sh\\outputs\\university-os\\.scratch\\attach-demo\\FA26课程资料\\STAT1000J\\大纲\\FA26_STAT1000J_Week4_Syllabus.pdf", "sha256": "7fd5e2c7a1f6947fc8fc87fac7516e0fce6c8b80b9dcc65bc630354920683492", "rule": "fa26-course", "renamed": false, "week": 4, "course": "STAT1000J"}
{"at": "2026-10-12T04:09:25+00:00", "action": "filed", "mode": "copy", "src": "<USER_HOME>\\Documents\\Codex\\2026-10-12\\ru-sh\\outputs\\university-os\\.scratch\\attach-demo\\inbox_files\\20261008\\1789374112_MATH1860J lec_1.pdf", "dest": "<USER_HOME>\\Documents\\Codex\\2026-10-12\\ru-sh\\outputs\\university-os\\.scratch\\attach-demo\\FA26课程资料\\MATH1860J\\讲义\\FA26_MATH1860J_Week4_lec_1.pdf", "sha256": "0f44583b76b353393baee3955f7a8705f576b33144185641fe280b6d57b60c77", "rule": "fa26-course", "renamed": false, "week": 4, "course": "MATH1860J"}
{"at": "2026-10-12T04:09:25+00:00", "action": "skip-same-content", "src": "<USER_HOME>\\Documents\\Codex\\2026-10-12\\ru-sh\\outputs\\university-os\\.scratch\\attach-demo\\inbox_files\\20261008\\1789374113_MATH1860J Assignment 2.pdf", "dest": "<USER_HOME>\\Documents\\Codex\\2026-10-12\\ru-sh\\outputs\\university-os\\.scratch\\attach-demo\\FA26课程资料\\MATH1860J\\作业\\FA26_MATH1860J_Week4_Assignment 2.pdf", "sha256": "5f3f339a0dc2a34c65f7e43dfd1c4e237f2ed9fb10d0d3625d948eab3dfd2896", "rule": "fa26-course"}
{"at": "2026-10-12T04:09:25+00:00", "action": "skip-same-content", "src": "<USER_HOME>\\Documents\\Codex\\2026-10-12\\ru-sh\\outputs\\university-os\\.scratch\\attach-demo\\inbox_files\\20261008\\1789374110_MATH1860J Assignment 2.pdf", "dest": "<USER_HOME>\\Documents\\Codex\\2026-10-12\\ru-sh\\outputs\\university-os\\.scratch\\attach-demo\\FA26课程资料\\MATH1860J\\作业\\FA26_MATH1860J_Week4_Assignment 2.pdf", "sha256": "5f3f339a0dc2a34c65f7e43dfd1c4e237f2ed9fb10d0d3625d948eab3dfd2896", "rule": "fa26-course"}
{"at": "2026-10-12T04:09:25+00:00", "action": "skip-same-content", "src": "<USER_HOME>\\Documents\\Codex\\2026-10-12\\ru-sh\\outputs\\university-os\\.scratch\\attach-demo\\inbox_files\\20261008\\1789374111_Syllabus_26FA_STAT1000J.pdf", "dest": "<USER_HOME>\\Documents\\Codex\\2026-10-12\\ru-sh\\outputs\\university-os\\.scratch\\attach-demo\\FA26课程资料\\STAT1000J\\大纲\\FA26_STAT1000J_Week4_Syllabus.pdf", "sha256": "7fd5e2c7a1f6947fc8fc87fac7516e0fce6c8b80b9dcc65bc630354920683492", "rule": "fa26-course"}
{"at": "2026-10-12T04:09:25+00:00", "action": "skip-same-content", "src": "<USER_HOME>\\Documents\\Codex\\2026-10-12\\ru-sh\\outputs\\university-os\\.scratch\\attach-demo\\inbox_files\\20261008\\1789374112_MATH1860J lec_1.pdf", "dest": "<USER_HOME>\\Documents\\Codex\\2026-10-12\\ru-sh\\outputs\\university-os\\.scratch\\attach-demo\\FA26课程资料\\MATH1860J\\讲义\\FA26_MATH1860J_Week4_lec_1.pdf", "sha256": "0f44583b76b353393baee3955f7a8705f576b33144185641fe280b6d57b60c77", "rule": "fa26-course"}
{"at": "2026-10-12T04:09:25+00:00", "action": "skip-same-content", "src": "<USER_HOME>\\Documents\\Codex\\2026-10-12\\ru-sh\\outputs\\university-os\\.scratch\\attach-demo\\inbox_files\\20261008\\1789374113_MATH1860J Assignment 2.pdf", "dest": "<USER_HOME>\\Documents\\Codex\\2026-10-12\\ru-sh\\outputs\\university-os\\.scratch\\attach-demo\\FA26课程资料\\MATH1860J\\作业\\FA26_MATH1860J_Week4_Assignment 2.pdf", "sha256": "5f3f339a0dc2a34c65f7e43dfd1c4e237f2ed9fb10d0d3625d948eab3dfd2896", "rule": "fa26-course"}
```

## 5 · 目标目录里现在有什么（相对路径）

- FA26课程资料\MATH1860J\作业\FA26_MATH1860J_Week4_Assignment 2.pdf
- FA26课程资料\MATH1860J\讲义\FA26_MATH1860J_Week4_lec_1.pdf
- FA26课程资料\STAT1000J\大纲\FA26_STAT1000J_Week4_Syllabus.pdf
