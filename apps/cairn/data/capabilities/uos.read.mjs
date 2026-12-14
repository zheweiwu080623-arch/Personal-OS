// uos.read —— Cairn × University OS 的**只读适配器**（Phase 10A §二）
//
// 它的位置：Cairn 的「用户能力」目录（<数据目录>/capabilities/），由 Cairn 现成的
// `POST /api/capabilities/invoke` 调用。它**不碰** Cairn 内核，也不碰 University OS 的数据文件。
//
// 数据流：
//   Cairn 前端  →  /api/capabilities/invoke {id:'uos.read', input:{view:'today_summary'}}
//              →  本文件：白名单校验 → spawn(固定可执行文件, 固定 argv数组, 无 shell, 有超时)
//              →  University OS：`run.py integration <view> --json`（只读、固定形状、带版本）
//              →  校验 schema → 盖上来源与时间 → 返回 {ok, view, data, ...}
//
// 十条纪律（对应 Phase 10A §二）：
//   1. 前端拿不到"任意命令 / 任意工具名 / 任意路径"——这里只认白名单里的 view，
//      以及三个**形状受校验**的过滤器（id / task / subject）与一个整数 limit；
//   2. 固定可执行文件 + **argv 数组**，`shell:false`（永不拼接字符串）；
//   3. 有超时（默认 8s），超时杀进程并回明确错误；
//   4. 非零退出 / 非法 JSON / schema 不符 → 结构化错误，不抛 500；
//   5. 每次都盖来源标记：source / fetched_at / view / duration_ms / os_available；
//   6. OS 不可用 → ok:false + os_available:false（UI 显示"不可用"，而不是"没有数据"）；
//   7. 只读：不调用任何写工具（OS 侧那一层本身也没有写路径）；
//   8. 不复制整个 Personal Context：结果带上限（OS 侧已截断）；
//   9. 不暴露凭据：不读 secrets、不打印 env、不把 stderr 原文透传给 UI（只给截断摘要）；
//  10. 不做静默兜底：拿不准就报错。

import { existsSync, readFileSync, statSync } from 'node:fs';

const supervisionCache = new Map();

function readSupervisionCache() {
  const path = process.env.SCHEDULE_LOOP_SUPERVISION_PATH;
  if (!path || !existsSync(path)) return null;
  try {
    const st = statSync(path);
    const hit = supervisionCache.get(path);
    if (hit && hit.mtimeMs === st.mtimeMs) return hit.payload;
    if (Date.now() - st.mtimeMs > 120000) return null;   // 过期快照不算数
    const payload = JSON.parse(readFileSync(path, 'utf8'));
    supervisionCache.set(path, { mtimeMs: st.mtimeMs, payload });
    return payload;
  } catch {
    return null;
  }
}

// ---- 元信息：Cairn 的能力登记表读这里 ----
export const meta = {
  id: 'uos.read',
  name: 'University OS 只读查询',
  version: '1.0.0',
  kind: 'read',                       // 只读
  permissions: ['exec:shell'],        // 仅用于起一个**固定的本地只读命令**
  idempotent: true,
  cost: 'none',
  ui: { label: 'University OS', group: '自写', icon: '🎓' },
  model: {
    expose: 'tool',
    description: '读 University OS 的只读视图（今日摘要 / 状态 / 项目与机会 / 证据 / 会话 / 健康）。不写任何东西。',
  },
  notes: 'Cairn × University OS 集成适配器：白名单 + 固定 argv + 超时 + schema 校验 + 来源标记。',
};

// ---- 白名单：只有这些视图能被调用 ----
export const VIEWS = Object.freeze([
  'today_summary',
  'status_snapshot',
  'projects_overview',
  'evidence_list',
  'evidence_detail',
  'sessions_summary',
  'health_snapshot',
  'attention_inputs',
  'schedule_loop',
]);

// 「任务完成判据」走单独的只读子命令（不是 integration 的七个视图之一）。
// 它调用 `run.py supervise --json`，只读 Cairn 任务并读取 UOS 自己的契约/证据；
// 结果原样包在 uos.integration.task_supervision.v1 信封里，交给前端归一化。
// 单独放一个常量、不进 VIEWS，是为了不改变既有 integration 白名单与它的测试。
export const SUPERVISION_VIEW = 'task_supervision';
export const SUPERVISION_TIMEOUT_MS = 20000;
export const SUPERVISION_DEFAULT_LIMIT = 60;
export const SUPERVISION_MAX_LIMIT = 200;

