// attention.mjs —— Display Layer 2.0 的**只读注意力投影**
//
// 它回答一个问题："现在、今天、收件箱里，什么需要我？"
//
// 三条纪律（对应 Goal §10 与用户要求"不得创建第二套引擎"）：
//   1) **只读投影**：不建表、不写任何权威数据、不做完成判定。所有条目都引用
//      已有权威实体（Cairn 的 task/event/notification、University OS 的判据），
//      这里只做"选出来 + 排好 + 解释为什么"。
//   2) **复用既有引擎**：通知的重要性/紧急度直接取 lib/recommended.mjs 的
//      annotateAll（它内部又复用 lib/priority.mjs 的 scoreImportance）；截止时间
//      规则取 lib/duedate.mjs。本文件不引入任何新评分公式。
//   3) **可解释**：每个条目的 tier 与 lifecycle 都带 reasons[]（命中了哪条规则），
//      前端只负责显示，不负责重新判断。
//
// 输出契约：contracts/attention.v1.schema.json
import { annotateAll } from './recommended.mjs';
import { createDecisionLog } from './decision-log.mjs';
import { dueMs, dueDayKey, hasTimeOfDay } from './duedate.mjs';

export const ATTENTION_SCHEMA = 'attention.v1';

const DAY = 86400000;
const MIN = 60000;
const p2 = (n) => String(n).padStart(2, '0');
const TIER_ORDER = { p0: 0, p1: 1, p2: 2, p3: 3 };

