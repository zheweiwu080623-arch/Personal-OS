// 「今日优先」单元测试：优先级带的数据契约、诚实降级与模块接线。

import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

import {
  COMPLETION_VIEW, NEW_WINDOW_HOURS, UPDATE_EPSILON_MS,
  buildBand, clock, deriveStatus, firstList, indexNotifications, keepFirst, openBrief,
  readBridge, readBriefing, readChanges, readNow, readOther, readProgress, readVerdicts,
  renderBand, spanLabel, timestampMs, whenLabel,
} from '../modules/today-priority/view.js';
import { scanModules } from '../lib/modules.mjs';
import { query as uosQuery } from '../data/capabilities/uos.read.mjs';

let failures = 0;
const ok = (label, cond, detail = '') => {
  if (cond) console.log('  PASS ' + label);
  else {
    failures += 1;
    console.log('  FAIL ' + label + (detail ? ' -- ' + detail : ''));
  }
};

console.log('today-priority.test.mjs');

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const FIXTURES = join(ROOT, 'tests', 'fixtures', 'today-priority');
const NOW = 1792160000000;
const HOUR = 3600000;
const morning = JSON.parse(readFileSync(join(FIXTURES, 'morning.json'), 'utf8'));
const evening = JSON.parse(readFileSync(join(FIXTURES, 'evening.json'), 'utf8'));

{
  const picked = readBriefing(morning, evening);
  ok('两份简报都存在时按 generated_at 选最新晚报',
    picked.ok && picked.kind === 'evening' && picked.paragraph.includes('晚报结论'));
  ok('报告日期不同时以生成时间为准，并披露日期差异',
    picked.date === '2026-10-31' && picked.selectionWarning.includes('日期不同'));

  const newerMorning = structuredClone(morning);
  newerMorning.brief.generated_at = '2026-11-01T01:00:00.000Z';
  const morningPicked = readBriefing(newerMorning, evening);
  ok('即使早报日期更早，只要生成时间更新就选早报',
    morningPicked.kind === 'morning' && morningPicked.paragraph.includes('早报结论'));

  const eveningNoTime = structuredClone(evening);
  delete eveningNoTime.brief.generated_at;
  const oneTime = readBriefing(morning, eveningNoTime);
  ok('只有一份有时间时选有时间的报告并说明原因',
    oneTime.kind === 'morning' && oneTime.selectionWarning.includes('晚报缺少'));

  const morningNoTime = structuredClone(morning);
  delete morningNoTime.brief.generated_at;
  const sameDateNoTime = structuredClone(morningNoTime);
  const eveningSameDateNoTime = structuredClone(eveningNoTime);
  eveningSameDateNoTime.brief.date = morningNoTime.brief.date;
  const stable = readBriefing(morningNoTime, eveningSameDateNoTime);
  ok('两份都缺时间且日期相同时稳定选早报，并明确不能判断真实新旧',
    stable.kind === 'morning' && stable.selectionWarning.includes('不能判断'));

  const laterDateNoTime = readBriefing(morningNoTime, eveningNoTime);
  ok('两份都缺时间时按日期选较新的晚报',
    laterDateNoTime.kind === 'evening' && laterDateNoTime.selectionWarning.includes('生成时间'));
  ok('两份都没有时明确失败', readBriefing(null, null).ok === false);
}

{
  const base = {
    id: 'n1', created_at: NOW - 2 * HOUR, updated_at: NOW - 2 * HOUR,
    first_seen_at: null, last_fired_at: null, is_deleted: 0,
  };
  const keys = (n) => deriveStatus(n, NOW).map((c) => c.key);
  ok('最近创建标记新增', keys(base).join(',') === 'new');
  ok('写入毫秒抖动不算更新',
    keys({ ...base, created_at: NOW - 30 * HOUR, updated_at: NOW - 30 * HOUR + 400 }).length === 0);
  ok('创建后实质修改标记更新',
    keys({ ...base, created_at: NOW - 30 * HOUR, updated_at: NOW - 3 * HOUR }).includes('updated'));
  ok('last_fired_at 只标已提醒，不声称已读',
    keys({ ...base, created_at: NOW - 30 * HOUR, updated_at: NOW - 30 * HOUR,
      last_fired_at: '2026-10-16T09:00:00.000Z' }).join(',') === 'fired');
  const captured = deriveStatus({
    ...base, created_at: NOW - 30 * HOUR, updated_at: NOW - 30 * HOUR,
    first_seen_at: NOW - HOUR,
  }, NOW);
  ok('first_seen_at 改名系统已捕获，绝不标已看过',
    captured.some((c) => c.key === 'captured' && c.label === '系统已捕获')
    && !captured.some((c) => /看过/.test(c.label)));
  ok('first_seen_at 的依据明确说明不是用户已读',
    captured.find((c) => c.key === 'captured').title.includes('不代表用户已读'));
}

