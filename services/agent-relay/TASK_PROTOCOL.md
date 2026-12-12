# Agent Relay Task Protocol v0.2

## Task

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `task_id` | string | Relay 生成的稳定 ID |
| `objective` | string | 用户目标 |
| `project` | string | 项目标签 |
| `source_repo` | string/null | 原始 Git 仓库 |
| `worktree_path` | string/null | 本任务独立 clone（兼容字段名） |
| `branch_name` | string/null | clone 中保留的 Relay 分支 |
| `base_commit` | string/null | Worktree 的基准 commit |
| `source_status_sha256` | string/null | 创建隔离 clone 时源仓库状态哈希 |
| `git_control_sha256` | string/null | 隔离仓库 `.git` 控制文件基线哈希 |
| `constraints` | string[] | 安全边界和固定测试命令 |
| `acceptance_criteria` | string[] | 必须逐条给出证据的验收标准 |
| `assigned_agent` | string | 当前实现者 `codex` |
| `status` | enum | 当前状态 |
| `iteration` | integer | 初始 0；修复轮次递增 |
| `worker_pid` | integer/null | 后台 worker PID |
| `worker_started_at` | string/null | UTC 启动时间 |
| `worker_finished_at` | string/null | UTC worker 完成时间 |
| `process_status` | string/null | `STARTING` / `RUNNING` / `EXITED` |
| `process_exit_code` | integer/null | Relay 记录的真实退出状态；终态映射见下 |
| `quality_status` | string/null | `PASS` / `BLOCKED` |
| `patch_ref` | string/null | 完整二进制裁剪 Patch |
| `receipt_ref` | string/null | `agent_relay.receipt.v1` 引用 |
| `artifacts` | string[] | 证据引用 |
| `created_at` / `updated_at` | RFC 3339 | UTC 时间 |

## States

`QUEUED`、`PLANNING`、`IMPLEMENTING`、`TESTING`、`REVIEWING`、
`REVISION_REQUESTED`、`PASSED`、`NEEDS_USER`、`BLOCKED`、`FAILED`。

终态：`PASSED`、`NEEDS_USER`、`BLOCKED`、`FAILED`。

终态退出码：

| State | Exit code |
| --- | ---: |
| `PASSED` | 0 |
| `FAILED` | 1 |
| `BLOCKED` | 2 |
| `NEEDS_USER` | 3 |

`run_task`、后台 worker 的真实返回码、`worker-exit.json`、SQLite
`process_exit_code` 和 Receipt 必须一致。cleanup 不得覆盖该结果。

## Transition Rules

```text
QUEUED -> PLANNING
PLANNING -> IMPLEMENTING
IMPLEMENTING -> TESTING
TESTING -> REVIEWING
REVIEWING -> REVISION_REQUESTED | PASSED
REVISION_REQUESTED -> IMPLEMENTING
Any non-terminal -> NEEDS_USER | BLOCKED | FAILED
```

非法迁移直接拒绝，终态任务不能继续迁移。每次迁移写入 SQLite `events`，
并更新 `tasks/<task_id>.json`。

隔离 checkout 在每个 Codex 阶段后必须满足：

* HEAD 仍等于 `base_commit`；
* stash 为空；
* `.git/config`、`.git/hooks`、`.git/info`、`.git/refs` 等控制文件哈希
  与创建时一致；
* 原仓库 HEAD 与 status 哈希不变。

任何一项失败进入 `BLOCKED`/`FAILED`，不得继续到 DSH PASS。

## Audit Input v2

`audit-input-iter-N.json` 包含：

```json
{
  "schema": "agent_relay.audit_input.v2",
  "task": {},
  "test_result": {},
  "audit_snapshot": {
    "changed_files": [],
    "deleted_files": [],
    "changed_file_manifest": [],
    "ignored_files": [],
    "blocking_ignored_files": [],
    "file_manifest_ref": "FILE_MANIFEST.json",
    "file_manifest_sha256": "...",
    "patch_ref": "patch-iter-0.diff",
    "audit_complete": true,
    "omissions": []
  }
}
```

审计输入只通过引用承载大 manifest；DSH 能读取同一 Worktree 和 manifest。

Git-ignored 文件必须逐项记录 path/kind/size/SHA-256/reason；内容不内联。
只有显式缓存、构建、依赖、覆盖率、Python bytecode、临时目录和虚拟环境
路径可以“可见但不阻断”。其他 ignored 文件必须令 `audit_complete=false`。

## DSH Audit v1

```json
{
  "schema": "agent_relay.audit.v1",
  "verdict": "PASS",
  "summary": "evidence-based summary",
  "findings": [],
  "tests_observed": ["specific evidence"],
  "criteria_evidence": [
    {
      "criterion": "verbatim acceptance criterion",
      "status": "SATISFIED",
      "evidence_refs": ["test-result-iter-0.json"]
    }
  ]
}
```

