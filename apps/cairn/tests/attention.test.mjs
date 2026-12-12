// attention.test.mjs —— Display Layer 2.0 只读注意力投影的单测（2026-10-21）
//
//   node tests/attention.test.mjs
//
// 覆盖：档位映射、通知生命周期、同族替代、无日期生命周期、空闲时段计算，
// 以及 buildAttention() 的整体契约（只读、NOW 只收 P0/P1、全天/无日期不进时间网格、
// 归档项移出活动面、计数自洽）。
import {
  buildAttention, taskAttention, notificationLifecycle, markSuperseded,
  undatedState, findFreeSlot, originOfEvent, QUADRANT_TIER, ATTENTION_SCHEMA,
} from '../lib/attention.mjs';

let failures = 0;
const ok = (label, cond, detail = '') => {
  if (cond) { /* console.log('  PASS ' + label); */ }
  else { failures += 1; console.log('  FAIL ' + label + (detail ? ' -- ' + detail : '')); }
};
const eq = (label, a, b, detail = '') => ok(label, JSON.stringify(a) === JSON.stringify(b), detail || ('got ' + JSON.stringify(a) + ' want ' + JSON.stringify(b)));

const DAY = 86400000;
const NOW = new Date(2026, 9, 21, 9, 30, 0, 0).getTime();   // 2026-10-21 09:30 本地（周三）
const KEY = '2026-10-21';
const at = (offsetDays, h = 0, m = 0) => new Date(2026, 9, 21 + offsetDays, h, m, 0, 0).getTime();
const isoDay = (offsetDays) => { const d = new Date(2026, 9, 21 + offsetDays); const p = (n) => String(n).padStart(2, '0'); return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()); };

console.log('attention.test.mjs');

// ---------------- 1 · 任务档位 ----------------
{
  const overdueHigh = taskAttention({ id: 'a', title: 'x', due_at: isoDay(-3), priority: 0, status: 'todo' }, NOW, KEY);
  eq('逾期 + 最高优先级 → P0', overdueHigh.tier, 'p0');
  ok('逾期理由带天数', overdueHigh.reasons.some((r) => r.code === 'overdue' && r.label.includes('3')), JSON.stringify(overdueHigh.reasons));

  const overdueLow = taskAttention({ id: 'b', due_at: isoDay(-1), priority: 2, status: 'todo' }, NOW, KEY);
  eq('逾期 + 普通优先级 → P1', overdueLow.tier, 'p1');

  const todayHigh = taskAttention({ id: 'c', due_at: isoDay(0), priority: 1, status: 'todo' }, NOW, KEY);
  eq('今天截止 + 高优先级 → P1', todayHigh.tier, 'p1');

  const todayLow = taskAttention({ id: 'd', due_at: isoDay(0), priority: 2, status: 'todo' }, NOW, KEY);
  eq('今天截止 + 普通优先级 → P2', todayLow.tier, 'p2');

  const later = taskAttention({ id: 'e', due_at: isoDay(6), priority: 0, status: 'todo' }, NOW, KEY);
  ok('更远的日期不进 NOW（P2/P3）', later.tier === 'p2' || later.tier === 'p3', later.tier);

  ok('已完成的任务不占注意力', taskAttention({ id: 'f', due_at: isoDay(-2), status: 'done' }, NOW, KEY) === null);
  ok('无日期的任务不进档位（走 undated 段）', taskAttention({ id: 'g', due_at: null, status: 'todo' }, NOW, KEY) === null);
  ok('带时刻的截止会标注 has_time', taskAttention({ id: 'h', due_at: KEY + 'T20:00', status: 'todo' }, NOW, KEY).has_time === true);
}