const localDateKey = (ms) => {
  const d = new Date(ms);
  return d.getFullYear() + '-' + p2(d.getMonth() + 1) + '-' + p2(d.getDate());
};
const localHM = (ms) => {
  const d = new Date(ms);
  return p2(d.getHours()) + ':' + p2(d.getMinutes());
};
const localDateTime = (ms) => localDateKey(ms) + 'T' + localHM(ms);
const startOfDay = (ms) => { const d = new Date(ms); d.setHours(0, 0, 0, 0); return d.getTime(); };
/** 日历天差（按本地日界算，避免"今天 08:00 起就算逾期"的老坑）。 */
const calendarDaysBetween = (fromKey, toKey) => {
  const a = new Date(fromKey + 'T00:00:00').getTime();
  const b = new Date(toKey + 'T00:00:00').getTime();
  return Math.round((b - a) / DAY);
};
const isDone = (t) => t && (t.status === 'done' || t.status === 'cancelled');
const clip = (s, n) => String(s == null ? '' : s).replace(/\s+/g, ' ').trim().slice(0, n);
const asList = (v) => (Array.isArray(v) ? v : []);
const canvasCanonical = (source, externalId) => {
  const raw = String(source || '').replace(/^connector:/, '');
  const ext = String(externalId || '');
  return /^canvas(?:#\d+)?$/.test(raw) && /^\d+-\d+$/.test(ext)
    ? 'canvas:' + ext : '';
};
const uniq = (rows) => [...new Set((rows || []).filter(Boolean).map(String))];

let uosAttentionCache = { at: 0, value: null };
async function readUosObservations() {
  if (Date.now() - uosAttentionCache.at < 15000 && uosAttentionCache.value) {
    return uosAttentionCache.value;
  }
  try {
    const adapter = await import(new URL('../data/capabilities/uos.read.mjs', import.meta.url));
    const out = await adapter.run({ view: 'attention_inputs', limit: 80 }, {});
    const value = {
      ok: Boolean(out.ok),
      items: out.ok ? asList(out.data && out.data.items) : [],
      available: Boolean(out.os_available),
      error: out.error || '',
      generated_at: out.generated_at || null,
    };
    uosAttentionCache = { at: Date.now(), value };
    return value;
  } catch (e) {
    const value = { ok: false, items: [], available: false,
      error: String((e && e.message) || e), generated_at: null };
    uosAttentionCache = { at: Date.now(), value };
    return value;
  }
}

// ---------------------------------------------------------------------------
// 1 · 档位映射（P0–P3）
// 规则是**显式表**，不是新模型：P0 = 现在就做，P1 = 重要，P2 = 普通，P3 = 背景。
// 通知侧直接沿用 /api/recommended 的四象限（urgent_important / urgent / important / other），
// 任务侧只看 due 与 priority 两个已有字段。改规则 = 改这一张表，别在别处加分支。
// ---------------------------------------------------------------------------
export const QUADRANT_TIER = Object.freeze({
  urgent_important: 'p0',
  urgent: 'p1',
  important: 'p2',
  other: 'p3',
});

/** 一条任务的档位 + 理由。返回 null = 不需要占注意力（已完成 / 无日期）。 */
export function taskAttention(task, nowMs = Date.now(), nowKey = localDateKey(nowMs)) {
  if (!task || isDone(task)) return null;
  if (!task.due_at) return null;                      // 无日期走 undated 段
  const due = dueMs(task.due_at);
  if (due === null) return null;
  const dueKey = dueDayKey(task.due_at);
  const daysLeft = calendarDaysBetween(nowKey, dueKey);
  const priority = Number.isFinite(Number(task.priority)) ? Number(task.priority) : 2;
  const reasons = [];
  let tier;
  if (due < nowMs) {
    tier = priority <= 1 ? 'p0' : 'p1';
    reasons.push({ code: 'overdue', label: '已逾期 ' + Math.abs(daysLeft) + ' 天' });
    if (priority <= 1) reasons.push({ code: 'priority-high', label: '优先级高' });
  } else if (daysLeft === 0) {
    tier = priority <= 1 ? 'p1' : 'p2';
    reasons.push({ code: 'due-today', label: hasTimeOfDay(task.due_at) ? '今天 ' + localHM(due) + ' 截止' : '今天截止' });
  } else if (daysLeft <= 2) {
    tier = priority <= 1 ? 'p1' : 'p2';
    reasons.push({ code: 'due-soon', label: daysLeft + ' 天后截止' });
  } else {
    tier = 'p3';
    reasons.push({ code: 'later', label: daysLeft + ' 天后截止' });
  }
  if (!hasTimeOfDay(task.due_at)) reasons.push({ code: 'no-exact-time', label: '只有日期，没有具体时刻' });
  return {
    tier, days_left: daysLeft, due_at: task.due_at,
    has_time: hasTimeOfDay(task.due_at), priority, reasons,
  };
}

// ---------------------------------------------------------------------------
// 2 · 通知生命周期（ACTIVE / SCHEDULED / WAITING / RESOLVED / ARCHIVED）
// 全部由现有字段推导；不删行。（契约缺口：通知表没有 archived_at / incorporated_into /
// superseded_by，所以这里只能推导，并在 superseded_by 里给出"哪条替代了它"。）
// ---------------------------------------------------------------------------
export const LIFECYCLES = Object.freeze(['ACTIVE', 'SCHEDULED', 'WAITING', 'RESOLVED', 'ARCHIVED']);

/**
 * @param row 通知行（store.listNotifications() 的一项）
 * @param ann recommended.annotate() 的结果（可缺省）
 */
export function notificationLifecycle(row, ann = null, nowMs = Date.now()) {
  const reasons = [];
  if (Number(row.is_deleted) === 1) {
    return { lifecycle: 'ARCHIVED', reasons: [{ code: 'archived', label: '已归档（行仍保留，可恢复）' }] };
  }
  const trigger = row.trigger_at ? new Date(row.trigger_at).getTime() : null;
  const hasDeadline = !ann || ann.has_deadline !== false;
  const daysLeft = ann ? ann.days_left : null;
  const ageH = trigger === null ? null : (nowMs - trigger) / 3600000;

  if (row.enabled !== undefined && Number(row.enabled) === 0) {
    reasons.push({ code: 'disabled', label: '提醒已停用' });
  }
  // 1) 未来才触发 → 已排期，不占"现在"
  if (trigger !== null && trigger > nowMs) {
    reasons.push({ code: 'scheduled', label: '安排在 ' + localDateTime(trigger) });
    return { lifecycle: 'SCHEDULED', reasons };
  }
  // 2) 没有真实截止时间（连接器补录型同步）：不是待办，也没有"过期"这回事 → 可等待 / 备查
  if (!hasDeadline) {
    reasons.push({ code: 'no-deadline', label: '没有真实截止时间（同步补录条目）' });
    return { lifecycle: 'WAITING', reasons };
  }
  // 3) 新鲜 = 48 小时内被发现 → 还在活动注意力面
  if (ageH !== null && ageH <= 48) {
    reasons.push({ code: 'fresh', label: ageH < 24 ? '24 小时内收到' : '48 小时内收到' });
    return { lifecycle: 'ACTIVE', reasons };
  }
  // 4) 信息旧了，但真实截止就在眼前（今天/明天）→ 仍然要行动
  if (daysLeft !== null && daysLeft >= 0 && daysLeft <= 2) {
    reasons.push({ code: 'deadline-now', label: '真实截止在 ' + (daysLeft === 0 ? '今天' : daysLeft + ' 天后') });
    return { lifecycle: 'ACTIVE', reasons };
  }
  // 5) 其余：信息已旧、截止已过或还太远 → 移出活动面，但保留可检索（任务侧另有 NOW 条目负责逾期工作）
  reasons.push({ code: 'info-aged', label: '信息已超过 48 小时，且没有 48 小时内的真实截止' });
  return { lifecycle: 'RESOLVED', reasons };
}

/** 同一族（同来源 + 同日期序号 / 同标题）只保留最新一条在活动面，其余标记 superseded。 */
export function markSuperseded(rows = []) {
  const groups = new Map();
  for (const r of rows) {
    if (Number(r.is_deleted) === 1) continue;
    const src = String(r.source || '');
    const ext = String(r.external_id || '');
    const dated = /^(.*?):(\d{4}-\d{2}-\d{2})$/.exec(ext);
    // DDL 提醒的 external_id 形如 ddl:<任务uuid>:<提前毫秒数>（7 天/3 天/1 天/3 小时/30 分钟…）：
    // 同一个任务的整串提醒是**同一件事的不同版本**，只保留最新一条在活动面，其余标 superseded。
    // 实测（2026-10-21）：不合并时 P0 活动面 11 条里有 5 条是同一批任务的旧版本，注意力被稀释。
    const ddl = /^ddl:([^:]+)(?::\d+)?$/.exec(ext);
    let key = null;
    if (src === 'ddl' && ddl) key = 'ddl|' + ddl[1];
    else if (dated) key = src + '|' + dated[1];
    else if (src === 'daily' || src.startsWith('connector:')) key = src + '|' + clip(r.title, 80);
    if (!key) continue;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(r);
  }
  const supersededBy = new Map();
  for (const [, list] of groups) {
    if (list.length < 2) continue;
    const newest = list.slice().sort((a, b) => {
      const am = a.trigger_at ? new Date(a.trigger_at).getTime() : Number(a.created_at) || 0;
      const bm = b.trigger_at ? new Date(b.trigger_at).getTime() : Number(b.created_at) || 0;
      return bm - am;
    })[0];
    for (const r of list) if (r.id !== newest.id) supersededBy.set(r.id, newest.id);
  }
  return supersededBy;
}

// ---------------------------------------------------------------------------
// 3 · 无日期任务的显式生命周期
// ---------------------------------------------------------------------------
export const UNDATED_STATES = Object.freeze(['triage', 'needs_decision', 'stale']);

/** 按"存在了几天"分档；没有日期 ≠ 永久保留。 */
export function undatedState(task, nowMs = Date.now()) {
  const created = Number(task && task.created_at) || nowMs;
  const ageDays = Math.max(0, Math.floor((nowMs - created) / DAY));
  if (ageDays <= 3) return { state: 'triage', age_days: ageDays, reasons: [{ code: 'fresh', label: '刚进来 ' + ageDays + ' 天，等你判断' }] };
  if (ageDays <= 14) return { state: 'needs_decision', age_days: ageDays, reasons: [{ code: 'undecided', label: '已 ' + ageDays + ' 天没有日期，需要你决定' }] };
  return { state: 'stale', age_days: ageDays, reasons: [{ code: 'stale', label: '已 ' + ageDays + ' 天没有日期（默认移出活动面）' }] };
}

/** 计算"下一个可用的专注时段"：未来 72h、09:00–22:00、避开已排的日程/课程/带时刻任务。 */
export function findFreeSlot(blocks = [], nowMs = Date.now(), opts = {}) {
  const durMin = opts.durationMin || 60;
  const from = opts.fromMs || nowMs;
  const horizon = from + (opts.horizonHours || 72) * 3600000;
  const dayStartH = 9, dayEndH = 22;
  const busy = blocks
    .map((b) => ({ s: new Date(b.start).getTime(), e: new Date(b.end).getTime() }))
    .filter((b) => Number.isFinite(b.s) && Number.isFinite(b.e) && b.e > b.s)
    .sort((a, b) => a.s - b.s);
  const roundToNextQuarter = (ms) => {
    const d = new Date(ms); d.setSeconds(0, 0);
    const add = (15 - (d.getMinutes() % 15)) % 15;
    d.setMinutes(d.getMinutes() + add);
    return d.getTime();
  };
  let cursor = Math.max(roundToNextQuarter(from), Math.ceil(from / MIN) * MIN);
  let guard = 0;
  while (cursor < horizon && guard++ < 400) {
    const d = new Date(cursor);
    const dayBegin = new Date(d.getFullYear(), d.getMonth(), d.getDate(), dayStartH, 0, 0, 0).getTime();
    const dayEnd = new Date(d.getFullYear(), d.getMonth(), d.getDate(), dayEndH, 0, 0, 0).getTime();
    if (cursor < dayBegin) cursor = dayBegin;
    if (cursor >= dayEnd) {
      cursor = new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1, dayStartH, 0, 0, 0).getTime();
      continue;
    }
    const clash = busy.find((b) => b.s < cursor + durMin * MIN && cursor < b.e);
    if (clash) { cursor = roundToNextQuarter(clash.e); continue; }
    return { start_ms: cursor, end_ms: cursor + durMin * MIN };
  }
  return null;
}