{
  ok('时间文案按真实天数和截止状态生成',
    whenLabel(0, true) === '今天截止' && whenLabel(1, true) === '明天截止'
    && whenLabel(5, true) === '5 天后截止' && whenLabel(-2, true) === '已逾期 2 天'
    && whenLabel(3, false) === '无截止' && whenLabel(null, true) === '无截止');
  ok('时间跨度文案', spanLabel(30000) === '不到 1 分钟'
    && spanLabel(5 * 60000) === '5 分钟' && spanLabel(3 * HOUR) === '3 小时'
    && spanLabel(2 * 86400000) === '2 天');
  ok('clock 支持毫秒和 ISO，坏值返回空串',
    /^\d{2}-\d{2} \d{2}:\d{2}$/.test(clock(NOW))
    && clock('2026-10-31T00:00:00.000Z').length === 11
    && clock('abc') === '' && clock(0) === '');
  ok('timestampMs 不接受空值和未来伪造以外的坏字符串',
    timestampMs('') === null && timestampMs('not-a-date') === null && timestampMs(NOW) === NOW);
}

{
  const priority = {
    ranked: [
      { id: 'notification:aaa', title: '交 RC 作业', why: '明天内到期', daysLeft: 1, source: 'canvas' },
      { id: 'notification:bbb', title: '复习 MATH', why: '和里程碑有关', daysLeft: 3, source: 'canvas' },
    ],
  };
  const uosOk = {
    ok: true, at: NOW,
    data: { fetched_at: NOW, data: { focus: [{
      title: '做 RC 复盘', why: 'Cairn 里已逾期 6 天', kind: 'task_due',
      source: 'Cairn', external_id: 'cairn:19071da8-12f1',
      due_at: '2026-10-10', days_left: -6, confidence: 'MEDIUM',
      basis: ['来自 Cairn 的只读快照（查询于 2026-10-16T15:03:02+00:00）'],
    }] } },
  };
  const uosNow = readNow(uosOk, priority);
  ok('University OS 有结论时优先使用并标明来源',
    uosNow.ok && uosNow.kind === 'uos' && uosNow.sourceLabel.includes('University OS'));
  ok('依据、置信度和 Cairn 任务引用都保留',
    uosNow.items[0].basis[0].includes('只读快照')
    && uosNow.items[0].confidence === 'MEDIUM' && uosNow.items[0].taskRef === '19071da8-12f1');
  ok('逾期在档位和时间上都清楚',
    uosNow.items[0].kindLabel === '已逾期' && uosNow.items[0].when === '已逾期 6 天');
  ok('与时间重复的理由不浪费第一屏行宽', uosNow.items[0].why === '');

  const fallback = readNow({ ok: false, error: 'Runtime 未连接' }, priority);
  ok('University OS 不可用时退回 Cairn 排序并保留真实错误',
    fallback.ok && fallback.kind === 'cairn' && fallback.note.includes('Runtime 未连接'));
  const none = readNow(null, null);
  ok('两边都不可用时 ok:false 且不造条目', none.ok === false && none.items.length === 0);
}