// 每个视图允许的入参（**只**这四个键，其它一律拒绝）
const VIEW_INPUT_KEYS = Object.freeze({
  today_summary: [],
  status_snapshot: [],
  projects_overview: [],
  evidence_list: ['task', 'subject', 'limit'],
  evidence_detail: ['id', 'task'],
  sessions_summary: ['limit'],
  health_snapshot: [],
  attention_inputs: ['limit'],
  schedule_loop: ['limit'],
});

const ID_RES = Object.freeze({
  id: /^ev_[A-Za-z0-9]{4,32}$/,
  task: /^task_[A-Za-z0-9]{4,32}$/,
});

const DEFAULT_TIMEOUT_MS = 8000;
const MAX_OUTPUT_BYTES = 2 * 1024 * 1024;      // 2MB：再多就不像是这一层该给的了
const MAX_LIMIT = 200;

/** 视图 → 必需字段（schema validation 用；不满足就判 invalid，不猜） */
const REQUIRED_FIELDS = Object.freeze({
  today_summary: ['focus', 'deadlines', 'risks', 'task_sources'],
  status_snapshot: ['long_term_goals', 'active_projects', 'counts'],
  projects_overview: ['projects', 'opportunities', 'task_sources'],
  evidence_list: ['count', 'items'],
  evidence_detail: ['trace'],
  sessions_summary: ['count', 'items'],
  health_snapshot: ['sources', 'pending_permissions', 'freshness'],
  attention_inputs: ['count', 'items', 'observation_summary'],
  schedule_loop: ['revision', 'blocks', 'tasks'],
});

// ---- 助理对话（Sprint §四）：独立于 integration 视图的一套白名单入口 ----
export const ASK_VIEW = 'ask';
export const ASK_TIMEOUT_MS = 300000;   // 真跑模型，比只读视图的 8s 长得多
export const ASK_MAX_CHARS = 2000;

/** 构造提问 argv（固定形状；消息作为**单个 argv 元素**，永不拼 shell 字符串）。 */
export function buildAskArgv(input = {}, runtime = {}) {
  const message = String((input && input.message) || '').trim();
  if (!message) throw new Error('没有提问内容');
  if (message.length > ASK_MAX_CHARS) throw new Error(`问题过长（上限 ${ASK_MAX_CHARS} 字）`);
  const argv = [...(runtime.flags || ['-X', 'utf8']), runtime.runPy];
  if (runtime.dataDir) argv.push('--data-dir', runtime.dataDir);
  argv.push('gateway', 'ask', message, '--json');
  if (input && input.conversation_id) argv.push('--conversation', String(input.conversation_id));
  return argv;
}

/**
 * 问一次 University OS 的 AgentGateway。**三态如实回传**：
 *   status = ok / deterministic → ok:true（UI 按文字区分是不是模型输出）
 *   status = runtime_unavailable → ok:false + error（UI 必须显示"未连接"，不许伪造回答）
 */
