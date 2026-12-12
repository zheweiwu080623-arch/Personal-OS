// A2（Display Layer 2.0）：首页「今天的安排」+ 任务页「无日期生命周期」的 HTML 级单测
//
//   node tests/today-tasks-lifecycle.test.mjs
//
// 验的是 app.js 里真实的渲染函数（不是另写一份模板）：
//   ① 今天的安排：只收"有具体时刻"的块（课程/日程/带时刻任务），最多 5 条 + origin chip + 时间/时长；
//      全天 / 只到日 / 无日期的不进面板，改一行字指向收件箱生命周期；
//   ② 无日期任务的截止列：不再是「—」，而是「无日期 · N 天」并按滞留天数分档 p3/p2/p1；
//   ③ 任务页顶部结论：计数优先取后端 /api/attention 的 undated.counts（只读，**不在前端重算分档**），
//      拿不到才退化为 DB.tasks 计数，并在页面上注明来源；
//   ④ 日视图时间轴默认可见窗口 07:00–24:00（与周视图一致），有 07:00 之前的块才向上扩；
//   ⑤ 顶部冲突横幅只报"当前可见范围"内的冲突（翻到这一周不再报上一周的冲突）。

import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
let failures = 0;
const ok = (label, cond, detail = '') => {
  if (cond) console.log(`  PASS ${label}`);
  else { failures += 1; console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`); }
};

function makeElement(tag = 'div') {
  return {
    tagName: tag, innerHTML: '', textContent: '', value: '', className: '', checked: false,
    style: {}, dataset: {}, children: [], firstChild: null, onclick: null,
    classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
    appendChild(c) { this.children.push(c); if (!this.firstChild) this.firstChild = c; return c; },
    prepend(c) { this.children.unshift(c); this.firstChild = c; return c; },
    insertBefore(c, ref) {
      const i = ref ? this.children.indexOf(ref) : 0;
      this.children.splice(i < 0 ? 0 : i, 0, c);
      this.firstChild = this.children[0] || null;
      return c;
    },
    removeChild() {}, remove() {}, setAttribute() {}, removeAttribute() {},
    addEventListener() {}, removeEventListener() {}, focus() {}, blur() {}, click() {},
    querySelector: () => null, querySelectorAll: () => [], insertAdjacentHTML() {},
    getBoundingClientRect: () => ({ top: 0, left: 0, width: 0, height: 0, bottom: 0, right: 0 }),
  };
}

function makeSandbox(fetchImpl) {
  const elements = new Map();
  const get = (key) => {
    if (!elements.has(key)) elements.set(key, makeElement(key.startsWith('#') ? key.slice(1) : 'div'));
    return elements.get(key);
  };
  const documentStub = {
    body: makeElement('body'), documentElement: makeElement('html'), title: '',
    querySelector: (s) => get(s), querySelectorAll: () => [],
    getElementById: (id) => get('#' + id),
    createElement: (t) => makeElement(t), createTextNode: (t) => ({ textContent: t }),
    addEventListener() {}, removeEventListener() {}, cookie: '',
  };
  const windowStub = {
    document: documentStub,
    location: { search: '', href: 'http://127.0.0.1:3210/', origin: 'http://127.0.0.1:3210' },
    navigator: { userAgent: 'node', language: 'zh-CN', clipboard: {} },
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }),
    requestAnimationFrame: (fn) => setTimeout(fn, 0),
    cancelAnimationFrame() {}, setTimeout, clearTimeout, setInterval: () => 0, clearInterval() {},
    addEventListener() {}, removeEventListener() {}, dispatchEvent() {},
    getComputedStyle: () => ({ getPropertyValue: () => '' }),
    innerWidth: 1280, innerHeight: 800, devicePixelRatio: 1,
    Audio: function Audio() { return { play() {}, pause() {}, addEventListener() {} }; },
    Image: function Image() { return makeElement('img'); },
    Notification: undefined,
    fetch: fetchImpl,
    console,
  };
  windowStub.window = windowStub;
  windowStub.self = windowStub;
  return { elements, get, document: documentStub, window: windowStub };
}

function loadApp(fetchImpl) {
  const sb = makeSandbox(fetchImpl);
  const src = readFileSync(join(ROOT, 'public', 'app.js'), 'utf8');
  const factory = new Function(
    'window', 'document', 'localStorage', 'sessionStorage', 'location', 'navigator',
    'URLSearchParams', 'requestAnimationFrame', 'getComputedStyle', 'fetch', 'console',
    `${src}
     return { DB, state, todayScheduleFor, todayScheduleRow, todayNoSlotHtml, todayHtml,
              legacyTodaySelection, taskRow, undatedPill, undatedTier, undatedSummaryHtml,
              ensureAttentionUndated, renderTasks, renderConflictBanner, dayTimelineInto,
              dayTimelineBlocks, legacyCalendarDaySelection, scheduleOrigin }; `,
  );
  const api = factory(
    sb.window, sb.document, sb.window.localStorage, sb.window.sessionStorage, sb.window.location,
    sb.window.navigator, URLSearchParams, sb.window.requestAnimationFrame,
    sb.window.getComputedStyle, fetchImpl, console,
  );
  return { ...api, sandbox: sb };
}

const emptyFetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve({}) });

// ---------------- 固定夹具：2026-10-21（周三） ----------------
const NOW = new Date(2026, 9, 21, 12, 0, 0, 0).getTime();
const DAY = 86400000;
const REAL_NOW = Date.now();   // 滞留天数按当前时间算（taskRow 用 Date.now()）
const makeDB = () => ({
  events: [
    { id: 'e-timed', title: '小组讨论', start_at: '2026-10-21T09:00', end_at: '2026-10-21T10:30', all_day: 0, color: '#4f7cff', source: 'app' },
    { id: 'e-allday', title: '全天活动', start_at: '2026-10-21', end_at: '2026-10-21', all_day: 1, color: '#16a085', source: 'codex-2026-10-06' },
    { id: 'e-canvas', title: 'Canvas 讲座', start_at: '2026-10-21T14:00', end_at: '2026-10-21T15:00', all_day: 0, color: '#7aa2ff', source: 'canvas:97780' },
    { id: 'e-16', title: '下午安排', start_at: '2026-10-21T16:00', end_at: '2026-10-21T17:00', all_day: 0, color: '#4f7cff', source: 'app' },
    { id: 'e-17', title: '傍晚安排', start_at: '2026-10-21T17:30', end_at: '2026-10-21T18:00', all_day: 0, color: '#4f7cff', source: 'app' },
    { id: 'e-19', title: '晚上安排', start_at: '2026-10-21T19:00', end_at: '2026-10-21T19:30', all_day: 0, color: '#4f7cff', source: 'app' },
    // 冲突对：发生在**上一周**（10/12），用来验"横幅只报可见范围"
    { id: 'c-a', title: '冲突 A', start_at: '2026-10-12T09:00', end_at: '2026-10-12T10:00', all_day: 0, color: '#ff2e40', source: 'app' },
    { id: 'c-b', title: '冲突 B', start_at: '2026-10-12T09:30', end_at: '2026-10-12T10:30', all_day: 0, color: '#ff2e40', source: 'app' },
  ],
  tasks: [
    { id: 't-timed', title: '交作业', due_at: '2026-10-21T10:00', status: 'todo', priority: 1, created_at: REAL_NOW - DAY },
    { id: 't-plain', title: '只到日的任务', due_at: '2026-10-21', status: 'todo', priority: 2, created_at: REAL_NOW },
    { id: 'u-1', title: '无日期 1 天', due_at: null, status: 'todo', priority: 2, created_at: REAL_NOW - 1 * DAY },
    { id: 'u-7', title: '无日期 7 天', due_at: null, status: 'todo', priority: 2, created_at: REAL_NOW - 7 * DAY },
    { id: 'u-20', title: '无日期 20 天', due_at: null, status: 'todo', priority: 2, created_at: REAL_NOW - 20 * DAY },
    { id: 't-done', title: '已完成的带日期任务', due_at: '2026-10-21T11:00', status: 'done', priority: 2, created_at: REAL_NOW },
    { id: 'u-done', title: '已完成的无日期任务', due_at: null, status: 'done', priority: 2, created_at: REAL_NOW - 30 * DAY },
  ],
  courses: [
    { id: 'c1', course: '高等数学', weekday: 3, start_at: '08:00', end_at: '09:40', weeks: '1-20', color: '#4f7cff', source: 'lifestyle' },
  ],
  academic: [{ id: 'term', kind: 'term', title: '2026秋 · 开学', start_at: '2026-09-07', end_at: '2027-01-15' }],
  notifications: [],
});

const withDB = (app) => { Object.assign(app.DB, makeDB()); app.state.tab = 'today'; return app; };

console.log('today-tasks-lifecycle.test.mjs');

// ---------------- ① 今天的安排：只收有具体时刻的块 ----------------
{
  const app = withDB(loadApp(emptyFetch));
  const sel = app.legacyTodaySelection(NOW);
  const sched = app.todayScheduleFor(sel, NOW);
  ok('今天的安排收到 7 个"有具体时刻"的块（1 课 + 4 个日程 + 1 个 Canvas 日程 + 1 个带时刻任务）',
    sched.blocks.length === 7, String(sched.blocks.length));
  ok('按时间排序（第一块是 08:00 的课）',
    sched.blocks[0].kind === 'course' && sched.blocks[0].when === '08:00–09:40',
    JSON.stringify(sched.blocks.map((b) => b.when)));
  ok('全天日程 / 只到日任务 / 无日期任务都被单独计数，不进时间块',
    sched.allDay === 1 && sched.dateOnly === 1 && sched.undated === 3,
    JSON.stringify({ allDay: sched.allDay, dateOnly: sched.dateOnly, undated: sched.undated }));
  ok('来源语义复用 scheduleOrigin：课程=external、source=app 的日程=confirmed、带时刻任务=inferred',
    sched.blocks.find((b) => b.kind === 'course').origin === 'external'
    && sched.blocks.find((b) => b.ref.id === 'e-timed').origin === 'confirmed'
    && sched.blocks.find((b) => b.kind === 'task').origin === 'inferred'
    && sched.blocks.find((b) => b.ref.id === 'e-canvas').origin === 'external');
}

// ---------------- ② 今天的安排：最多 5 条 + 还有 N 项 + origin chip + 时间/时长 ----------------
{
  const app = withDB(loadApp(emptyFetch));
  const html = app.todayHtml(app.legacyTodaySelection(NOW), NOW);
  ok('面板最多渲染 5 条（7 条只显示前 5）', (html.match(/class="today-slot"/g) || []).length === 5,
    String((html.match(/class="today-slot"/g) || []).length));
  ok('多出来的写「还有 2 项」', html.includes('还有 2 项'), html.slice(html.indexOf('today-more'), html.indexOf('today-more') + 60));
  ok('每条带 data-origin（CSS 用 data-origin 区分 confirmed/external/inferred）',
    /class="today-slot" data-origin="(confirmed|external|inferred)"/.test(html));
  ok('origin chip 文案正确（已确认 / 外部导入 / 系统安排）',
    html.includes('data-state="confirmed">已确认<') && html.includes('data-state="external">外部导入<')
    && html.includes('data-state="inferred">系统安排<'));
  ok('带时间与时长（08:00–09:40 这门 100 分钟的课）',
    html.includes('08:00–09:40') && html.includes('1 小时 40 分'), '');
  ok('全天 / 只到日 / 无日期不进面板：面板里没有它们的 data-key',
    !html.includes('data-key="event:e-allday"') && !html.includes('data-key="task:t-plain"')
    && !html.includes('data-key="task:u-1"'));
  ok('改用一行字说明去向（2 个只到日/全天 + 3 个完全没有日期 → 收件箱生命周期）',
    html.includes('today-noslot')
    && html.includes('另有 <b>2</b> 个只到日/全天的事项')
    && html.includes('<b>3</b> 个任务完全没有日期')
    && html.includes('data-goto="recommend-notifications"'));
  ok('「今天的安排」标题还在（today-html 等既有断言依赖它）', html.includes('今天的安排'));
}

// ---------------- ③ 无日期任务：pill「无日期 · N 天」按滞留天数分档 ----------------
{
  const app = withDB(loadApp(emptyFetch));
  const row7 = app.taskRow(app.DB.tasks.find((t) => t.id === 'u-7'));
  ok('无日期任务不再只显示「—」，改成「无日期 · N 天」', !row7.includes('>—<') && row7.includes('无日期 · 7 天'), row7.slice(0, 400));
  ok('7 天 → 4–14 天档 p2', /class="pill p2 undated-pill"/.test(row7), row7.slice(0, 300));
  const row1 = app.taskRow(app.DB.tasks.find((t) => t.id === 'u-1'));
  ok('1 天 → 3 天内档 p3', /class="pill p3 undated-pill"/.test(row1) && row1.includes('无日期 · 1 天'), row1.slice(0, 300));
  const row20 = app.taskRow(app.DB.tasks.find((t) => t.id === 'u-20'));
  ok('20 天 → 超 14 天档 p1', /class="pill p1 undated-pill"/.test(row20) && row20.includes('无日期 · 20 天'), row20.slice(0, 300));
  ok('分档函数：<=3 → p3 / 4–14 → p2 / >14 → p1',
    app.undatedTier(0) === 'p3' && app.undatedTier(3) === 'p3' && app.undatedTier(4) === 'p2'
    && app.undatedTier(14) === 'p2' && app.undatedTier(15) === 'p1');
  const doneUndated = app.taskRow(app.DB.tasks.find((t) => t.id === 'u-done'));
  ok('已完成的无日期任务：只标「无日期」，不再算滞留天数（生命周期已结束）',
    doneUndated.includes('>无日期<') && !/无日期 · \\d+ 天/.test(doneUndated) && doneUndated.includes('data-source="done"'), doneUndated.slice(0, 320));
  const dueRow = app.taskRow(app.DB.tasks.find((t) => t.id === 't-timed'));
  ok('有截止时间的任务照旧显示截止 pill，不出现 undated-pill',
    !dueRow.includes('undated-pill') && dueRow.includes('2026-10-21 10:00'), dueRow.slice(0, 400));
}

// ---------------- ④ 任务页顶部：后端 counts 优先，退化时注明来源 ----------------
{
  const app = withDB(loadApp(emptyFetch));
  app.renderTasks();
  const html = app.sandbox.get('#view-tasks').innerHTML;
  ok('没拿到 /api/attention 时退化成本机计数，并注明来源',
    html.includes('data-source="local"') && html.includes('本机 DB.tasks 计数'), '');
  ok('退化时仍有一句结论（3 个任务没有日期 + 三档计数）',
    html.includes('<b>3</b> 个任务没有日期') && html.includes('1 个超 14 天')
    && html.includes('1 个 4–14 天') && html.includes('1 个 3 天内'), '');
}

{
  const payload = {
    undated: {
      total: 3,
      counts: { triage: 1, needs_decision: 1, stale: 1, archived: 0 },
      items: [
        { ref_id: 'u-1', age_days: 2 },
        { ref_id: 'u-7', age_days: 9 },
        { ref_id: 'u-20', age_days: 20 },
      ],
    },
  };
  const fetchImpl = (url) => Promise.resolve({
    ok: true,
    json: () => Promise.resolve(String(url).includes('/api/attention') ? payload : {}),
  });
  const app = withDB(loadApp(fetchImpl));
  await app.ensureAttentionUndated(true);
  app.renderTasks();
  const html = app.sandbox.get('#view-tasks').innerHTML;
  ok('拿到 /api/attention 后顶部改成后端 counts 口径（data-source="attention"）',
    html.includes('data-source="attention"'), '');
  ok('结论用的是后端 undated.counts：total 3 / 超14天 1 / 需要决定 1 / 待分诊 1',
    html.includes('<b>3</b> 个任务没有日期') && html.includes('1 个已超 14 天')
    && html.includes('1 个需要你决定') && html.includes('1 个待分诊'), '');
  ok('页面上写明只读来源（GET /api/attention · undated.counts），没有前端重算的措辞',
    html.includes('GET /api/attention · undated.counts') && html.includes('不在前端重算'), '');
  ok('无日期 pill 用后端 age_days（u-7：created 7 天前，但后端说 9 天 → 显示 9 天）',
    html.includes('data-undated-days="9"') && html.includes('无日期 · 9 天')
    && !html.includes('无日期 · 7 天'), '');
  ok('pill 标注来源 = attention', /data-undated-days="9" data-source="attention"/.test(html), '');
}

// ---------------- ⑤ 日视图时间轴：默认 07:00–24:00，有早块才向上扩 ----------------
{
  const app = withDB(loadApp(emptyFetch));
  const el = makeElement('div');
  app.dayTimelineInto(el, new Date(2026, 9, 21));
  const html = el.innerHTML;
  ok('日时间轴默认从 07:00 开始（不再先给 00:00–07:00 的空夜段）',
    html.includes('>07:00<') && !html.includes('>00:00<'), '');
  ok('时间轴仍然画到 24:00', html.includes('>24:00<'));
  ok('时间轴卡片仍在、只到日的任务进了「没有具体时刻」清单',
    html.includes('class="tl-item') && html.includes('tl-notime') && html.includes('只到日的任务'));
  ok('全天日程不进时间轴（顶部条里有，tl-item 里没有）',
    html.includes('tl-allday') && html.includes('data-key="event:e-allday"')
    && !/class="tl-item[^"]*"[^>]*data-key="event:e-allday"/.test(html));
}
{
  const app = withDB(loadApp(emptyFetch));
  // 一条 00:00 触发的提醒不该把整夜空拉回来（提醒不是"安排"）
  app.DB.notifications.push({ id: 'n-mid', title: '午夜提醒', trigger_at: '2026-10-21T00:00:00', enabled: true, repeat: 'none' });
  const el0 = makeElement('div');
  app.dayTimelineInto(el0, new Date(2026, 9, 21));
  ok('00:00 的提醒不会把时间轴拉回 24 小时（窗口仍从 07:00 起）',
    el0.innerHTML.includes('>07:00<') && !el0.innerHTML.includes('>00:00<'), '');
}
{
  const app = withDB(loadApp(emptyFetch));
  app.DB.events.push({ id: 'e-early', title: '晨跑', start_at: '2026-10-21T06:00', end_at: '2026-10-21T06:40', all_day: 0, color: '#4f7cff', source: 'app' });
  const el = makeElement('div');
  app.dayTimelineInto(el, new Date(2026, 9, 21));
  const html = el.innerHTML;
  ok('存在 06:00 的块时窗口向上扩到 06:00（并保留 07:00 刻度）',
    html.includes('>06:00<') && html.indexOf('>06:00<') < html.indexOf('>07:00<'), '');
}

// ---------------- ⑥ 冲突横幅只报当前可见范围 ----------------
{
  const app = withDB(loadApp(emptyFetch));
  app.state.sched.follow = false;
  const bannerOf = () => {
    const el = makeElement('div');
    app.renderConflictBanner(el);
    return el.children.length ? el.children[0] : null;
  };
  app.state.sched.level = 'week';
  app.state.sched.cursor = new Date(2026, 9, 19);        // 10/19–10/25
  ok('翻到 10/19 这一周：上一周（10/12）的冲突不再占第一屏', bannerOf() === null);
  app.state.sched.cursor = new Date(2026, 9, 12);        // 10/12–10/18（冲突所在周）
  const box = bannerOf();
  ok('翻到冲突所在那一周：横幅出现，并写明范围「本周 10/12–10/18」',
    box !== null && box.innerHTML.includes('本周 10/12–10/18') && box.innerHTML.includes('冲突 A'), box ? box.innerHTML.slice(0, 160) : 'null');
  app.state.sched.level = 'day';
  app.state.sched.cursor = new Date(2026, 9, 21);        // 当天 10/21（无冲突）
  ok('日视图：当天没有冲突 → 不显示横幅', bannerOf() === null);
  app.state.sched.cursor = new Date(2026, 9, 12);        // 当天 10/12（有冲突）
  const dayBox = bannerOf();
  ok('日视图：冲突当天才显示，并写明范围「当天 10/12」',
    dayBox !== null && dayBox.innerHTML.includes('当天 10/12'), dayBox ? dayBox.innerHTML.slice(0, 120) : 'null');
}

console.log('');
console.log(failures === 0 ? 'today-tasks-lifecycle.test: PASS' : `today-tasks-lifecycle.test: FAIL (${failures})`);
process.exit(failures === 0 ? 0 : 1);