`verdict` 只能是 `PASS`、`CHANGES_REQUESTED`、`BLOCKED`。
`criteria_evidence` 必须逐字覆盖任务验收标准，状态只能是
`SATISFIED`、`UNSATISFIED`、`UNKNOWN`，且至少一个 evidence ref。

## Quality Gate v1

以下全部为真才允许 `PASSED`：

```json
{
  "test_exit_zero": true,
  "test_not_timed_out": true,
  "dsh_exit_zero": true,
  "dsh_audit_schema_valid": true,
  "dsh_final_unique": true,
  "dsh_turn_end_completed": true,
  "ndjson_no_parse_errors": true,
  "dsh_verdict_pass": true,
  "no_blocking_findings": true,
  "all_criteria_evidenced": true,
  "audit_snapshot_complete": true
}
```

Gate 结果写入 `quality-gate-iter-N.json`。测试失败时，即使 DSH 错报 PASS，
Relay 仍进入 `BLOCKED`。

## Background Worker

`start --background` 的启动记录位于 `logs/<task_id>/worker-launch.json`：

```json
{
  "schema": "agent_relay.background_launch.v1",
  "task_id": "relay_...",
  "pid": 1234,
  "started_at": "...",
  "stdout_log": "...",
  "stderr_log": "..."
}
```

worker 完成时写 `worker-exit.json`。`status` 同时报告
`process_alive`、snapshot mismatch、`report_ready` 和 `receipt_ready`。

## Recovery

`recover --task-id <id>` 或 `recover`：

* PID 不存在/worker 已退出：active task -> `BLOCKED`；
* terminal task 仍有 live PID、snapshot mismatch、log timeout/provider mark：
  写入 recovery finding；
* 历史 PASS 无 Phase 2 gate/receipt：保留原状态，标记 `legacy_pass_without_hard_gate`；
* 绝不自动转成 `PASSED`，也不无依据重跑。

`recover --fix` 只允许以 SQLite 为权威重写 task snapshot，不改变事实状态。
如果 PID 仍存活但 `last_heartbeat_at` 超过阈值，只记录
`stale_worker_heartbeat`；使用 `cancel --task-id <id>` 才能显式终止 worker，
并收敛为 `BLOCKED`。

## Receipt v1

每个终态任务生成：

```text
artifacts/<task_id>/agent_relay.receipt.v1.json
```

Schema：
`contracts/agent_relay.receipt.v1.schema.json`

Receipt 是 Relay 对一次执行的工程事实快照，不等于 University OS 的
`Evidence`，也不自动代表用户任务完成。

Receipt 只在终态生成。同一终态任务的并发/重复生成必须原子 no-clobber：
首次写入成功后，后续调用返回同一 Receipt；不同语义内容不得覆盖或并存。
UOS pending request 的 `request_hash` 排除 envelope `created_at`，所以跨秒
重放仍返回 `DUPLICATE`。

## DSH Scope

DSH 使用一次性 checkout 内的 `.git/relay-audit/iter-N/` 相对审查包。
review prompt 不含原仓库绝对路径。`DSH_PERMISSION_MODE=read-only` 仅限制
写，不构成 OS 级路径沙箱；该限制写入 task artifact
`dsh-scope-iter-N.json`，不得宣称强制只读路径隔离。

## Phase A Pipeline v1

Pipeline task states:

```text
READY -> IMPLEMENTING -> REVIEW_PENDING -> REVIEWING
REVIEWING -> PASS -> VERIFIED -> INTEGRATION_READY
REVIEWING -> CHANGES_REQUIRED -> linked repair revision -> REVIEWING
Any non-terminal -> BLOCKED
```

Every task records:

- `task_id`, `revision`, logical `repository_id`, and source repository path;
- `baseline_head`;
- `baseline_dirty_manifest_ref` and SHA-256;
- dependency IDs;
- fixed test commands, changed files, and test evidence;
- implementation report, bundle ID, snapshot hash, and bundle hash;
- review status and structured result reference;
- queue ID and enablement state.

Concurrency limits:

- one Codex implementation worker;
- one review worker;
- one frozen bundle waiting for review plus one bundle under review;
- no two workers may modify the same mutable checkout.

Dependency rule: a dependent task stays durable as `READY` but is not
schedulable until every dependency is at least `PASS`.

Freeze rule: implementation completion means a separate immutable review
bundle has been created and `TASK_REVIEW_REQUESTED` has been emitted. A task
cannot enter review directly from the mutable checkout.

Review result schema: `agent_relay.review_result.v2`. Each finding requires
severity, file, line/function, evidence, required change, and regression risk.
PASS requires exact task/revision/snapshot-hash matches, complete criterion
evidence that resolves inside the bundle, no blocking finding, and no bundle
mutation.

Security rule: evidence of OS read isolation is required before unattended
direct-DSH execution. `DSH_PERMISSION_MODE=read-only` alone does not satisfy
that rule. The current status is `SECURITY_BLOCKED`.

