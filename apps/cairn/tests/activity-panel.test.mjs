// activity-panel.test.mjs —— Display Layer 4 系统活动面板纯函数 + 挂载测试（node:test）
//
// 覆盖（work/briefing/DESIGN_HANDOFF.md §四/§五）：
//   1. classifyRuns：ok/failed 分类；status=ok 但 summary 报告失败（真实 icloud 样例）单独标出；
//      summary/error 原样保留；空/失败输入显式“未接入”。
//   2. pickChanges：observed_at 倒序、最多 3 条；低价值（来源侧已解决）折叠计数；
//      仅 canonical_item_id 可靠时归并；没有 canonical 标“可能重复”。
//   3. summarizeObservations：observations.total / observation_feed 真实计数 / 状态分布；
//      归并数只能前端实算，后端没有该字段 → dedupCountAvailable=false。
//   4. sourceSummary：system.counts + 最近成功同步 + 失败运行。
//   5. 挂载：执行回执必须显式“未接入”，不得出现“替你完成”；读不到 pending 不得当 0 条。
//   6. fetchActivity：并行请求 3 个只读接口，不请求 /api/attention；单接口失败不拖垮其它。
//
// fixture 说明：下面的数据是按 2026-10-26 真实 API 响应裁剪的【测试 fixture】（真实数据快照，
// 只在本文件内使用，不写入生产、不冒充线上）。测试不需要服务器。
//
// 运行：node --test tests/activity-panel.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import vm from 'node:vm';

const ROOT = dirname(fileURLToPath(import.meta.url));
const PUBLIC = join(ROOT, '..', 'public');