// ---------------------------------------------------------------------------
// 4 · 日程块的"来源/权威"语义（confirmed 用户确认 / external 导入 / inferred 系统排的）
// 只用真实字段：event.source / course / task.due_at。
// 【契约缺口】Cairn 没有 schedule_origin 字段，也没有记录"用户是否确认过这个时间"，
// 所以这里只表达"来源"，不声称"用户已确认"。autoAdjustConflicts 改过 due_at 也不留痕。
// ---------------------------------------------------------------------------
export function originOfEvent(ev) {
  const src = String((ev && ev.source) || '');
  if (src === 'app' || src === '') return { origin: 'confirmed', label: '手动日程' };
  if (/^(canvas|ical|caldav|rss|webpage|email|connector)/i.test(src)) return { origin: 'external', label: '导入 · ' + src };
  return { origin: 'inferred', label: 'Agent 写入 · ' + src };
}

function courseWeekNumber(dateKey, terms = []) {
  const term = terms.find((t) => t && t.kind === 'term' && t.start_at)
    || terms.slice().sort((a, b) => String(a.start_at).localeCompare(String(b.start_at)))[0];
  if (!term || !term.start_at) return null;
  const base = new Date(String(term.start_at).slice(0, 10) + 'T00:00:00');
  const monday = (d) => { const r = new Date(d); r.setHours(0, 0, 0, 0); r.setDate(r.getDate() - ((r.getDay() + 6) % 7)); return r; };
  const b = monday(base).getTime();
  const m = monday(new Date(dateKey + 'T00:00:00')).getTime();
  return Math.floor((m - b) / (7 * DAY)) + 1;
}
function courseActiveOn(course, dateKey, terms) {
  if (!course || !course.weeks) return true;
  const wn = courseWeekNumber(dateKey, terms);
  if (wn === null) return true;
  for (const part of String(course.weeks).split(',')) {
    const m = /^(\d+)(?:-(\d+))?$/.exec(part.trim());
    if (!m) continue;
    const s = Number(m[1]);
    const e = m[2] ? Number(m[2]) : s;
    if (wn >= s && wn <= e) return true;
  }
  return false;
}

// ---------------------------------------------------------------------------
// 5 · 主投影
// ---------------------------------------------------------------------------
/**
 * @param {object} args
 * @param {object} args.store  Cairn 的 store（只读调用 listTasks/listEvents/listNotifications/listCourses/listAcademic/listConnectors/listPending）
 * @param {number} [args.now]
 * @param {function} [args.context] () => 规划上下文（与 /api/priority 同源）；缺省也能跑
 */