export async function askGateway(input = {}, opts = {}) {
  const started = Date.now();
  const now = opts.now || (() => new Date().toISOString());
  const base = { ok: false, view: ASK_VIEW, source: 'University OS',
                 fetched_at: now(), os_available: true };
  const runtime = opts.runtime || resolveRuntime({ env: opts.env || process.env, config: opts.config });
  if (runtime.missing && runtime.missing.length) {
    return { ...base, os_available: false,
             error: `适配器还没配置好：缺少 ${runtime.missing.join('、')}` };
  }
  let argv;
  try {
    argv = buildAskArgv(input, runtime);
  } catch (e) {
    return { ...base, os_available: false, error: String((e && e.message) || e) };
  }
  const spawnImpl = opts.spawnImpl || (await import('node:child_process')).spawn;
  const budgetMs = opts.askTimeoutMs || ASK_TIMEOUT_MS;
  const result = await new Promise((resolve) => {
    let child;
    try {
      child = spawnImpl(runtime.python, argv, { shell: false, windowsHide: true });
    } catch (e) {
      resolve({ spawnError: String((e && e.message) || e) });
      return;
    }
    let stdout = '';
    let stderr = '';
    let settled = false;
    const finish = (p) => { if (!settled) { settled = true; resolve(p); } };
    const timer = setTimeout(() => {
      try { child.kill(); } catch { /* 已退出 */ }
      finish({ timeout: true });
    }, budgetMs);
    if (child.stdout && child.stdout.on) {
      child.stdout.on('data', (c) => { stdout += String(c); });
    }
    if (child.stderr && child.stderr.on) {
      child.stderr.on('data', (c) => { stderr += String(c); });
    }
    child.on('error', (e) => finish({ spawnError: String((e && e.message) || e) }));
    child.on('close', (code) => { clearTimeout(timer); finish({ code, stdout, stderr }); });
  });
  const duration_ms = Date.now() - started;
  if (result.timeout) {
    return { ...base, os_available: false, duration_ms,
             error: `助理这次超过 ${Math.round(budgetMs / 1000)}s 没返回（已停止等待）` };
  }
  if (result.spawnError) {
    return { ...base, os_available: false, duration_ms, error: result.spawnError };
  }
  let payload = null;
  try {
    payload = JSON.parse(String(result.stdout || '').trim() || 'null');
  } catch {
    return { ...base, os_available: false, duration_ms,
             error: '返回值不是合法 JSON' + (result.stderr ? `（stderr 摘要：${String(result.stderr).slice(0, 160)}）` : '') };
  }
  if (!payload || typeof payload !== 'object' || !payload.status) {
    return { ...base, os_available: false, duration_ms,
             error: '返回结构不符合契约（缺 status）' };
  }
  return {
    ...base,
    ok: payload.status === 'ok' || payload.status === 'deterministic',
    duration_ms,
    conversation_id: payload.conversation_id || '',
    turn_id: payload.turn_id || '',
    status: payload.status,
    answer: payload.answer || null,
    relevant_sources: payload.relevant_sources || [],
    evidence_ids: payload.evidence_ids || [],
    agent_runtime: payload.agent_runtime || '',
    error: payload.error || '',
    fallback: payload.fallback || null,
    context_freshness: payload.context_freshness || {},
    unknowns: payload.unknowns || [],
  };
}

export function isView(view) {
  return VIEWS.includes(String(view || '').trim());
}

/**
 * 构造任务监督 argv（固定形状）：
 *   -X utf8 <run.py> [--data-dir <dir>] supervise --limit <n> [--days <d>] --json
 *
 * 前端只能传 limit / days；不能传路径、对象名或任意子命令。
 */
export function buildSupervisionArgv(input = {}, runtime = {}) {
  const argv = [...(runtime.flags || ['-X', 'utf8']), runtime.runPy];
  if (runtime.dataDir) argv.push('--data-dir', runtime.dataDir);
  argv.push('supervise');

  for (const key of Object.keys(input || {})) {
    if (key === 'view') continue;
    if (!['limit', 'days'].includes(key)) {
      throw new Error(`任务监督视图不接受参数 ${key}（允许：limit, days）`);
    }
  }

  const limit = input.limit === undefined ? SUPERVISION_DEFAULT_LIMIT : Number(input.limit);
  if (!Number.isFinite(limit) || limit < 1 || limit > SUPERVISION_MAX_LIMIT) {
    throw new Error(`limit 要在 1..${SUPERVISION_MAX_LIMIT} 之间，收到 ${input.limit}`);
  }
  argv.push('--limit', String(Math.floor(limit)));

  if (input.days !== undefined) {
    const days = Number(input.days);
    if (!Number.isFinite(days) || days < 1 || days > 365) {
      throw new Error(`days 要在 1..365 之间，收到 ${input.days}`);
    }
    argv.push('--days', String(Math.floor(days)));
  }
  argv.push('--json');
  return argv;
}

/**
 * 运行时配置：谁、在哪、多久算超时。
 * 顺序：显式传入 → 环境变量 → 数据目录里的 `_uos.json`（安装器写的）→ 报错。
 * **不接受前端传入路径**：`input.path` 之类的东西这里根本不看。
 */
export function resolveRuntime({ env = process.env, config = null } = {}) {
  const cfg = config && typeof config === 'object' ? config : {};
  const python = env.UOS_PYTHON || cfg.python || '';
  const runPy = env.UOS_RUN_PY || cfg.run_py || '';
  const dataDir = env.UOS_DATA_DIR || cfg.data_dir || '';
  const timeoutMs = Number(env.UOS_TIMEOUT_MS || cfg.timeout_ms || DEFAULT_TIMEOUT_MS);
  const missing = [];
  if (!python) missing.push('python 解释器路径');
  if (!runPy) missing.push('University OS 的 run.py 路径');
  return {
    python, runPy, dataDir,
    timeoutMs: Number.isFinite(timeoutMs) && timeoutMs > 200 ? timeoutMs : DEFAULT_TIMEOUT_MS,
    // 解释器附加参数（默认按 Python 的 UTF-8 模式来）。写成配置是为了让测试能用别的解释器验证边界。
    flags: Array.isArray(cfg.flags) ? cfg.flags.map(String) : ['-X', 'utf8'],
    missing,
  };
}

