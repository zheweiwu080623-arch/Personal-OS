# Agent Relay MVP — Phase 4

Agent Relay 让用户提交一次工程任务，然后离开电脑：

1. Relay 从用户仓库创建独立、无 remote 的本地 Git clone。
2. Codex 只能在隔离 checkout 中修改代码。
3. Relay 运行固定测试命令。
4. Relay 生成包含完整变更、文件清单和 SHA-256 的审计快照。
5. DSH 以显式 `read-only` 模式独立审查。
6. 若 DSH 要求修改，Codex 自动修复并重新测试/审查，最多两轮。
7. 只有 Relay 的硬质量门禁通过后才写 `PASSED`。
8. 最终保存 Patch、Receipt、报告和原始调用日志。

Phase 2 的真实后台 E2E 任务：
`relay_c856f21a6b94440e`（`PASSED`）。

## 用户流程

以下命令从项目根目录执行。`--test` 必须放在命令最后，其后的参数会原样
作为测试命令。

```powershell
python -X utf8 RELAY_MVP\relay.py submit `
  --objective "Fix the failing parser and add edge-case tests" `
  --project "my-project" `
  --repo "C:\path\to\clean-git-repository" `
  --constraint "Do not use the network" `
  --acceptance "Parser handles malformed input" `
  --acceptance "Tests cover the regression" `
  --test python -m unittest -v
```

命令返回 `task_id`。启动后台执行：

```powershell
python -X utf8 RELAY_MVP\relay.py start `
  --task-id relay_... `
  --repo "C:\path\to\clean-git-repository" `
  --background
```

启动后终端立即返回 PID 和日志路径。用户可继续使用电脑：

```powershell
python -X utf8 RELAY_MVP\relay.py status --task-id relay_...
python -X utf8 RELAY_MVP\relay.py logs --task-id relay_... --tail 200
python -X utf8 RELAY_MVP\relay.py report --task-id relay_...
```

如果通知显示任务处于非终态但 worker 已不在：

```powershell
python -X utf8 RELAY_MVP\relay.py recover
python -X utf8 RELAY_MVP\relay.py recover --task-id relay_...
python -X utf8 RELAY_MVP\relay.py recover --task-id relay_... --fix
python -X utf8 RELAY_MVP\relay.py cancel --task-id relay_...
python -X utf8 RELAY_MVP\relay.py export-receipt --task-id relay_...
```

恢复不会自动重跑，也不会把中断任务改成 `PASSED`。
`recover --fix` 只以 SQLite 为权威修复任务快照，不改变任务语义状态。
`cancel` 会终止仍存活的 worker，并把尚未完成的任务收敛为 `BLOCKED`。

## 隔离 checkout 与安全边界

* 源仓库必须是一个 Git 仓库。
* 源仓库默认必须干净，包括没有 untracked files。
* 仅当用户明确传入 `--allow-dirty-base` 时才允许以脏仓库的当前 HEAD 建
  隔离 clone；脏状态哈希会写进证据。
* 隔离 checkout 位于 `worktrees/<task_id>`（兼容字段名），分支为
  `relay/<task_id>`；clone 的 remote 被移除。
* Codex 只拿到 checkout 路径，使用 `workspace-write`，并显式关闭 MCP/hooks。
* 每个 Codex 阶段后检查 HEAD 仍等于基准 commit、stash 为空，且
  `.git/config`、`.git/hooks`、`.git/refs` 等控制文件哈希未变化。
* DSH 使用 `DSH_PERMISSION_MODE=read-only`，并且只收到 checkout 内的
  相对审查包 `.git/relay-audit/iter-N/`。
* `read-only` 只阻止写入，**不是**操作系统路径沙箱；DSH 理论上仍能读取
  本机其他可读路径。该限制逐任务写入 `dsh-scope-iter-N.json`，不得把路径
  指令描述成强制安全边界。
* Relay 不自动 commit、stash、merge、push 或 release；自行 commit/stash 会阻断。
* 同一源仓库使用 SQLite 原子 lease，一次只允许一个任务。

## 完整审计快照

`git_audit.py` 先用临时 Git index 将当前 checkout 与基准 commit 对齐，
然后 `git add -A` 到临时 index。因此 `patch-iter-N.diff` 同时包含：

* staged 与 unstaged tracked changes；
* untracked files；
* deleted 与 renamed files；
* 二进制变更；
* Git 支持的 symlink 变更。

还会生成：

* `FILE_MANIFEST.json`：当前 tracked/non-ignored untracked 文件清单、大小、
  SHA-256、二进制/文本/symlink 类型及可内联内容；
* `worktrees/<task_id>/.git/relay-audit/iter-N/audit-input.json`：任务、
  测试、变更列表、遗漏项和 evidence refs，供 DSH 用相对路径读取；
* 文件大小上限：默认单文件 10 MiB；超过时保留哈希和显式 omission，
  并阻止 `PASSED`；
* 所有 Git-ignored 文件都会进入 `ignored_files` 和 `omissions`，记录路径、
  类型、大小和哈希，但不内联内容；
* `__pycache__`、缓存、构建、依赖、覆盖率和虚拟环境目录属于明确的
  “可见但不阻断” omission；其他任何 ignored 内容都会让审计不完整并阻断
  `PASSED`。clone 不复制源仓库已有的 ignored 文件，这个 scope 边界也会
  写入 manifest。

