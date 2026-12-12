# COMPLETION_AUTHORITY_UI —— Cairn × University OS 完成权威的只读展示契约

> Goal: `cairn-completion-authority-ui`　·　日期：2026-10-17
> 本文件由 **契约/测试 owner（DeepSeek Harness）** 维护；生产 UI 源码由 **Codex** 拥有。
> 本文件只定义**契约与验收**，不定义配色之外的实现细节，不改任务状态写入。

## 0 · 一句话

Cairn 的任务界面要显示「这个任务凭什么算完成」：**机器核实**（`machine_verified`）、
**机器核实 + 你确认**（`machine_and_user`）、**只有你的声明**（未核实）、**无法判断**，
四种必须**视觉上可分**；**绝不能**从 `status=done`、一句用户声明、或"存在任意证据"推断出已验证完成。

## 1 · 拥有权（谁改哪个文件）

| 文件 | 拥有者 | 说明 |
| --- | --- | --- |
| `cairn/contracts/uos-task-supervision.v1.schema.json` | 契约 owner | 生产者 payload 契约（只读参考） |
| `cairn/contracts/completion-authority.v1.schema.json` | 契约 owner | Cairn 归一化视图模型契约 |
| `cairn/docs/COMPLETION_AUTHORITY_UI.md` | 契约 owner | 本文件 |
| `cairn/tests/fixtures/completion-authority/*.json` | 契约 owner | 由真实生产输出/生产者代码派生的 fixture |
| `cairn/tests/completion-authority-ui.test.mjs` | 契约 owner | 回归测试 |
| `cairn/tests/run-portable.mjs`（注册行） | 契约 owner | 把测试登记进跨平台套件 |
| `cairn/public/completion-authority.js`（新增） | **Codex** | 归一化 + 徽标文案的纯函数模块（ESM） |
| `cairn/public/app.js` / `styles.css` / `index.html` | **Codex** | 接入任务页渲染 |
| `cairn/server.mjs` / `university-os/**` | **都不是本 Goal 的 owner** | 若需要传输通道，先按 §6 提案并获批 |

> 规则：任何一方都不得**静默**修改对方拥有的文件。跨拥有的接口改动必须先提提案（见 §6）。

## 2 · 生产者（University OS）真实输出

- 生产者：`university_os.supervision.supervise()`，payload `schema = "uos.task_supervision.v1"`。
- 真实捕获（只读参考，本契约的 fixture 基线）：
  `university-os/.scratch/completion-authority-supervise-20261017-final.json`
- 生产者契约文档：`university-os/CAIRN_TASK_STATE_CONTRACT.md`（2026-10-17 21:26）。

真实捕获里**实际出现**的两种行（不是推测）：

| 场景 | state | verdict | machine_checked | completion_authority | claim | evidence_ids | missing | confidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 无契约 | UNKNOWN | UNKNOWN | `false` | `null` | `null` | `[]` | `[]` | LOW |
| 机器核实完成 | DONE | COMPLETED | `true` | `machine_verified` | `null` | 4 条 | `[]` | HIGH |

生产者代码还支持（fixture 覆盖）：`PARTIAL` / `BLOCKED` / 不支持的策略（UNKNOWN）、
`machine_and_user`、`claim`（用户声明，可能在 DONE 或非 DONE 的行上出现）。

### 2.1 行字段语义（Cairn 只读消费）

| 字段 | 类型 | 语义 / 可信度规则 |
| --- | --- | --- |
| `ref` | string | 任务身份 `ext:cairn:task:<uuid>` 或 `uos:task:<id>`。**用它 join，不要按标题匹配** |
| `state` | enum | 对外四档：`DONE/PARTIAL/BLOCKED/UNKNOWN`（由内部五档折算，`NO_VERIFIABLE_PROGRESS → UNKNOWN`） |
| `verdict` | enum | 内部五档，仅作诊断用；UI **不要**自己再折算 |
| `completion_authority` | string\|null | 仅 DONE 时非空；已知值 `machine_verified` / `machine_and_user`。**未知字符串必须显示为"无法判断"，绝不可当成已验证**（前向兼容） |
| `machine_checked` | bool | 评估器是否真的逐条跑了判据（含隐含的用户确认要求）。旧 payload 可能缺失 |
| `confidence` | string\|null | 结论置信度（最弱环节）；`LOW/MEDIUM/HIGH/CONFIRMED` |
| `evidence_ids` | string[] | 真正支撑判据结论的证据 id（不包含中性观察） |
| `missing` | string[] | 还差哪些必需判据（判据 id；隐含的用户确认要求显示为 `policy:user_confirmation`） |
| `claim` | object\|null | 用户声明的**原文**：`{authority:"user_declared", source, text, evidence_id, machine_verified:false}`。**声明 ≠ 证据 ≠ 完成**；它可能出现在 DONE 行上（契约显式要求用户确认时），也可能出现在未完成的行上（声明不足以完成） |
| `has_contract` | bool | 是否有**已确认**的完成条件；false 时结论只能是 UNKNOWN |
| `why` | string | 生产者给的人话解释（UI 直接展示，不要改写语义） |
| `criteria` | array | 每条判据的 `judgement`（SATISFIED/UNSATISFIED/UNKNOWN/CONFLICTED）与证据 id |