{
  const state = {
    notifications: [
      { id: 'a', title: '刚来的公告', source: 'connector:webpage', created_at: NOW - HOUR,
        updated_at: NOW - HOUR, first_seen_at: null, last_fired_at: null, is_deleted: 0 },
      { id: 'b', title: '被改过的通知', source: 'connector:canvas', created_at: NOW - 30 * HOUR,
        updated_at: NOW - 2 * HOUR, first_seen_at: null, last_fired_at: null, is_deleted: 0 },
      { id: 'c', title: '老条目', source: 'connector:canvas', created_at: NOW - 90 * HOUR,
        updated_at: NOW - 90 * HOUR, first_seen_at: null, last_fired_at: null, is_deleted: 0 },
    ],
    insights: { tasks: { doneToday: 1, done: 79, total: 232, open: 153, completion: 34 } },
  };
  const changes = readChanges(state, null, NOW);
  ok('新增和更新分别统计', changes.ok && changes.newCount === 1 && changes.updatedCount === 1);
  ok('doneToday 使用服务端值并改名为今天完成',
    changes.doneToday === 1 && !Object.hasOwn(changes, 'progressCount'));
  ok('今天完成明确披露自然日范围',
    changes.doneTodayScope.includes('自然日') && changes.doneTodayScope.includes('不是滚动 24 小时'));
  ok('明细按时间倒序且最多三条', changes.items.length === 2 && changes.items[0].title === '刚来的公告');
  ok('窗口固定为 ' + NEW_WINDOW_HOURS + ' 小时', changes.windowHours === NEW_WINDOW_HOURS);
  ok('通知表缺失是不知道，不是空',
    readChanges({}, null, NOW).ok === false);
  ok('通知表存在但为空是确定的零',
    readChanges({ notifications: [], insights: { tasks: {} } }, null, NOW).ok === true);
  ok('小于更新阈值的抖动不算更新', UPDATE_EPSILON_MS === 60000);
}

{
  const recommended = {
    total: 429,
    counts: { urgent_important: 69, urgent: 11, important: 15, other: 334 },
    items: [
      { id: 'n-a', quadrant: 'urgent_important', quadrant_label: '紧急且重要',
        title: 'lab1 交作业', source: 'canvas', days_left: 1, has_deadline: true, score: 100 },
      { id: 'n-d', quadrant: 'other', quadrant_label: '一般',
        title: '群发通知 1', source: 'email_sjtu', days_left: null, has_deadline: false, score: 5 },
    ],
  };
  const state = { notifications: [{
    id: 'n-a', created_at: NOW - HOUR, updated_at: NOW - HOUR,
    first_seen_at: null, last_fired_at: null, is_deleted: 0,
  }] };
  const other = readOther(recommended, state, NOW);
  ok('items 被截断时分类总数仍取服务端 counts',
    other.needCount === 80 && other.importantCount === 15
    && other.ordinaryCount === 334 && other.total === 429);
  ok('可见行与完整计数分开记录',
    other.visibleCounts.all === 2 && other.visibleCounts.need === 1
    && other.countsComplete === true);
  ok('可见分区保持服务端顺序', other.buckets.need[0].title === 'lab1 交作业');
  ok('通知状态按 id 接回', other.buckets.need[0].chips.some((c) => c.key === 'new'));
  ok('普通来源聚合只统计可见一般条目',
    other.sources[0].name === 'email_sjtu' && other.sources[0].count === 1);
  const noCounts = readOther({ total: 2, items: recommended.items }, state, NOW);
  ok('缺 counts 时只把可见数当可见数，并标记不完整',
    noCounts.countsComplete === false && noCounts.needCount === 1 && noCounts.ordinaryCount === 1);
  ok('推荐接口缺失时 ok:false', readOther(null, state, NOW).ok === false);
}

