# 读写边界（§6 / §7 / §9）

## 1) 可以提议：观察（写成 INFERRED）
```json
{
  "level": "propose",
  "note": "已记为 OBSERVATION / INFERRED —— 它不是事实，也不参与 CONFIRMED 的判断。"
}
```
- 落库后的 status = `INFERRED`，source = `agent-inference`

## 2) 必须等人：个人事实
```json
{
  "level": "needs_confirmation",
  "needs_user_confirmation": true,
  "note": "「fact」属于必须人工确认的类别 —— 已落成待确认提议 prop_10d932688b5a；确认：python run.py propose confirm prop_10d932688b5a"
}
```
- 此刻 ctx 里的 FACT 数量：`1`（其中没有这一条）

- 人确认后：`CONFIRMED` / `source=user` / key=`decision.direction`

## 3) 不能直接写记忆：只能产出候选
```json
{
  "id": "prop_02096f4f492a",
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
}
```
- 此刻记忆条数：`1`（候选还没提交）

- 提交后记忆条数：`2`（状态 `CONFIRMED`）

## 4) 不能直接改任务状态（§9）
```json
{
  "ok": false,
  "error": "不能直接改 status（§9）：任务状态要由证据 + 完成判据得出。请用 uos.event.append / AgentAction 证据 + uos.task.evaluate。"
}
```
- 任务当前状态仍是 `open`

