// briefing-panel.test.mjs —— Display Layer 4 · briefing 面板纯函数与取数契约测试（node:test）
//
// 覆盖（对应 task-8 验收）：
//   ① 状态推导 READY / PARTIAL / STALE / FAILED / NOT_GENERATED（fixture 覆盖）
//   ② Top3 上限（后端给 5 条只展示 3）与空数据
//   ③ 摘要：morning 统计/结论来自后端文本；evening 保 today_done/today_open/overdue + 明日安排 + 风险
//   ④ 动作入口：notification/task/未知 id 的跳转，以及 evidence_refs/next_action 缺失的显式契约缺口
//   ⑤ 完整简报文本：结构化 Top3/建议 + 后端 brief.lines 原文（并验证转义，不编造 evidence）
//   ⑥ 取数：HTTP 非 2xx / ok!==true / schema 不对 / 无 briefs / 网络错误 / 超时
//
// 说明：fixture 结构照抄 2026-10-27 01:07 实抓的 digest.v1 响应（字段名/嵌套一致），
//       条目与数值是测试样例，不是真实业务数据；不在生产数据里写任何东西。
//
// 运行：cd cairn && node --test tests/briefing-panel.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import vm from 'node:vm';

const ROOT = dirname(fileURLToPath(import.meta.url));
const PUBLIC = join(ROOT, '..', 'public');
const SOURCE = readFileSync(join(PUBLIC, 'briefing-panel.js'), 'utf8');

/* ------------------------------- 时间与 fixture ------------------------------- */

// 本机本地时间 2026-10-27 01:08（用本地构造保证与 localDateKey 的时区一致）
const NOW = new Date(2026, 9, 27, 1, 8, 0).getTime();
const GEN = new Date(2026, 9, 27, 1, 7, 49).toISOString();

function morningFixture(overrides = {}) {
  return Object.assign({
    schema: 'digest.v1',
    kind: 'morning',
    label: '早报',
    icon: '🌅',
    focus: '今天',
    title: '早报 · 10月27日',
    generated_at: GEN,
    date: '2026-10-27',
    weekday: '周二',
    counts: { high: 5, normal: 134, low: 61 },
    stats: { open_tasks: 161, events: 78, overdue: 13, today_due: 0, today_done: 0, today_open: 0 },
    top: [
      { id: 'notification:a1', title: '⏰ 明晚 21:00 MATH1860J 期中', band: 'high', importance: 91, daysLeft: 2, source: 'codex-2026-10-22-math', why: '3 天内到期（+25） · 和你的里程碑有关' },
      { id: 'notification:a2', title: '⏰ 20:45 直接去 DSY215', band: 'high', importance: 91, daysLeft: 3, source: 'codex-2026-10-22-math', why: '3 天内到期（+25）' },
      { id: 'notification:a3', title: 'Data Science for Future Engineers · Homework 3', band: 'high', importance: 81, daysLeft: 4, source: 'connector:canvas', why: '一周内到期（+15）' },
    ],
    schedule: { date: '2026-10-27', weekday: '周二', lines: ['校历：2026秋 · 开学', '07:30  🌅 起床 / 洗漱 / 早餐', '10:00  综合英语 · Academic Writing I', '…还有 14 条'] },
    advice: [
      { id: 'urgent', level: 'high', text: '「⏰ 明晚 21:00 MATH1860J 期中」只剩 2 天，建议今天先处理这一件。', refs: ['notification:a1'] },
      { id: 'crowded', level: 'warn', text: '10/26 同一天有 3 件事到期，建议提前一天做掉其中一件。', refs: [] },
      { id: 'goal-aligned', level: 'info', text: '这条信息和你的规划直接相关。', refs: ['notification:a1'] },
    ],
    lines: [
      'OS Contributors的Planner · 早报 · 2026-10-27 周二 01:07',
      '==================================',
      '今天最值得先看 3 条 · 未完成 161 项 · 逾期 13 项',
      '',
      '【最值得先看的 3 条】',
      '  1. [重要 91] ⏰ 明晚 21:00 MATH1860J 期中（2 天后 · codex-2026-10-22-math）',
      '',
      '【今天的安排】 2026-10-27 周二',
      '  07:30  🌅 起床 / 洗漱 / 早餐',
      '',
      '【建议】',
      '  · 「⏰ 明晚 21:00 MATH1860J 期中」只剩 2 天，建议今天先处理这一件。',
      '',
      '本摘要由本机 Cairn 生成；排序依据是「你的未来规划」。',
    ],
    text: '（text 字段与 lines 同内容，测试里不用）',
    push: { title: '早报 · 10月27日', body: '1. …' },
  }, overrides);
}

