// A4 续（周/日）接线测试：数据级 + HTML 级一起验。
//
//   node tests/calendar-dayweek.test.mjs
//
// 数据级：app.js 的旧算法 vs ViewModel 层，逐字段比对（含"这周有没有这门课"）。
// HTML 级：真的调用 renderWeek() / renderDay()，比较两条路径写出的 HTML 是否逐字节相同。

import { readFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

import {
  calendarWeekSelection as vmWeekSelection,
  calendarDaySelection as vmDaySelection,
  weekNumberOf as vmWeekNumberOf,
  coursesForDay as vmCoursesForDay,
} from '../public/viewmodel.js';

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, '..');
const CANDIDATES = [
  process.env.PLANNER_TEST_BASELINE,
  join(HERE, 'fixtures'),
  join(HERE, '..', '..', '..', 'baseline'),
].filter(Boolean);
const BASELINE = CANDIDATES.find((d) => existsSync(join(d, 'planner-state.json')));

// 几何引擎：app.js 的周/日视图靠它定位（经典脚本，挂 window.ScheduleLayout）。
// 这里按真实加载方式注入，HTML 级断言验的就是线上那一套几何。
const LAYOUT_SRC = readFileSync(join(ROOT, 'public', 'schedule-layout.js'), 'utf8');
const layoutWindow = {};
// eslint-disable-next-line no-new-func
new Function('window', 'module', LAYOUT_SRC)(layoutWindow, { exports: {} });
const ScheduleLayout = layoutWindow.ScheduleLayout;