/**
 * 构造 argv（**固定形状**：`-X utf8 <run.py> [--data-dir <dir>] integration <view> --json [过滤器]`）。
 * 单独导出是为了能被测试直接断言，不需要真的跑进程。
 */
export function buildArgv(view, input = {}, runtime = {}) {
  if (!isView(view)) throw new Error(`未知视图：${view}（允许：${VIEWS.join(' / ')}）`);
  const argv = [...(runtime.flags || ['-X', 'utf8']), runtime.runPy];
  if (runtime.dataDir) argv.push('--data-dir', runtime.dataDir);
  argv.push('integration', view, '--json');
  const allowed = VIEW_INPUT_KEYS[view] || [];
  for (const key of Object.keys(input || {})) {
    if (key === 'view') continue;        // view 是"调哪个视图"，不是过滤参数
    if (!allowed.includes(key)) {
      throw new Error(`视图 ${view} 不接受参数 ${key}（允许：${allowed.join(', ') || '无'}）`);
    }
  }
  if (input.id !== undefined) {
    const id = String(input.id || '');
    if (!ID_RES.id.test(id)) throw new Error(`id 形状不对：${id}（应该形如 ev_xxxxxxxx）`);
    argv.push('--id', id);
  }
  if (input.task !== undefined) {
    const task = String(input.task || '');
    if (!ID_RES.task.test(task)) throw new Error(`task 形状不对：${task}（应该形如 task_xxxxxxxx）`);
    argv.push('--task', task);
  }
  if (input.subject !== undefined) {
    const subject = String(input.subject || '').slice(0, 120);
    argv.push('--subject', subject);
  }
  if (input.limit !== undefined) {
    const n = Number(input.limit);
    if (!Number.isFinite(n) || n < 1 || n > MAX_LIMIT) {
      throw new Error(`limit 要在 1..${MAX_LIMIT} 之间，收到 ${input.limit}`);
    }
    argv.push('--limit', String(Math.floor(n)));
  }
  return argv;
}

/** 校验 OS 回来的信封（版本、视图、必需字段）。不满足 → problems[] */
export function validateEnvelope(view, payload) {
  const problems = [];
  if (!payload || typeof payload !== 'object') return ['返回值不是对象'];
  if (payload.schema !== `uos.integration.${view}.v1`) {
    problems.push(`schema 不对：期望 uos.integration.${view}.v1，收到 ${payload.schema}`);
  }
  if (payload.source !== 'University OS') problems.push(`source 不是 University OS：${payload.source}`);
  if (!payload.generated_at) problems.push('缺少 generated_at');
  const data = payload.data;
  if (!data || typeof data !== 'object') problems.push('缺少 data 对象');
  else {
    for (const field of REQUIRED_FIELDS[view] || []) {
      if (!(field in data)) problems.push(`data 里缺少字段：${field}`);
    }
  }
  if (!Array.isArray(payload.unknowns)) problems.push('缺少 unknowns 数组');
  return problems;
}

function truncate(text, n = 400) {
  const s = String(text || '').replace(/\s+/g, ' ').trim();
  return s.length <= n ? s : s.slice(0, n) + '…';
}

/**
 * 跑一次只读查询。**永不抛异常**：所有失败都变成结构化结果（UI 才能好好显示）。
 * @param {{view:string, id?:string, task?:string, subject?:string, limit?:number}} input
 * @param {{spawnImpl?:Function, runtime?:object, env?:object, now?:Function, config?:object}} opts
 */