export function buildAttention({ store, now = Date.now(), context = null,
  observations = [], observationFeed = null } = {}) {
  const nowKey = localDateKey(now);
  const tasks = asList(store.listTasks && store.listTasks());
  const events = asList(store.listEvents && store.listEvents());
  const notifications = asList(store.listNotifications && store.listNotifications());
  const courses = asList(store.listCourses && store.listCourses());
  const academic = asList(store.listAcademic && store.listAcademic());
  const connectors = asList(store.listConnectors && store.listConnectors());
  const pending = asList(store.listPending && store.listPending());
  const connectorRows = asList(store.listConnectorData && store.listConnectorData());
  const canvasRowBySourceTitle = new Map();
  const canvasRowByTaskId = new Map();
  for (const row of connectorRows) {
    if (String(row.kind || '') !== 'task' || Number(row.is_deleted) === 1) continue;
    const key = String(row.source || '') + '\0' + String(row.title || '').trim();
    if (!canvasRowBySourceTitle.has(key)) canvasRowBySourceTitle.set(key, row);
    if (row.linked_task_id && !canvasRowByTaskId.has(String(row.linked_task_id))) {
      canvasRowByTaskId.set(String(row.linked_task_id), row);
    }
  }

  // ---- 5.1 通知：先复用既有引擎标注，再叠生命周期 ----
  const annAll = annotateAll(notifications, typeof context === 'function' ? context() : (context || {}));
  const annById = new Map(annAll.items.map((it) => [String(it.id), it]));
  const supersededBy = markSuperseded(notifications);
  const inboxItems = notifications.map((row) => {
    const ann = annById.get(String(row.id)) || null;
    const lc = notificationLifecycle(row, ann, now);
    const sup = supersededBy.get(row.id) || null;
    const ageH = row.first_seen_at ? (now - Number(row.first_seen_at)) / 3600000
      : row.created_at ? (now - Number(row.created_at)) / 3600000 : null;
    const lifecycle = sup && lc.lifecycle !== 'ARCHIVED' ? 'ARCHIVED' : lc.lifecycle;
    const reasons = lc.reasons.slice();
    if (sup) reasons.push({ code: 'superseded', label: '被同族更新的条目替代（不删，仍可检索）' });
    const canonical = canvasCanonical(row.source, row.external_id);
    return {
      id: row.id,
      canonical_item_id: canonical || null,
      source_refs: ['cairn:notification:' + row.id],
      evidence_refs: [],
      dedup_reason: canonical ? 'same Canvas assignment/course stable id' : '',
      action_required: lifecycle === 'ACTIVE',
      why_now: ann ? clip(ann.why, 300) : '',
      next_action: lifecycle === 'ACTIVE' ? 'open' : null,
      decision_kind: canonical ? 'canvas_assignment' : 'notification',
      last_changed_at: row.updated_at || row.created_at || null,
      tier: ann ? (QUADRANT_TIER[ann.quadrant] || 'p3') : 'p3',
      lifecycle,
      title: clip(row.title, 200),
      message: clip(row.message, 500),
      source: ann ? ann.source : String(row.source || '').replace(/^connector:/, ''),
      source_raw: row.source || '',
      age_hours: ageH === null ? null : Math.round(ageH * 10) / 10,
      created_at: Number(row.created_at) || null,
      trigger_at: row.trigger_at || null,
      has_deadline: ann ? ann.has_deadline !== false : true,
      days_left: ann ? ann.days_left : null,
      quadrant: ann ? ann.quadrant : null,
      quadrant_label: ann ? ann.quadrant_label : null,
      score: ann ? ann.score : null,
      band: ann ? ann.band : null,
      why: ann ? clip(ann.why, 300) : '',
      reasons: (ann ? (ann.reasons || []).map((r) => ({ code: r.rule, label: r.label, delta: r.delta })) : []).concat(reasons),
      superseded_by: sup,
      url: row.url || null,
      enabled: Number(row.enabled) !== 0,
      // 只给真的有写入口的动作：open + archive/restore（软归档 PATCH is_deleted）。
      // 通知没有"稍后"接口，就不假装有（Team B 的缺口 #3）。
      actions: lifecycle === 'ARCHIVED' && !sup ? ['open', 'restore'] : ['open', 'archive'],
    };
  });
  const lcCounts = { ACTIVE: 0, SCHEDULED: 0, WAITING: 0, RESOLVED: 0, ARCHIVED: 0 };
  const inboxTiers = { p0: 0, p1: 0, p2: 0, p3: 0 };      // ACTIVE + SCHEDULED（"今天要发生"）
  const inboxTiersActive = { p0: 0, p1: 0, p2: 0, p3: 0 }; // 只数 ACTIVE（"现在需要你"）
  for (const it of inboxItems) {
    if (lcCounts[it.lifecycle] !== undefined) lcCounts[it.lifecycle] += 1;
    if (it.lifecycle === 'ACTIVE' || it.lifecycle === 'SCHEDULED') inboxTiers[it.tier] += 1;
    if (it.lifecycle === 'ACTIVE') inboxTiersActive[it.tier] += 1;
  }
  inboxItems.sort((a, b) => (TIER_ORDER[a.tier] - TIER_ORDER[b.tier])
    || ((b.score || 0) - (a.score || 0))
    || String(b.trigger_at || '').localeCompare(String(a.trigger_at || '')));
  // 活动注意力面只算 ACTIVE（现在需要你）；SCHEDULED / WAITING 是可等待，单独给计数。
  const activeInbox = inboxItems.filter((it) => it.lifecycle === 'ACTIVE');
  const waitingInbox = inboxItems.filter((it) => it.lifecycle === 'WAITING' || it.lifecycle === 'SCHEDULED');

  // ---- 5.2 任务 NOW 段 ----
  const nowTasks = [];
  for (const t of tasks) {
    const att = taskAttention(t, now, nowKey);
    if (!att) continue;
    if (att.tier !== 'p0' && att.tier !== 'p1') continue;
    const connectorSource = String(t.source || '').replace(/^connector:/, '');
    const canvasRow = canvasRowByTaskId.get(String(t.id))
      || canvasRowBySourceTitle.get(connectorSource + '\0' + String(t.title || '').trim());
    const canonical = canvasCanonical(connectorSource, canvasRow && canvasRow.external_id);
    nowTasks.push({
      id: 'task:' + t.id, ref_kind: 'task', ref_id: t.id,
      canonical_item_id: canonical || null,
      related_task_ref: canonical ? 'cairn:task:' + t.id : null,
      source_refs: ['cairn:task:' + t.id],
      evidence_refs: [],
      dedup_reason: canonical
        ? 'task title/source exactly matched one Canvas connector row' : '',
      action_required: true,
      why_now: att.reasons.map((r) => r.label).join(' · '),
      next_action: 'open_task',
      decision_kind: canonical ? 'canvas_assignment' : 'task_due',
      last_changed_at: Number(t.updated_at) || Number(t.created_at) || null,
      tier: att.tier, title: clip(t.title, 200),
      subtitle: att.days_left < 0 ? '逾期 ' + Math.abs(att.days_left) + ' 天' : (att.days_left === 0 ? '今天截止' : att.days_left + ' 天后截止'),
      why: att.reasons.map((r) => r.label).join(' · '),
      reasons: att.reasons,
      due_at: t.due_at, days_left: att.days_left,
      source: t.source || 'app', authority: 'cairn',
      confidence: null,
      actions: ['open_task', 'schedule', 'defer'],
      meta: { priority: att.priority, status: t.status, has_time: att.has_time, created_at: Number(t.created_at) || null },
    });
  }

  // ---- 5.3 今日日程块（时间网格用；全天/无日期不进网格） ----
  const dayBlocks = [];
  const allDay = [];
  const pushBlock = (b) => {
    if (!b) return;
    if (b.all_day) { allDay.push(b); return; }
    dayBlocks.push(b);
  };
  for (const ev of events) {
    if (dueDayKey(String(ev.start_at || '').slice(0, 10)) !== nowKey && localDateKey(new Date(ev.start_at).getTime()) !== nowKey) {
      if (localDateKey(new Date(ev.start_at).getTime()) !== nowKey) continue;
    }
    const s = new Date(ev.start_at).getTime();
    if (!Number.isFinite(s)) continue;
    const e = ev.end_at ? new Date(ev.end_at).getTime() : s + 3600000;
    const o = originOfEvent(ev);
    pushBlock({
      id: 'event:' + ev.id, ref_kind: 'event', ref_id: ev.id, title: clip(ev.title, 200),
      start: localDateTime(s), end: localDateTime(e), start_min: new Date(s).getHours() * 60 + new Date(s).getMinutes(),
      end_min: new Date(e).getHours() * 60 + new Date(e).getMinutes(),
      all_day: Boolean(ev.all_day), origin: o.origin, origin_label: o.label,
      color: ev.color || null, source: ev.source || 'app', authority: 'cairn',
      confidence: o.origin === 'inferred' ? 'MEDIUM' : 'HIGH', conflict: false,
    });
  }
  for (const c of courses) {
    if (Number(c.weekday) !== (new Date(nowKey + 'T00:00:00').getDay() + 6) % 7 + 1) continue;
    if (!courseActiveOn(c, nowKey, academic)) continue;
    const [sh, sm] = String(c.start_at || '0:0').split(':').map(Number);
    const [eh, em] = String(c.end_at || '0:0').split(':').map(Number);
    dayBlocks.push({
      id: 'course:' + c.id, ref_kind: 'course', ref_id: c.id, title: clip(c.course || c.title, 200),
      start: nowKey + 'T' + p2(sh) + ':' + p2(sm), end: nowKey + 'T' + p2(eh) + ':' + p2(em),
      start_min: sh * 60 + sm, end_min: eh * 60 + em, all_day: false,
      origin: 'external', origin_label: '课表', color: c.color || null, source: 'course', authority: 'cairn',
      confidence: 'HIGH', conflict: false,
    });
  }
  for (const t of tasks) {
    if (isDone(t) || !t.due_at || !hasTimeOfDay(t.due_at)) continue;
    const s = new Date(t.due_at).getTime();
    if (!Number.isFinite(s) || localDateKey(s) !== nowKey) continue;
    dayBlocks.push({
      id: 'task:' + t.id, ref_kind: 'task', ref_id: t.id, title: clip(t.title, 200),
      start: localDateTime(s), end: localDateTime(s + 60 * MIN), start_min: new Date(s).getHours() * 60 + new Date(s).getMinutes(),
      end_min: new Date(s + 60 * MIN).getHours() * 60 + new Date(s + 60 * MIN).getMinutes(), all_day: false,
      origin: 'inferred', origin_label: '系统排的时间', color: '#ffd166', source: t.source || 'app', authority: 'cairn',
      confidence: 'LOW', conflict: false,
    });
  }
  dayBlocks.sort((a, b) => a.start_min - b.start_min);
  // 冲突检测：只用块的几何，不改任何数据
  const conflicts = [];
  for (let i = 0; i < dayBlocks.length; i += 1) {
    for (let j = i + 1; j < dayBlocks.length; j += 1) {
      const a = dayBlocks[i]; const b = dayBlocks[j];
      if (a.start_min < b.end_min && b.start_min < a.end_min) {
        a.conflict = true; b.conflict = true;
        conflicts.push({ id: a.id + '|' + b.id, a: a.title, b: b.title, start_min: Math.max(a.start_min, b.start_min), end_min: Math.min(a.end_min, b.end_min) });
      }
    }
  }
  const timedMinutes = dayBlocks.reduce((n, b) => n + Math.max(0, b.end_min - b.start_min), 0);

  // ---- 5.4 NOW 段合成（任务 + 冲突 + P0/P1 通知 + 待批准动作） ----
  const nowItems = nowTasks.slice();
  if (conflicts.length) {
    nowItems.push({
      id: 'conflict:' + nowKey, ref_kind: 'conflict', ref_id: nowKey,
      tier: 'p1', title: '今日 ' + conflicts.length + ' 处时间冲突',
      subtitle: '固定日程未自动移动',
      why: conflicts.slice(0, 3).map((c) => '「' + c.a + '」×「' + c.b + '」').join(' · '),
      reasons: conflicts.slice(0, 6).map((c) => ({ code: 'overlap', label: c.a + ' × ' + c.b })),
      due_at: nowKey, days_left: 0, source: 'app', authority: 'cairn', confidence: 'HIGH',
      actions: ['open_calendar'], meta: { count: conflicts.length },
    });
  }
  // 待批准的动作：聚合成一条结论，而不是把 5 封待确认邮件当成 5 张 P1 卡（注意力预算有限）。
  if (pending.length) {
    const samples = pending.slice(0, 3).map((p) => clip(p.title || p.kind || '未命名', 40)).filter(Boolean);
    nowItems.push({
      id: 'approval:queue', ref_kind: 'approval', ref_id: null,
      tier: 'p1', title: pending.length + ' 条外部信息等你确认',
      subtitle: '连接器收进来的，还没决定要不要变成任务',
      why: samples.length ? '例如：' + samples.join('、') + (pending.length > samples.length ? ' …' : '') : '等你确认来源条目',
      reasons: pending.slice(0, 6).map((p) => ({ code: 'approval', label: clip(p.title || p.kind || '待确认', 60) })),
      due_at: null, days_left: null, source: 'app', authority: 'cairn', confidence: 'HIGH',
      actions: ['open_pending'], meta: { count: pending.length, samples },
    });
  }
  const hotNotifs = activeInbox.filter((it) => it.tier === 'p0' || it.tier === 'p1').slice(0, 5);
  for (const n of hotNotifs) {
    nowItems.push({
      id: 'notification:' + n.id, ref_kind: 'notification', ref_id: n.id,
      canonical_item_id: n.canonical_item_id || null,
      related_task_ref: null,
      source_refs: n.source_refs || ['cairn:notification:' + n.id],
      evidence_refs: n.evidence_refs || [],
      dedup_reason: n.dedup_reason || '',
      action_required: true,
      why_now: n.why_now || n.why || n.message,
      next_action: 'open_notification',
      decision_kind: n.decision_kind || 'notification',
      last_changed_at: n.last_changed_at || n.trigger_at,
      tier: n.tier, title: n.title, subtitle: n.source + (n.age_hours !== null ? ' · ' + Math.round(n.age_hours) + ' 小时前' : ''),
      why: n.why || n.message, reasons: n.reasons.slice(0, 6),
      due_at: n.trigger_at, days_left: n.days_left, source: n.source, authority: 'cairn',
      confidence: null, actions: ['open_notification', 'archive'],
      meta: { quadrant: n.quadrant, score: n.score },
    });
  }
  // UOS observations are evidence-derived. They can enrich the matching Cairn
  // task/notification, but never create a second card for the same canonical id.
  const observationItems = [];
  for (const obs of asList(observations)) {
    const canonical = String(obs.canonical_item_id || '');
    const advisory = String(obs.status || '') !== 'RESOLVED' && (
      obs.relevance_role === 'advisory'
      || obs.cairn_review_status === 'PENDING'
      || obs.cairn_review_status === 'LEGACY_ADVISORY_ARCHIVED');
    const open = advisory || ['ACTIVE', 'ACKNOWLEDGED', 'ACTIONABLE', 'SCHEDULED'].includes(
      String(obs.status || ''));
    const current = canonical ? nowItems.find((it) => it.canonical_item_id === canonical) : null;
    const sourceRef = 'uos:observation:' + String(obs.id || '');
    const evidenceRefs = asList(obs.evidence_refs).map((id) => 'uos:evidence:' + id);
    if (current) {
      current.source_refs = uniq([...(current.source_refs || []), sourceRef]);
      current.evidence_refs = uniq([...(current.evidence_refs || []), ...evidenceRefs]);
      current.last_changed_at = obs.last_changed_at || obs.observed_at || current.last_changed_at;
      current.confidence = obs.confidence || current.confidence;
      current.related_task_ref = current.related_task_ref || obs.related_task_ref || null;
      current.observation_ref = obs.id || null;
      current.source_status = obs.submit_state || null;
      current.decision_kind = obs.status === 'RESOLVED'
        ? 'source_resolved' : (current.decision_kind || obs.decision_kind || 'observation');
      current.next_action = obs.status === 'RESOLVED'
        ? 'review_task_completion' : (current.next_action || 'review_observation');
      if (obs.status === 'RESOLVED') {
        current.why = (current.why || '') + ' · Canvas 来源已标记为 '
          + clip(obs.submit_state || 'resolved', 30) + '；任务完成仍由判据决定';
      }
      if (obs.related_task_ref && !current.related_task_ref) {
        current.related_task_ref = obs.related_task_ref;
      }
      continue;
    }
    if (!open) continue;
    const deadline = obs.possible_deadline || {};
    const dueKey = String(deadline.date || '').slice(0, 10);
    const days = dueKey ? calendarDaysBetween(nowKey, dueKey) : null;
    const tier = days !== null && days <= 2 ? 'p1' : 'p2';
    const item = {
      id: 'observation:' + String(obs.id || canonical),
      ref_kind: 'observation',
      ref_id: obs.id || null,
      canonical_item_id: canonical || null,
      related_task_ref: obs.related_task_ref || null,
      source_refs: [sourceRef],
      evidence_refs: evidenceRefs,
      dedup_reason: canonical ? 'same canonical source item' : '',
      action_required: Boolean(obs.action_required),
      why_now: clip((obs.relevance && (obs.relevance.reasons || []).join(' · '))
        || obs.summary, 300),
      next_action: obs.possible_task ? 'review_observation_candidate' : 'review_observation',
      decision_kind: obs.decision_kind || 'observation',
      last_changed_at: obs.last_changed_at || obs.observed_at || null,
      tier,
      title: clip(obs.summary || '世界观察', 200),
      subtitle: clip(obs.change_type || obs.source || '', 80),
      why: clip(obs.summary || '', 300),
      reasons: [{ code: obs.change_type || 'observation',
        label: clip(obs.summary || obs.decision_kind || 'observation', 120) }],
      due_at: dueKey || null,
      days_left: days,
      source: obs.source || 'University OS',
      authority: 'uos',
      confidence: obs.confidence || null,
      actions: ['review_observation'],
      meta: {
        status: obs.status,
        submit_state: obs.submit_state || null,
        relevance_role: obs.relevance_role || 'advisory',
        cognitive_assessment_owner: obs.cognitive_assessment_owner || 'Cairn',
        cairn_review_status: obs.cairn_review_status || null,
      },
    };
    observationItems.push(item);
    if (tier === 'p0' || tier === 'p1') nowItems.push(item);
  }

  // Deterministic canonical merge: task is primary, then notification, then
  // observation. Only an equal stable source id qualifies; title similarity does not.
  const rank = { task: 0, notification: 1, observation: 2 };
  const canonicalGroups = new Map();
  for (const item of nowItems) {
    if (!item.canonical_item_id) continue;
    if (!canonicalGroups.has(item.canonical_item_id)) canonicalGroups.set(item.canonical_item_id, []);
    canonicalGroups.get(item.canonical_item_id).push(item);
  }
  const drop = new Set();
  for (const [canonical, group] of canonicalGroups) {
    if (group.length < 2) continue;
    const ordered = group.slice().sort((a, b) =>
      (rank[a.ref_kind] ?? 9) - (rank[b.ref_kind] ?? 9));
    const primary = ordered[0];
    for (const extra of ordered.slice(1)) {
      primary.source_refs = uniq([...(primary.source_refs || []), ...(extra.source_refs || [])]);
      primary.evidence_refs = uniq([...(primary.evidence_refs || []), ...(extra.evidence_refs || [])]);
      primary.reasons = uniq([...(primary.reasons || []).map((r) => r.label),
        ...(extra.reasons || []).map((r) => r.label)])
        .map((label) => ({ code: 'merged', label }));
      primary.related_task_ref = primary.related_task_ref || extra.related_task_ref || null;
      primary.last_changed_at = primary.last_changed_at || extra.last_changed_at || null;
      primary.meta = {
        ...(primary.meta || {}),
        notification_refs: uniq([
          ...((primary.meta || {}).notification_refs || []),
          ...(extra.ref_kind === 'notification' ? [extra.ref_id] : []),
        ]),
      };
      drop.add(extra);
    }
    primary.dedup_reason = 'same canonical Canvas assignment id (' + canonical
      + '); task kept primary, notification/observation attached';
  }
  const dedupedNowItems = nowItems.filter((it) => !drop.has(it));
  nowItems.length = 0;
  nowItems.push(...dedupedNowItems);
  nowItems.sort((a, b) => (TIER_ORDER[a.tier] - TIER_ORDER[b.tier]) || String(a.due_at || '').localeCompare(String(b.due_at || '')));
  const nowTiers = { p0: 0, p1: 0, p2: 0, p3: 0 };
  for (const it of nowItems) nowTiers[it.tier] += 1;
  const nowTotalAttention = nowItems.filter((it) => it.tier === 'p0' || it.tier === 'p1').length;

  // ---- 5.4b 用户处置（归档/恢复）：读 decision-log 的只追加记录，不删行、不改任务状态 ----
  // 契约缺口：tasks 表没有归档位，所以"归档"落成一条用户决策记录（kind=disposition），
  // 任务行原样保留；"恢复"再追加一条。前端只在用户点击时调用 POST /api/attention/disposition。
  const dispositions = new Map();
  try {
    const rows = asList(store.listDecisions && store.listDecisions({ limit: 2000 }));
    for (const r of rows) {
      if (r && r.kind === 'disposition' && r.subject_id && !dispositions.has(r.subject_id)) {
        dispositions.set(r.subject_id, { outcome: r.outcome, at: r.at || r.last_at || null, reason: r.reason || '' });
      }
    }
  } catch { /* 决策日志读不到也不影响主投影 */ }

  // ---- 5.5 无日期任务 ----
  const undatedItems = [];
  for (const t of tasks) {
    if (isDone(t) || t.due_at) continue;
    const st = undatedState(t, now);
    const dispo = dispositions.get(t.id) || null;
    const archived = Boolean(dispo && dispo.outcome === 'archived');
    const slot = archived || st.state === 'stale' ? null : findFreeSlot(dayBlocks, now, { durationMin: 60, horizonHours: 72 });
    undatedItems.push({
      id: 'undated:' + t.id, ref_id: t.id, title: clip(t.title, 200),
      priority: Number(t.priority) || 2, age_days: st.age_days, state: st.state,
      source: t.source || 'app', created_at: Number(t.created_at) || null, reasons: st.reasons,
      disposition: dispo ? { outcome: dispo.outcome, at: dispo.at } : null,
      archived,
      active: !archived,
      // 只有真的算得出空闲时段才给建议时间；算不出就 null + 说明（不编一个日期）。
      proposal: slot ? {
        start: localDateTime(slot.start_ms), end: localDateTime(slot.end_ms),
        confidence: 'MEDIUM',
        basis: ['未来 72 小时内 09:00–22:00 有空档', '该任务没有截止日期，任何日期都需要你确认'],
        rationale: '按日程空档排的，不是你的承诺；点了确认才会写进任务。',
      } : null,
      proposal_note: archived
        ? '你已归档：不在活动注意力面，任务行仍在，可随时恢复。'
        : st.state === 'stale'
          ? '已超过 14 天没有日期：默认移出活动面，但行不删，可以随时捞回来。'
          : (slot ? '' : '未来 72 小时没有 60 分钟空档，需要你直接给一个日期。'),
      actions: ['schedule_accept', 'schedule_edit', 'defer', 'archive', 'open_task'],
    });
  }
  undatedItems.sort((a, b) => (a.archived === b.archived ? b.age_days - a.age_days : (a.archived ? 1 : 0) - (b.archived ? 1 : 0)));
  const undatedCounts = { triage: 0, needs_decision: 0, stale: 0, archived: 0 };
  for (const it of undatedItems) {
    if (it.archived) { undatedCounts.archived += 1; continue; }
    undatedCounts[it.state] += 1;
  }
  const undatedActive = undatedItems.filter((it) => !it.archived);

  // ---- 5.6 系统段：数据源新鲜度（Cairn 侧） ----
  const systemSources = connectors.map((c) => {
    const last = Number(c.last_sync) || null;
    const ageH = last ? (now - last) / 3600000 : null;
    const down = String(c.status || '') === 'error' || Boolean(c.last_error);
    const stale = !down && ageH !== null && ageH > 24;
    return {
      id: c.source, label: c.source, state: down ? 'down' : (last === null ? 'unknown' : (stale ? 'stale' : 'ok')),
      last_sync: last, age_hours: ageH === null ? null : Math.round(ageH * 10) / 10,
      detail: clip(c.last_error || '', 200),
    };
  }).sort((a, b) => ({ down: 0, stale: 1, unknown: 2, ok: 3 }[a.state] - ({ down: 0, stale: 1, unknown: 2, ok: 3 }[b.state])));
  const system = {
    state: systemSources.some((s) => s.state === 'down') ? 'error'
      : systemSources.some((s) => s.state === 'stale' || s.state === 'unknown') ? 'warn' : 'ok',
    sources: systemSources.slice(0, 20),
    counts: {
      ok: systemSources.filter((s) => s.state === 'ok').length,
      stale: systemSources.filter((s) => s.state === 'stale').length,
      down: systemSources.filter((s) => s.state === 'down').length,
      unknown: systemSources.filter((s) => s.state === 'unknown').length,
    },
  };

  return {
    schema: ATTENTION_SCHEMA,
    generated_at: new Date(now).toISOString(),
    meta: {
      now, now_key: nowKey, tz: 'local', window_hours: 72,
      observation_feed: observationFeed || null,
    },
    now: { total: nowTotalAttention, items: nowItems, tiers: nowTiers },
    today: {
      date: nowKey,
      blocks: dayBlocks,
      all_day: allDay,
      conflicts,
      undated_count: undatedItems.length,
      load: { timed_minutes: timedMinutes, count: dayBlocks.length },
    },
    inbox: {
      total: inboxItems.length,
      active: activeInbox.length,
      counts: lcCounts,
      tiers: inboxTiers,
      tiers_active: inboxTiersActive,
      items: inboxItems,
    },
    undated: { total: undatedActive.length, counts: undatedCounts, items: undatedItems },
    observations: {
      total: observationItems.length,
      items: observationItems,
      available: observationFeed ? observationFeed.available !== false : observations.length > 0,
      error: observationFeed ? observationFeed.error || '' : '',
    },
    system,
    counts: {
      p0: nowTiers.p0,
      p1: nowTiers.p1,
      // 逾期 / 今天截止按**全部未完成任务**算，不只看 NOW 里的 P0/P1 ——
      // 否则 P2 的"今天截止"任务会被 KPI 漏计（现在数据里恰好是 0，但规则要正确）。
      overdue: tasks.filter((t) => !isDone(t) && t.due_at && dueMs(t.due_at) !== null && dueMs(t.due_at) < now).length,
      due_today: tasks.filter((t) => !isDone(t) && t.due_at && dueDayKey(t.due_at) === nowKey).length,
      undated: undatedActive.length,
      inbox_active: activeInbox.length,
      inbox_waiting: waitingInbox.length,
      inbox_archived: lcCounts.ARCHIVED,
      conflicts: conflicts.length,
    },
  };
}