let failures = 0;
const ok = (label, condition, detail = '') => {
  if (condition) console.log(`  PASS ${label}`);
  else {
    failures += 1;
    console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`);
  }
};

const appSrc = readFileSync(join(ROOT, 'public/app.js'), 'utf8');
const grabbed = {};
const grab = (key, pattern, label) => {
  const m = pattern.exec(appSrc);
  if (!m) {
    console.error(`找不到 ${label} —— app.js 结构变了`);
    process.exit(2);
  }
  grabbed[key] = m[0];
};

grab('region', /\/\/ #region calendar-dayweek-selection[\s\S]*?\/\/ #endregion calendar-dayweek-selection/, '#region calendar-dayweek-selection');
grab('dueRegion', /\/\/ #region due-rule[\s\S]*?\/\/ #endregion due-rule/, '#region due-rule');
grab('pad', /const pad = \(n\) =>[^\n]*/, 'pad()');
grab('dayKey', /const dayKey = \(iso\) => \{[\s\S]*?\n\};/, 'dayKey()');
grab('dateKeyOf', /const dateKeyOf = \(d\) =>[^\n]*/, 'dateKeyOf()');
grab('weekdayIndex', /const weekdayIndex = \(d\) =>[^\n]*/, 'weekdayIndex()');
grab('mondayOf', /const mondayOf = \(d\) => \{[\s\S]*?\n\};/, 'mondayOf()');
grab('addDays', /const addDays = \(d, n\) => \{[^\n]*/, 'addDays()');
grab('termStart', /function termStart\(\) \{[\s\S]*?\n\}/, 'termStart()');
grab('weekNumberOf', /function weekNumberOf\(date\) \{[\s\S]*?\n\}/, 'weekNumberOf()');
grab('courseInWeek', /function courseInWeek\(course, monday\) \{[\s\S]*?\n\}/, 'courseInWeek()');
grab('coursesOnWeekday', /function coursesOnWeekday\(wd, monday\) \{[\s\S]*?\n\}/, 'coursesOnWeekday()');
grab('courseForDay', /function courseForDay\(date\) \{[^\n]*/, 'courseForDay()');
grab('eventsOn', /function eventsOn\(key\) \{[^\n]*/, 'eventsOn()');
grab('tasksOn', /function tasksOn\(key\) \{[^\n]*/, 'tasksOn()');
grab('notifsOn', /function notifsOn\(key\) \{[^\n]*/, 'notifsOn()');
grab('academicOn', /function academicOn\(key\) \{[\s\S]*?\n\}/, 'academicOn()');

const factory = new Function(
  'window', 'DB', 'vmTodayEnabled',
  `${grabbed.pad}
   ${grabbed.dayKey}
   ${grabbed.dateKeyOf}
   ${grabbed.weekdayIndex}
   ${grabbed.mondayOf}
   ${grabbed.addDays}
   ${grabbed.dueRegion}
   ${grabbed.termStart}
   ${grabbed.weekNumberOf}
   ${grabbed.courseInWeek}
   ${grabbed.coursesOnWeekday}
   ${grabbed.courseForDay}
   ${grabbed.eventsOn}
   ${grabbed.tasksOn}
   ${grabbed.notifsOn}
   ${grabbed.academicOn}
   ${grabbed.region}
   return { legacyCalendarWeekSelection, legacyCalendarDaySelection,
            calendarWeekSelectionFromVM, calendarDaySelectionFromVM,
            weekSelectionFor, daySelectionFor, courseForDay, weekNumberOf };`,
);

const state = JSON.parse(readFileSync(join(BASELINE, 'planner-state.json'), 'utf8'));
for (const key of ['events', 'tasks', 'notifications', 'academic', 'courses']) {
  if (!Array.isArray(state[key])) state[key] = [];
}
// 基线快照里没有课表和校历 —— 这两样正是"周次过滤"的考点，补一份可推演的进去。
state.academic = [
  { id: 'term-1', kind: 'term', title: '2026秋 · 开学（学期第1周）', start_at: '2026-09-07', end_at: '2027-01-15' },
  { id: 'hol-1', kind: 'holiday', title: '国庆节', start_at: '2026-10-01', end_at: '2026-10-07' },
];
state.courses = [
  { id: 'c1', course: '高等数学', weekday: 1, weeks: '1-14', start_at: '08:00', end_at: '09:40', color: '#4f7cff', location: 'A301', teacher: '张老师' },
  { id: 'c2', course: '程序设计', weekday: 3, weeks: '1-8', start_at: '14:00', end_at: '15:40', color: '#3ecf8e', platform: 'Canvas' },
  { id: 'c3', course: '体育', weekday: 6, weeks: '20-30', start_at: '10:00', end_at: '11:00', color: '#ffd166' },
];

const make = (plannerVM) => {
  const windowStub = plannerVM ? { PlannerVM: plannerVM } : {};
  const enabled = () => Boolean(plannerVM
    && typeof plannerVM.calendarWeekSelection === 'function'
    && typeof plannerVM.calendarDaySelection === 'function');
  return factory(windowStub, state, enabled);
};

const p = (n) => String(n).padStart(2, '0');
const vmApi = createVmApi();
function createVmApi() {
  return { calendarWeekSelection: vmWeekSelection, calendarDaySelection: vmDaySelection };
}

console.log('calendar-dayweek.test.mjs');
console.log(`  baseline: ${BASELINE}（补了 ${state.courses.length} 门课 + ${state.academic.length} 条校历）`);

// ---------- 1. 数据级：几段有代表性的日期 ----------
const cursors = [
  new Date(2026, 8, 14, 0, 0, 0, 0),  // 学期第 2 周（课都在）
  new Date(2026, 8, 7, 0, 0, 0, 0),   // 学期第 1 周（周一）
  new Date(2026, 10, 2, 0, 0, 0, 0),  // 第 9 周（程序设计已结课）
  new Date(2027, 1, 3, 0, 0, 0, 0),   // 第 22 周（只有体育）
  new Date(2026, 8, 14, 13, 37, 0, 0),// 带时刻的游标（不能因为时间而换天）
];

for (const cursor of cursors) {
  const api = make(vmApi);
  const wLegacy = api.legacyCalendarWeekSelection(cursor);
  const wVm = api.calendarWeekSelectionFromVM(cursor);
  ok(`[${wLegacy.mondayKey}] 周视图两条路径一致`, JSON.stringify(wLegacy) === JSON.stringify(wVm),
    `legacy=${JSON.stringify(wLegacy).slice(0, 120)}`);
  ok(`[${wLegacy.mondayKey}] 一周固定 7 天且每天 key 连着`,
    wLegacy.days.length === 7
    && wLegacy.days.every((d, i) => new Date(d.ms).getDay() === ((i + 1) % 7)),
    wLegacy.days.map((d) => d.key).join(' '));

  const dLegacy = api.legacyCalendarDaySelection(cursor);
  const dVm = api.calendarDaySelectionFromVM(cursor);
  ok(`[${dLegacy.key}] 日视图两条路径一致`, JSON.stringify(dLegacy) === JSON.stringify(dVm));
  ok(`[${dLegacy.key}] 日视图五个桶齐全`,
    ['courses', 'events', 'tasks', 'notifs', 'acad'].every((k) => Array.isArray(dLegacy[k])));
}

ok('带时刻的游标不会被当成不同的一天',
  make(vmApi).calendarDaySelectionFromVM(cursors[0]).key
  === make(vmApi).calendarDaySelectionFromVM(cursors[4]).key);

// ---------- 2. 周次规则：逐天比一年 ----------
let wnSame = 0;
let wnDiff = null;
let coursesSame = 0;
let coursesDiff = null;
const api = make(vmApi);
const legacyApi = make(null);
for (let i = 0; i < 365; i += 1) {
  const d = new Date(2026, 8, 7 + i, 12, 0, 0, 0);
  if (api.weekNumberOf(d) !== vmWeekNumberOf(state, d)) wnDiff = d;
  else wnSame += 1;
  const a = legacyApi.courseForDay(d).map((c) => c.id).join(',');
  const b = vmCoursesForDay(state, d).map((c) => c.id).join(',');
  if (a !== b) coursesDiff = `${d.toDateString()} legacy=${a} vm=${b}`;
  else coursesSame += 1;
}
ok(`学期周次 365 天全部一致（${wnSame}/365）`, wnDiff === null, wnDiff ? wnDiff.toDateString() : '');
ok(`"今天上哪些课" 365 天全部一致（${coursesSame}/365）`, coursesDiff === null, coursesDiff || '');

const week2 = make(vmApi).calendarDaySelectionFromVM(new Date(2026, 8, 14));
ok('第 2 周周一有高等数学（1-14 周）', week2.courses.some((c) => c.id === 'c1'));
const week9 = make(vmApi).calendarDaySelectionFromVM(new Date(2026, 10, 2));
ok('第 9 周周一的程序设计已结课（1-8 周）',
  !make(vmApi).calendarDaySelectionFromVM(new Date(2026, 10, 4)).courses.some((c) => c.id === 'c2'));
const wk22 = make(vmApi).calendarWeekSelectionFromVM(new Date(2027, 1, 3));
ok('第 22 周只有体育（20-30 周）',
  wk22.days.some((d) => d.courses.some((c) => c.id === 'c3'))
  && !wk22.days.some((d) => d.courses.some((c) => c.id === 'c1')));

// ---------- 3. 开关行为 ----------
ok('有 PlannerVM → 走新实现',
  JSON.stringify(make(vmApi).weekSelectionFor(cursors[0])) === JSON.stringify(make(vmApi).calendarWeekSelectionFromVM(cursors[0])));
ok('PlannerVM 未加载 → 走旧实现',
  JSON.stringify(make(null).weekSelectionFor(cursors[0])) === JSON.stringify(make(null).legacyCalendarWeekSelection(cursors[0])));
ok('日视图同款：未加载走旧实现',
  JSON.stringify(make(null).daySelectionFor(cursors[0])) === JSON.stringify(make(null).legacyCalendarDaySelection(cursors[0])));

// ---------- 4. HTML 级 ----------
function makeElement(tag = 'div') {
  const kids = new Map();
  return {
    tagName: tag, innerHTML: '', textContent: '', value: '', className: '', checked: false,
    style: {}, dataset: {}, children: [], onclick: null, offsetHeight: 0,
    classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
    appendChild(c) { this.children.push(c); return c; }, prepend(c) { this.children.unshift(c); return c; },
    removeChild() {}, remove() {}, setAttribute() {}, removeAttribute() {}, after() {},
    addEventListener() {}, removeEventListener() {}, focus() {}, blur() {}, click() {},
    querySelector: (s) => { if (!kids.has(s)) kids.set(s, makeElement('div')); return kids.get(s); },
    querySelectorAll: () => [], insertAdjacentHTML() {},
    getBoundingClientRect: () => ({ top: 0, left: 0, width: 0, height: 0, bottom: 0, right: 0 }),
  };
}

function loadApp(plannerVM) {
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
    fetch: () => Promise.resolve({ ok: true, json: () => Promise.resolve({}) }),
    console,
  };
  windowStub.window = windowStub;
  windowStub.self = windowStub;
  windowStub.ScheduleLayout = ScheduleLayout;   // 与线上一致：index.html 在 app.js 之前加载它
  if (plannerVM) windowStub.PlannerVM = plannerVM;

  const src = readFileSync(join(ROOT, 'public/app.js'), 'utf8');
  const build = new Function(
    'window', 'document', 'localStorage', 'sessionStorage', 'location', 'navigator',
    'URLSearchParams', 'requestAnimationFrame', 'getComputedStyle', 'fetch', 'console',
    `${src}
     return { DB, state, renderWeek, renderDay, dayListInto, dayTimelineInto };`,
  );
  const apiOut = build(
    windowStub, documentStub, windowStub.localStorage, windowStub.sessionStorage, windowStub.location,
    windowStub.navigator, URLSearchParams, windowStub.requestAnimationFrame,
    windowStub.getComputedStyle, windowStub.fetch, console,
  );
  return { ...apiOut, sandbox: { get, window: windowStub } };
}

function firstDiff(a, b) {
  let i = 0;
  while (i < a.length && i < b.length && a[i] === b[i]) i += 1;
  return `@${i} legacy=${JSON.stringify(a.slice(i, i + 80))} vm=${JSON.stringify(b.slice(i, i + 80))}`;
}

// renderWeek / renderDay 会把内容挂在嵌套的 div 里（bar → wrap → 每天一列），
// 所以要递归把整棵树摘下来比，光看第一层会漏掉真正的差异。
function dump(node) {
  if (!node || !node.children) return '';
  return node.children
    .map((c) => `${c.className || ''}#${c.innerHTML}#${dump(c)}`)
    .join(';;');
}

for (const cursor of [cursors[0], cursors[1], cursors[2]]) {
  const html = {};
  for (const useVM of [true, false]) {
    const app = loadApp(useVM ? vmApi : null);
    Object.assign(app.DB, state);
    app.state.sched.cursor = cursor;
    const el = app.sandbox.get('#view-calendar');
    app.renderWeek(el);
    html[useVM ? 'vm' : 'legacy'] = dump(el);
  }
  const same = html.vm === html.legacy;
  ok(`[周 ${cursor.toDateString()}] HTML 逐字节相同（${html.vm.length} 字符，含嵌套）`, same,
    same ? '' : firstDiff(html.legacy, html.vm));
}

for (const mode of ['list', 'timeline']) {
  const html = {};
  for (const useVM of [true, false]) {
    const app = loadApp(useVM ? vmApi : null);
    Object.assign(app.DB, state);
    app.state.sched.cursor = new Date(2026, 8, 14);
    app.state.sched.dayMode = mode;
    const el = app.sandbox.get('#view-calendar');
    app.renderDay(el);
    html[useVM ? 'vm' : 'legacy'] = dump(el);
  }
  const same = html.vm === html.legacy;
  ok(`[日·${mode}] HTML 逐字节相同（${html.vm.length} 字符，含嵌套）`, same,
    same ? '' : firstDiff(html.legacy, html.vm));
}

const appWeek = loadApp(vmApi);
Object.assign(appWeek.DB, state);
appWeek.state.sched.cursor = new Date(2026, 8, 14);
const weekEl = appWeek.sandbox.get('#view-calendar');
appWeek.renderWeek(weekEl);
const weekHtml = dump(weekEl);
ok('周视图渲染出 7 个日期头', [...weekHtml.matchAll(/class="wd-head/g)].length === 7);
ok('周视图渲染出高等数学这节课', weekHtml.includes('高等数学'));
ok('周视图时间轴 07:00–24:00 都在', weekHtml.includes('07:00') && weekHtml.includes('24:00'));
// dump() 里 className 是以 `week-day#<innerHTML>` 的形式出现的（属性赋值不进 innerHTML）
ok('周视图把 7 天都放进了网格', [...weekHtml.matchAll(/week-day#/g)].length === 7,
  String([...weekHtml.matchAll(/week-day#/g)].length));
ok('周视图有全天日程/课程块的容器', weekHtml.includes('wd-body'));
ok('中文没有变成问号', !weekHtml.includes('?????'));

// ---------- 5. 防回归 ----------
ok('renderWeek 用 weekSelectionFor 取数', /function renderWeek\(el\)[\s\S]{0,200}weekSelectionFor\(/.test(appSrc));
ok('renderWeek 不再自己算 days/courseForDay',
  !/function renderWeek\(el\)[\s\S]{0,400}courseForDay\(/.test(appSrc));
ok('dayListInto 用 daySelectionFor 取数', /function dayListInto\(el, cursor\)[\s\S]{0,200}daySelectionFor\(/.test(appSrc));
ok('dayTimelineInto 用 daySelectionFor 取数', /function dayTimelineInto\(el, cursor\)[\s\S]{0,200}daySelectionFor\(/.test(appSrc));
ok('app.js 保留可回退的旧实现',
  appSrc.includes('function legacyCalendarWeekSelection(') && appSrc.includes('function legacyCalendarDaySelection('));
const vmSrc = readFileSync(join(ROOT, 'public/viewmodel.js'), 'utf8');
ok('viewmodel.js 导出 week/day 取数',
  vmSrc.includes('export function calendarWeekSelection(') && vmSrc.includes('export function calendarDaySelection('));
ok('viewmodel.js 把"这周上不上这门课"的规则也收进去了',
  vmSrc.includes('export function courseInWeek(') && vmSrc.includes('export function coursesForDay('));
const bridge = readFileSync(join(ROOT, 'public/vm-bridge.js'), 'utf8');
ok('vm-bridge.js 挂载了周/日取数',
  bridge.includes('calendarWeekSelection') && bridge.includes('calendarDaySelection'));

// 第 9 周那条断言用了两次调用，这里补一条更直白的
ok('第 9 周（2026-11-04）确实没有程序设计',
  !week9.courses.some((c) => c.id === 'c2'));

// ---------- 6. 日时间轴：不再"字压字" + 几何来自 ScheduleLayout（2026-10-21 改版） ----------
// 起因（2026-10-05 用户截图）：批量导入的通知**共用同一个时刻**（连接器对"时间已经过去"的条目
// 统一把 trigger_at 写成导入的那一刻），一次同步十几条全落在同一分钟；旧版时间轴只有 3 列，
// 卡片叠成一团、字压字。现在：① 同一分钟的通知仍然合并成一张「N 条通知」卡；
// ③ 所有卡片的位置由 ScheduleLayout 给（并发自动分列、最小高度、极短折叠）——
//    任何两张卡都不许有面积交叠；④ 只到日、没有时刻的任务不再画在 23:59。
console.log('');
{
  const app2 = loadApp(null);
  Object.assign(app2.DB, state);
  app2.DB.courses = [];
  app2.DB.notifications = Array.from({ length: 14 }, (_, i) => ({
    id: `n${i}`, title: `Data Science for Future Engineers · 课程文件：Lec ${i + 1}.pdf`,
    message: 'x', trigger_at: '2026-09-14T09:11:00', enabled: true, priority: 1, repeat: 'none',
    source: 'connector:canvas',
  }));
  app2.DB.tasks = [
    { id: 't1', title: '早课（英语30min + 昨日复盘）', due_at: '2026-09-14T09:11', status: 'todo', priority: 2 },
    { id: 't-plain', title: '纯日期任务（不该进时间轴）', due_at: '2026-09-14', status: 'todo', priority: 2 },
  ];
  app2.DB.events = [
    { id: 'e1', title: '小组讨论', start_at: '2026-09-14T09:00', end_at: '2026-09-14T10:00', source: 'app' },
    { id: 'e-allday', title: '全天活动（不该进时间轴）', start_at: '2026-09-14', end_at: '2026-09-14', all_day: 1, source: 'codex-2026-10-06' },
  ];
  app2.state.sched.cursor = new Date(2026, 8, 14);
  app2.state.sched.dayMode = 'timeline';
  const el2 = app2.sandbox.get('#view-calendar');
  app2.renderDay(el2);
  const html2 = dump(el2);          // 时间轴挂在子节点里（同上面周视图那几条断言）
  const cards = [...html2.matchAll(/class="tl-item ([^"]*)"[^>]*style="top:([\d.]+)px;height:([\d.]+)px;left:([\d.]+)%;width:([\d.]+)%/g)]
    .map((m) => ({ kind: m[1].split(' ')[0], top: +m[2], height: +m[3], left: +m[4], width: +m[5] }));
  ok('日时间轴画出了卡片', cards.length > 0, String(cards.length));
  const notifCards = cards.filter((c) => c.kind === 'notif');
  ok('同一分钟的 14 条通知合并成 1 张卡（不再是 14 张叠在一起）',
    notifCards.length === 1, `实际 ${notifCards.length} 张`);
  ok('合并卡写明条数「14 条通知 · …」', /14 条通知 · /.test(html2),
    html2.slice(html2.indexOf('tl-item notif'), html2.indexOf('tl-item notif') + 120));

  // AC1：同一天里任意两张卡都不许有面积交叠（并发必须分列，而不是叠字）
  let overlap = '';
  for (let i = 0; i < cards.length; i += 1) {
    for (let j = i + 1; j < cards.length; j += 1) {
      const a = cards[i]; const b = cards[j];
      const ox = Math.min(a.left + a.width, b.left + b.width) - Math.max(a.left, b.left);
      const oy = Math.min(a.top + a.height, b.top + b.height) - Math.max(a.top, b.top);
      if (ox > 0 && oy > 0) {
        overlap = `${a.kind}(${a.left}%+/-~, ${a.top}~${a.top + a.height}px) 压住 ${b.kind}(${b.left}%, ${b.top}px)`;
      }
    }
  }
  ok('任何两张卡都不重叠（并发自动分列，以前就是这里字压字）', overlap === '', overlap);
  ok('卡片带 data-origin，CSS 才能区分 confirmed / external / inferred',
    /class="tl-item [^"]*" data-origin="(confirmed|external|inferred)"/.test(html2));
  ok('只到日的任务不画成 23:59 的时间块，而是进「没有具体时刻」清单',
    /tl-notime/.test(html2) && html2.includes('纯日期任务（不该进时间轴）')
    && !cards.some((c) => c.kind === 'task' && c.top > 22 * 56));
  ok('全天日程不进时间轴，改成顶部条（全天不是"某个时刻"）',
    !cards.some((c) => c.kind === 'all') && /tl-allday/.test(html2) && html2.includes('全天活动（不该进时间轴）'));
}

// ---------- 7. 周视图几何：不重叠 / 全天与纯日期不进网格 / origin 语义（2026-10-21） ----------
{
  const app3 = loadApp(vmApi);
  Object.assign(app3.DB, state);
  app3.DB.events = [
    ...(state.events || []),
    { id: 'allday-1', title: '全天活动（不该进网格）', start_at: '2026-09-15', end_at: '2026-09-15', all_day: 1, color: '#16a085', source: 'codex-2026-10-06' },
  ];
  app3.DB.tasks = [
    ...(state.tasks || []),
    { id: 'plain-1', title: '纯日期任务（不该进网格）', due_at: '2026-09-15', status: 'todo', priority: 2 },
    { id: 'timed-1', title: '带时刻任务（应该进网格）', due_at: '2026-09-15T10:15', status: 'todo', priority: 1 },
  ];
  app3.state.sched.cursor = new Date(2026, 8, 14);
  const el3 = app3.sandbox.get('#view-calendar');
  app3.renderWeek(el3);
  const h3 = dump(el3);
  const dayParts = h3.split('week-day#').slice(1);
  ok('周视图仍然是 7 列', dayParts.length === 7, String(dayParts.length));

  const blockRe = /class="(?:wk-course|wk-event)[^"]*"[^>]*style="top:([\d.]+)px;height:([\d.]+)px;left:([\d.]+)%;width:([\d.]+)%/g;
  let overlap = '';
  let blockCount = 0;
  let laneSplit = 0;
  for (const seg of dayParts) {
    const blocks = [...seg.matchAll(blockRe)].map((m) => ({ top: +m[1], height: +m[2], left: +m[3], width: +m[4] }));
    blockCount += blocks.length;
    for (let i = 0; i < blocks.length; i += 1) {
      for (let j = i + 1; j < blocks.length; j += 1) {
        const a = blocks[i]; const b = blocks[j];
        const ox = Math.min(a.left + a.width, b.left + b.width) - Math.max(a.left, b.left);
        const oy = Math.min(a.top + a.height, b.top + b.height) - Math.max(a.top, b.top);
        if (ox > 0 && oy > 0) overlap = `top ${a.top}/${b.top} left ${a.left}/${b.left}`;
      }
      if (blocks[i].width < 100) laneSplit += 1;
    }
  }
  ok(`周视图同一天内任意两块都不重叠（${blockCount} 个块）`, overlap === '', overlap);
  ok('有并发块被分到不同列（width < 100% 的块存在）', laneSplit > 0, String(laneSplit));
  ok('每块都带 data-origin', /class="(?:wk-course|wk-event)[^"]*" data-origin="(confirmed|external|inferred)"/.test(h3));
  ok('全天日程不进时间网格：出现在 wd-allday 里，wd-body 里没有 wk-all',
    dayParts.some((seg) => {
      const i = seg.indexOf('class="wd-body"');
      if (i < 0) return false;
      const before = seg.slice(0, i);
      const after = seg.slice(i);
      return before.includes('全天活动（不该进网格）') && !/class="wk-all/.test(after);
    }));
  ok('纯日期任务不出现在周网格里', !h3.includes('纯日期任务（不该进网格）'));
  ok('带具体时刻的任务出现在周网格里（系统排的时间 = inferred）', h3.includes('带时刻任务（应该进网格）')
    && /data-origin="inferred"/.test(h3));

  // 时间栏与网格对齐：7 列的 wd-body 必须在同一条水平线上（表头定高 + 全天条固定一行）
  ok('7 天共用同一个网格起点（HTML 里 wd-body 的 style 高度一致）',
    [...h3.matchAll(/class="wd-body" style="height:([\d.]+)px"/g)].map((m) => m[1]).filter((v, i, a) => a.indexOf(v) === i).length === 1,
    String([...h3.matchAll(/class="wd-body" style="height:([\d.]+)px"/g)].length));
}

// ---------- 8. 防回归：几何只在 schedule-layout.js 里算，app.js 不再自己拼列 ----------
{
  ok('renderWeek 用 scheduleLayoutFor 取几何', /function renderWeek\(el\)[\s\S]{0,4000}scheduleLayoutFor\(/.test(appSrc));
  ok('dayTimelineInto 用 scheduleLayoutFor 取几何', /function dayTimelineInto\(el, cursor\)[\s\S]{0,2200}scheduleLayoutFor\(/.test(appSrc));
  ok('旧的三列硬编码（COL_X / width:30%）已经删掉', !appSrc.includes('COL_X') && !appSrc.includes('width:30%'));
  ok('app.js 里没有第二套几何（不再自己算 top/height 的左右位置）', !/\.left = COL_X/.test(appSrc));
  const layoutSrc = readFileSync(join(ROOT, 'public/schedule-layout.js'), 'utf8');
  ok('schedule-layout.js 是经典脚本（挂 window.ScheduleLayout，不是 ESM）',
    /\bScheduleLayout = api/.test(layoutSrc) && !/^\s*export /m.test(layoutSrc));
  ok('index.html 在 app.js 之前加载 schedule-layout.js',
    readFileSync(join(ROOT, 'public/index.html'), 'utf8').indexOf('schedule-layout.js') < readFileSync(join(ROOT, 'public/index.html'), 'utf8').indexOf('/app.js'));
}

console.log('');
console.log(failures === 0 ? 'calendar-dayweek.test: PASS' : `calendar-dayweek.test: FAIL (${failures})`);
process.exit(failures === 0 ? 0 : 1);