## 硬性质量门禁

以下全部为真才允许 `PASSED`：

* 测试退出码 0；
* 测试没有超时；
* DSH 退出码 0；
* audit 是合法 `agent_relay.audit.v1`；
* 恰好一个 `final`；
* 恰好一个 `turn_end` 且 `kind=completed`；
* NDJSON 无解析错误；
* verdict 为 `PASS`；
* 没有 blocking findings；
* 每条验收标准都有 `SATISFIED` 的 `criteria_evidence`；
* 文件审计快照完整。

结果写入 `artifacts/<task_id>/quality-gate-iter-N.json`。

## Receipt

每个终态任务导出：
`artifacts/<task_id>/agent_relay.receipt.v1.json`

契约：
`contracts/agent_relay.receipt.v1.schema.json`

Receipt 包含任务、源仓库、基准 commit、可选 resulting commit、Patch、
测试结果、DSH verdict、质量门禁、真实 `process_exit_code`、artifact refs
和时间戳。相同终态任务重复或并发导出 Receipt 时，只保留首次落盘的稳定
Receipt，不允许产生不同 idempotency key 的冲突证明。它尚未自动写入
University OS 的生产 Evidence Store；接入方案见
`../reports/UNIVERSITY_OS_INTEGRATION_PLAN.md`。

退出码映射：

| Task state | Process exit |
| --- | ---: |
| `PASSED` | 0 |
| `FAILED` | 1 |
| `BLOCKED` | 2 |
| `NEEDS_USER` | 3 |

后台 worker、`worker-exit.json`、SQLite `process_exit_code` 与该映射一致。
清理逻辑不得覆盖真实结果。

## 日志、脱敏与保留

* 子进程结束后立即重写 stdout/stderr 留存文件，脱敏常见 API key、
  bearer token、password、token 和 secret 形式；
* Receipt 和最终报告在写入前再次脱敏；
* 默认每个任务最多 512 MiB artifacts、128 MiB logs、2000 个文件；
* 超限不会自动删除证据，而是将 `artifact_retention_ok=false` 并阻止 PASS，
  等待人工保留决策。

## 测试

```powershell
python -X utf8 -m unittest discover -s RELAY_MVP\tests -v
python -X utf8 RELAY_MVP\run_phase4_tests.py
```

测试前置条件见 `tests/README.md`。干净环境 runner 会清除 provider 覆盖，
只保留 Python、Git 和系统临时目录。测试覆盖：

* untracked/staged/unstaged/delete/rename/binary/symlink；
* 测试失败、超时、缺失 final/turn_end、非法 JSON；
* 非法状态迁移、脏源仓库拒绝、单仓库 lease；
* 源工作树不变、clone 隔离；
* 自动修复/复核路径；
* 中断任务 fail-closed；
* 后台 PID/日志/状态元数据；
* 报告证据追溯。
* 自行 commit、stash 与 Git 控制文件修改检测；
* no-op、未知 audit 字段、损坏 JSON 与非法 timeout。
* ignored 文件逐项透明与 PASS 阻断；
* Receipt 跨秒重放和并发原子写入；
* 真实退出码、lease 释放、stale heartbeat、worker 取消；
* restart 后 `BLOCKED` 收敛、snapshot repair；
* DSH 相对审查包、credential redaction、artifact retention；
* 从 Relay 自身 Git root 创建隔离 clone。

重跑真实后台闭环：

```powershell
python -X utf8 RELAY_MVP\run_phase2_e2e.py
```

脚本不删除源仓库或隔离 checkout。

## Phase A continuous implementation/review pipeline

`pipeline.py` wraps the existing Relay task mechanisms with one implementation
slot, one independent review slot, dependency-aware queueing, repair revisions,
and immutable review bundles.

```powershell
python -X utf8 RELAY_MVP\pipeline.py seed-phase-a
python -X utf8 RELAY_MVP\pipeline.py status
python -X utf8 RELAY_MVP\pipeline.py security
python -X utf8 RELAY_MVP\pipeline.py run `
  --queue phase-a-truth-safety-gate `
  --manual-supervised-review
```

The Phase A queue is intentionally materialized as `READY` with
`enabled=false`. Enabling it requires an explicit user decision:

```powershell
python -X utf8 RELAY_MVP\pipeline.py approve-queue `
  --queue-id phase-a-truth-safety-gate
```

The synthetic E2E uses protocol shims and an isolated fixture:

```powershell
python -X utf8 RELAY_MVP\run_phase_a_pipeline_e2e.py
```

Unattended DSH is disabled. The live path probe proves that
`DSH_PERMISSION_MODE=read-only` can still read outside the review root. See
`reports/phaseA/SECURITY_ISOLATION_REPORT.md`. Direct DSH requires explicit
foreground supervision until an OS-isolated broker passes its canary suite.

Phase A contracts and evidence:

- `contracts/phase_a_task_queue.v1.json`
- `reports/phaseA/PIPELINE_DESIGN.md`
- `reports/phaseA/TASK_STATE_MACHINE.md`
- `reports/phaseA/REVIEW_BUNDLE_SPEC.md`
- `reports/phaseA/DSH_REVIEW_CONTRACT.md`
- `reports/phaseA/SECURITY_ISOLATION_REPORT.md`
- `reports/phaseA/PIPELINE_E2E_REPORT.md`