export async function query(input = {}, opts = {}) {
  // 「助理对话」走独立分支（Sprint §四）：它不是 integration 视图，而是
  // `run.py gateway ask <消息> --json`。**同样遵守本文件的纪律**：固定 argv、无 shell、
  // 有超时、结果做契约校验、失败如实返回（不静默兜底）。
  if (String(input.view || '').trim() === ASK_VIEW) return askGateway(input, opts);
  const started = Date.now();
  const now = opts.now || (() => new Date().toISOString());
  const view = String(input.view || '').trim();
  const base = {
    ok: false, view, source: 'University OS',
    fetched_at: now(), os_available: true,
  };
  const isSupervision = view === SUPERVISION_VIEW;
  if (!isSupervision && !isView(view)) {
    return { ...base, os_available: false, error: `未知视图：${view || '(空)'}`,
             hint: `只允许：${VIEWS.join(' / ')}` };
  }
  if (isSupervision) {
    const cached = readSupervisionCache();
    if (cached && cached.schema === 'uos.task_supervision.v1') {
      return {
        ...base, ok: !cached.unavailable, duration_ms: 0,
        data: { schema: 'uos.integration.task_supervision.v1',
                generated_at: cached.generated_at || null, supervision: cached },
        generated_at: cached.generated_at || null,
        unknowns: cached.unknowns || [], conflicts: cached.conflicts || [],
        notes: cached.notes || [], command: view,
      };
    }
  }
  const runtimeBase = opts.runtime || resolveRuntime({ env: opts.env || process.env, config: opts.config });
  // 监督要读取 Cairn 任务并逐条判据；给它比 7 个 integration 视图更长的预算。
  const runtime = isSupervision
    ? { ...runtimeBase, timeoutMs: SUPERVISION_TIMEOUT_MS }
    : runtimeBase;
  if (runtime.missing && runtime.missing.length) {
    return { ...base, os_available: false,
             error: `适配器还没配置好：缺少 ${runtime.missing.join('、')}`,
             hint: '在 University OS 里跑 `python run.py integration install-cairn --apply`，'
                 + '或设置环境变量 UOS_PYTHON / UOS_RUN_PY / UOS_DATA_DIR。' };
  }
  let argv;
  try {
    const filters = { ...input };
    delete filters.view;
    argv = isSupervision
      ? buildSupervisionArgv(filters, runtime)
      : buildArgv(view, filters, runtime);
  } catch (e) {
    return { ...base, os_available: false, error: String((e && e.message) || e) };
  }

  const spawnImpl = opts.spawnImpl || (await import('node:child_process')).spawn;
  const result = await new Promise((resolve) => {
    let child;
    try {
      child = spawnImpl(runtime.python, argv, { shell: false, windowsHide: true });
    } catch (e) {
      resolve({ spawnError: String((e && e.message) || e) });
      return;
    }
    let stdout = '';
    let stderr = '';
    let settled = false;
    const finish = (payload) => { if (!settled) { settled = true; resolve(payload); } };
    const timer = setTimeout(() => {
      try { child.kill(); } catch { /* 已经退出 */ }
      finish({ timeout: true });
    }, runtime.timeoutMs);
    if (child.stdout && child.stdout.on) {
      child.stdout.on('data', (chunk) => {
        stdout += String(chunk);
        if (stdout.length > MAX_OUTPUT_BYTES) {
          try { child.kill(); } catch { /* 忽略 */ }
          finish({ tooBig: true });
        }
      });
    }
    if (child.stderr && child.stderr.on) {
      child.stderr.on('data', (chunk) => { stderr += String(chunk); });
    }
    child.on('error', (e) => finish({ spawnError: String((e && e.message) || e) }));
    child.on('close', (code) => { clearTimeout(timer); finish({ code, stdout, stderr }); });
  });

  const duration_ms = Date.now() - started;
  if (result.timeout) {
    return { ...base, os_available: false, duration_ms,
             error: `University OS 在 ${runtime.timeoutMs}ms 内没有回应（已停止这次查询）` };
  }
  if (result.tooBig) {
    return { ...base, os_available: false, duration_ms, error: '返回值过大，已拒绝（这一层不该返回这么多）' };
  }
  if (result.spawnError) {
    return { ...base, os_available: false, duration_ms,
             error: `起不了 University OS 的命令：${truncate(result.spawnError)}`,
             hint: '检查 UOS_PYTHON / UOS_RUN_PY 是否指向真实存在的文件。' };
  }
  const payloadText = String(result.stdout || '').trim();
  if (!payloadText) {
    return { ...base, os_available: false, duration_ms,
             error: `University OS 没有输出（退出码 ${result.code}）`,
             stderr: truncate(result.stderr, 200) };
  }
  let parsed = null;
  try {
    parsed = JSON.parse(payloadText);
  } catch (e) {
    return { ...base, os_available: false, duration_ms,
             error: `University OS 的输出不是 JSON：${truncate(String((e && e.message) || e), 120)}`,
             stdout: truncate(payloadText, 200) };
  }
  // OS 侧明确报错（例如缺参数 / 不认识的对象）：原样带出来，别让它看起来像"结构坏了"
  if (parsed && parsed.schema === 'uos.integration.error.v1') {
    return { ...base, os_available: true, duration_ms,
             error: truncate(parsed.error || 'University OS 拒绝了这次查询', 240) };
  }
  if (isSupervision) {
    const problems = [];
    if (!parsed || typeof parsed !== 'object') problems.push('返回值不是对象');
    if (!parsed || parsed.schema !== 'uos.task_supervision.v1') {
      problems.push(`schema 不对：期望 uos.task_supervision.v1，收到 ${parsed && parsed.schema}`);
    }
    if (!parsed || !parsed.data || !Array.isArray(parsed.data.rows)) {
      problems.push('缺少 data.rows 数组');
    }
    if (problems.length) {
      return { ...base, os_available: true, duration_ms,
               error: '返回结构不符合契约', problems };
    }
    if (result.code !== 0) {
      return { ...base, duration_ms, error: `University OS 报了错（退出码 ${result.code}）`,
               problems: Array.isArray(parsed.problems) ? parsed.problems : undefined,
               data: parsed };
    }
    return {
      ok: true, view, source: 'University OS', fetched_at: now(), os_available: true, duration_ms,
      data: {
        schema: 'uos.integration.task_supervision.v1',
        generated_at: parsed.generated_at || null,
        supervision: parsed,
      },
      generated_at: parsed.generated_at || null,
      unknowns: parsed.unknowns || [], conflicts: parsed.conflicts || [], notes: parsed.notes || [],
      command: view,
    };
  }
  const problems = validateEnvelope(view, parsed);
  if (problems.length) {
    return { ...base, os_available: true, duration_ms, error: '返回结构不符合契约',
             problems, data: parsed.data || null };
  }
  if (result.code !== 0) {
    return { ...base, duration_ms, error: `University OS 报了错（退出码 ${result.code}）`,
             problems: Array.isArray(parsed.problems) ? parsed.problems : undefined,
             data: parsed.data || null };
  }
  return {
    ok: true, view, source: 'University OS', fetched_at: now(), os_available: true, duration_ms,
    data: parsed.data, freshness: parsed.freshness || null,
    unknowns: parsed.unknowns || [], conflicts: parsed.conflicts || [],
    notes: parsed.notes || [], generated_at: parsed.generated_at,
    command: view,          // 只记子命令名，不记完整路径（§二.9）
  };
}