// ---------------------------------------------------------------------------
// 6 · 路由（保持 server.mjs 的行数闸门：接线只占一行）
// ---------------------------------------------------------------------------
export const DISPOSITION_ACTIONS = Object.freeze({ archive: 'archived', restore: 'restored' });

export function createAttentionRoutes({ store, sendJson, readBody, context = null,
  observationReader = readUosObservations } = {}) {
  const decisions = store && typeof store.appendDecision === 'function' ? createDecisionLog({ store }) : null;
  return {
    handles(p, method) {
      return (p === '/api/attention' && method === 'GET')
        || (p === '/api/attention/disposition' && method === 'POST');
    },
    async handle(req, res) {
      try {
        if (req.method === 'POST') {
          // 用户明确处置一条无日期事项：归档 / 恢复。**只追加一条决策记录，不删任务行、不改任务状态。**
          if (!decisions) return sendJson(res, 503, { ok: false, error: '决策日志不可用（store.appendDecision 缺失）' });
          const body = (typeof readBody === 'function' ? await readBody(req) : null) || {};
          const taskId = String(body.task_id || body.id || '').trim();
          const action = String(body.action || 'archive').toLowerCase();
          if (!taskId) return sendJson(res, 400, { ok: false, error: '缺少 task_id' });
          if (!DISPOSITION_ACTIONS[action]) return sendJson(res, 400, { ok: false, error: 'action 只能是 archive 或 restore' });
          const task = typeof store.getTask === 'function' ? store.getTask(taskId) : null;
          if (!task) return sendJson(res, 404, { ok: false, error: '任务不存在' });
          const outcome = DISPOSITION_ACTIONS[action];
          const rec = decisions.record({
            kind: 'disposition', outcome,
            reason_code: action === 'archive' ? 'user-archived' : 'user-restored',
            reason: String(body.note || '').slice(0, 200),
            subject: String(task.title || '').slice(0, 200), subject_id: taskId,
            source: 'display-layer', actor: 'user', refs: ['task:' + taskId],
          });
          return sendJson(res, 200, { ok: true, action, outcome, decision_id: rec && rec.id, task_id: taskId });
        }
        const feed = typeof observationReader === 'function'
          ? await observationReader() : { ok: false, items: [], available: false, error: '' };
        return sendJson(res, 200, buildAttention({
          store, now: Date.now(), context,
          observations: feed.items || [], observationFeed: feed,
        }));
      } catch (e) {
        return sendJson(res, 500, { ok: false, error: String((e && e.message) || e) });
      }
    },
  };
}