// ---------------- 2 · 通知生命周期 ----------------
{
  const row = (o) => ({ id: 'n1', title: 't', source: 'connector:canvas', trigger_at: new Date(NOW - 2 * 3600000).toISOString(), enabled: 1, is_deleted: 0, created_at: NOW - 2 * 3600000, ...o });
  const ann = (o) => ({ has_deadline: true, days_left: 5, quadrant: 'other', ...o });
  eq('2 小时前收到 → ACTIVE', notificationLifecycle(row({}), ann({}), NOW).lifecycle, 'ACTIVE');
  eq('未来触发 → SCHEDULED', notificationLifecycle(row({ trigger_at: new Date(NOW + DAY).toISOString() }), ann({}), NOW).lifecycle, 'SCHEDULED');
  eq('没有真实截止（补录型）→ WAITING', notificationLifecycle(row({}), ann({ has_deadline: false }), NOW).lifecycle, 'WAITING');
  eq('旧的、截止还很远 → RESOLVED（移出活动面，但不删）', notificationLifecycle(row({ trigger_at: new Date(NOW - 5 * DAY).toISOString() }), ann({ days_left: 9 }), NOW).lifecycle, 'RESOLVED');
  eq('旧的、但真实截止就在明天 → ACTIVE', notificationLifecycle(row({ trigger_at: new Date(NOW - 5 * DAY).toISOString() }), ann({ days_left: 1 }), NOW).lifecycle, 'ACTIVE');
  eq('is_deleted=1 → ARCHIVED', notificationLifecycle(row({ is_deleted: 1 }), ann({}), NOW).lifecycle, 'ARCHIVED');
  ok('生命周期每档都带 reasons', ['ACTIVE', 'SCHEDULED', 'WAITING', 'RESOLVED', 'ARCHIVED']
    .every((lc) => {
      const r = notificationLifecycle(row({ is_deleted: lc === 'ARCHIVED' ? 1 : 0 }), ann({ has_deadline: lc !== 'WAITING', days_left: lc === 'ACTIVE' ? 1 : 9 }), NOW);
      return r.reasons.length > 0;
    }));
  eq('四象限 → 档位映射是显式的', QUADRANT_TIER, { urgent_important: 'p0', urgent: 'p1', important: 'p2', other: 'p3' });
}

// ---------------- 3 · 同族替代（superseded） ----------------
{
  const rows = [
    { id: 'a', source: 'daily', external_id: 'daily:2026-10-10', title: '每日开工', trigger_at: '2026-10-10T10:00', is_deleted: 0 },
    { id: 'b', source: 'daily', external_id: 'daily:2026-10-12', title: '每日开工', trigger_at: '2026-10-12T10:00', is_deleted: 0 },
    { id: 'c', source: 'app', external_id: 'x', title: '别的', trigger_at: '2026-10-12T10:00', is_deleted: 0 },
  ];
  const sup = markSuperseded(rows);
  eq('旧日报被新日报替代', sup.get('a'), 'b');
  ok('最新的那条不被替代', !sup.has('b'));
  ok('不同族不互相替代', !sup.has('c'));
}

// ---------------- 4 · 无日期生命周期 ----------------
{
  const mk = (days) => ({ id: 'u', title: 'x', created_at: NOW - days * DAY, status: 'todo', due_at: null });
  eq('刚进来 1 天 → triage', undatedState(mk(1), NOW).state, 'triage');
  eq('7 天没日期 → needs_decision', undatedState(mk(7), NOW).state, 'needs_decision');
  eq('20 天没日期 → stale', undatedState(mk(20), NOW).state, 'stale');
  ok('每档都带理由', ['triage', 'needs_decision', 'stale'].every((s, i) => undatedState(mk([1, 7, 20][i]), NOW).reasons.length > 0));
}

// ---------------- 5 · 空闲时段 ----------------
{
  const blocks = [{ start: '2026-10-21T09:00', end: '2026-10-21T12:00' }, { start: '2026-10-21T13:00', end: '2026-10-21T15:00' }];
  const slot = findFreeSlot(blocks, NOW, { durationMin: 60, horizonHours: 72 });
  ok('跳过占用时段，返回一个 60 分钟空档', slot && (slot.end_ms - slot.start_ms) === 60 * 60000, JSON.stringify(slot));
  const clash = slot && blocks.some((b) => {
    const s = new Date(b.start).getTime(); const e = new Date(b.end).getTime();
    return s < slot.end_ms && slot.start_ms < e;
  });
  ok('返回的空档不和已排的块重叠', !clash);
  const full = [];
  for (let d = 0; d < 4; d += 1) for (let h = 9; h < 22; h += 1) full.push({ start: KEY.replace(/\d+$/, String(21 + d)) + 'T' + String(h).padStart(2, '0') + ':00', end: KEY.replace(/\d+$/, String(21 + d)) + 'T' + String(h + 1).padStart(2, '0') + ':00' });
  ok('72 小时全排满时如实返回 null（不编时间）', findFreeSlot(full, NOW, { durationMin: 60, horizonHours: 72 }) === null);
}