> ⚠️ 生产者的 `state` 已经折算过；**Cairn 不得再次折算**（比如把 `PARTIAL` 当 `DONE`，或把 `NO_VERIFIABLE_PROGRESS` 当完成）。

## 3 · 「已验证完成」的判定（唯一规则）

```
verified === (
  state === "DONE"
  && (authority === "machine_verified" || authority === "machine_and_user")
  && machineChecked === true
  && evidenceIds.length > 0
)
```

补充规则（都要有测试）：

1. `status=done`（Cairn 任务状态）**不是**输入——归一化器根本不读它。
2. 用户 `claim` 单独存在 → `authority="user_claim"`、`verified=false`。
3. 没有 `completion_authority` 且没有 `claim` → `authority="none"`、`verified=false`。
4. 未知 authority 字符串（例如未来新增的 `external_receipt`）→ `authority="unknown"`、`verified=false`，并保留 `legacyAuthority` 供诊断。
5. 非 DONE 的行即使带着机器 authority 字段（生产者不会这样发，但旧/坏数据可能）→ 降级为 `none`/`user_claim`，`verified=false`，并记一条 warning。
6. `machine_checked !== true` 或 `evidenceIds` 为空 → `verified=false`（机器没跑判据/没有可列证据，就不能说已验证）。
7. 缺失字段（旧 payload）→ 字段默认 `null/[]/false`，并记入 `degraded`；**渲染必须照常，不得抛错、不得升级为已验证**。
8. 数据不一致（声称机器权威，却 `machine_checked!==true` 或 `evidence_ids` 为空）→ 有效权威降级为 `unknown`，原值放进 `legacyAuthority` 供诊断，`verified=false`。

## 4 · 归一化视图模型（Codex 要实现的最小接口）

`public/completion-authority.js`（ESM，纯函数，**不发请求、不写状态**）必须导出：

```js
export const COMPLETION_AUTHORITY_SCHEMA = "completion-authority.v1";
export const AUTHORITY = {
  MACHINE: "machine_verified", MACHINE_AND_USER: "machine_and_user",
  USER_CLAIM: "user_claim", NONE: "none", UNKNOWN: "unknown",
};
export function normalizeRow(row);            // → normalized row（见 schema）
export function normalizeSupervision(payload, opts); // → { schema, source, rows, counts, warnings }
export function authorityBadge(row);         // → { key, label, tone, title, verified }
export function completionSummary(model);    // → { text, verified, claimed, unknown }
```

`authorityBadge` 至少区分四类（`tone` 供样式用，**文案不得把 user_claim 说成已验证**）：

| authority | 建议标签 | tone | 允许的 title |
| --- | --- | --- | --- |
| `machine_verified` | 机器核实 | `verified` | 判据全部有合格证据 |
| `machine_and_user` | 机器核实 + 你确认 | `verified` | 证据齐 + 任务关联的用户确认 |
| `user_claim` | 你的声明（未核实） | `claim` | 只是你说过，未经过判据 |
| `none` | 未验证 | `muted` | 没有完成判据结论 |
| `unknown` | 无法判断 | `warn` | 没有完成条件 / 策略不受支持 / 未知权威 / 数据不一致 |

> `authority` 是**有效**权威：原始 `completion_authority` 与 `machine_checked`/`evidence_ids` 不一致时降级为 `unknown`，原值放 `legacyAuthority`。

`normalizeSupervision` **必须同时接受**：裸生产者 payload（`{schema:"uos.task_supervision.v1", data:{rows}}`）
与外包了一层 envelope 的形式（`{ok, view:"task_supervision", data:{schema:"uos.integration.task_supervision.v1", supervision:<payload>}}`）。
实现上按 `supervision → data → payload → result` 逐层找那个带 `data.rows` 的对象即可；
测试 `envelope-capability-response.json` 已覆盖两种输入的等价性。

`normalizeSupervision` 在 payload 缺失/坏掉时必须返回：
`{ schema:"completion-authority.v1", source:{available:false, schema:null, transport:"none", reason:"..."}, rows:[], counts:全 0, warnings:[...] }`，
UI 显示 **"完成判据：未接入"**（而不是显示成"未完成"或"已验证"）。

## 5 · Fixture 清单（`tests/fixtures/completion-authority/`）