/** 能力入口：Cairn 会调 `run(input, ctx)`。 */
export async function run(input = {}, ctx = {}) {
  const config = await readInstalledConfig(ctx);
  return query(input, { config, env: process.env });
}

/**
 * 读安装器写的配置（`_uos.json`，就在**本文件旁边**）。
 *
 * 为什么按"本文件的位置"找、而不是等运行时传数据目录：Cairn 调用户能力时
 * 给的 ctx 并不保证带 dataDir（实测 2026-10-12 就没带）。而能力文件自己的位置
 * （`import.meta.url`）总是知道的 —— `<数据目录>/capabilities/uos.read.mjs`，
 * 所以配置就在同一个目录里，最稳。
 *
 * 读不到就返回 null —— 由 resolveRuntime 报「还没配置好」，**不猜路径**。
 */
async function readInstalledConfig(ctx) {
  try {
    const path = await import('node:path');
    const fs = await import('node:fs');
    const { fileURLToPath } = await import('node:url');
    const here = path.dirname(fileURLToPath(import.meta.url));
    const dataDir = (ctx && ctx.dataDir) || process.env.UOS_CAIRN_DATA_DIR || '';
    const candidates = [
      path.join(here, '_uos.json'),
      dataDir ? path.join(String(dataDir), 'capabilities', '_uos.json') : '',
    ].filter(Boolean);
    for (const file of candidates) {
      try {
        if (!fs.existsSync(file)) continue;
        const raw = JSON.parse(fs.readFileSync(file, 'utf8'));
        if (raw && typeof raw === 'object') return raw;
      } catch { /* 换下一个候选 */ }
    }
    return null;
  } catch {
    return null;
  }
}