{
  const state = {
    insights: { tasks: { total: 232, done: 79, open: 153, completion: 34, doneToday: 1, doneWeek: 40 } },
    student_view: { undone: [1, 2, 3] },
  };
  const probe = { ok: false, error: '未知视图：' + COMPLETION_VIEW, hint: '只允许：today_summary / …' };
  const verdicts = readVerdicts(probe);
  ok('不支持的任务监督视图明确标记 available:false',
    verdicts.ok === false && verdicts.available === false && verdicts.reason.includes('未知视图'));
  const progress = readProgress(state, verdicts, {
    label: 'Cairn 任务（只读）', available: true, count: 30, freshness: 'live',
    queriedAt: '2026-10-16T15:03:02+00:00',
  });
  ok('进度直接读服务端 insights 与 student_view',
    progress.done === 79 && progress.total === 232 && progress.completion === 34
    && progress.undoneHomework === 3);
  ok('桥接状态原样透传', progress.bridge.available === true && progress.bridge.count === 30);
  const provided = readVerdicts({
    ok: true, fetched_at: 'x',
    data: { supervision: {
      schema: 'uos.task_supervision.v1',
      data: { by_verdict: { DONE: 4, PARTIAL: 2, BLOCKED: 1, UNKNOWN: 1 }, rows: [] },
    } },
  });
  ok('真实 task_supervision 契约可读四档',
    provided.ok && provided.available && provided.counts.done === 4
    && provided.counts.partial === 2 && provided.counts.blocked === 1
    && provided.counts.unknown === 1);
  ok('缺 insights 时如实报缺', readProgress({}, verdicts, null).ok === false);
  ok('缺 task_sources 时桥接返回 null',
    readBridge({ ok: true, data: { data: {} } }) === null);
}

{
  const vm = buildBand({
    uos: { ok: true, at: NOW, data: { data: {
      focus: [{ title: '目标 A', why: '理由 A', kind: 'task_due', external_id: 'cairn:abc',
        confidence: 'HIGH', basis: ['依据 A'] }],
      task_sources: { external: { label: 'Cairn 任务（只读）', available: true, count: 30,
        freshness: 'live', queried_at: 'x' } },
    } } },
    priority: { ranked: [] },
    recommended: {
      total: 429,
      counts: { urgent_important: 69, urgent: 11, important: 15, other: 334 },
      items: [
        { id: 'n-a', quadrant: 'urgent_important', quadrant_label: '紧急且重要',
          title: 'lab1', source: 'canvas', days_left: 1, has_deadline: true, score: 100 },
        { id: 'n-z', quadrant: 'other', quadrant_label: '一般',
          title: '群发通知', source: 'email_sjtu', days_left: null, has_deadline: false, score: 5 },
      ],
    },
    morning,
    evening,
    state: {
      insights: { tasks: { total: 232, done: 79, open: 153, completion: 34, doneToday: 1 } },
      notifications: [],
    },
    completion: { ok: false, error: '未知视图：task_supervision' },
  }, NOW);
  const html = renderBand(vm, { tab: 'need', basis: null });
  ok('六块编号都在',
    ['1', '2', '3', '4', '5', '6'].every((n) => html.includes('<span class="tp-num">' + n + '</span>')));
  ok('② 使用「今天完成」而不是「进度变化」',
    html.includes('今天完成') && !html.includes('进度变化'));
  ok('② 显示自然日范围', html.includes('统计') && html.includes('自然日'));
  ok('⑤ 页签使用完整 counts',
    html.includes('需要行动 <b>80</b>') && html.includes('重要（不急） <b>15</b>')
    && html.includes('普通信息 <b>334</b>') && html.includes('全部 <b>429</b>'));
  ok('⑤ 说明页签计数与可见行样本的差别', html.includes('页签总数来自服务端 counts'));
  ok('④ 明确 UNKNOWN 不等于未完成',
    html.includes('无法判断 不等于 未完成') && html.includes('未知视图'));
  ok('④ 缺判据时显示破折号，不写成 0 个无法判断',
    html.includes('<b>—</b><span>无法判断</span>'));
  ok('交互控件使用语义 button',
    !html.includes('role="button"') && html.includes('<button type="button" class="tp-more"')
    && html.includes('<button type="button" class="tp-tab'));
  ok('结论和任务入口仍可用',
    html.includes('晚报结论') && html.includes('查看任务 →') && html.includes('data-tp-basis="0"'));
  ok('卡片根仍是 card 的直接结构',
    /<div class="card tp-band" id="today-priority"><div class="tp-inner">/.test(html));

  const evil = renderBand(buildBand({
    uos: { ok: true, data: { data: { focus: [
      { title: '<img src=x onerror=1>', why: '<b>x</b>', external_id: 'cairn:x' },
    ] } } },
    recommended: { total: 1, counts: {
      urgent_important: 1, urgent: 0, important: 0, other: 0,
    }, items: [{ id: 'n', quadrant: 'urgent_important',
      title: '<script>alert(1)</script>', source: 's', days_left: 0, has_deadline: true, score: 1 }] },
    state: {},
  }, NOW), { tab: 'need' });
  ok('第三方字段经过 HTML 转义',
    !evil.includes('<img') && !evil.includes('<script>'));
  ok('完全没数据也不崩', renderBand({}, {}).includes('还没有数据'));
}