| 文件 | 内容 | 用途 |
| --- | --- | --- |
| `supervise-synthetic.json` | **按生产者字段形状构造的合成数据**（2 UNKNOWN + 1 DONE/machine_verified） | 证明"契约来自真实输出" |
| `rows-machine-verified.json` | DONE/machine_verified（有 claim / 无 claim 各一行） | 机器核实两种合法形态 |
| `rows-machine-and-user.json` | DONE/machine_and_user + claim | 双权威 |
| `rows-user-claim-only.json` | UNKNOWN/claim、PARTIAL/claim | 声明不足以完成 |
| `rows-mixed-outcomes.json` | PARTIAL / BLOCKED / UNKNOWN（无契约、有契约缺证据） | 未完成三档 |
| `rows-legacy-unsupported-policy.json` | 不支持策略 → UNKNOWN；缺 `completion_authority/claim/machine_checked` 的旧行 | 遗留/缺字段 |
| `rows-status-done-without-authority.json` | `state=DONE` 但无 authority / machine_checked=false / 无证据；未知 authority 字符串 | **对抗**：不得显示为已验证 |

> fixture 来源标注：`supervise-synthetic.json` 为合成测试数据（字段形状与生产者一致）；其余为**按生产者代码路径派生**（字段集合与语义与真实输出一致，值经过裁剪以便测试）。

## 6 · 传输通道（**需要批准**，见共享任务 `task-3`）

现状（已核实的确切机制，2026-10-17 读码）：

```
Cairn 前端 --POST /api/capabilities/invoke {id:"uos.read", input:{view}}-->
cairn/data/capabilities/uos.read.mjs（VIEWS 白名单 + 固定 argv + schema 校验）-->
run.py integration <view> --json --> 视图 payload
```

`uos.read.mjs` 的 `VIEWS` 目前只有 `today_summary / status_snapshot / projects_overview /
evidence_list / evidence_detail / sessions_summary / health_snapshot` —— **没有** supervision 视图；
Cairn 也没有对应 `/api` 路由。所以现在任务界面**拿不到**完成权威。可选：

| 方案 | 改动 | 评价 |
| --- | --- | --- |
| **A（推荐）** | ① `university-os/university_os/integration.py`：`VIEWS` 加 `task_supervision`，视图返回 `{schema:"uos.integration.task_supervision.v1", generated_at, supervision:<supervise() 原样>}`；② `cairn/data/capabilities/uos.read.mjs`：`VIEWS`/`VIEW_INPUT_KEYS`（空）/`REQUIRED_FIELDS`（`supervision`）各加一项；③ UI 用 `ctx.api('POST','/api/capabilities/invoke',{id:'uos.read',input:{view:'task_supervision'}})`，再 `normalizeSupervision(resp.data.supervision)` | 复用既有只读桥；UOS 侧只读；跨 UOS 拥有权 + 改生产 `data/capabilities/`（AGENTS.md 认可的适配器位置）→ **需批准** |
| B | Cairn 增加只读 `GET /api/completion-authority`，内部调能力层 | 改 `server.mjs`（非 UI 源）；跨 Cairn 后端 |
| C（过渡） | 先做 UI 语义；payload 缺失时显示"未接入" | 诚实降级，但不能算"已接入" |

**在批准前**：Codex 只实现 §4 的纯函数与"未接入"降级；我的测试用 fixture 验证语义（与传输无关）。

## 7 · 测试与验收

```bash
cd cairn
node tests/completion-authority-ui.test.mjs                  # 契约+fixture 必过；UI 模块缺失时明确标 PENDING
node tests/completion-authority-ui.test.mjs --require-implementation   # 实现落地后必须通过（缺模块即失败）
node tests/run-portable.mjs                                 # 全套兼容性
```

验收（对应 Goal Acceptance）：

1. UI 用**生产者语义**，不从 status 推断 → §3 规则 + fixture 对抗用例。
2. 机器核实 vs 用户声明在文案/色调上可区分 → `authorityBadge` 四类断言。
3. 未知/未完成不显示成已验证 → verified 门控断言。
4. 缺字段不崩 → 旧 payload fixture + degraded 断言。
5. 回归测试覆盖 status × authority 组合 → fixture 矩阵 + 对抗用例。
6. 只读/兼容边界不变 → 模块源码不得含写请求；`run-portable` 全绿。

## 8 · 兼容与已知限制

- 生产者 `evidence_ids` 不含中性观察；Cairn 只展示，不回算。
- `evidence_list`（UOS 能力视图）里的 `evaluations` 是 **UOS 本地任务**的评估，**与 Cairn 任务无关**，UI 不得混用。
- 没有完成条件的任务（当前绝大多数）会显示"无法判断：没有完成条件"——这是**正确**的显示，不是缺数据。
- 生产者的 `caused`（延期归因）与本 Goal 无关，UI 不应展示。
