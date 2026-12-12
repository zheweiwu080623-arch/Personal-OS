# Agent Relay MVP Architecture — Phase 4

## 定位

Relay 是工程任务的执行编排器，拥有任务执行状态、隔离 checkout 引用和运行证据。
它不拥有 Cairn、Pigeon 或 University OS 的数据，也不复制个人任务库。

```text
User
  -> submit/create task
  -> start --background
  -> isolated local clone (no remote)
  -> Codex exec (workspace-write)
  -> fixed test command
  -> complete Git snapshot + manifest + SHA-256
  -> DSH headless (read-only)
  -> deterministic quality gate
       PASS -> receipt + report + PASSED
       REVISE -> Codex -> test -> DSH (max 2)
       FAIL -> BLOCKED/FAILED with report
```

## 模块

| 模块 | 职责 |
| --- | --- |
| `relay.py` | CLI、SQLite 状态机、隔离 clone、后台 worker、恢复、gate、receipt |
| `git_audit.py` | 完整 Git 快照、临时 index、manifest、hash、遗漏记录 |
| `process_runner.py` | 有超时的子进程，Windows `taskkill /T` / POSIX `killpg` |
| Codex `exec` | 唯一代码修改者 |
| DSH `headless` | 只读独立审查 |
| JSON/Markdown/SQLite | 任务状态、日志、证据和用户报告 |

## 数据布局

```text
RELAY_MVP/
  relay.sqlite3
  tasks/<task_id>.json
  artifacts/<task_id>/
    worktree.json
    plan.json
    codex-prompt-iter-N.md
    codex-result-iter-N.json
    test-result-iter-N.json
    artifact-retention.json
    FILE_MANIFEST.json
    patch-iter-N.diff
    dsh-scope-iter-N.json
    dsh-audit-iter-N.json
    quality-gate-iter-N.json
    agent_relay.receipt.v1.json
  logs/<task_id>/
  worktrees/<task_id>/
    .git/relay-audit/iter-N/
      audit-input.json
      FILE_MANIFEST.json
      patch.diff
      test logs
  reports/
```

SQLite 新增列只通过 `ALTER TABLE ADD COLUMN` 迁移；历史任务和 events 不删除。

## Git 隔离生命周期

1. 解析源仓库的 top-level、HEAD 和 status 哈希。
2. 默认拒绝 dirty source，包括 untracked files。
3. 在 SQLite `BEGIN IMMEDIATE` 中获取 repo lease。
4. 从用户仓库创建无 remote 的本地 clone。
5. 在 clone 中从基准 HEAD 创建 `relay/<task_id>` 分支并移除 remote。
6. 保存源仓库状态哈希、基准 commit、Git 控制文件哈希和 checkout 路径。
7. Codex 与 DSH 都只接收 clone。
8. 每个 Codex 阶段后比较源仓库 HEAD/status，并检查 clone HEAD 未移动、
   stash 为空、Git 控制文件未变；任一失败立即阻断。
9. PASS 后保留 clone 分支、Patch 和 Receipt；不 merge/push。

如果传入 `--allow-dirty-base`，创建 clone 时仍以 `HEAD` 为 base，源仓库
的 dirty 状态哈希会写入 `worktree.json`，表示用户显式确认。

## 完整审计

`git_audit.build_audit_bundle()` 使用临时 `GIT_INDEX_FILE`：

```text
read-tree <base_commit>
add -A .
diff --cached --binary --find-renames
diff --cached --raw -z
ls-files -co --exclude-standard -z
```

它不会改任务 checkout 的 index。临时 index 把所有 tracked/untracked 变化
放在同一快照里，因此不会只看到 staged 或 unstaged 的一半。

manifest 为每个可审计文件记录：

* path / size / SHA-256；
* text / binary / symlink / special；
* symlink target；
* 小文件的内容内联。

缓存、构建产物、凭据通过显式 omission 记录。凭据变化、不可读文件或超过
大小上限的变更把 `audit_complete` 置为 false，硬门禁拒绝 PASS。

## 状态与锁

```text
QUEUED -> PLANNING -> IMPLEMENTING -> TESTING -> REVIEWING
REVIEWING -> REVISION_REQUESTED -> IMPLEMENTING
REVIEWING -> PASSED
Any non-terminal -> NEEDS_USER | BLOCKED | FAILED
```

每次变化追加到 SQLite `events`，并原子更新 `tasks/<id>.json`。
`repo_locks` 以规范化仓库路径哈希为 key，防止同一源仓库并发写入。

## 后台执行

`start --background`：

1. 父进程建立/验证隔离 clone 和 lease。
2. Windows 使用 detached、无新窗口的方式启动 `_worker`。
3. 父进程把 PID、启动时间、日志路径写入 SQLite 后立即返回。
4. worker 完成终态、Receipt、报告后退出。
5. 真实进程退出由 PID 存活检查、`worker-exit.json` 和 SQLite 字段共同识别。

