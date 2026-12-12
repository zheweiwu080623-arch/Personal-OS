# 标准工具面（uos.*）：JSON 进、JSON 出

## `uos.sync.check`
```json
{
  "ok": true,
  "schema": "uos.tool_result.v1",
  "tool": "uos.sync.check",
  "as_of": "2026-10-12T04:20:30+00:00",
  "data": {
    "freshness": {
      "state": "fresh",
      "last_rebuilt": "2026-10-12T04:20:30+00:00",
      "state_age_minutes": 0.0,
      "state_phrase": "just now",
      "evidence_total": 1,
      "events_last": "2026-10-12T04:20:30+00:00",
      "source_freshness": [
        {
          "source": "git:demo",
          "source_type": "GIT",
          "enabled": true,
          "last_pull": "2026-10-12T04:20:30+00:00",
          "age_minutes": 0.0,
          "phrase": "just now",
          "stale_after_minutes": 1440,
          "freshness": "fresh",
          "device": "",
          "device_offline": false,
          "last_result": "拉取 1：新增 1（重复 0、被取代 0、冲突 0）"
        }
      ],
      "stale_sources": [],
      "unavailable_sources": [],
      "checked_at": "2026-10-12T04:20:30+00:00"
    },
    "plans": {
      "SYNC_NEVER": {
        "policy": "SYNC_NEVER",
        "will_sync": [],
        "reason": "策略要求不问外部 —— 只用现有数据",
        "skipped": [
          "git:demo"
        ]
      },
      "SYNC_IF_STALE": {
        "policy": "SYNC_IF_STALE",
        "will_sync": [],
        "reason": "现有数据都还新鲜，不必同步",
        "skipped": [
          "git:demo"
        ]
      },
      "SYNC_REQUIRED": {
        "policy": "SYNC_REQUIRED",
        "will_sync": [
          "git:demo"
        ],
        "reason": "策略要求必须同步（会真的去拉）",
        "skipped": []
      },
      "SYNC_AFTER_ACTION": {
        "policy": "SYNC_AFTER_ACTION",
        "will_sync": [
          "git:demo"
 
```

## `uos.task.evaluate`
```json
{
  "ok": true,
  "schema": "uos.tool_result.v1",
  "tool": "uos.task.evaluate",
  "as_of": "2026-10-12T04:20:30+00:00",
  "data": {
    "task_id": "task_0cef618455e1",
    "task_title": "把 Pigeon README 整理完（演示）",
    "verdict": "UNKNOWN",
    "why": "还没有任何判据拿到证据 —— 现在无法判断",
    "criteria": [
      {
        "id": "crit_372211e78b70",
        "kind": "file_exists",
        "description": "README 存在",
        "required": true,
        "verdict": "UNKNOWN",
        "reason": "没有任何达到要求的证据",
        "evidence": [],
        "min_confidence": "MEDIUM"
      },
      {
        "id": "crit_f80358073568",
        "kind": "user_confirmation",
        "description": "用户本人确认",
        "required": true,
        "verdict": "UNKNOWN",
        "reason": "没有任何达到要求的证据",
        "evidence": [],
        "min_confidence": "MEDIUM"
      }
    ],
    "evidence": [],
    "sources": [],
    "source_types": [],
    "evidence_confidence": null,
    "conflicts": [],
    "current_status": "open",
    "evaluated_at": "2026-10-12T04:20:30+00:00"
  },
  "freshness": {
    "state": "fresh",
    "last_rebuilt": "2026-10-12T04:20:30+00:00",
    "stale_sources": [],
    "sources": [
      {
        "source": "git:demo",
        "freshness": "fresh",
        "phrase": "just now"
      }
    ]
  },
  "unknowns": [],
  "conflicts": [],
  "notes": [
    "结论由证据 + 判据得出；本调用**不会**改动任务状态"
  ]
}
```