{
  const view = { id: 'view-today', children: [] };
  Object.defineProperty(view, 'firstElementChild', { get() { return view.children[0] || null; } });
  view.insertBefore = (node, ref) => {
    const i = ref ? view.children.indexOf(ref) : view.children.length;
    view.children.splice(i < 0 ? view.children.length : i, 0, node);
  };
  const box = { parentNode: view };
  view.children.push({ id: 'other' }, box);
  ok('今日优先会移到第一段', keepFirst(box) === true && view.children[0] === box);
  ok('已经在第一段时幂等', keepFirst(box) === false);
  ok('别的视图不重排',
    keepFirst({ parentNode: { id: 'view-tasks', firstElementChild: null } }) === false);
  ok('无父节点安全', keepFirst({}) === false);
  ok('Node 环境打开简报安全返回 false', openBrief({}, 'morning') === false);
}

{
  const mods = scanModules(join(ROOT, 'modules'));
  const mine = mods.find((m) => m.id === 'today-priority');
  ok('真实模块加载器能发现今日优先且无错误',
    !!mine && !mine.error, JSON.stringify(mine && mine.error));
  ok('模块声明为 today gadget',
    !!mine && mine.kind === 'gadget' && mine.mount_into === 'today'
    && mine.entry.view === 'view.js');
  ok('模块声明无写入', !!mine && mine.data.writes.length === 0
    && mine.permissions.length === 0);

  const src = readFileSync(join(ROOT, 'modules', 'today-priority', 'view.js'), 'utf8');
  ok('唯一 POST 是只读能力 invoke',
    (src.match(/requestWithTimeout\([^\\n]*'POST'/g) || []).length === 1
    && src.includes("/api/capabilities/invoke"));
  ok('不碰任务、通知或日历写接口',
    !/api\('(PUT|DELETE|PATCH)'/.test(src)
    && !/api\('POST', '\/api\/(tasks|notifications|events|plan)/.test(src));
  ok('从真实 ctx.DB 读取 state',
    src.includes('state: (ctx && ctx.DB)')
    && src.includes('insights.tasks'));
  ok('模块 import 时接管第一屏结论',
    src.includes('window.__todayPriorityBand = true'));

  const uos = readFileSync(join(ROOT, 'public', 'uos-assistant.js'), 'utf8');
  ok('assistant 发布同一份结论到 window 与事件',
    uos.includes('window.__uosConclusion = payload')
    && uos.includes("CustomEvent('cairn:uos-conclusion'"));
  ok('有 Gadget 时不显示浮层，无 Gadget 时保留浮层',
    uos.includes('__todayPriorityBand') && uos.includes('showFloating'));
  ok('原有助理折叠偏好保留',
    uos.includes("planner-assistant-folded") && uos.includes('localStorage.setItem(FOLD_KEY'));
}

{
  let spawned = 0;
  const result = await uosQuery(
    { view: 'definitely_unsupported_view' },
    {
      runtime: { python: 'python', runPy: 'run.py', flags: ['-X', 'utf8'], missing: [] },
      spawnImpl: () => { spawned += 1; throw new Error('must not spawn'); },
      now: () => '2026-10-31T00:00:00.000Z',
    },
  );
  ok('不支持的视图在 spawn 前 fail closed',
    result.ok === false && result.os_available === false
    && result.error.includes('未知视图') && spawned === 0);
}

{
  ok('firstList 取第一个非空数组', firstList({ items: [], focus: [1] }, ['items', 'focus']).length === 1);
  ok('通知索引跳过坏行', Object.keys(indexNotifications([{ id: 'a' }, { id: 'b' }, null])).length === 2);
}

console.log(failures === 0 ? 'today-priority.test: PASS' : 'today-priority.test: FAIL (' + failures + ')');
process.exit(failures === 0 ? 0 : 1);