function eveningFixture(overrides = {}) {
  return Object.assign({
    schema: 'digest.v1',
    kind: 'evening',
    label: '晚报',
    icon: '🌙',
    focus: '明天',
    title: '晚报 · 10月27日',
    generated_at: GEN,
    date: '2026-10-27',
    weekday: '周二',
    counts: { high: 5, normal: 134, low: 61 },
    stats: { open_tasks: 161, events: 78, overdue: 13, today_due: 0, today_done: 0, today_open: 0 },
    top: [
      { id: 'notification:a1', title: '⏰ 明晚 21:00 MATH1860J 期中', band: 'high', importance: 91, daysLeft: 2, source: 'codex-2026-10-22-math', why: '3 天内到期（+25）' },
      { id: 'notification:a2', title: '⏰ 20:45 直接去 DSY215', band: 'high', importance: 91, daysLeft: 3, source: 'codex-2026-10-22-math', why: '3 天内到期（+25）' },
      { id: 'notification:a3', title: 'Data Science for Future Engineers · Homework 3', band: 'high', importance: 81, daysLeft: 4, source: 'connector:canvas', why: '一周内到期（+15）' },
    ],
    schedule: { date: '2026-10-28', weekday: '周三', lines: ['校历：2026秋 · 开学', '07:30  🌅 起床 / 洗漱 / 早餐', '15:40  🏸 打球（羽毛球）', '18:00  数据科学入门 STAT1000J', '…还有 6 条'] },
    advice: [
      { id: 'urgent', level: 'high', text: '「⏰ 明晚 21:00 MATH1860J 期中」只剩 2 天，建议今天先处理这一件。', refs: ['notification:a1'] },
      { id: 'goal-aligned', level: 'info', text: '这条信息和你的规划直接相关。', refs: [] },
      { id: 'crowded', level: 'warn', text: '10/26 同一天有 3 件事到期，建议提前一天做掉其中一件。', refs: [] },
    ],
    lines: [
      'OS Contributors的Planner · 晚报 · 2026-10-27 周二 01:07',
      '==================================',
      '今天完成 0 项 · 今天还没做完 0 项 · 逾期 13 项',
      '',
      '【今天做完 / 没做完】',
      '  今天没有到期的任务。',
      '',
      '【最值得先看的 3 条】',
      '  1. [重要 91] ⏰ 明晚 21:00 MATH1860J 期中（2 天后）',
      '',
      '【明天的安排】 2026-10-28 周三',
      '  07:30  🌅 起床 / 洗漱 / 早餐',
      '',
      '【建议】',
      '  · 「⏰ 明晚 21:00 MATH1860J 期中」只剩 2 天，建议今天先处理这一件。',
      '',
      '本摘要由本机 Cairn 生成；排序依据是「你的未来规划」。',
    ],
  }, overrides);
}

/* ------------------------------- 加载被测脚本 ------------------------------- */