终态到进程退出码是固定映射：

```text
PASSED=0  FAILED=1  BLOCKED=2  NEEDS_USER=3
```

`run_task` 先确定终态，再写进程退出码、Receipt 和报告；`finally` 只释放
lease，不再把失败覆盖为 0。

Codex/DSH 子进程均经过 `process_runner`。超时后：

* Windows：`taskkill /PID <pid> /T /F`；
* POSIX：终止整个 process group；
* 然后验证子进程已退出。

## 硬质量门禁

`quality_gate()` 是确定性代码，不能由 DSH 的 `verdict` 绕过。它同时验证
测试、进程退出、NDJSON、final/turn_end、verdict、findings、criteria evidence
和审计完整性。任一项失败都不能写 `PASSED`。

## 恢复

lease 在任务运行期间保存 worker PID；每个主要阶段更新
`last_heartbeat_at`。`cancel` 可以显式终止仍存活的 worker，并将未完成
任务收敛为 `BLOCKED`。

`recover` 检查：

* active task 对应 PID 是否存活；
* terminal task 是否仍有 worker；
* 日志中的 timeout/provider 标记；
* SQLite 与 task snapshot 是否一致；
* 历史 PASS 是否有 Phase 2 gate 和 receipt。

非终态但 worker 已死时，只进入 `BLOCKED` 并生成 recovery report，不自动
重跑或自动完成。`recover --fix` 仅从 SQLite 修复缺失/陈旧的 task snapshot。
历史终态不因 recovery 改状态；心跳过旧但 PID 仍存活时只记录
`stale_worker_heartbeat`，不会自动 PASS 或静默杀掉。

## DSH 审查输入与限制

DSH 的 prompt 和 audit input 不包含原仓库绝对路径。每次审查前，Relay 在
一次性 checkout 内生成：

```text
.git/relay-audit/iter-N/
  audit-input.json
  FILE_MANIFEST.json
  patch.diff
  test logs
```

DSH 的 cwd 是该 checkout，prompt 只引用相对路径。审查包会移除任务里的
Windows 绝对路径指针并记录 scope。

**限制：** `DSH_PERMISSION_MODE=read-only` 只阻止写操作，DSH CLI 没有可验证
的 OS 级读路径 allowlist；它仍可能读取本机其他可读文件。Relay 因此不把
相对路径提示称为安全沙箱，而是在每个任务的 `dsh-scope-iter-N.json` 中记录
`os_path_sandbox=false`。

## Artifact 保留与脱敏

每个任务的 artifacts、logs 和文件数量有硬上限。超限只阻断 PASS 并报告，
不自动删除证据。常见凭据格式在进程日志、Receipt 和报告中脱敏。

## University OS 边界

Relay 生成 `agent_relay.receipt.v1`，但不写 University OS production store。
未来通过已存在的 `uos.session.*`、Evidence Store、`uos.receipt.append` 和
`uos.task.evaluate` 进行授权后的接线；详见
`../reports/UNIVERSITY_OS_INTEGRATION_PLAN.md`。

## Phase A continuous pipeline

`pipeline.py` is a coordinator above the existing single-task Relay primitives.
It keeps one implementation slot and one review slot:

```text
pipeline_tasks / dependencies / revisions
  -> implement_task()
       -> Relay clone + lease + Codex + tests
       -> task-specific diff against captured dirty baseline
       -> review-bundles/<task>/<bundle>/
       -> TASK_REVIEW_REQUESTED
  -> review_task()
       -> fixed bundle only
       -> structured review_result.v2
       -> REVIEW_RESULT_RECEIVED
       -> PASS / CHANGES_REQUIRED / BLOCKED
```

The pipeline task states are:

```text
READY -> IMPLEMENTING -> REVIEW_PENDING -> REVIEWING
REVIEWING -> PASS -> VERIFIED -> INTEGRATION_READY
REVIEWING -> CHANGES_REQUIRED -> repair revision -> REVIEW_PENDING
ANY non-terminal -> BLOCKED
```

Task rows retain baseline HEAD, dirty-state manifest, dependency list, revision,
bundle hashes, changed files, test evidence, implementation report, and review
result references. `pipeline_events` is append-only. The internal Relay task
still owns isolated checkout, lease, test, gate, report, and Receipt facts.

The review slot runs against a fixed copy under `review-bundles/`, never the
mutable implementation checkout. Source snapshots include all tracked and
unignored files. The task patch is computed from the captured dirty baseline so
pre-existing user changes are not misattributed to Codex.

The Phase A queue contract is
`contracts/phase_a_task_queue.v1.json`. It is materialized disabled and cannot
run until explicit queue enablement and an explicit `run` invocation.

OS-level reviewer isolation remains **SECURITY_BLOCKED**. The live probe under
`evidence/phase4-dsh-path-probe-20261104-004818.json` read a marker outside the
review root. Consequently the architecture supports synthetic protocol tests
and foreground/manual-supervised DSH review, but not unattended DSH.