function loadSandbox(fetchImpl) {
  const sandbox = {
    console: { log() {}, warn() {}, error() {}, info() {} },
    setTimeout,
    clearTimeout,
    AbortController,
    fetch: fetchImpl || (async () => { throw new Error('no network in unit test'); }),
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(readFileSync(join(PUBLIC, 'attention-contract.js'), 'utf8'), sandbox, { filename: 'attention-contract.js' });
  vm.runInContext(readFileSync(join(PUBLIC, 'activity-panel.js'), 'utf8'), sandbox, { filename: 'activity-panel.js' });
  return sandbox;
}
const api = (s) => s.window.CairnActivity;
const pure = (s) => s.window.CairnActivity.pure;

/* --------------------- 真实响应裁剪的 fixture（仅测试用） --------------------- */

const RUNS = {
  days: 2,
  job: null,
  count: 7,
  last_by_job: {},
  runs: [
    {
      id: 'run-lab-1', job_id: 'lab-deadlines', trigger: 'tick', status: 'ok',
      started_at: 1793023462207, finished_at: 1793023462762, duration_ms: 555,
      summary: 'lab 讲义扫描：4 份（新建 0 / 更新 0 / 没摘到 0）', error: null, session_id: null, meta_json: null,
    },
    {
      id: 'run-audit-1', job_id: 'schedule-audit', trigger: 'tick', status: 'failed',
      started_at: 1793020269075, finished_at: 1793020269509, duration_ms: 434,
      summary: null, error: '课表核对没跑成：fetch failed', session_id: null, meta_json: null,
    },
    {
      id: 'run-lab-2', job_id: 'lab-deadlines', trigger: 'tick', status: 'ok',
      started_at: 1793001861833, finished_at: 1793001862944, duration_ms: 1111,
      summary: 'lab 讲义扫描：4 份（新建 0 / 更新 0 / 没摘到 0）', error: null, session_id: null, meta_json: null,
    },
    {
      id: 'run-icloud-1', job_id: 'icloud', trigger: 'tick', status: 'ok',
      started_at: 1792980172663, finished_at: 1792980172725, duration_ms: 62,
      summary: '日历同步失败：getaddrinfo ENOTFOUND caldav.icloud.com.cn（域名解析失败，检查网络或改用另一个区域）',
      error: null, session_id: null, meta_json: null,
    },
    {
      id: 'run-canvas-1', job_id: 'canvas-watch', trigger: 'tick', status: 'failed',
      started_at: 1792980171903, finished_at: 1792980171911, duration_ms: 8,
      summary: null, error: 'fetch failed', session_id: null, meta_json: null,
    },
    {
      id: 'run-autosync-1', job_id: 'autosync', trigger: 'tick', status: 'ok',
      started_at: 1792979337900, finished_at: 1792980171902, duration_ms: 834002,
      summary: '每日外部数据同步完成：共 0 条待批准', error: null, session_id: null, meta_json: null,
    },
    {
      id: 'run-lab-3', job_id: 'lab-deadlines', trigger: 'tick', status: 'ok',
      started_at: 1792948321539, finished_at: 1792948323360, duration_ms: 1821,
      summary: 'lab 讲义扫描：4 份（新建 1 / 更新 0 / 没摘到 0）', error: null, session_id: null, meta_json: null,
    },
  ],
};

const OBS_ITEMS = [
  {
    id: 'observation:obs_1', canonical_item_id: 'canvas:97780-433870',
    related_task_ref: 'ext:cairn:task:25993c60-cea3-4bc1-9aaa-d74a9a821f84',
    dedup_reason: 'same canonical source item', next_action: 'review_observation_candidate',
    meta: { status: 'RESOLVED', submit_state: 'submitted' },
  },
  {
    id: 'observation:obs_2', canonical_item_id: 'canvas:97780-427236',
    related_task_ref: 'ext:cairn:task:d1d292fe-f051-49ad-90ec-bbf40ea9bac9',
    dedup_reason: 'same canonical source item', next_action: 'review_observation_candidate',
    meta: { status: 'RESOLVED', submit_state: 'graded' },
  },
  {
    id: 'observation:obs_3', canonical_item_id: 'canvas:97780-435364',
    related_task_ref: 'ext:cairn:task:8052efd2-c870-4aef-8514-d01f4239f2a8',
    dedup_reason: 'same canonical source item', next_action: 'review_observation',
    meta: { status: 'ACTIONABLE', submit_state: 'unsubmitted' },
  },
  {
    id: 'observation:obs_4', canonical_item_id: 'canvas:97780-440001',
    related_task_ref: 'ext:cairn:task:8052efd2-c870-4aef-8514-d01f4239f2a8',
    dedup_reason: 'same canonical source item', next_action: 'review_observation',
    meta: { status: 'ACTIONABLE', submit_state: 'unsubmitted' },
  },
  {
    id: 'observation:obs_5', canonical_item_id: 'canvas:97780-440002',
    related_task_ref: 'ext:cairn:task:8052efd2-c870-4aef-8514-d01f4239f2a8',
    dedup_reason: 'same canonical source item', next_action: 'review_observation',
    meta: { status: 'ACTIONABLE', submit_state: 'unsubmitted' },
  },
];

const FEED_ITEMS = [
  {
    id: 'obs_a', canonical_item_id: 'canvas:97780-440001', summary: 'Honors Mathematics II · Assignment 6',
    change_type: 'created', source: 'cairn:canvas', source_type: 'EXTERNAL_API',
    observed_at: '2026-10-25T02:56:00+00:00', last_changed_at: '2026-10-25T02:56:00+00:00',
    status: 'ACTIONABLE', processing_status: 'needs_review', previous_state: '',
    action_required: true, related_task_ref: 'ext:cairn:task:8052efd2-c870-4aef-8514-d01f4239f2a8',
    evidence_refs: ['ev_a1'], relevance: { score: 0.85, label: 'high', reasons: ['explicit mapping'] },
  },
  {
    id: 'obs_b', canonical_item_id: 'canvas:97780-435364', summary: 'canvas:canvas:97780-435364 Honors Mathematics II · Assignment 5',
    change_type: 'created', source: 'cairn:canvas', source_type: 'EXTERNAL_API',
    observed_at: '2026-10-25T02:55:30+00:00', last_changed_at: '2026-10-25T02:55:30+00:00',
    status: 'ACTIONABLE', processing_status: 'needs_review', previous_state: '',
    action_required: true, related_task_ref: 'ext:cairn:task:8052efd2-c870-4aef-8514-d01f4239f2a8',
    evidence_refs: [], relevance: { score: 0.85, label: 'high', reasons: [] },
  },
  {
    id: 'obs_c', canonical_item_id: 'canvas:97780-433870', summary: 'Honors Mathematics II · Assignment 4',
    change_type: 'status_changed', source: 'cairn:canvas', source_type: 'EXTERNAL_API',
    observed_at: '2026-10-25T02:54:52+00:00', last_changed_at: '2026-10-25T02:54:52+00:00',
    status: 'RESOLVED', processing_status: 'resolved_by_source', submit_state: 'submitted',
    previous_state: 'unsubmitted', action_required: false,
    related_task_ref: 'ext:cairn:task:25993c60-cea3-4bc1-9aaa-d74a9a821f84',
    evidence_refs: ['ev_64b6a1f63534', 'ev_149de4429075'],
    possible_task: { title: 'Explicitly mapped progress', confidence: 0.95, authority: 'MAPPED', reason: 'candidate only' },
    relevance: { score: 0.85, label: 'high', reasons: [] },
  },
  {
    id: 'obs_d', canonical_item_id: 'canvas:97780-427236', summary: 'Honors Mathematics II · Course Outcome Quiz 3 of 7',
    change_type: 'status_changed', source: 'cairn:canvas', source_type: 'EXTERNAL_API',
    observed_at: '2026-10-25T02:54:52+00:00', last_changed_at: '2026-10-25T02:54:52+00:00',
    status: 'RESOLVED', processing_status: 'resolved_by_source', submit_state: 'graded',
    previous_state: 'unsubmitted', action_required: false,
    related_task_ref: 'ext:cairn:task:d1d292fe-f051-49ad-90ec-bbf40ea9bac9', evidence_refs: [],
    relevance: { score: 0.7, label: 'medium', reasons: [] },
  },
  {
    id: 'obs_e', canonical_item_id: 'canvas:97780-435365', summary: 'Honors Mathematics II · Assignment 5 (old)',
    change_type: 'created', source: 'cairn:canvas', source_type: 'EXTERNAL_API',
    observed_at: '2026-10-25T02:54:52+00:00', last_changed_at: '2026-10-25T02:54:52+00:00',
    status: 'ACTIONABLE', processing_status: 'needs_review', previous_state: '',
    action_required: true, related_task_ref: 'ext:cairn:task:8052efd2-c870-4aef-8514-d01f4239f2a8',
    evidence_refs: [], relevance: { score: 0.8, label: 'high', reasons: [] },
  },
  {
    id: 'obs_f', canonical_item_id: 'canvas:97780-433870', summary: 'Honors Mathematics II · Assignment 4 (older duplicate)',
    change_type: 'status_changed', source: 'cairn:canvas', source_type: 'EXTERNAL_API',
    observed_at: '2026-10-23T02:06:52+00:00', last_changed_at: '2026-10-23T02:06:52+00:00',
    status: 'RESOLVED', processing_status: 'resolved_by_source', submit_state: 'submitted',
    previous_state: 'unsubmitted', action_required: false,
    related_task_ref: 'ext:cairn:task:25993c60-cea3-4bc1-9aaa-d74a9a821f84', evidence_refs: [],
    relevance: { score: 0.7, label: 'medium', reasons: [] },
  },
];

const ATTENTION = {
  schema: 'attention.v1',
  generated_at: '2026-10-26T17:07:00+00:00',
  observations: { total: 5, items: OBS_ITEMS, available: true, error: null },
  meta: { now: 1793034485958, observation_feed: { ok: true, items: FEED_ITEMS, available: true, error: null } },
  system: {
    state: 'warn',
    sources: [
      { id: 'canvas', label: 'canvas', state: 'stale', last_sync: 1791283790145, age_hours: 486.3, detail: '' },
      { id: 'email', label: 'email', state: 'stale', last_sync: 1788844764841, age_hours: 1163.8, detail: '' },
      { id: 'feishu', label: 'feishu', state: 'stale', last_sync: 1789522055053, age_hours: 975.7, detail: '' },
      { id: 'email_sjtu', label: 'email_sjtu', state: 'unknown', last_sync: null, age_hours: null, detail: '' },
    ],
    counts: { ok: 0, stale: 3, down: 0, unknown: 1 },
  },
  counts: { p0: 4, p1: 14, inbox_active: 5, conflicts: 0 },
};

const PENDING = [
  { id: 'p1', source: 'email', kind: 'task', external_id: '1334', title: 'GPT-6 带你看见更多', verdict: 'review', url: 'https://mail.example/x' },
  { id: 'p2', source: 'email', kind: 'task', external_id: '1336', title: '关于 DeepSeek 服务恢复及补偿通知', verdict: 'review', url: 'https://mail.example/y' },
  { id: 'p3', source: 'email', kind: 'event', external_id: '1338', title: 'October own your intelligence', verdict: 'review', url: null },
];

const STATUS = {
  schema: 'app-status.v1', app: 'planner', version: 'Vol.2.6', running: true,
  pid: 21916, started_at: '2026-10-24T16:47:06.041Z', heartbeat_at: '2026-10-26T17:08:03.556Z', state: 'ok',
  sections: [
    { id: 'core', label: '核心服务', state: 'ok', detail: 'http 127.0.0.1:3210 · node v24.20.0 · 运行 2901 分钟' },
    { id: 'canvas_watch', label: 'Canvas 巡检', state: 'ok', detail: '每 3 小时', last_run: '2026-10-26T17:03:05.133Z', next_run: '2026-10-26T20:03:05.133Z' },
  ],
  metrics: { tasks: 280, notifications: 324, pending: 3, uptime_sec: 174058, port: 3210 },
};

const ACTIVITY = { ok: true, fetched_at: 1793034500000, runs: RUNS, pending: PENDING, status: STATUS, errors: {}, error: null };
const $$ = (html, re) => (html.match(re) || []).length;

/* ------------------------------- 1. 运行记录 ------------------------------- */

test('classifyRuns：ok/failed 分类，summary 原样，status=ok 但 summary 失败要单独标出', () => {
  const p = pure(loadSandbox());
  const r = p.classifyRuns(RUNS);
  assert.equal(r.available, true);
  assert.equal(r.total, 7);
  assert.equal(r.ok, 4, 'lab×3 + autosync = 4');
  assert.equal(r.failed, 2, 'schedule-audit + canvas-watch = 2');
  assert.equal(r.degraded, 1, 'icloud 后端 status=ok，但 summary 说了日历同步失败');
  assert.equal(r.rows[0].job_id, 'lab-deadlines', '按最近运行倒序');
  const icloud = r.rows.find((x) => x.job_id === 'icloud');
  assert.equal(icloud.status, 'degraded');
  assert.equal(icloud.raw_status, 'ok', '不能改写后端 status');
  assert.equal(
    icloud.summary,
    '日历同步失败：getaddrinfo ENOTFOUND caldav.icloud.com.cn（域名解析失败，检查网络或改用另一个区域）',
    'summary 必须原样保留'
  );
  assert.match(icloud.reason, /summary/);
  assert.equal(r.last_success_at, 1793023462762, '最近成功不能算上 summary 失败的 icloud');
  assert.equal(r.last_failure_at, 1793020269509, '最近失败 = schedule-audit');
});

test('classifyRuns：空/缺字段/裸数组输入都显式处理', () => {
  const p = pure(loadSandbox());
  assert.equal(p.classifyRuns(null).available, false);
  assert.match(p.classifyRuns(null).error, /未接入/);
  assert.equal(p.classifyRuns({}).available, false);
  assert.equal(p.classifyRuns({ runs: [] }).available, true);
  assert.equal(p.classifyRuns({ runs: [] }).total, 0);
  assert.equal(p.classifyRuns(RUNS.runs).total, 7, '也接受裸 runs 数组');
  const noStatus = p.classifyRuns([{ job_id: 'x', status: null, summary: null }]);
  assert.equal(noStatus.rows[0].status, 'unknown', '没有 status 不能当成 ok');
});

test('classifyRuns：error 非空即使 status=ok 也算失败；不会隐藏 error', () => {
  const p = pure(loadSandbox());
  const r = p.classifyRuns([{ job_id: 'x', status: 'ok', summary: 'done', error: 'boom', finished_at: 1000 }]);
  assert.equal(r.failed, 1);
  assert.equal(r.rows[0].status, 'failed');
  assert.equal(r.rows[0].error, 'boom');
});

/* ------------------------------- 2. 最近变化 ------------------------------- */

test('pickChanges：observed_at 倒序、最多 3 条；低价值（已解决）折叠计数', () => {
  const p = pure(loadSandbox());
  const r = p.pickChanges(ATTENTION, 3);
  assert.equal(r.available, true);
  assert.equal(r.total, 6);
  assert.equal(r.items.length, 3);
  assert.deepEqual(Array.from(r.items, (x) => x.summary), [
    'Honors Mathematics II · Assignment 6',
    'canvas:canvas:97780-435364 Honors Mathematics II · Assignment 5',
    'Honors Mathematics II · Assignment 5 (old)',
  ]);
  const times = Array.from(r.items, (x) => x.observed_ms);
  assert.ok(times[0] >= times[1] && times[1] >= times[2], '时间倒序');
  for (const it of r.items) assert.notEqual(it.status, 'RESOLVED', '低价值已解决事件不占前 3');
  assert.equal(r.folded.low, 3, '两条 RESOLVED + 1 条同组旧记录 = 3 行低价值');
  assert.equal(r.folded.other, 0);
  assert.equal(r.folded.total, 3);
  assert.equal(r.folded.items.length, 2, '同组两条合成一条折叠项');
});

test('pickChanges：只有 canonical_item_id 可靠时才归并；同组只留一条主变化', () => {
  const p = pure(loadSandbox());
  const r = p.pickChanges(ATTENTION, 3);
  const mergedFold = r.folded.items.find((x) => x.merged_count > 0);
  assert.ok(mergedFold, 'canvas:97780-433870 的两条要归并成一组');
  assert.equal(mergedFold.merged_count, 1);
  const sum = p.summarizeObservations(ATTENTION);
  assert.equal(sum.mergeGroups, 1);
  assert.equal(sum.mergeRows, 2);
});

test('pickChanges：没有 canonical_item_id 时不归并，标“可能重复”', () => {
  const p = pure(loadSandbox());
  const att = {
    meta: {
      observation_feed: {
        items: [
          { id: 'n1', summary: '同标题 A', change_type: 'created', source: 'cairn:email', observed_at: '2026-10-25T02:00:00+00:00', status: 'ACTIONABLE', action_required: true },
          { id: 'n2', summary: '同标题 A', change_type: 'created', source: 'cairn:email', observed_at: '2026-10-25T01:00:00+00:00', status: 'ACTIONABLE', action_required: true },
        ],
      },
    },
  };
  const r = p.pickChanges(att, 3);
  assert.equal(r.items.length, 2, '没有 canonical 绝不按标题合并');
  assert.ok(r.items.every((x) => x.possible_duplicate === true));
  assert.ok(r.items.every((x) => x.merged.count === 0));
});

test('pickChanges：变化流缺失/为空显式说明，不伪装成“最近没有变化”', () => {
  const p = pure(loadSandbox());
  const missing = p.pickChanges({}, 3);
  assert.equal(missing.available, false);
  assert.match(missing.error, /未接入/);
  const empty = p.pickChanges({ meta: { observation_feed: { items: [] } } }, 3);
  assert.equal(empty.available, true);
  assert.equal(empty.total, 0);
  const errFeed = p.pickChanges({ meta: { observation_feed: { error: 'feed down' } } }, 3);
  assert.equal(errFeed.available, false);
  assert.match(errFeed.error, /feed down/);
});

/* ------------------------------- 3. 观察与归并 ------------------------------- */

test('summarizeObservations：真实计数、状态分布、去重字段缺口', () => {
  const p = pure(loadSandbox());
  const s = p.summarizeObservations(ATTENTION);
  assert.equal(s.available, true);
  assert.equal(s.total, 5, 'attention.observations.total');
  assert.equal(s.itemsCount, 5);
  assert.equal(s.feedAvailable, true);
  assert.equal(s.feedTotal, 6);
  assert.equal(s.actionable, 3);
  assert.equal(s.resolved, 3);
  assert.equal(s.needsReview, 3);
  assert.equal(s.actionRequired, 3);
  assert.equal(s.obsCanonicalPresent, 5);
  assert.equal(s.obsDedupPresent, 5);
  assert.equal(s.dedupCountAvailable, false, '后端没有归并条数字段，不能伪造');
});

test('summarizeObservations：缺失时说明未接入，不把 0 当事实', () => {
  const p = pure(loadSandbox());
  const s = p.summarizeObservations({ observations: {} });
  assert.equal(s.feedAvailable, false);
  assert.equal(s.feedTotal, null, '没有 items 时是 null，不是 0');
  assert.equal(s.total, null);
  const s2 = p.summarizeObservations(null);
  assert.equal(s2.available, false);
  assert.equal(s2.feedTotal, null);
});

/* ------------------------------- 4. 来源健康 ------------------------------- */

test('sourceSummary：后端 counts + 最近成功同步 + 失败运行', () => {
  const p = pure(loadSandbox());
  const s = p.sourceSummary(ATTENTION, RUNS);
  assert.equal(s.available, true);
  assert.equal(s.total, 4);
  assert.equal(s.countsFromBackend, true);
  assert.equal(s.counts.stale, 3);
  assert.equal(s.counts.unknown, 1);
  assert.equal(s.last_sync_at, 1791283790145);
  assert.equal(s.last_sync_source, 'canvas');
  assert.equal(s.runs.failed, 2);
  assert.equal(s.runs.degraded, 1);
  assert.equal(s.latest_failure.job_id, 'schedule-audit');
  assert.equal(s.unhealthy.length, 4);
});

test('sourceSummary：缺 system / 缺 runs 显式未接入', () => {
  const p = pure(loadSandbox());
  const s = p.sourceSummary({}, null);
  assert.equal(s.available, false);
  assert.match(s.error, /未接入/);
  assert.equal(s.runs.available, false);
});

test('pickCanvasWatch：取 /api/status 的 canvas_watch.next_run；缺失时返回 null', () => {
  const p = pure(loadSandbox());
  const cw = p.pickCanvasWatch(STATUS);
  assert.equal(cw.next_run, Date.parse('2026-10-26T20:03:05.133Z'));
  assert.equal(cw.state, 'ok');
  assert.equal(p.pickCanvasWatch({ sections: [] }), null);
  assert.equal(p.pickCanvasWatch(null), null);
});

/* ------------------------- 5. 标签 / 关联任务 / 转义 ------------------------- */

test('changeTypeLabel / linkTaskRef / nextActionLabel', () => {
  const p = pure(loadSandbox());
  assert.equal(p.changeTypeLabel('created').label, '新增');
  assert.equal(p.changeTypeLabel('status_changed').label, '状态变化');
  assert.equal(p.changeTypeLabel('weird_type').label, 'weird_type', '未知但存在的类型原样显示');
  assert.equal(p.changeTypeLabel('').missing, true);
  assert.match(p.changeTypeLabel('').label, /未接入/);

  const t = p.linkTaskRef('ext:cairn:task:25993c60-cea3-4bc1-9aaa-d74a9a821f84');
  assert.equal(t.kind, 'task');
  assert.equal(t.id, '25993c60-cea3-4bc1-9aaa-d74a9a821f84');
  assert.equal(p.linkTaskRef(null), null);
  assert.equal(p.linkTaskRef(''), null);
  assert.equal(p.linkTaskRef('uos:something').kind, 'unknown');

  assert.equal(p.nextActionLabel('review_observation_candidate'), '复核这条观察（人工判断）');
  assert.equal(p.nextActionLabel(''), null);
});

/* ------------------------------- 6. 挂载渲染 ------------------------------- */

function mount(apiObj, fn, ctx) {
  const el = { innerHTML: '', __dl4aSeq: 0 };
  return Promise.resolve(apiObj[fn](el, ctx)).then((r) => ({ el, html: el.innerHTML, result: r }));
}

test('mountSystem：运行记录 / 观察归并 / 待批准分开显示；执行回执显式未接入', async () => {
  const s = loadSandbox();
  const { html } = await mount(api(s), 'mountSystem', { attention: ATTENTION, activity: ACTIVITY });
  assert.match(html, /系统刚刚运行/);
  assert.match(html, /① 运行记录/);
  assert.match(html, /② 观察与归并/);
  assert.match(html, /③ 等待批准/);
  assert.match(html, /执行回执 · 未接入/);
  assert.match(html, /ExecutionReceipt/);
  assert.match(html, /不能证明任何任务已被完成/);
  assert.match(html, /课表核对/);
  assert.match(html, /课表核对没跑成：fetch failed/);
  assert.match(html, /日历同步失败：getaddrinfo ENOTFOUND/);
  assert.match(html, /summary 失败/);
  assert.match(html, /3 条待批准/);
  assert.match(html, /归并 1 组（canonical 前端实算）/);
  assert.match(html, /后端没有“归并条数”字段/);
  assert.doesNotMatch(html, /已替你完成|替你完成任务|系统已完成/, '禁止把运行日志说成替你完成');
});

test('mountSystem：/api/pending 失败时必须显式“未接入”，不能显示 0 条', async () => {
  const s = loadSandbox(async () => { throw new Error('network down'); });
  const att = Object.assign({}, ATTENTION);
  const { html } = await mount(api(s), 'mountSystem', { attention: att });
  assert.match(html, /\/api\/pending 请求失败/);
  assert.match(html, /不能把“读不到”当成“没有待批准”/);
  assert.doesNotMatch(html, /0 条待批准/);
  assert.match(html, /未接入：\/api\/job-runs/);
  assert.match(html, /执行回执 · 未接入/);
});

test('mountSystem：标题等后端文本要转义，不能注入 HTML', async () => {
  const s = loadSandbox();
  const activity = Object.assign({}, ACTIVITY, {
    pending: [{ id: 'x', source: 'email', kind: 'task', title: '<b>危险</b><script>alert(1)</script>', verdict: 'review' }],
  });
  const { html } = await mount(api(s), 'mountSystem', { attention: ATTENTION, activity });
  assert.match(html, /&lt;b&gt;危险&lt;\/b&gt;/);
  assert.doesNotMatch(html, /<b>危险<\/b><script>/);
});

test('mountChanges：最多 3 条、关联任务入口、折叠计数、依据可展开', async () => {
  const s = loadSandbox();
  const { html } = await mount(api(s), 'mountChanges', { attention: ATTENTION });
  assert.match(html, /最近发现的变化/);
  assert.equal($$(html, /class="dl4a-chgrow"/g), 3);
  assert.match(html, /关联任务 #8052efd2/);
  assert.match(html, /data-edit="task" data-id="8052efd2-c870-4aef-8514-d01f4239f2a8"/);
  assert.match(html, /低价值\/已解决 3 条/);
  assert.match(html, /条已折叠/);
  assert.match(html, /class="dl4a-fold-details"/);
  assert.match(html, /复核这条观察（人工判断）/);
  assert.match(html, /observed_at/);
});

test('mountChanges：变化流未接入时显式错误，空流不写成“没有变化”', async () => {
  const s = loadSandbox();
  const missing = await mount(api(s), 'mountChanges', { attention: {} });
  assert.match(missing.html, /未接入/);
  const empty = await mount(api(s), 'mountChanges', { attention: { meta: { observation_feed: { items: [] } } } });
  assert.match(empty.html, /变化流为空/);
  assert.match(empty.html, /不等于没有变化/);
});

test('mountSources：单行条包含健康计数/最近成功/失败运行/下次检查，异常可见', async () => {
  const s = loadSandbox();
  const { html } = await mount(api(s), 'mountSources', { attention: ATTENTION, activity: ACTIVITY });
  assert.match(html, /数据源状态/);
  assert.match(html, /正常 0 · 过期 3 · 不可用 0 · 未知 1/);
  assert.match(html, /最近成功同步/);
  assert.match(html, /失败运行 <b>2<\/b> 次/);
  assert.match(html, /课表核对：课表核对没跑成：fetch failed/);
  assert.match(html, /下次检查 <b>/);
  assert.match(html, /Canvas 巡检/);
  assert.match(html, /data-tone="bad"/);
  assert.match(html, /<details class="dl4a-src-details">/);
});

test('mountSources：/api/status 失败时下次检查写“未接入”，不猜时间', async () => {
  const s = loadSandbox();
  const activity = Object.assign({}, ACTIVITY, { status: null, errors: { status: 'HTTP 500' } });
  const { html } = await mount(api(s), 'mountSources', { attention: ATTENTION, activity });
  assert.match(html, /下次检查 未接入（\/api\/status 失败）/);
});

test('fetchActivity：并行请求 3 个只读接口，不请求 /api/attention', async () => {
  const calls = [];
  const s = loadSandbox(async (url) => {
    calls.push(url);
    const payload = url.indexOf('/api/job-runs') === 0 ? RUNS
      : url.indexOf('/api/pending') === 0 ? PENDING
        : STATUS;
    return { ok: true, status: 200, text: async () => JSON.stringify(payload) };
  });
  const r = await api(s).fetchActivity(ATTENTION);
  assert.equal(r.ok, true);
  assert.equal(r.runs.count, 7);
  assert.equal(r.pending.length, 3);
  assert.equal(r.status.sections.length, 2);
  assert.equal(calls.length, 3);
  assert.ok(calls.some((u) => u === '/api/job-runs?days=2'));
  assert.ok(calls.some((u) => u === '/api/pending'));
  assert.ok(calls.some((u) => u === '/api/status'));
  assert.ok(!calls.some((u) => u.indexOf('/api/attention') === 0), '不得重复请求 /api/attention');
});

test('fetchActivity：单接口失败不拖垮其它，错误逐项记录', async () => {
  const calls = [];
  const s = loadSandbox(async (url) => {
    calls.push(url);
    if (url.indexOf('/api/pending') === 0) {
      return { ok: false, status: 503, text: async () => 'down' };
    }
    const payload = url.indexOf('/api/job-runs') === 0 ? RUNS : STATUS;
    return { ok: true, status: 200, text: async () => JSON.stringify(payload) };
  });
  const r = await api(s).fetchActivity(ATTENTION);
  assert.equal(r.ok, false);
  assert.match(r.errors.pending, /HTTP 503/);
  assert.equal(r.runs.count, 7, '其它接口仍然可用');
  assert.equal(r.status.state, 'ok');
  assert.match(r.error, /pending/);
});
