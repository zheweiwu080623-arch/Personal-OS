# Agent Context Packet（给人看的一版）

# Context Packet：科研、学业和项目该怎么排优先级
- 意图：unknown（命中 无）
- 同步：SYNC_NEVER —— 策略要求不问外部 —— 只用现有数据

## 新鲜度
```
State:    fresh
  last rebuilt: 2026-10-12T04:20:30+00:00  (just now)
  git:demo [GIT]: fresh — just now
```

## 目标（2）
- 本学期把算法基础打扎实
- 找到愿意带我的科研导师

## 约束（1）
- 周四下午有实验课，不能排别的事

## 相关任务（1）
- 把 Pigeon README 整理完（演示）（截止 2026-10-20）  判据 2 条

## 相关记忆（1）
- (0.15) 偏好用纸笔推导算法再写代码

## 相关证据（1）
- [2026-10-12T01:00:00+00:00] GIT/git:demo · commit_created（HIGH）

## 不知道的事（1）
- 学期未设定（等 Personal Context 注入）

## 冲突（0）
- （无）

## 原始 JSON 的键（机器接口）

```json
{
  "schema": "uos.agent_context.v1",
  "request": "科研、学业和项目该怎么排优先级",
  "intent": "unknown",
  "intent_hits": [],
  "state": "…",
  "goals": [
    {
      "id": "ctx_b672a2eaf0e5",
      "title": "本学期把算法基础打扎实",
      "source": "user"
    },
    {
      "id": "ctx_5be95e7f47bd",
      "title": "找到愿意带我的科研导师",
      "source": "user"
    }
  ],
  "constraints": [
    {
      "id": "ctx_705c9aa488f1",
      "content": "周四下午有实验课，不能排别的事",
      "source": "user",
      "confidence": 0.95
    }
  ],
  "projects": [
    {
      "id": "proj_4d0b7d237386",
      "title": "个人网站 v1",
      "domain": "projects",
      "status": "active",
      "goal_id": ""
    }
  ],
  "tasks": [
    {
      "id": "task_0cef618455e1",
      "title": "把 Pigeon README 整理完（演示）",
      "due_at": "2026-10-20",
      "priority": 3,
      "status": "open",
      "criteria_count": 2
    }
  ],
  "relevant_memory": [
    {
      "id": "mem_f8d625e78b8d",
      "content": "偏好用纸笔推导算法再写代码",
      "tier": "semantic",
      "score": 0.15,
      "status": "ACTIVE"
    }
  ],
  "relevant_evidence": [
    {
      "id": "ev_736437818bbf",
      "timestamp": "2026-10-12T01:00:00+00:00",
      "source": "git:demo",
      "source_type": "GIT",
      "subject": "docs: 整理 README 的章节",
      "event": "commit_created",
      "confidence": "HIGH",
      "status": "ACTIVE",
      "related_task": "task_0cef618455e1"
    }
  ],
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
        "age_min
```