function loadSandbox(fetchImpl) {
  const sandbox = {
    console: { log() {}, warn() {}, error() {}, info() {} },
    setTimeout, clearTimeout, setInterval: () => 0, clearInterval() {},
    AbortController,
    fetch: fetchImpl || (async () => { throw new Error('no network in unit test'); }),
    localStorage: { getItem: () => null, setItem() {} },
    document: {
      getElementById: () => null,
      addEventListener() {}, removeEventListener() {},
      visibilityState: 'visible',
      body: { appendChild() {} },
      createElement: () => ({ style: {}, classList: { add() {} }, addEventListener() {}, querySelector: () => null, appendChild() {} }),
    },
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(SOURCE, sandbox, { filename: 'briefing-panel.js' });
  return sandbox;
}
const B = (s) => s.window.CairnBriefing;
const P = (s) => s.window.CairnBriefing.pure;
const resp = (status, payload) => ({
  ok: status >= 200 && status < 300,
  status,
  text: async () => (typeof payload === 'string' ? payload : JSON.stringify(payload)),
});

/* ================================ 测试 ================================ */

test('接口：window.CairnBriefing 不是 placeholder，必需方法与 pure 导出齐全', () => {
  const s = loadSandbox();
  const b = B(s);
  assert.ok(b, 'window.CairnBriefing 必须存在');
  assert.equal(b.stub, undefined, '不能保留 Lead 的 placeholder stub');
  for (const fn of ['fetchBriefs', 'deriveState', 'mountHero', 'mountEvening', 'openFull', 'closeFull']) {
    assert.equal(typeof b[fn], 'function', '缺少接口 ' + fn);
  }
  for (const fn of ['pickTop3', 'summarizeBrief', 'stateLabel', 'buildBriefActions', 'formatGenerated']) {
    assert.equal(typeof b.pure[fn], 'function', '缺少 pure.' + fn);
  }
});

test('状态：无 brief / 无 generated_at → NOT_GENERATED（并指出契约缺口）', () => {
  const s = loadSandbox();
  const { deriveState } = B(s);
  const r1 = deriveState(null, NOW);
  assert.equal(r1.state, 'NOT_GENERATED');
  assert.ok(r1.reasons.length > 0);
  const r2 = deriveState({ date: '2026-10-27' }, NOW);
  assert.equal(r2.state, 'NOT_GENERATED');
  assert.match(r2.reasons.join(' '), /generated_at/);
});

test('状态：真实 morning fixture → READY，reasons 为空', () => {
  const s = loadSandbox();
  const r = B(s).deriveState(morningFixture(), NOW);
  assert.equal(r.state, 'READY');
  assert.equal(r.reasons.length, 0, 'READY 不应有 reasons');
});

test('状态：brief.date 不是本机今天 → STALE', () => {
  const s = loadSandbox();
  const r = B(s).deriveState(morningFixture({ date: '2026-10-26' }), NOW);
  assert.equal(r.state, 'STALE');
  assert.match(r.reasons.join(' '), /不是本日简报/);
});

test('状态：同日但生成超过 18h → STALE', () => {
  const s = loadSandbox();
  const late = new Date(2026, 9, 27, 23, 30, 0).getTime();
  const gen21h = new Date(late - 21 * 3600 * 1000).toISOString(); // 10-27 02:30，同一日期
  const brief = morningFixture({ generated_at: gen21h, date: '2026-10-27' });
  const r = B(s).deriveState(brief, late);
  assert.equal(r.state, 'STALE');
  assert.match(r.reasons.join(' '), /超过 18 小时/);
});

test('状态：fetch 失败对象 → FAILED（不等于“今天没简报”）', () => {
  const s = loadSandbox();
  const r = B(s).deriveState({ __fetchError: 'HTTP 500' }, NOW);
  assert.equal(r.state, 'FAILED');
  assert.match(r.reasons.join(' '), /HTTP 500/);
  assert.match(r.reasons.join(' '), /≠/);
});

test('状态：缺 top → PARTIAL，并指名缺什么', () => {
  const s = loadSandbox();
  const r = B(s).deriveState(morningFixture({ top: [] }), NOW);
  assert.equal(r.state, 'PARTIAL');
  assert.match(r.reasons.join(' '), /top/);
});

test('状态：缺 schedule.lines → PARTIAL', () => {
  const s = loadSandbox();
  const r = B(s).deriveState(morningFixture({ schedule: { date: '2026-10-27', weekday: '周二', lines: [] } }), NOW);
  assert.equal(r.state, 'PARTIAL');
  assert.match(r.reasons.join(' '), /schedule\.lines/);
});

test('状态：缺 advice → PARTIAL', () => {
  const s = loadSandbox();
  const r = B(s).deriveState(morningFixture({ advice: [] }), NOW);
  assert.equal(r.state, 'PARTIAL');
  assert.match(r.reasons.join(' '), /advice/);
});

test('Top3：后端给 5 条只取 3 条（不重排、不重算）', () => {
  const s = loadSandbox();
  const top = [1, 2, 3, 4, 5].map((n) => ({ id: 'notification:' + n, title: 'T' + n, band: 'high', importance: 10 - n }));
  const r = P(s).pickTop3({ top });
  assert.equal(r.length, 3);
  assert.deepEqual(r.map((x) => x.title), ['T1', 'T2', 'T3']);
});

test('Top3：无 top / null / 非数组 → 空数组（不伪造条目）', () => {
  const s = loadSandbox();
  const { pickTop3 } = P(s);
  assert.deepEqual(Array.from(pickTop3({})), []);
  assert.deepEqual(Array.from(pickTop3(null)), []);
  assert.deepEqual(Array.from(pickTop3({ top: 'oops' })), []);
});

test('摘要 morning：统计与结论直接来自后端字段/原文', () => {
  const s = loadSandbox();
  const m = P(s).summarizeBrief(morningFixture());
  assert.equal(m.kind, 'morning');
  assert.equal(m.stats.open_tasks, 161);
  assert.equal(m.stats.overdue, 13);
  assert.equal(m.top.length, 3);
  assert.equal(m.conclusions[0], '今天最值得先看 3 条 · 未完成 161 项 · 逾期 13 项');
  assert.equal(m.schedule.weekday, '周二');
  assert.ok(m.scheduleLines.length >= 3);
  assert.ok(m.advice.length >= 2);
});

test('摘要 evening：保留 today_done/today_open/overdue、明日安排与 high/warn 风险', () => {
  const s = loadSandbox();
  const e = P(s).summarizeBrief(eveningFixture());
  assert.equal(e.kind, 'evening');
  assert.equal(e.stats.today_done, 0);
  assert.equal(e.stats.today_open, 0);
  assert.equal(e.stats.overdue, 13);
  assert.equal(e.schedule.weekday, '周三');
  assert.ok(e.scheduleLines.some((l) => l.indexOf('打球') >= 0));
  assert.deepEqual(Array.from(e.risk.map((a) => a.level)).sort(), ['high', 'warn']);
  const done = P(s).sectionLines(e.lines, '【今天做完 / 没做完】');
  assert.deepEqual(Array.from(done), ['今天没有到期的任务。']);
});

test('摘要：stats 缺失时标 missingStats，不把缺字段当 0', () => {
  const s = loadSandbox();
  const brief = morningFixture({ stats: { open_tasks: 161 } });
  const m = P(s).summarizeBrief(brief);
  assert.equal(m.stats.open_tasks, 161);
  assert.equal(m.stats.overdue, null);
  assert.ok(m.missingStats.includes('overdue'));
});

test('状态标签：五种状态都有明确且互不相同的文案', () => {
  const s = loadSandbox();
  const labels = ['READY', 'PARTIAL', 'STALE', 'FAILED', 'NOT_GENERATED'].map((k) => P(s).stateLabel(k));
  assert.equal(new Set(labels).size, 5);
  for (const l of labels) assert.ok(l && l.length >= 2);
});

test('动作入口：notification/task/未知 id 的下一步 + 来源 + evidence 契约缺口', () => {
  const s = loadSandbox();
  const { buildBriefActions } = P(s);
  const n = buildBriefActions({ id: 'notification:a1', source: 'connector:canvas', band: 'high', importance: 91, daysLeft: 2 });
  assert.equal(n.next.tab, 'recommend-notifications');
  assert.match(n.next.label, /信息/);
  assert.equal(n.source.label, 'connector:canvas');
  assert.equal(n.evidence.present, false);
  assert.match(n.evidence.gap, /evidence_refs/);
  assert.match(n.next.note, /next_action/);

  const t = buildBriefActions({ id: 'task:t1', source: 'local' });
  assert.equal(t.next.tab, 'tasks');

  const u = buildBriefActions({ title: '没有 id 的条目' });
  assert.equal(u.next.tab, 'recommend-notifications');
  assert.equal(u.source, null);
  assert.match(u.sourceNote, /没有 source/);
});

test('formatGenerated：今天/昨天/超过一天/无效/缺失', () => {
  const s = loadSandbox();
  const { formatGenerated } = P(s);
  assert.equal(formatGenerated(GEN, NOW), '今天 01:07 生成 · 刚刚');
  const y = new Date(2026, 9, 26, 23, 30, 0).toISOString();
  assert.match(formatGenerated(y, NOW), /^昨天 23:30 生成 · /);
  const old = new Date(2026, 9, 20, 9, 0, 0).toISOString();
  assert.match(formatGenerated(old, NOW), /^10-20 09:00 生成 · /);
  assert.match(formatGenerated('not-a-date', NOW), /无法解析/);
  assert.match(formatGenerated(null, NOW), /未知/);
});

test('完整简报：结构化 Top3/建议 + 后端 brief.lines 原文，且全部转义', () => {
  const s = loadSandbox();
  const brief = morningFixture();
  brief.top[0] = Object.assign({}, brief.top[0], { title: '标题 <script>alert(1)</script> & 符号' });
  brief.lines = brief.lines.concat(['  含 <b>标签</b> 的原文行']);
  const html = P(s).buildFullHtml(brief, { kind: 'morning', now: NOW });
  assert.match(html, /完整简报原文/);
  assert.ok(html.indexOf('今天最值得先看 3 条') >= 0, '结论行来自后端原文');
  assert.ok(html.indexOf('&lt;script&gt;alert(1)&lt;/script&gt;') >= 0, '标题必须转义');
  assert.ok(html.indexOf('&lt;b&gt;标签&lt;/b&gt;') >= 0, 'lines 必须转义');
  assert.ok(html.indexOf('<script>alert(1)</script>') < 0, '不能出现未转义脚本');
  assert.ok(html.indexOf('只剩 2 天，建议今天先处理这一件。') >= 0, '建议来自后端');
  assert.match(html, /evidence_refs/);
  assert.match(html, /digest\.v1 没有 state\/status/);
});

test('完整简报：无简报时明确“尚未生成”，不伪造内容', () => {
  const s = loadSandbox();
  const html = P(s).buildFullHtml(null, { kind: 'morning', now: NOW });
  assert.match(html, /本日简报尚未生成/);
  assert.match(html, /brief 缺失/);
  assert.ok(html.indexOf('最值得先看的 Top') < 0, '没有数据时不能伪造 Top 区块');
});

test('AC-C：NOT_GENERATED 的 Hero 只给状态/原因，不渲染 brief 的 top/stats/schedule/advice', () => {
  const s = loadSandbox();
  const staleTop = morningFixture();           // 保留旧 top/stats/schedule/advice
  delete staleTop.generated_at;                 // 只去掉 generated_at → NOT_GENERATED
  const html = P(s).buildHeroHtml('morning', { morning: staleTop, evening: null }, null, NOW);
  assert.match(html, /NOT_GENERATED/);
  assert.match(html, /本日简报尚未生成/);
  assert.match(html, /本机上次成功读取|本机还没有成功读取记录/);
  assert.ok(html.indexOf('⏰ 明晚 21:00 MATH1860J 期中') < 0, '不能出现旧 Top3 标题');
  assert.ok(html.indexOf('161') < 0, '不能出现旧 stats 数值');
  assert.ok(html.indexOf('起床 / 洗漱') < 0, '不能出现旧 schedule 内容');
  assert.ok(html.indexOf('只剩 2 天') < 0, '不能出现旧 advice 内容');
  assert.ok(html.indexOf('为什么：') < 0, '不能渲染 Top3 的 why');
});

test('AC-C：FAILED 的 Hero 同样不渲染任何旧内容（即使有缓存 brief）', () => {
  const s = loadSandbox();
  const cached = morningFixture(); // 有 generated_at 的旧简报
  const html = P(s).buildHeroHtml('morning', { morning: cached, evening: null }, 'HTTP 500', NOW);
  assert.match(html, /FAILED/);
  assert.match(html, /读不到 \/api\/digest/);
  assert.match(html, /HTTP 500/);
  assert.ok(html.indexOf('⏰ 明晚 21:00 MATH1860J 期中') < 0, 'FAILED 不能展示缓存 Top3');
  assert.ok(html.indexOf('161') < 0, 'FAILED 不能展示缓存 stats');
});

test('STALE：Hero 仍展示内容，但必须有显眼的“不是最新”标注', () => {
  const s = loadSandbox();
  const stale = morningFixture({ date: '2026-10-26' });
  const html = P(s).buildHeroHtml('morning', { morning: stale, evening: null }, null, NOW);
  assert.match(html, /STALE/);
  assert.match(html, /不是最新/);
  assert.ok(html.indexOf('⏰ 明晚 21:00 MATH1860J 期中') >= 0, 'STALE 可以展示已有内容');
});

test('AC-C：NOT_GENERATED 时完整简报也不渲染旧 Top/原文', () => {
  const s = loadSandbox();
  const staleTop = morningFixture();
  delete staleTop.generated_at;
  const html = P(s).buildFullHtml(staleTop, { kind: 'morning', now: NOW });
  assert.match(html, /本日简报尚未生成/);
  assert.match(html, /NOT_GENERATED/);
  assert.ok(html.indexOf('未命名条目') < 0);
  assert.ok(html.indexOf('最值得先看的 Top') < 0, '不能渲染 Top 区块');
  assert.ok(html.indexOf('完整简报原文') < 0, '不能渲染 brief.lines 原文');
});

test('fetchBriefs：正常 digest.v1 → ok:true 并带回 morning+evening', async () => {
  let called = null;
  const s = loadSandbox(async (url, opts) => { called = { url, opts }; return resp(200, { ok: true, schema: 'digest.v1', briefs: { morning: morningFixture(), evening: eveningFixture() } }); });
  const r = await B(s).fetchBriefs();
  assert.equal(r.ok, true);
  assert.equal(r.error, null);
  assert.equal(r.briefs.morning.kind, 'morning');
  assert.equal(r.briefs.evening.kind, 'evening');
  assert.ok(r.fetched_at > 0);
  assert.equal(called.url, '/api/digest?kind=both');
  assert.equal(called.opts.cache, 'no-store');
});

test('fetchBriefs：HTTP 500 → ok:false 且错误可读', async () => {
  const s = loadSandbox(async () => resp(500, 'db is locked'));
  const r = await B(s).fetchBriefs();
  assert.equal(r.ok, false);
  assert.match(r.error, /HTTP 500/);
  assert.match(r.error, /db is locked/);
});

test('fetchBriefs：HTTP 200 但 ok!==true → ok:false（不把异常响应当简报）', async () => {
  const s = loadSandbox(async () => resp(200, { ok: false, schema: 'digest.v1', briefs: { morning: morningFixture() } }));
  const r = await B(s).fetchBriefs();
  assert.equal(r.ok, false);
  assert.match(r.error, /ok !== true/);
});

test('fetchBriefs：schema 不是 digest.v1 → ok:false', async () => {
  const s = loadSandbox(async () => resp(200, { ok: true, schema: 'digest.v2', briefs: { morning: morningFixture() } }));
  const r = await B(s).fetchBriefs();
  assert.equal(r.ok, false);
  assert.match(r.error, /schema=digest\.v2/);
});

test('fetchBriefs：payload 缺 briefs → ok:false（契约缺口）', async () => {
  const s = loadSandbox(async () => resp(200, { ok: true, schema: 'digest.v1' }));
  const r = await B(s).fetchBriefs();
  assert.equal(r.ok, false);
  assert.match(r.error, /briefs/);
});

test('fetchBriefs：briefs 里早晚报都没有 → ok:false', async () => {
  const s = loadSandbox(async () => resp(200, { ok: true, schema: 'digest.v1', briefs: {} }));
  const r = await B(s).fetchBriefs();
  assert.equal(r.ok, false);
  assert.match(r.error, /既没有早报也没有晚报/);
});

test('fetchBriefs：响应不是 JSON → ok:false', async () => {
  const s = loadSandbox(async () => resp(200, '<html>502</html>'));
  const r = await B(s).fetchBriefs();
  assert.equal(r.ok, false);
  assert.match(r.error, /不是 JSON/);
});

test('fetchBriefs：网络错误/超时（AbortError）都转成可读失败，不抛给调用方', async () => {
  const net = loadSandbox(async () => { throw new Error('ECONNREFUSED'); });
  const r1 = await B(net).fetchBriefs();
  assert.equal(r1.ok, false);
  assert.match(r1.error, /ECONNREFUSED/);

  const abort = loadSandbox(async () => { const e = new Error('aborted'); e.name = 'AbortError'; throw e; });
  const r2 = await B(abort).fetchBriefs({ timeoutMs: 1234 });
  assert.equal(r2.ok, false);
  assert.match(r2.error, /请求超时/);
});

test('晚间复盘：真实晚报 fixture 的摘要含 today_done/today_open/overdue 与明日风险', () => {
  const s = loadSandbox();
  const summary = P(s).summarizeBrief(eveningFixture());
  assert.equal(summary.stats.today_done, 0);
  assert.equal(summary.stats.today_open, 0);
  assert.equal(summary.stats.overdue, 13);
  assert.ok(summary.risk.length >= 2, 'high+warn 两条风险');
  assert.ok(summary.risk.some((a) => /到期/.test(a.text)), 'warn 级建议（同一天 3 件事到期）必须进入风险');
});