// ---------------- 6 · 日程块来源语义 ----------------
{
  eq('app 来源 → 已确认', originOfEvent({ source: 'app' }).origin, 'confirmed');
  eq('canvas 来源 → 外部导入', originOfEvent({ source: 'canvas:97780' }).origin, 'external');
  eq('codex 写入 → 系统推断', originOfEvent({ source: 'codex-2026-10-21-sick-day' }).origin, 'inferred');
}

// ---------------- 7 · buildAttention 整体契约（假 store，纯只读） ----------------
{
  const writes = [];
  const tasks = [
    { id: 't1', title: '逾期重要任务', due_at: isoDay(-2), priority: 1, status: 'todo', created_at: NOW - 9 * DAY, source: 'app' },
    { id: 't2', title: '无日期任务', due_at: null, priority: 2, status: 'todo', created_at: NOW - 20 * DAY, source: 'connector:email_sjtu' },
    { id: 't3', title: '今天的任务', due_at: KEY + 'T14:00', priority: 2, status: 'todo', created_at: NOW - DAY, source: 'app' },
    { id: 't4', title: '已完成', due_at: isoDay(-1), priority: 0, status: 'done', created_at: NOW - 3 * DAY },
    { id: 't5', title: '以后的任务', due_at: isoDay(9), priority: 2, status: 'todo', created_at: NOW - DAY },
  ];
  const events = [
    { id: 'e1', title: '已确认日程', start_at: KEY + 'T10:00', end_at: KEY + 'T11:00', all_day: 0, source: 'app' },
    { id: 'e2', title: '系统排的日程', start_at: KEY + 'T10:30', end_at: KEY + 'T11:30', all_day: 0, source: 'codex-x' },
    { id: 'e3', title: '全天事件', start_at: KEY + 'T00:00', end_at: KEY + 'T00:00', all_day: 1, source: 'app' },
  ];
  const notifications = [
    { id: 'n1', title: '新通知', message: 'm', source: 'connector:canvas', trigger_at: new Date(NOW - DAY).toISOString(), enabled: 1, is_deleted: 0, created_at: NOW - DAY, priority: 0 },
    { id: 'n2', title: '旧通知', message: 'm', source: 'connector:canvas', trigger_at: new Date(NOW - 30 * DAY).toISOString(), enabled: 1, is_deleted: 0, created_at: NOW - 30 * DAY },
    { id: 'n3', title: '已归档通知', message: 'm', source: 'connector:canvas', trigger_at: new Date(NOW - DAY).toISOString(), enabled: 1, is_deleted: 1, created_at: NOW - DAY },
  ];
  const store = {
    listTasks: () => tasks,
    listEvents: () => events,
    listNotifications: () => notifications,
    listCourses: () => [],
    listAcademic: () => [],
    listConnectors: () => [{ source: 'canvas', status: 'ok', last_sync: NOW - 3600000 }],
    listPending: () => [{ id: 'p1', title: '待确认 A' }, { id: 'p2', title: '待确认 B' }],
    listDecisions: () => [],
    createTask: (...a) => writes.push(['createTask', a]),
    updateTask: (...a) => writes.push(['updateTask', a]),
    deleteTask: (...a) => writes.push(['deleteTask', a]),
    createNotification: (...a) => writes.push(['createNotification', a]),
    updateNotification: (...a) => writes.push(['updateNotification', a]),
    deleteNotification: (...a) => writes.push(['deleteNotification', a]),
  };
  const p = buildAttention({ store, now: NOW });
  eq('schema 正确', p.schema, ATTENTION_SCHEMA);
  ok('buildAttention 全程没有调用任何写方法（只读投影）', writes.length === 0, JSON.stringify(writes));

  ok('NOW 只收 P0/P1', p.now.items.every((i) => i.tier === 'p0' || i.tier === 'p1'));
  ok('NOW 里没有已完成任务', !p.now.items.some((i) => i.title === '已完成'));
  ok('NOW 里没有无日期任务（那是 undated 段）', !p.now.items.some((i) => i.title === '无日期任务'));
  ok('逾期任务在 NOW 里', p.now.items.some((i) => i.title === '逾期重要任务'));
  ok('待批准动作聚合成一条', p.now.items.filter((i) => i.ref_kind === 'approval').length === 1);
  eq('待批准条目的 count 是真实条数', p.now.items.find((i) => i.ref_kind === 'approval').meta.count, 2);

  ok('全天事件不进时间网格', !p.today.blocks.some((b) => b.ref_id === 'e3'));
  ok('全天事件进 all_day 段', p.today.all_day.some((b) => b.ref_id === 'e3'));
  ok('无日期任务不在时间网格里', !p.today.blocks.some((b) => b.ref_id === 't2'));
  ok('带时刻的任务进网格且标为 inferred', p.today.blocks.some((b) => b.ref_id === 't3' && b.origin === 'inferred'));
  ok('app 事件标 confirmed', p.today.blocks.some((b) => b.ref_id === 'e1' && b.origin === 'confirmed'));
  ok('codex 事件标 inferred', p.today.blocks.some((b) => b.ref_id === 'e2' && b.origin === 'inferred'));
  ok('重叠的两块都被标记 conflict', p.today.blocks.filter((b) => b.conflict).length >= 2 && p.today.conflicts.length >= 1);
  ok('冲突条目出现在 NOW 里', p.now.items.some((i) => i.ref_kind === 'conflict'));

  eq('已归档通知计入 ARCHIVED', p.inbox.counts.ARCHIVED, 1);
  ok('已归档通知不在活动面', !p.inbox.items.some((i) => i.id === 'n3' && i.lifecycle !== 'ARCHIVED'));
  ok('inbox.active 只算 ACTIVE', p.inbox.active === p.inbox.counts.ACTIVE);
  ok('inbox.tiers_active 只数 ACTIVE（与 tiers 区分）',
    Object.values(p.inbox.tiers_active).reduce((a, b) => a + b, 0) === p.inbox.counts.ACTIVE);
  // 连接器补录型条目没有真实截止（trigger_at 只是同步时刻）→ 它的正确去向是 WAITING（备查），不是 ACTIVE。
  eq('旧的补录型通知不在活动面（WAITING）', p.inbox.items.find((i) => i.id === 'n2').lifecycle, 'WAITING');

  eq('无日期 20 天 → stale', p.undated.items.find((i) => i.ref_id === 't2').state, 'stale');
  ok('stale 项不给建议时间', p.undated.items.find((i) => i.ref_id === 't2').proposal === null);
  ok('undated.total 只算活动面', p.undated.total === p.undated.items.filter((i) => !i.archived).length);

  eq('顶层 counts 与各段自洽', [p.counts.p0, p.counts.p1], [p.now.tiers.p0, p.now.tiers.p1]);
  // 逾期/今天截止按全部未完成任务算（P2 的今日/逾期任务也要计入 KPI）
  eq('顶层 overdue 计入 P2 逾期任务', p.counts.overdue, 1);
  eq('顶层 due_today 计入 P2 今日任务', p.counts.due_today, 1);
  ok('system 段有来源状态', p.system.sources.length === 1 && p.system.sources[0].state === 'ok');
}

// ---------------- 8 · 用户处置（归档）影响活动面 ----------------
{
  const tasks = [{ id: 'u1', title: '无日期', due_at: null, priority: 2, status: 'todo', created_at: NOW - 30 * DAY }];
  const store = {
    listTasks: () => tasks, listEvents: () => [], listNotifications: () => [],
    listCourses: () => [], listAcademic: () => [], listConnectors: () => [], listPending: () => [],
    listDecisions: () => [{ kind: 'disposition', outcome: 'archived', subject_id: 'u1', at: NOW - DAY, reason: '' }],
  };
  const p = buildAttention({ store, now: NOW });
  eq('处置记录让 undated 项归档', p.undated.items.find((i) => i.ref_id === 'u1').archived, true);
  eq('归档后不在活动面的 total 里', p.undated.total, 0);
  eq('归档计数单独给出', p.undated.counts.archived, 1);
  ok('任务行本身没有被改动（只读）', tasks[0].status === 'todo' && tasks[0].due_at === null);
}

if (failures) { console.log('\nFAILURES: ' + failures); process.exit(1); }
console.log('ALL PASS');