## `uos.task.why`
```json
{
  "ok": true,
  "schema": "uos.tool_result.v1",
  "tool": "uos.task.why",
  "as_of": "2026-10-12T04:20:30+00:00",
  "data": {
    "task_id": "task_0cef618455e1",
    "task_title": "把 Pigeon README 整理完（演示）",
    "verdict": "UNKNOWN",
    "why": "还没有任何判据拿到证据 —— 现在无法判断",
    "criteria": [
      {
        "id": "crit_372211e78b70",
        "kind": "file_exists",
        "description": "README 存在",
        "required": true,
        "verdict": "UNKNOWN",
        "reason": "没有任何达到要求的证据",
        "evidence": [],
        "min_confidence": "MEDIUM"
      },
      {
        "id": "crit_f80358073568",
        "kind": "user_confirmation",
        "description": "用户本人确认",
        "required": true,
        "verdict": "UNKNOWN",
        "reason": "没有任何达到要求的证据",
        "evidence": [],
        "min_confidence": "MEDIUM"
      }
    ],
    "evidence": [],
    "sources": [],
    "source_types": [],
    "evidence_confidence": null,
    "conflicts": [],
    "current_status": "open",
    "evaluated_at": "2026-10-12T04:20:30+00:00",
    "markdown": "# 为什么这个任务是这样的状态：把 Pigeon README 整理完（演示）\n\n**结论：UNKNOWN** —— 还没有任何判据拿到证据 —— 现在无法判断\n（任务当前记录状态：open）\n\n## 判据\n- · README 存在  → UNKNOWN（最低置信度要求 MEDIUM）\n    没有任何达到要求的证据\n- · 用户本人确认  → UNKNOWN（最低置信度要求 MEDIUM）\n    没有任何达到要求的证据\n\n## 用到的证据\n- （没有证据）\n\n## 汇总\n- 来源：—\n- 结论置信度（取最弱环节）：—\n- 冲突：无"
  },
  "freshness": {
    "state": "fresh",
    "last_rebuilt": "2026-10-12T04:20:30+00:00",
    "stale_sources": [],
    "sources": [
      {
        "source": "git:demo",
        "freshness": "fresh",
        "phrase": "just now"
      }
    ]
  },
  "unknowns": 
```

## `uos.memory.propose`
```json
{
  "ok": true,
  "schema": "uos.tool_result.v1",
  "tool": "uos.memory.propose",
  "as_of": "2026-10-12T04:20:30+00:00",
  "data": {
    "candidate": {
      "id": "prop_d6c9368cc27f",
      "content": "以后每周日晚上复盘一次，这是个习惯",
      "tier": "semantic",
      "decision": "weak",
      "checks": [
        {
          "name": "importance",
          "score": 0.0,
          "why": "没有明显的重要性信号"
        },
        {
          "name": "future_relevance",
          "score": 0.3,
          "why": "含长期/反复出现的措辞"
        },
        {
          "name": "conflict",
          "hit": false,
          "why": "没发现冲突"
        }
      ]
    },
    "needs_user_confirmation": true,
    "note": "这只是**候选** —— 记忆不会被直接写入。 提交：python run.py propose confirm prop_d6c9368cc27f"
  },
  "freshness": {
    "state": "fresh",
    "last_rebuilt": "2026-10-12T04:20:30+00:00",
    "stale_sources": [],
    "sources": [
      {
        "source": "git:demo",
        "freshness": "fresh",
        "phrase": "just now"
      }
    ]
  },
  "unknowns": [],
  "conflicts": [],
  "notes": [
    "这是**候选**；记忆不会被直接写入（§7）"
  ]
}
```

## `uos.task.update`
```json
{
  "ok": false,
  "schema": "uos.tool_result.v1",
  "tool": "uos.task.update",
  "error": "不能直接改 status（§9）：任务状态要由证据 + 完成判据得出。请用 uos.event.append / AgentAction 证据 + uos.task.evaluate。",
  "freshness": {
    "state": "fresh",
    "last_rebuilt": "2026-10-12T04:20:30+00:00",
    "stale_sources": [],
    "sources": [
      {
        "source": "git:demo",
        "freshness": "fresh",
        "phrase": "just now"
      }
    ]
  },
  "unknowns": [],
  "conflicts": [],
  "notes": []
}
```

