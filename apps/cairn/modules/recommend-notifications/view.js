// 模块：推荐通知 / 收件箱生命周期（recommend-notifications）—— **自己的一页**（kind: view）。
//
// Display Layer 2.0 · 注意力优先的收件箱
//
// 用户原话（这一页的验收口径）：
//   * 「收件箱不是消息仓库，而是待处理事项的入口。」
//   * 「不允许旧通知无限期留在活动面。」
//   * 「不得删除信息，而是归档并从注意力面移出。」
//
// 三条边界（有冲突时以这三条为准）：
//   1) **只渲染后端投影**：档位（tier p0–p3）、生命周期（ACTIVE/SCHEDULED/WAITING/
//      RESOLVED/ARCHIVED）、顺序、分数与理由全部来自 GET /api/attention 的字段；
//      前端只做分组/过滤/文案，**不重排、不重算、不推导第二套生命周期或排名**。
//   2) **归档 = 软归档**：PATCH /api/notifications/:id {is_deleted:1}，行保留、可恢复；
//      这一页没有删除入口。二次确认不做弹窗（单次点击 + toast 说明 + ARCHIVED 分段可恢复）。
//   3) **降级要说清**：/api/attention 不可用时退回 GET /api/recommended，只按它自己给的四象限
//      显示，并明确写「生命周期分段不可用」——不把"读不到"伪装成"没有待处理事项"。
//
// 纯函数导出（renderHeader / renderLifecycleTabs / renderTierTabs / groupByTier / renderItem /
// renderInbox / renderUndated / renderPage / summarize / ageLabel / deadlineLabel）方便离线测试；
// mount() 只负责拉数据 + 接按钮。

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (m) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[m]));

const asList = (v) => (Array.isArray(v) ? v : []);
const clip = (s, n) => {
  const t = String(s == null ? '' : s).replace(/\s+/g, ' ').trim();
  return t.length > n ? t.slice(0, n - 1) + '…' : t;
};
const num = (v) => (Number.isFinite(Number(v)) ? Number(v) : 0);

// ---------------------------------------------------------------------------
// 0 · Display Layer 3 · 共享字段契约（public/attention-contract.js → window.CairnAttention3）
// ---------------------------------------------------------------------------
// 后端（GOAL_CODEX_BACKEND，另一个 Goal）还没给这些可选字段。L3 的唯一正确做法：
// 能读到就展示，读不到就显式写“未接入/契约缺口”，**绝不当 0/false、绝不前端补一个默认值**。
// 判定集中在 public/attention-contract.js；这里只做调用。
// Node 单测里没有 window（helper 是浏览器 classic script），所以保留一个**同口径**的最小
// 兜底（只判定“有没有值”，不含任何打分/归并/生命周期推导）。
/** L3 可选字段（与共享 helper 的 FIELDS 一致）。 */
export const CONTRACT_FIELDS = Object.freeze([
  'canonical_item_id', 'related_task_ref', 'source_refs', 'evidence_refs', 'dedup_reason',
  'action_required', 'why_now', 'next_action', 'confidence', 'last_changed_at',
]);
export const CONTRACT_FIELD_LABEL = Object.freeze({
  canonical_item_id: '统一事项 ID', related_task_ref: '关联任务', source_refs: '来源引用',
  evidence_refs: '证据引用', dedup_reason: '去重依据', action_required: '需动作',
  why_now: '为什么现在', next_action: '下一步', confidence: '置信度', last_changed_at: '最近变化',
});

function c3() {
  return (typeof window !== 'undefined' && window.CairnAttention3) || null;
}

/** 字段状态：{state:'present'|'missing', value?} —— 只判定有无值，不补默认值。 */
export function fieldState(item, key) {
  const h = c3();
  if (h && typeof h.stateOf === 'function') {
    const st = h.stateOf(item, key);
    return st && st.state === 'present' ? { state: 'present', value: st.value } : { state: 'missing' };
  }
  if (!item || typeof item !== 'object' || !Object.prototype.hasOwnProperty.call(item, key)) return { state: 'missing' };
  const v = item[key];
  const present = v !== null && v !== undefined
    && !(typeof v === 'string' && v.trim() === '')
    && !(Array.isArray(v) && v.length === 0);
  return present ? { state: 'present', value: v } : { state: 'missing' };
}

/** 契约缺口 chip：优先用共享 helper 的文案（含字段解释 title）。 */
export function gapChip(key) {
  const h = c3();
  if (h && typeof h.gapChip === 'function') return h.gapChip(key);
  const label = CONTRACT_FIELD_LABEL[key] || key;
  return '<span class="dl3-gap" data-missing="1" data-gap-field="' + esc(key) + '">未接入 · ' + esc(label) + '</span>';
}

/** 时间差文案：优先用共享 helper。 */
function relTimeText(ms, now) {
  const h = c3();
  if (h && typeof h.relTime === 'function') return h.relTime(ms, now);
  const n = Number(ms);
  if (!Number.isFinite(n) || n <= 0) return '';
  return ageLabel((Number(now) - n) / 3600000);
}

/** 来源同步年龄：优先用共享 helper（后端 age_hours 原样显示，不自己判断新鲜）。 */
function srcAgeText(hours) {
  const h = c3();
  if (h && typeof h.sourceAge === 'function') return h.sourceAge(hours);
  if (hours === null || hours === undefined || !Number.isFinite(Number(hours))) return '从未同步';
  return ageLabel(Number(hours));
}

/** 来源状态词：优先用共享 helper。 */
function srcStateOf(state) {
  const h = c3();
  if (h && typeof h.sourceState === 'function') return h.sourceState(state);
  const map = {
    ok: { label: '正常', tone: 'ok' }, stale: { label: '过期', tone: 'warn' },
    down: { label: '不可用', tone: 'bad' }, error: { label: '错误', tone: 'bad' },
    unknown: { label: '未知/未同步', tone: 'unknown' },
  };
  return map[String(state || 'unknown')] || map.unknown;
}

/** 后端是否给了“已合并到任务”的权威关联字段（前端绝不按标题相似合并）。 */
export function hasCanonicalRef(item) {
  return fieldState(item, 'related_task_ref').state === 'present'
    || fieldState(item, 'canonical_item_id').state === 'present';
}

// ---------------------------------------------------------------------------
// 1 · 展示口径表（把后端字段翻成人话；不参与任何判断）
// ---------------------------------------------------------------------------
export const ATTENTION_SCHEMA = 'attention.v1';

/** 生命周期：顺序与后端一致（ACTIVE 在最前）。 */
export const LIFECYCLES = Object.freeze(['ACTIVE', 'SCHEDULED', 'WAITING', 'RESOLVED', 'ARCHIVED']);
export const LIFECYCLE_LABEL = Object.freeze({
  ACTIVE: '活动', SCHEDULED: '已排期', WAITING: '等待', RESOLVED: '已解决', ARCHIVED: '已归档',
});
export const LIFECYCLE_HINT = Object.freeze({
  ACTIVE: '仍需你处理或关注（只有 ACTIVE 算"活动注意力面"）',
  SCHEDULED: '已安排后续时间/提醒，到点再说',
  WAITING: '在等别人回复，或等你决定；不算"现在要处理"',
  RESOLVED: '已处理完，留档可查；不再占据活动面',
  ARCHIVED: '已从注意力面移出——没有删除；手动归档可恢复，同族替代历史只读',
});

/** 档位：P0 立即 / P1 重要 / P2 普通 / P3 背景。 */
export const TIERS = Object.freeze(['p0', 'p1', 'p2', 'p3']);
export const TIER_LABEL = Object.freeze({ p0: '立即处理', p1: '重要', p2: '普通', p3: '背景' });
export const TIER_HINT = Object.freeze({
  p0: '现在就该动手；压过其它一切',
  p1: '重要，但仍可安排时间',
  p2: '普通信息，处理完就走',
  p3: '背景/归档级别，不占注意力',
});
const TIER_ACCENT = { p0: 'hot', p1: 'warm', p2: 'calm', p3: 'calm' };

/** 一次最多画多少条（后端已排好序，前端只截断、不重排）。 */
export const MAX_ROWS = 80;
/** 无日期任务默认只列前多少条（全量 50 条会把页面撑爆）。 */
export const MAX_UNDATED_ROWS = 12;

/** 降级模式：只把服务端已给的象限映射成 CSS 层级（**不参与筛选/排序/计数/文案**）。 */
const QUADRANT_STYLE_TIER = Object.freeze({
  urgent_important: 'p0', urgent: 'p1', important: 'p2', other: 'p3',
});
export const QUADRANT_LABEL = Object.freeze({
  urgent_important: '紧急且重要', urgent: '紧急', important: '重要', other: '一般',
});
const QUADRANT_ORDER = ['urgent_important', 'urgent', 'important', 'other'];

// ---------------------------------------------------------------------------
// 2 · 字段读法（缺字段就如实留空，不猜）
// ---------------------------------------------------------------------------
export const isAttentionPayload = (p) => !!p && p.schema === ATTENTION_SCHEMA && !!p.inbox;

/** 档位：只认后端给的 p0–p3；认不出来就返回 null（不按分数自己判档）。 */
export function tierOf(item) {
  const t = String((item && item.tier) || '').toLowerCase();
  return TIERS.includes(t) ? t : null;
}

/** 生命周期：只认后端给的五个值；缺省按 ACTIVE 处理（不推导）。 */
export function lifecycleOf(item) {
  const lc = String((item && item.lifecycle) || '').toUpperCase();
  return LIFECYCLES.includes(lc) ? lc : 'ACTIVE';
}

/** 相对新鲜度：age_hours → 「2 小时前」「3 天前」；没有就不显示。 */
export function ageLabel(hours) {
  if (hours === null || hours === undefined || !Number.isFinite(Number(hours))) return '';
  const h = Number(hours);
  if (h < 0) return '刚刚';
  if (h < 1) return String(Math.max(1, Math.round(h * 60))) + ' 分钟前';
  if (h < 24) return String(Math.round(h)) + ' 小时前';
  const d = Math.round(h / 24);
  return d === 1 ? '昨天' : String(d) + ' 天前';
}

/**
 * 截止时间：**只有 has_deadline 为真才渲染**（后端明确说"同步补录的提醒时间不是截止时间"）。
 * 返回 null = 这一条不显示任何截止文案。
 */
export function deadlineLabel(item) {
  if (!item || item.has_deadline !== true) return null;
  const d = item.days_left;
  if (d === null || d === undefined || !Number.isFinite(Number(d))) return null;
  const n = Number(d);
  if (n < 0) return { text: '已逾期 ' + Math.abs(n) + ' 天', tone: 'hot' };
  if (n === 0) return { text: '今天截止', tone: 'hot' };
  if (n === 1) return { text: '明天截止', tone: 'warm' };
  return { text: n + ' 天后截止', tone: 'calm' };
}

/** 截止的置信度：后端只给 undated.proposal.confidence；inbox 条目没有这个字段时不编。 */
export function confidenceLabel(item) {
  const c = item && item.confidence;
  if (!c) return null;
  return { MEDIUM: '中', HIGH: '高', LOW: '低' }[String(c).toUpperCase()] || String(c);
}

/** 理由：兼容 attention 的 {code,label,delta} 与 recommended 的 {rule,label,delta}。 */
export function reasonsOf(item) {
  return asList(item && item.reasons).map((r) => ({
    code: String((r && (r.code || r.rule)) || ''),
    label: String((r && r.label) || ''),
    delta: Number.isFinite(Number(r && r.delta)) ? Number(r.delta) : null,
  })).filter((r) => r.label);
}

/** 时间：本地 ISO → 「10-21 09:00」。纯字符串解析，避免 UTC 偏移坑。 */
export function fmtLocal(dt) {
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/.exec(String(dt || ''));
  if (!m) return String(dt || '');
  return m[4] ? m[2] + '-' + m[3] + ' ' + m[4] + ':' + m[5] : m[2] + '-' + m[3];
}

/** 在本地日期时间上加天数（用于"延后 3 天"的默认值）。 */
export function addDaysToLocal(dt, days) {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(String(dt || ''));
  if (!m) return '';
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4]), Number(m[5]), 0, 0);
  d.setDate(d.getDate() + Number(days || 0));
  const p2 = (n) => String(n).padStart(2, '0');
  return d.getFullYear() + '-' + p2(d.getMonth() + 1) + '-' + p2(d.getDate()) + 'T' + p2(d.getHours()) + ':' + p2(d.getMinutes());
}

/** 生成时间：HH:MM + 相对新鲜度。 */
export function formatGeneratedAt(iso, now = Date.now()) {
  const ms = Date.parse(String(iso || ''));
  if (!Number.isFinite(ms)) return '生成时间未知';
  const d = new Date(ms);
  const p2 = (n) => String(n).padStart(2, '0');
  const age = ageLabel((Number(now) - ms) / 3600000);
  return '生成于 ' + p2(d.getHours()) + ':' + p2(d.getMinutes()) + (age ? '（' + age + '）' : '');
}

// ---------------------------------------------------------------------------
// 3 · 结论条（"N 条需要你现在处理，M 条可以等"——不是"426 条通知"）
// ---------------------------------------------------------------------------
/**
 * 后端口径：inbox.active = counts.ACTIVE（只有 ACTIVE 算活动注意力面）；
 * WAITING/SCHEDULED 属于"可等待"。inbox.tiers 只统计 ACTIVE+SCHEDULED，所以
 * 这里的 P0/P1（现在处理）按 ACTIVE 条目现数——**只是计数**，排序/打分仍在后端。
 */
export function summarize(payload) {
  const inbox = (payload && payload.inbox) || {};
  const items = asList(inbox.items);
  const counts = {};
  for (const k of LIFECYCLES) counts[k] = num((inbox.counts || {})[k]);
  // 「现在处理」的档位计数：优先用后端给的 inbox.tiers_active（只数 ACTIVE）。
  // 老 payload / 服务刚重启还没带这个字段时，才退回"数 ACTIVE 条目"——只是计数，不排序、不打分。
  const tiers = { p0: 0, p1: 0, p2: 0, p3: 0 };
  const hasTiersActive = inbox.tiers_active && typeof inbox.tiers_active === 'object';
  if (hasTiersActive) {
    for (const t of TIERS) tiers[t] = num(inbox.tiers_active[t]);
  } else {
    for (const it of items) {
      if (lifecycleOf(it) !== 'ACTIVE') continue;
      const t = tierOf(it);
      if (t) tiers[t] += 1;
    }
  }
  const activeItems = items.filter((it) => lifecycleOf(it) === 'ACTIVE').length;
  // 再兜底：只有计数、没有 items 的极简 payload 也能给出结论条（数字仍来自后端）。
  if (!items.length && inbox.tiers) {
    tiers.p0 = num(inbox.tiers.p0); tiers.p1 = num(inbox.tiers.p1);
    tiers.p2 = num(inbox.tiers.p2); tiers.p3 = num(inbox.tiers.p3);
  }
  const activeCount = hasTiersActive ? TIERS.reduce((n, t) => n + tiers[t], 0) : activeItems;
  const hot = tiers.p0 + tiers.p1;
  const calm = tiers.p2 + tiers.p3;
  const active = Number.isFinite(Number(inbox.active)) ? num(inbox.active) : activeCount;
  const total = num(inbox.total) || items.length;
  return {
    total, active, counts, activeTiers: tiers, hot, calm,
    scheduled: counts.SCHEDULED, waiting: counts.WAITING,
    resolved: counts.RESOLVED, archived: counts.ARCHIVED,
    movedOut: counts.RESOLVED + counts.ARCHIVED,
  };
}

export function headlineText(s) {
  if (!s || !s.total) return '收件箱里还没有通知。';
  if (!s.active) return '没有需要你现在处理的通知。';
  return s.hot + ' 条需要你现在处理，' + s.calm + ' 条可以等。';
}

export function conclusionText(s) {
  if (!s || !s.total) return '还没有任何通知：要么还没连数据源，要么同步还没跑过。';
  if (!s.active) return '活动面是空的；共 ' + s.total + ' 条通知都已解决或归档——没有删除，仍可查。';
  let t = '活动面 ' + s.active + ' 条：' + s.hot + ' 条需要你现在处理，' + s.calm + ' 条可以等。';
  if (s.scheduled) t += '另有 ' + s.scheduled + ' 条已排期（到点再说）。';
  if (s.waiting) t += ' ' + s.waiting + ' 条在等别人回复 / 等你决定。';
  if (s.movedOut) t += ' ' + s.movedOut + ' 条已解决或归档：移出活动面，但没有删除。';
  return t;
}

/** 降级模式：/api/recommended 只有四象限计数，没有生命周期；结论行只用它自己的字段。 */
export function summarizeRecommended(payload) {
  const items = asList(payload && payload.items);
  const counts = (payload && payload.counts) || {};
  const total = num(payload && payload.total) || items.length;
  const ui = num(counts.urgent_important), u = num(counts.urgent);
  const im = num(counts.important), ot = num(counts.other);
  return { total, urgent_important: ui, urgent: u, important: im, other: ot, hot: ui + u, calm: im + ot };
}

export function degradedHeadline(s) {
  if (!s.total) return '收件箱里还没有通知。';
  return s.hot + ' 条需要尽快处理，' + s.calm + ' 条可以等。';
}

export function degradedConclusion(s) {
  if (!s.total) return '还没有任何通知：要么还没连数据源，要么同步还没跑过。';
  return s.total + ' 条通知：' + s.urgent_important + ' 条紧急且重要、' + s.urgent + ' 条紧急、'
    + s.important + ' 条重要、' + s.other + ' 条一般。这是 /api/recommended 的四象限口径，不是生命周期。';
}

/** 降级模式的结论数字（没有生命周期，所以不摆"已归档"这类数字）。 */
export function renderKpisRecommended(s) {
  const k = (n, label, tier) => '<div class="dl2-kpi"' + (tier ? ' data-tier="' + tier + '"' : '') + '>'
    + '<b>' + n + '</b><span>' + label + '</span></div>';
  return '<div class="dl2-kpis">'
    + k(s.urgent_important, '紧急且重要', 'p0')
    + k(s.urgent, '紧急但不重要', 'p1')
    + k(s.important, '重要（不急）', 'p3')
    + k(s.other, '一般', 'p3')
    + '</div>';
}

/** KPIs：结论数字，不是原始计数。 */
export function renderKpis(s) {
  const k = (n, label, tier, title) => ''
    + '<div class="dl2-kpi"' + (tier ? ' data-tier="' + tier + '"' : '') + (title ? ' title="' + esc(title) + '"' : '') + '>'
    + '<b>' + n + '</b><span>' + label + '</span></div>';
  return '<div class="dl2-kpis">'
    + k(s.hot, '需要你现在处理（P0/P1 · 活动中）', 'p0', '只数 ACTIVE 里的 P0/P1；档位来自后端')
    + k(s.calm, '可以等（P2/P3 · 活动中）', 'p3', '只数 ACTIVE 里的 P2/P3')
    + k(s.scheduled, '已排期', '', '已安排后续时间/提醒，不算"现在要处理"')
    + k(s.waiting, '在等别人 / 等你决定', 'p3', '同步补录、没有真实截止时间的条目通常落在这里')
    + k(s.movedOut, '已解决或归档（不删，可查）', 'p3', '已解决 ' + s.resolved + ' · 已归档 ' + s.archived)
    + '</div>';
}

/** 数据源状态：只显示后端 system 段给的数字，不自己猜"是否新鲜"。 */
export function renderSourceHealth(system) {
  if (!system || !system.sources) return '';
  const c = system.counts || {};
  const tone = system.state === 'error' ? 'bad' : (system.state === 'warn' ? '' : 'ok');
  const label = system.state === 'error' ? '有数据源不可用' : (system.state === 'warn' ? '有数据源超期' : '数据源正常');
  return '<div class="dl2-item-meta" data-sources-state="' + esc(system.state || '') + '">'
    + '<span class="dl2-chip" data-state="' + (tone === 'bad' ? 'unknown' : (tone === 'ok' ? 'resolved' : 'inferred')) + '">'
    + esc(label) + '</span>'
    + '<span>数据源 ' + asList(system.sources).length + ' 个：正常 ' + num(c.ok) + ' · 超期 ' + num(c.stale)
    + ' · 不可用 ' + num(c.down) + ' · 未知 ' + num(c.unknown) + '</span></div>';
}

// ---------------------------------------------------------------------------
// 4 · 结论条 + 分段筛选
// ---------------------------------------------------------------------------
export function renderHeader(payload, { mode = 'attention', now = Date.now(), error = null, compact = false } = {}) {
  const degraded = mode === 'degraded';
  const s = degraded ? summarizeRecommended(payload) : summarize(payload);
  const generated = formatGeneratedAt(payload && payload.generated_at, now);
  const source = mode === 'degraded'
    ? '数据来源：Cairn · /api/recommended（注意力投影不可用，已降级）'
    : '数据来源：Cairn · /api/attention（只读投影，前端不重算）';
  const note = mode === 'degraded'
    ? '这不是「没有待处理事项」：/api/attention 现在读不到' + (error ? '（' + esc(error) + '）' : '')
      + '，只能退回 /api/recommended 的四象限；生命周期分段在本模式下不可用（前端不重新推导）。'
    : '收件箱不是消息仓库，而是待处理事项的入口。旧通知不删除：移出活动面后仍可查；被同族替代的历史只读，你手动归档的条目可恢复。';
  return '<header class="dl2-sec" data-accent="hot" id="rn-head" data-mode="' + esc(mode) + '">'
    + '<div class="dl2-sec-h">'
    + '<span class="dl2-kicker">INBOX · 生命周期</span>'
    + '<h2 class="dl2-h2">' + esc(degraded ? degradedHeadline(s) : headlineText(s)) + '</h2>'
    + '<span class="dl2-sec-meta">' + esc(source) + ' · ' + esc(generated) + '</span>'
    + '</div>'
    + '<div class="dl2-sec-sub">' + note + '</div>'
    + '<div class="dl2-sec-sub">' + esc(degraded ? degradedConclusion(s) : conclusionText(s)) + '</div>'
    + '<div class="dl3i-kpi-wrap' + (compact ? ' is-compact' : '') + '">' + (degraded ? renderKpisRecommended(s) : renderKpis(s)) + '</div>'
    + (compact ? '' : renderSourceHealth(payload && payload.system))
    + '</header>';
}

export function renderLifecycleTabs(inbox, { lifecycle = 'ACTIVE' } = {}) {
  const counts = (inbox && inbox.counts) || {};
  const items = asList(inbox && inbox.items);
  // 「已归档」要区分两种语义：你手动归档的（可恢复）vs 被同族替代的历史（只读）。
  const archivedTotal = items.filter((it) => lifecycleOf(it) === 'ARCHIVED').length || num(counts.ARCHIVED);
  const restorable = items.filter((it) => lifecycleOf(it) === 'ARCHIVED' && !it.superseded_by).length;
  const hint = lifecycle === 'ARCHIVED'
    ? (restorable > 0
      ? '已移出活动面，没有删除：其中 ' + restorable + ' 条是你手动归档的，可在这里恢复；其余是同族历史替代（只读可查）。'
      : '已移出活动面，没有删除：当前 ' + archivedTotal + ' 条都是同族历史替代（只读可查），暂时没有可恢复的手动归档条目。')
    : (LIFECYCLE_HINT[lifecycle] || '');
  const btn = (k) => '<button class="dl2-tab" type="button" data-rn-life="' + k + '" aria-pressed="'
    + (lifecycle === k) + '">' + LIFECYCLE_LABEL[k] + ' <span class="n">' + num(counts[k]) + '</span></button>';
  return '<div class="dl2-tabs" role="tablist" aria-label="通知生命周期">' + LIFECYCLES.map(btn).join('') + '</div>'
    + '<div class="dl2-sec-sub" data-rn-life-hint="' + esc(lifecycle) + '">' + esc(hint) + '</div>';
}

export function renderTierTabs(items, { tier = 'all', counts: countsOverride = null } = {}) {
  const counts = { p0: 0, p1: 0, p2: 0, p3: 0 };
  if (countsOverride && typeof countsOverride === 'object') {
    for (const t of TIERS) counts[t] = num(countsOverride[t]);
  } else {
    for (const it of asList(items)) { const t = tierOf(it); if (t) counts[t] += 1; }
  }
  const total = asList(items).length;
  const btn = (k, label, n) => '<button class="dl2-tab" type="button" data-rn-tier="' + k + '" aria-pressed="'
    + (tier === k) + '">' + label + ' <span class="n">' + n + '</span></button>';
  return '<div class="dl2-tabs" role="tablist" aria-label="通知档位">'
    + btn('all', '全部档位', total)
    + TIERS.filter((t) => counts[t] > 0 || tier === t).map((t) => btn(t, t.toUpperCase(), counts[t])).join('')
    + '</div>';
}

/** 按档位分组（顺序 p0→p3；组内保持后端顺序，前端不排序）。 */
export function groupByTier(items) {
  const buckets = { p0: [], p1: [], p2: [], p3: [] };
  for (const it of asList(items)) { const t = tierOf(it); if (t) buckets[t].push(it); }
  return TIERS.filter((t) => buckets[t].length).map((t) => ({ tier: t, items: buckets[t] }));
}

// ---------------------------------------------------------------------------
// 5 · 单条渲染（档位 chip / 来源 / 新鲜度 / 截止 / why+reasons / 动作）
// ---------------------------------------------------------------------------
function chip(label, state, title) {
  return '<span class="dl2-chip" data-state="' + esc(state) + '"'
    + (title ? ' title="' + esc(title) + '"' : '') + '>' + esc(label) + '</span>';
}

/** why + reasons：默认收起（"可解释"随取随看，不把原始数据摊在首屏）。 */
export function renderReasons(item) {
  const reasons = reasonsOf(item);
  const why = String((item && item.why) || '').trim();
  if (!reasons.length && !why) return '';
  const lis = reasons.map((r) => '<li>' + esc(r.label)
    + (r.delta !== null && r.delta !== 0 ? ' <span class="dl2-mono">(' + (r.delta > 0 ? '+' : '') + r.delta + ')</span>' : '')
    + '</li>').join('');
  return '<details class="dl2-reasons">'
    + '<summary>为什么 · 后端给了 ' + reasons.length + ' 条依据</summary>'
    + (why ? '<div class="dl2-item-why" style="margin:4px 0 2px">后端结论：' + esc(clip(why, 300)) + '</div>' : '')
    + (reasons.length ? '<ul>' + lis + '</ul>' : '')
    + '</details>';
}

/**
 * L3 单条详情（默认折叠）：来源 / 更新时间 / 推断依据 / 证据 / 关联任务 / 契约缺口。
 * 只渲染后端真给的字段；缺的就显示“未接入 · 字段名”，不猜、不补默认值。
 */
function localDateTime(ms) {
  const d = new Date(Number(ms));
  if (Number.isNaN(d.getTime())) return String(ms);
  const p2 = (n) => String(n).padStart(2, '0');
  return (d.getMonth() + 1) + '-' + p2(d.getDate()) + ' ' + p2(d.getHours()) + ':' + p2(d.getMinutes());
}

/** 时间字段后端可能给 ISO 字符串或 epoch 毫秒（实测两种都出现过）：统一成本地 MM-DD HH:MM。 */
function fmtAnyTime(v) {
  if (v === null || v === undefined || v === '') return '';
  const n = Number(v);
  const h = c3();
  if (Number.isFinite(n) && n > 1000000000000) {
    if (h && typeof h.absTime === 'function') return h.absTime(n);
    return localDateTime(n);
  }
  if (h && typeof h.absTime === 'function') return h.absTime(v);
  return fmtLocal(v);
}

/** 引用数组 → 一行文本（只展示前 max 项，其余计数；不展开成假证据）。 */
function fmtRefs(v, max = 3) {
  const arr = Array.isArray(v) ? v : [v];
  const shown = arr.slice(0, max).map((x) => (typeof x === 'string' ? x : JSON.stringify(x)));
  return shown.join('、') + (arr.length > max ? ' 等 ' + arr.length + ' 项' : '');
}

const NEXT_ACTION_LABEL = Object.freeze({ open: '打开来源', open_task: '去任务页', archive: '归档', restore: '恢复', reply: '回复', confirm: '确认' });

/**
 * L3 单条详情（默认折叠）：来源 / 更新时间 / 推断依据 / 证据 / 关联任务 / 契约缺口。
 * 只渲染后端真给的字段；缺的就显示“未接入 · 字段名”，不猜、不补默认值。
 * 2026-10-23 实测后端已开始返回 canonical_item_id / source_refs / dedup_reason /
 * action_required / why_now / next_action / last_changed_at；evidence_refs 仍为空数组。
 */
export function renderItemDetailL3(item = {}, opts = {}) {
  const reasons = reasonsOf(item);
  const why = String((item && item.why) || '').trim();
  const id = String((item && item.id) || '');
  const rows = [];
  const row = (k, v) => rows.push('<dt>' + esc(k) + '</dt><dd>' + v + '</dd>');
  const present = (key) => fieldState(item, key).state === 'present';
  const val = (key) => fieldState(item, key).value;

  // 来源：source/source_raw + 后端 source_refs（引用数组）。
  if (String((item && item.source) || '').trim()) {
    row('来源', esc(String(item.source))
      + (item.source_raw && item.source_raw !== item.source ? ' <span class="dl3-muted">(' + esc(String(item.source_raw)) + ')</span>' : '')
      + (present('source_refs')
        ? ' <span class="dl3-muted">refs: ' + esc(fmtRefs(val('source_refs'))) + '</span>'
        : ' ' + gapChip('source_refs')));
  } else {
    row('来源', present('source_refs') ? esc(fmtRefs(val('source_refs'))) : gapChip('source_refs'));
  }

  // 更新时间：last_changed_at（实测是 epoch ms）优先；没有才退回 age_hours，并说明口径。
  if (present('last_changed_at')) {
    row('更新时间', esc(fmtAnyTime(val('last_changed_at')))
      + (Number.isFinite(Number(item && item.age_hours)) ? ' <span class="dl3-muted">（后端 age_hours：' + esc(ageLabel(item.age_hours)) + '）</span>' : ''));
  } else {
    row('更新时间', gapChip('last_changed_at')
      + (Number.isFinite(Number(item && item.age_hours)) ? ' <span class="dl3-muted">只有相对新鲜度：' + esc(ageLabel(item.age_hours)) + '</span>' : ''));
  }

  // 推断依据：why + reasons（后端既有字段）。
  if (reasons.length || why) {
    row('推断依据', (why && !reasons.length ? '<div>' + esc(clip(why, 300)) + '</div>' : '')
      + (reasons.length ? '<ul class="dl3-reasons">' + reasons.map((r) => '<li>' + esc(r.label)
        + (r.delta !== null && r.delta !== 0 ? ' <span class="dl2-mono">(' + (r.delta > 0 ? '+' : '') + r.delta + ')</span>' : '')
        + '</li>').join('') + '</ul>' : ''));
  } else {
    row('推断依据', gapChip('why_now'));
  }

  // 为什么现在：why_now 是后端字段；和 why 文本相同就只显示一次（不重复刷屏）。
  if (present('why_now') && String(val('why_now')) !== why) {
    row('为什么现在', esc(clip(String(val('why_now')), 360)));
  }

  // 证据：evidence_refs（实测为空数组 → 未接入）；不编造证据条目。
  row('证据', present('evidence_refs')
    ? esc(fmtRefs(val('evidence_refs')))
    : gapChip('evidence_refs') + ' <span class="dl3-muted">后端暂未返回证据引用，这里不编造。</span>');

  // 关联任务：related_task_ref / canonical_item_id；不按标题相似合并。
  const rel = present('related_task_ref') ? val('related_task_ref') : null;
  const canon = present('canonical_item_id') ? val('canonical_item_id') : null;
  row('关联任务', (rel || canon)
    ? (rel ? '<span>关联任务 ' + esc(String(rel)) + '</span>' : '')
      + (canon ? ' <span class="dl3-muted">统一事项 ' + esc(String(canon)) + '</span>' : '')
    : gapChip('related_task_ref') + ' ' + gapChip('canonical_item_id'));

  // 去重依据：dedup_reason 有就显示；同时把 superseded_by 的替代关系照实补上。
  row('去重依据', (present('dedup_reason') ? esc(String(val('dedup_reason'))) : gapChip('dedup_reason'))
    + (item && item.superseded_by
      ? ' <span class="dl3-muted">（同族替代 superseded_by=' + esc(String(item.superseded_by)) + '）</span>' : ''));

  // 需动作：布尔字段翻成人话，同时保留原始值，避免把 false 当“缺失”。
  if (present('action_required')) {
    const ar = val('action_required');
    row('需动作', (ar === true ? '需要你动手' : (ar === false ? '只是告知' : esc(String(ar))))
      + ' <span class="dl3-muted">（action_required=' + esc(String(ar)) + '）</span>');
  } else {
    row('需动作', gapChip('action_required'));
  }
  // 下一步：后端给的是动作码，翻成按钮语义；未知码原样显示。
  if (present('next_action')) {
    const na = String(val('next_action'));
    row('下一步', esc(NEXT_ACTION_LABEL[na] || na) + ' <span class="dl3-muted">（' + esc(na) + '）</span>');
  } else {
    row('下一步', gapChip('next_action'));
  }
  // 置信度：后端没给就标未接入（不把缺失当低置信度）。
  row('置信度', present('confidence') ? esc(String(val('confidence'))) : gapChip('confidence'));

  return '<details class="dl3-details dl3i-detail" data-dl3-detail="' + esc(id) + '">'
    + '<summary>来源 · 更新时间 · 推断依据 · 证据 · 关联任务</summary>'
    + '<dl class="dl3-detail-grid">' + rows.join('') + '</dl>'
    + '<div class="dl3-muted" style="margin-top:5px">缺失字段统一标「未接入」：这是后端契约缺口（GOAL_CODEX_BACKEND），前端不当 0/false、也不自己补一个判断。</div>'
    + '</details>';
}

/**
 * 一条通知。mode='attention' 用后端 tier；mode='degraded' 用象限做**视觉层级**
 * （QUADRANT_STYLE_TIER 只进 CSS，不参与筛选/排序/计数）。
 */
export function renderItem(item = {}, opts = {}) {
  const mode = opts.mode || 'attention';
  const busy = Boolean(opts.busy);
  const id = String(item.id || '');
  const tier = tierOf(item) || (mode === 'degraded' ? QUADRANT_STYLE_TIER[String(item.quadrant || '')] : null);
  const lifecycle = lifecycleOf(item);
  const archived = lifecycle === 'ARCHIVED';
  const superseded = Boolean(item.superseded_by);
  const dl = deadlineLabel(item);
  const conf = confidenceLabel(item);
  const age = ageLabel(item.age_hours);

  const meta = [];
  if (age) meta.push('<span title="相对新鲜度（后端给 age_hours）">' + esc(age) + '</span>');
  if (item.source) meta.push('<span>来源 ' + esc(item.source) + '</span>');
  if (item.quadrant_label) meta.push('<span class="dl2-dim">' + esc(item.quadrant_label) + '</span>');
  if (dl) meta.push(chip(dl.text, dl.tone === 'hot' ? 'unknown' : 'external', '截止判断来自后端（has_deadline=true）'));
  if (conf) meta.push(chip('置信度 ' + conf, 'inferred', '系统推断，不是你的承诺'));
  if (item.has_deadline === false) meta.push(chip('无真实截止（同步补录）', 'unknown', '这个时间只是同步时刻，不是别人给的截止时间'));
  if (item.enabled === false) meta.push(chip('提醒已停用', 'unknown'));
  if (item.related_task_ref || item.canonical_item_id) {
    meta.push(chip('关联任务 ' + clip(item.related_task_ref || item.canonical_item_id, 28), 'external', '来自后端 related_task_ref/canonical_item_id'));
  }
  if (superseded) meta.push(chip('已被同族更新条目替代', 'archived', 'superseded_by=' + item.superseded_by));
  if (item.__local_archive) meta.push(chip('本页已归档 · 服务端未回读', 'archived', '本地先移出；下次刷新以后端为准'));

  const actions = [];
  if (!archived && id) {
    actions.push('<button class="btn small" type="button" data-rn-archive="' + esc(id) + '"'
      + (busy ? ' disabled' : '')
      + ' title="软归档：行保留，可在「已归档」里恢复">归档</button>');
  }
  if (archived && !superseded && id) {
    actions.push('<button class="btn small" type="button" data-rn-restore="' + esc(id) + '"'
      + (busy ? ' disabled' : '')
      + ' title="恢复：PATCH is_deleted=0，回到活动面">恢复</button>');
  }
  if (item.url) actions.push('<a class="btn small" href="' + esc(item.url) + '" target="_blank" rel="noopener">打开来源</a>');

  const score = Number.isFinite(Number(item.score))
    ? '<span class="dl2-mono" title="后端给的重要性分（前端不重算）">' + num(item.score) + '</span><span class="dl2-dim">分</span>'
    : '';
  const sideChips = (archived ? chip('已归档', 'archived') : '') + (superseded ? chip('历史', 'archived') : '');
  const message = String(item.message || '').trim();

  return '<div class="dl2-item"'
    + (tier ? ' data-tier="' + tier + '"' : '')
    + ' data-lifecycle="' + esc(lifecycle) + '"'
    + ' data-id="' + esc(id) + '"'
    + (archived ? ' data-archived="1"' : '')
    + '>'
    + '<div class="dl2-item-side" style="align-items:flex-start">'
    + (tier ? '<span class="dl2-tier" data-tier="' + tier + '">' + tier.toUpperCase() + '</span>' : '')
    + sideChips
    + '</div>'
    + '<div>'
    + '<div class="dl2-item-title">' + esc(item.title || '') + '</div>'
    + (message ? '<div class="dl2-item-why">' + esc(clip(message, 240)) + '</div>' : '')
    + (meta.length ? '<div class="dl2-item-meta">' + meta.join('') + '</div>' : '')
    + renderReasons(item)
    + renderItemDetailL3(item, opts)
    + (actions.length ? '<div class="dl2-actions">' + actions.join('') + '</div>' : '')
    + '</div>'
    + '<div class="dl2-item-side">' + score + '</div>'
    + '</div>';
}

/** 一个档位分组（P0 在最前；组内顺序保持后端给的顺序）。 */
export function renderSection(tier, items, opts = {}) {
  const list = asList(items);
  const accent = TIER_ACCENT[tier] || 'calm';
  return '<section class="dl2-sec" data-accent="' + accent + '" data-tier-group="' + esc(tier) + '" id="rn-group-' + esc(tier) + '">'
    + '<div class="dl2-sec-h">'
    + '<span class="dl2-kicker">' + esc(String(tier).toUpperCase()) + '</span>'
    + '<h2 class="dl2-h2">' + esc(TIER_LABEL[tier] || tier) + '</h2>'
    + '<span class="dl2-sec-meta">' + list.length + ' 条 · 顺序由后端给，前端不重排</span>'
    + '</div>'
    + '<div class="dl2-sec-sub">' + esc(TIER_HINT[tier] || '') + '</div>'
    + list.map((it) => renderItem(it, opts)).join('')
    + '</section>';
}

// ---------------------------------------------------------------------------
// 6 · 空状态：必须说明"为什么空"，并且"没有待处理" ≠ "读不到"
// ---------------------------------------------------------------------------
export function renderEmpty(kind, opts = {}) {
  const summary = opts.summary || null;
  const lifecycle = opts.lifecycle || 'ACTIVE';
  const tier = opts.tier || 'all';
  if (kind === 'offline') {
    return '<div class="dl2-empty" data-empty="offline" data-tone="bad">'
      + '<b>读不到注意力投影——这不是「没有待处理事项」</b>'
      + '/api/attention 与 /api/recommended 都没有响应：Cairn 可能刚重启、或后台没在运行。'
      + (opts.attentionError ? ' 注意力接口：' + esc(opts.attentionError) : '')
      + (opts.fallbackError ? ' 降级接口：' + esc(opts.fallbackError) : '')
      + (opts.lastOk && opts.lastOk.generated_at
        ? ' 上次成功读取投影：' + esc(fmtLocal(opts.lastOk.generated_at))
          + (opts.lastOk.at ? '（' + esc(ageLabel((Date.now() - Number(opts.lastOk.at)) / 3600000)) + '）' : '')
          + '；但那是旧数据，不能当作现在的状态。'
        : '')
      + ' <button class="btn small" type="button" data-rn-retry="1">重试</button>'
      + '</div>';
  }
  if (kind === 'degraded-empty') {
    return '<div class="dl2-empty" data-empty="degraded" data-tone="bad">'
      + '<b>注意力投影不可用（/api/attention）——这不是「没有待处理事项」</b>'
      + '已降级到 /api/recommended；它现在也没有任何通知：要么真的没有，要么数据源还没同步。'
      + '生命周期分段在本模式下不可用（前端不重新推导）。'
      + '</div>';
  }
  if (kind === 'attention-empty') {
    const trouble = sourceTrouble(opts.system);
    return '<div class="dl2-empty" data-empty="empty" data-tone="' + (trouble ? 'bad' : 'ok') + '">'
      + '<b>没有需要你现在处理的通知</b>'
      + (summary ? '共 ' + summary.total + ' 条通知都已解决或归档（ACTIVE 为 0）；没有删除任何一条，可以到「已归档」里查。' : '')
      + (trouble
        ? '<div class="dl3i-empty-warn" data-source-trouble="1">但来源侧有异常：' + esc(trouble.text) + '。这不是「来源没有新内容」——可能只是同步没跑到新数据。</div>'
        : '<div class="dl3i-empty-ok">来源侧没有报异常：这属于「确实没有新内容」。旧通知没有删除。</div>')
      + '</div>';
  }
  return '<div class="dl2-empty" data-empty="filtered">'
    + '<b>这个分段暂时是空的</b>当前「' + esc(LIFECYCLE_LABEL[lifecycle] || lifecycle) + '」'
    + (tier !== 'all' ? ' · ' + esc(String(tier).toUpperCase()) : '')
    + ' 下没有条目。换一个生命周期或档位看看；归档的条目在「已归档」里，不会丢。'
    + '</div>';
}

// ---------------------------------------------------------------------------
// 7 · 页面主体：结论条 → 生命周期分段 → 档位过滤 → 分组列表
// ---------------------------------------------------------------------------
export function renderInbox(payload, opts = {}) {
  const lifecycle = opts.lifecycle || 'ACTIVE';
  const tier = opts.tier || 'all';
  const inbox = (payload && payload.inbox) || {};
  const all = asList(inbox.items);
  const inLifecycle = all.filter((it) => lifecycleOf(it) === lifecycle);
  // L3 默认页只列 P0/P1（focusTiers）；其它生命周期页列全部档位。
  const scoped = Array.isArray(opts.focusTiers) && opts.focusTiers.length
    ? inLifecycle.filter((it) => opts.focusTiers.includes(tierOf(it)))
    : inLifecycle;
  const inTier = tier === 'all' ? scoped : scoped.filter((it) => tierOf(it) === tier);
  const summary = summarize(payload);
  // ACTIVE 页签的档位数字用后端 tiers_active；其它生命周期没有这个字段，仍按条目数计数（只是计数）。
  const activeCounts = lifecycle === 'ACTIVE' && inbox.tiers_active && typeof inbox.tiers_active === 'object'
    ? inbox.tiers_active : null;
  const tabs = opts.hideTabs ? '' : renderLifecycleTabs(inbox, { lifecycle })
    + renderTierTabs(inLifecycle, { tier, counts: activeCounts });
  if (!all.length) {
    return tabs + (lifecycle === 'ACTIVE' ? renderEmpty('attention-empty', { summary }) : renderEmpty('filtered', { lifecycle, tier }));
  }
  if (!inTier.length) return tabs + renderEmpty('filtered', { lifecycle, tier });
  const shown = inTier.slice(0, MAX_ROWS);
  const hidden = inTier.length - shown.length;
  const note = hidden > 0
    ? '<div class="dl2-dim" style="margin:6px 0 10px">「' + esc(LIFECYCLE_LABEL[lifecycle] || lifecycle) + '」共 '
      + inTier.length + ' 条，这里先画最靠前的 ' + MAX_ROWS + ' 条（顺序是后端给的）；处理完再刷新看下一批。</div>'
    : '';
  const body = opts.collapseCalm
    ? renderCollapsedTierGroups(shown, opts)
    : groupByTier(shown).map((g) => renderSection(g.tier, g.items, opts)).join('');
  return tabs + note + body;
}

/** L3：P0/P1 平铺，P2/P3 收进默认折叠的摘要区（20 条低价值项不占首屏）。 */
function renderCollapsedTierGroups(items, opts = {}) {
  const groups = groupByTier(items);
  const hot = groups.filter((g) => g.tier === 'p0' || g.tier === 'p1');
  const calm = groups.filter((g) => g.tier === 'p2' || g.tier === 'p3');
  return hot.map((g) => renderSection(g.tier, g.items, opts)).join('')
    + calm.map((g) => renderCalmFold(g.tier, g.items, opts)).join('');
}

// ---------------------------------------------------------------------------
// 7 · Display Layer 3：来源健康 / 生命周期导航 / 默认「需要我处理」
// ---------------------------------------------------------------------------
// 默认 tab 不是「全部通知」，而是「需要我处理」= ACTIVE 且 P0/P1（档位来自后端）。
// 其它 tab 只用后端 counts 分组：已合并到任务 / 等待确认 / 已安排 / 已解决 / 已归档。
// 前端不重排、不重算分、不推导生命周期，也不按标题相似合并（GOAL 明确禁止）。
export const L3_STAGES = Object.freeze([
  { id: 'action', label: '需要我处理', hint: 'ACTIVE · P0/P1' },
  { id: 'merged', label: '已合并到任务', hint: '后端关联字段' },
  { id: 'waiting', label: '等待确认', hint: 'WAITING' },
  { id: 'scheduled', label: '已安排', hint: 'SCHEDULED' },
  { id: 'resolved', label: '已解决', hint: 'RESOLVED' },
  { id: 'archived', label: '已归档', hint: 'ARCHIVED' },
]);
const STAGE_HINT = Object.freeze({
  action: '默认视图：只列后端标成 ACTIVE 且 P0/P1 的事项。P2 折叠成摘要，P3 收进背景区，不占首屏。',
  merged: '只在后端给出 related_task_ref / canonical_item_id 后才显示。当前这两个字段未接入，所以这一栏是契约缺口，不是“没有”。',
  waiting: 'WAITING：在等别人回复，或等你决定。用后端 counts，前端只分组。',
  scheduled: 'SCHEDULED：已安排后续时间/提醒，到点再说。用后端 counts，前端只分组。',
  resolved: 'RESOLVED：已处理完，留档可查；没有删除。',
  archived: 'ARCHIVED：已从注意力面移出（软归档，可恢复；同族替代历史只读）。没有删除任何数据。',
});
/** 首屏最多平铺几件 P0/P1（其余折叠；这是展示上限，不是优先级计算）。 */
export const FOCUS_ROWS = 3;

const CONTRACT_FIELD_WHY = Object.freeze({
  canonical_item_id: '把同一事项的通知/任务/证据归并到一个主对象',
  related_task_ref: '收件箱条目展开时指向现有 canonical task',
  source_refs: '列出这条事项汇总了哪些来源',
  evidence_refs: '展示支撑判断的证据条目而不是只给一句结论',
  dedup_reason: '说明为什么这些条目被归并（可审计）',
  action_required: '明确这条是“要你做”还是“只是告知”',
  why_now: '后端给出的时效/后果判据（前端不自造）',
  next_action: '可直接执行的下一步描述',
  confidence: '归并/推断的可信程度',
  last_changed_at: '来源侧最后一次真实变化时间',
});
const fieldWhy = (key) => {
  const h = c3();
  const fm = h && h.FIELD_MAP && h.FIELD_MAP[key];
  return (fm && fm.why) || CONTRACT_FIELD_WHY[key] || '';
};

/** 来源异常摘要：把 system.state/counts 翻成一句人话；null = 没看到异常。 */
export function sourceTrouble(system) {
  if (!system) return null;
  const c = system.counts || {};
  const ok = num(c.ok), stale = num(c.stale), down = num(c.down), unknown = num(c.unknown);
  const total = ok + stale + down + unknown;
  if (!total && !system.state) return null;
  if (system.state === 'error' || down > 0) {
    return {
      state: 'error', total, ok, stale, down, unknown,
      text: down + ' 个来源不可用' + (stale ? '、' + stale + ' 个超期' : '') + (unknown ? '、' + unknown + ' 个未同步' : ''),
    };
  }
  if (system.state === 'warn' || stale > 0 || unknown > 0) {
    return {
      state: 'warn', total, ok, stale, down, unknown,
      text: stale + ' 个来源超期' + (unknown ? '、' + unknown + ' 个未同步' : '') + '；只有 ' + ok + ' 个正常',
    };
  }
  return null;
}

/** 来源状态带：stale/error 与「没有新内容」必须在视觉上分开（data-src-tone）。 */
export function renderSourceBanner(payload, opts = {}) {
  const now = opts.now || Date.now();
  const system = payload && payload.system;
  const sources = asList(system && system.sources);
  const trouble = sourceTrouble(system);
  const genMs = Date.parse(String((payload && payload.generated_at) || ''));
  const genAge = Number.isFinite(genMs) ? relTimeText(genMs, now) : '';
  const c = (system && system.counts) || {};
  // 「上次成功同步」：取后端 sources[].last_sync 里最新的一条（只排序展示，不参与业务判断）。
  let latest = null;
  for (const s of sources) {
    const t = Number(s && s.last_sync);
    if (Number.isFinite(t) && t > 0 && (!latest || t > latest.t)) latest = { t, label: String((s && (s.label || s.id)) || '来源') };
  }
  const tone = trouble ? (trouble.state === 'error' ? 'bad' : 'warn') : 'ok';
  const stateLabel = trouble ? (trouble.state === 'error' ? '有来源不可用' : '有来源超期') : '来源状态正常';
  return '<section class="dl3i-src" data-src-tone="' + esc(tone) + '" id="rn-sources">'
    + '<div class="dl3i-src-head">'
    + '<span class="dl2-chip" data-state="' + (tone === 'bad' ? 'unknown' : (tone === 'ok' ? 'resolved' : 'inferred')) + '">' + esc(stateLabel) + '</span>'
    + '<span class="dl3i-src-line">数据源 ' + sources.length + ' 个：正常 ' + num(c.ok) + ' · 超期 ' + num(c.stale)
    + ' · 不可用 ' + num(c.down) + ' · 未知 ' + num(c.unknown) + '</span>'
    + '<span class="dl3i-src-line">生成于 ' + esc(Number.isFinite(genMs) ? fmtAnyTime(genMs) : '未知')
    + (genAge ? '（' + esc(genAge) + '）' : '') + '</span>'
    + (latest ? '<span class="dl3i-src-line">上次成功同步：' + esc(latest.label) + ' ' + esc(relTimeText(latest.t, now)) + '</span>' : '')
    + '</div>'
    + '<div class="dl3i-src-note">'
    + (trouble
      ? '⚠ 这和「来源没有新内容」不是一回事——可能只是同步没跑到新数据。'
      : '来源侧当前没有报异常；下面如果为空，是“确实没有新内容”，不是读不到。')
    + '</div>'
    + (sources.length
      ? '<details class="dl3-details"><summary>逐源同步状态（system.sources，' + sources.length + ' 个）</summary>'
        + '<div class="dl3-src-list">'
        + sources.map((s, i) => {
          const st = srcStateOf(s && s.state);
          const label = String((s && (s.label || s.id)) || ('来源 ' + (i + 1)));
          const age = (s && s.age_hours !== null && s.age_hours !== undefined) ? srcAgeText(s.age_hours) : '从未同步';
          const last = (s && s.last_sync) ? relTimeText(Number(s.last_sync), now) : '';
          return '<div class="dl3-src-row" data-source-id="' + esc(String((s && s.id) || label)) + '">'
            + '<span class="dl3-src-name">' + esc(label) + '</span>'
            + '<span class="dl3-src-detail">' + (last ? '上次同步 ' + esc(last) : '没有 last_sync') + ' · ' + esc(age)
            + (s && s.detail ? ' · ' + esc(String(s.detail)) : '') + '</span>'
            + '<span class="dl3-src-chip" data-tone="' + esc(st.tone) + '">' + esc(st.label) + '</span></div>';
        }).join('')
        + '</div><div class="dl3-muted" style="margin-top:5px">state / last_sync / age_hours 全部来自后端；前端不自己判断「是否新鲜」。</div></details>'
      : '')
    + '</section>';
}

/** 生命周期 tab 的计数：只用后端字段；merged 在没有关联字段时显示「未接入」而不是假 0。 */
export function stageCount(payload, stage) {
  const inbox = (payload && payload.inbox) || {};
  const counts = inbox.counts || {};
  const items = asList(inbox.items);
  if (stage === 'action') {
    const ta = inbox.tiers_active && typeof inbox.tiers_active === 'object' ? inbox.tiers_active : null;
    return ta ? num(ta.p0) + num(ta.p1) : items.filter((it) => lifecycleOf(it) === 'ACTIVE' && (tierOf(it) === 'p0' || tierOf(it) === 'p1')).length;
  }
  if (stage === 'merged') {
    const n = items.filter(hasCanonicalRef).length;
    return { n: n, gap: !items.some(hasCanonicalRef) };
  }
  const lc = { waiting: 'WAITING', scheduled: 'SCHEDULED', resolved: 'RESOLVED', archived: 'ARCHIVED' }[stage];
  return lc ? num(counts[lc]) : 0;
}

export function renderLifecycleNav3(payload, opts = {}) {
  const active = opts.active || 'action';
  return '<div class="dl3i-tabs dl2-tabs" role="tablist" aria-label="收件箱生命周期（后端 counts）">'
    + L3_STAGES.map((s) => {
      const c = stageCount(payload, s.id);
      const obj = c && typeof c === 'object' ? c : { n: c };
      const nHtml = obj.gap ? '<span class="n dl3i-gapn" title="后端还没有 related_task_ref / canonical_item_id">未接入</span>' : '<span class="n">' + num(obj.n) + '</span>';
      return '<button class="dl2-tab dl3i-tab" type="button" data-dl3-stage="' + esc(s.id) + '" aria-pressed="' + (active === s.id) + '">'
        + esc(s.label) + nHtml + '<span class="dl3i-tab-hint">' + esc(s.hint) + '</span></button>';
    }).join('')
    + '</div>'
    + (active === 'action' ? '' : '<div class="dl2-sec-sub" data-dl3-stage-hint="' + esc(active) + '">' + esc(STAGE_HINT[active] || '') + '</div>');
}

/** P2/P3 折叠区：默认不展开（20 条低价值项不得铺满主屏）。 */
export function renderCalmFold(tier, items, opts = {}) {
  const list = asList(items);
  const n = Number.isFinite(Number(opts.count)) ? num(opts.count) : list.length;
  const label = tier === 'p2' ? 'P2 普通信息（折叠摘要）' : 'P3 背景 / 后台区（默认折叠）';
  const hint = tier === 'p2' ? '默认折叠，展开可看明细；不占首屏' : '默认折叠；背景/存档性质，展开可看';
  return '<details class="dl3i-fold" data-dl3-fold="' + esc(tier) + '">'
    + '<summary><span class="dl3i-fold-title">' + esc(label) + ' · ' + n + ' 条</span><span class="dl3i-fold-hint">' + esc(hint) + '</span></summary>'
    + '<div class="dl3i-fold-body">'
    + (list.length
      ? list.slice(0, MAX_ROWS).map((it) => renderItem(it, opts)).join('')
      : '<div class="dl3-dim">这一档的条目不在本页展示范围内（后端 counts 仍为准）。</div>')
    + '</div></details>';
}

/** 默认「需要我处理」：P0/P1 主列表（最多 FOCUS_ROWS 件），其余折叠。 */
export function renderActionable(payload, opts = {}) {
  const inbox = (payload && payload.inbox) || {};
  const items = asList(inbox.items);
  const active = items.filter((it) => lifecycleOf(it) === 'ACTIVE');
  const hot = active.filter((it) => { const t = tierOf(it); return t === 'p0' || t === 'p1'; });
  const p2 = active.filter((it) => tierOf(it) === 'p2');
  const p3 = active.filter((it) => tierOf(it) === 'p3');
  const ta = inbox.tiers_active && typeof inbox.tiers_active === 'object' ? inbox.tiers_active : null;
  const hotCount = ta ? num(ta.p0) + num(ta.p1) : hot.length;
  const shown = hot.slice(0, FOCUS_ROWS);
  const rest = hot.slice(FOCUS_ROWS);
  const head = '<div class="dl2-sec-h"><span class="dl2-kicker">ACTION</span><h2 class="dl2-h2">需要你现在处理</h2>'
    + '<span class="dl2-sec-meta">' + hotCount + ' 件 · 档位/顺序由后端给，前端不重排</span></div>';
  if (!hot.length) {
    const trouble = sourceTrouble(payload && payload.system);
    const hasActive = active.length > 0;
    const tone = trouble ? 'bad' : 'ok';
    return '<section class="dl2-sec" data-accent="' + (trouble ? 'hot' : 'calm') + '" id="rn-focus">' + head
      + '<div class="dl2-sec-sub">' + esc(STAGE_HINT.action) + '</div>'
      + '<div class="dl2-empty" data-empty="empty" data-tone="' + tone + '">'
      + '<b>没有需要你现在处理的高优先级事项</b>'
      + (hasActive
        ? '活动面还有 ' + active.length + ' 条，但都不是 P0/P1（P2 已折叠成摘要、P3 在背景区），不占首屏。'
        : (trouble
          ? '活动面是空的，**同时来源侧有异常**：' + esc(trouble.text) + '。这不是“没有新内容”，可能只是同步没跑到新数据——先看下面的来源状态。'
          : '活动面是空的，来源侧也没有报异常：这属于“确实没有新内容”，不是读不到接口。旧通知都没有删除，可到「已归档」查。'))
      + '</div>'
      + (p2.length ? renderCalmFold('p2', p2, { ...opts, count: ta ? num(ta.p2) : p2.length }) : '')
      + (p3.length ? renderCalmFold('p3', p3, { ...opts, count: ta ? num(ta.p3) : p3.length }) : '')
      + '</section>';
  }
  return '<section class="dl2-sec" data-accent="hot" id="rn-focus">' + head
    + '<div class="dl2-sec-sub">默认只看 ACTIVE 且 P0/P1。展开任意一条可看来源、更新时间、推断依据、证据和关联任务；P2 折叠摘要、P3 在背景区。</div>'
    + shown.map((it) => renderItem(it, opts)).join('')
    + (rest.length
      ? '<details class="dl3i-fold" data-dl3-fold="hot-rest"><summary><span class="dl3i-fold-title">还有 ' + rest.length + ' 件 P0/P1（折叠）</span><span class="dl3i-fold-hint">默认只平铺前 ' + FOCUS_ROWS + ' 件，避免首屏铺满</span></summary>'
        + '<div class="dl3i-fold-body">' + rest.map((it) => renderItem(it, opts)).join('') + '</div></details>'
      : '')
    + (p2.length || (ta && num(ta.p2))
      ? renderCalmFold('p2', p2, { ...opts, count: ta ? num(ta.p2) : p2.length })
      : '')
    + (p3.length || (ta && num(ta.p3))
      ? renderCalmFold('p3', p3, { ...opts, count: ta ? num(ta.p3) : p3.length })
      : '')
    + '</section>';
}

/** 「已合并到任务」tab：后端有关联字段才显示条目，否则显式契约缺口（不按标题合并）。 */
export function renderMergedStage(payload, opts = {}) {
  const inbox = (payload && payload.inbox) || {};
  const items = asList(inbox.items);
  const merged = items.filter(hasCanonicalRef);
  const superseded = items.filter((it) => it && it.superseded_by);
  const head = '<div class="dl2-sec-h"><span class="dl2-kicker">MERGED</span><h2 class="dl2-h2">已合并到任务</h2>'
    + '<span class="dl2-sec-meta">' + (merged.length ? merged.length + ' 条带后端关联字段' : '后端未接入关联字段') + '</span></div>';
  if (merged.length) {
    const groups = new Map();
    for (const it of merged) {
      const k = String(it.related_task_ref || it.canonical_item_id);
      if (!groups.has(k)) groups.set(k, []);
      groups.get(k).push(it);
    }
    return '<section class="dl2-sec" data-accent="warm" id="rn-merged">' + head
      + '<div class="dl2-sec-sub">按后端给的 related_task_ref / canonical_item_id 分组；前端不自己合并。</div>'
      + Array.from(groups.entries()).map(([ref, list]) => '<div class="dl3i-merged-group"><div class="dl3i-merged-ref">关联任务 <code>' + esc(ref) + '</code> · ' + list.length + ' 条来源</div>'
        + list.map((it) => renderItem(it, opts)).join('') + '</div>').join('')
      + '</section>';
  }
  return '<section class="dl2-sec" data-accent="warm" id="rn-merged">' + head
    + '<div class="dl2-sec-sub">这一栏只在后端给出 <code>related_task_ref</code> / <code>canonical_item_id</code> 后才显示条目。当前 ' + items.length + ' 条通知里 <b>0</b> 条带这两个字段——这是<b>契约缺口</b>，不是“没有要合并的”。</div>'
    + '<div class="dl3i-gapbox" data-contract-gap="merged">' + gapChip('related_task_ref') + gapChip('canonical_item_id') + gapChip('dedup_reason') + gapChip('source_refs') + gapChip('evidence_refs') + '</div>'
    + '<ul class="dl3i-gap-list">'
    + '<li><b>不会用标题相似来合并</b>：GOAL 明确禁止前端按标题判断同一事件；模糊情况只能显示“可能重复/需确认”。</li>'
    + '<li>后端目前能给的替代关系：<code>superseded_by</code> 非空 ' + superseded.length + ' 条（这是通知同族替代，不等于“合并到任务”）。</li>'
    + '<li>补齐方式：<code>attention.inbox.items[]</code> 增加 <code>related_task_ref</code> / <code>canonical_item_id</code>，并给 <code>dedup_reason</code> 说明归并依据。</li>'
    + '</ul></section>';
}

/** 字段需求汇总：给后端 Codex 的显式契约缺口清单（10 项可选字段）。 */
export function renderContractGaps(payload) {
  const inbox = (payload && payload.inbox) || {};
  const items = asList(inbox.items);
  const rows = CONTRACT_FIELDS.map((key) => ({ key: key, n: items.filter((it) => fieldState(it, key).state === 'present').length }));
  const missing = rows.filter((r) => r.n === 0).length;
  return '<details class="dl2-sec" data-accent="calm" id="rn-contract-gaps">'
    + '<summary class="dl2-sec-h" style="cursor:pointer">'
    + '<span class="dl2-kicker">字段需求</span><h2 class="dl2-h2">后端契约缺口 · ' + missing + '/' + rows.length + ' 项完全未接入</h2>'
    + '<span class="dl2-sec-meta">只显示缺失，不补默认值</span>'
    + '</summary>'
    + '<div class="dl2-sec-sub">这些字段属于 GOAL_CODEX_BACKEND 的范围。补齐前，本页在条目详情里逐项标「未接入」；空值不会被当成 0/false。</div>'
    + '<table class="dl3i-gap-table"><thead><tr><th>字段</th><th>带值条数（共 ' + items.length + '）</th><th>作用</th></tr></thead><tbody>'
    + rows.map((r) => '<tr data-gap-field="' + esc(r.key) + '"><td>' + esc(CONTRACT_FIELD_LABEL[r.key] || r.key) + ' <code>' + esc(r.key) + '</code></td>'
      + '<td>' + (r.n === 0 ? '<span class="dl3-gap" data-missing="1">未接入</span>' : r.n + ' / ' + items.length) + '</td>'
      + '<td class="dl3-muted">' + esc(fieldWhy(r.key)) + '</td></tr>').join('')
    + '</tbody></table></details>';
}

function renderLifecycleStage(payload, life, opts = {}) {
  return renderInbox(payload, {
    lifecycle: life, hideTabs: true, collapseCalm: true, now: opts.now, busy: opts.busy,
  });
}

/** L3 页面主体：action / merged / waiting / scheduled / resolved / archived。 */
export function renderAttentionStage(payload, opts = {}) {
  const stage = opts.stage || 'action';
  if (stage === 'merged') return renderMergedStage(payload, opts);
  if (stage === 'waiting') return renderLifecycleStage(payload, 'WAITING', opts);
  if (stage === 'scheduled') return renderLifecycleStage(payload, 'SCHEDULED', opts);
  if (stage === 'resolved') return renderLifecycleStage(payload, 'RESOLVED', opts);
  if (stage === 'archived') return renderLifecycleStage(payload, 'ARCHIVED', opts);
  return renderActionable(payload, opts);
}

/** 口径说明（可折叠；告诉用户这些状态是谁定的，以及归档到底是什么）。 */
export function renderNotes() {
  return '<details class="dl2-sec" data-accent="calm" id="rn-notes">'
    + '<summary class="dl2-sec-h" style="cursor:pointer">'
    + '<span class="dl2-kicker">口径</span><h2 class="dl2-h2">这些状态是谁定的</h2>'
    + '</summary>'
    + '<div class="dl2-sec-sub">生命周期 / 档位 / 顺序全部来自 GET /api/attention（只读投影）：'
    + '前端只做分组与文案，不重排、不重算、不推导第二套生命周期，也不做第二套排名。'
    + '归档是软归档：PATCH /api/notifications/:id {"is_deleted":1}，行保留、可在「已归档」恢复，'
    + '这一页没有删除入口。降到 /api/recommended 时只显示它自己的四象限，并明确标注生命周期不可用。'
    + '（详细口径见 modules/recommend-notifications/README.md）</div>'
    + '</details>';
}

// ---------------------------------------------------------------------------
// 8 · 降级模式（/api/attention 不可用）：只用 /api/recommended 自己的字段
// ---------------------------------------------------------------------------
export function renderThresholds(cfg, describe) {
  if (!cfg && !describe) return '';
  const parts = [];
  if (cfg) {
    if (cfg.important_min !== undefined) parts.push('分数 ≥ ' + num(cfg.important_min) + ' 算「重要」');
    if (cfg.urgent_days !== undefined) parts.push(num(cfg.urgent_days) + ' 天内到点算「紧急」');
    if (cfg.overdue_days !== undefined) parts.push('待办逾期 ' + num(cfg.overdue_days) + ' 天内仍算「紧急」');
  }
  return '<details class="dl2-sec" data-accent="calm" id="rn-thresholds">'
    + '<summary class="dl2-sec-h" style="cursor:pointer">'
    + '<span class="dl2-kicker">口径</span><h2 class="dl2-h2">推荐方式（服务端阈值，前端只读）</h2>'
    + '</summary>'
    + '<div class="dl2-sec-sub">' + esc(describe || parts.join('；')) + '</div>'
    + '<div class="dl2-dim">判定在服务端 lib/recommended.mjs；这一页只显示，不重算。阈值入口不在这一页（POST /api/recommended）。</div>'
    + '</details>';
}

export function renderDegraded(recommended, opts = {}) {
  const now = opts.now || Date.now();
  const items = asList(recommended && recommended.items);
  const total = num(recommended && recommended.total) || items.length;
  const header = renderHeader(recommended, { mode: 'degraded', now, error: opts.attentionError });
  if (!items.length) return header + renderEmpty('degraded-empty');
  const shown = items.slice(0, MAX_ROWS);
  const backendCounts = (recommended && recommended.counts) || {};
  const groups = QUADRANT_ORDER.map((q) => ({
    q, total: num(backendCounts[q]),
    items: shown.filter((it) => String((it && it.quadrant) || 'other') === q),
  })).filter((g) => g.items.length || g.total > 0);
  const body = groups.map((g) => {
    const tier = QUADRANT_STYLE_TIER[g.q] || 'p3';
    const label = (g.items[0] && g.items[0].quadrant_label) || QUADRANT_LABEL[g.q] || g.q;
    const accent = tier === 'p0' ? 'hot' : (tier === 'p1' ? 'warm' : 'calm');
    // R4：组头计数用 /api/recommended 的 counts（后端权威），不拿"本页截断后的条数"冒充总数。
    const total = g.total || g.items.length;
    const meta = total + ' 条（后端四象限计数）'
      + (g.items.length < total ? ' · 本页展示 ' + g.items.length + ' 条，其余受 ' + MAX_ROWS + ' 条上限约束' : '');
    const body = g.items.length
      ? g.items.map((it) => renderItem(it, { mode: 'degraded', now, busy: opts.busy })).join('')
      : '<div class="dl2-dim">这一档本页没有展开（已到 ' + MAX_ROWS + ' 条展示上限），计数仍以上面数字为准。</div>';
    return '<section class="dl2-sec" data-accent="' + accent + '" data-quadrant="' + esc(g.q) + '">'
      + '<div class="dl2-sec-h"><span class="dl2-kicker">降级</span><h2 class="dl2-h2">' + esc(label) + '</h2>'
      + '<span class="dl2-sec-meta">' + meta + '</span></div>'
      + body
      + '</section>';
  }).join('');
  const hidden = items.length - shown.length;
  const note = hidden > 0
    ? '<div class="dl2-dim" style="margin:6px 0">共 ' + total + ' 条，这里只画前 ' + MAX_ROWS + ' 条（顺序由后端给，前端不重排）。</div>'
    : '';
  return header + note + body + renderDegradedExtras(recommended);
}

// ---------------------------------------------------------------------------
// 9 · 无日期任务（显式生命周期；没有日期 ≠ 永久保留）
// ---------------------------------------------------------------------------
const UNDATED_STATE = {
  triage: { label: '刚进来', chip: 'unknown' },
  needs_decision: { label: '等你决定', chip: 'inferred' },
  stale: { label: '已过时', chip: 'archived' },
};

export function renderUndatedItem(it = {}, opts = {}) {
  const id = String(it.id || '');
  const ref = String(it.ref_id || '');
  const busy = Boolean(opts.busy);
  const confirmAccept = opts.confirmAccept || '';
  const confirmDefer = opts.confirmDefer || '';
  const archived = Boolean(it.archived);
  const st = archived
    ? { label: '已归档', chip: 'archived' }
    : (UNDATED_STATE[String(it.state || 'triage')] || UNDATED_STATE.triage);
  const p = it.proposal || null;
  const when = !archived && p && p.start ? fmtLocal(p.start) : '';
  const conf = p && p.confidence ? '置信度 ' + String(p.confidence) : '';

  const meta = ['无日期'];
  if (it.age_days !== undefined) meta.push(num(it.age_days) + ' 天');
  if (it.source) meta.push('来源 ' + it.source);
  if (archived && it.disposition && it.disposition.at) meta.push('你归档于 ' + shortTime(it.disposition.at));

  const actions = [];
  if (when && ref) {
    const accepting = confirmAccept === id;
    actions.push('<button class="btn small primary" type="button" data-rn-undated-accept="' + esc(id) + '"'
      + ' data-ref="' + esc(ref) + '" data-time="' + esc(p.start) + '"' + (busy ? ' disabled' : '') + '>'
      + (accepting ? '再点一次：确认写入 ' + esc(when) + '？' : '确认并安排到 ' + esc(when)) + '</button>');
    const later = addDaysToLocal(p.start, 3);
    if (later) {
      actions.push('<button class="btn small" type="button" data-rn-undated-defer="' + esc(id) + '"'
        + ' data-ref="' + esc(ref) + '" data-time="' + esc(later) + '"' + (busy ? ' disabled' : '') + '>'
        + (confirmDefer === id ? '再点一次：延后到 ' + esc(fmtLocal(later)) + '？' : '延后 3 天') + '</button>');
    }
  }
  actions.push('<button class="btn small" type="button" data-rn-nav-tasks="1">去任务页</button>');
  if (ref && archived) {
    actions.push('<button class="btn small" type="button" data-rn-undated-restore="' + esc(ref) + '"'
      + (busy ? ' disabled' : '')
      + ' title="恢复：追加一条用户决策记录；任务行本来就没删">恢复</button>');
  } else if (ref) {
    actions.push('<button class="btn small" type="button" data-rn-undated-archive="' + esc(ref) + '"'
      + (busy ? ' disabled' : '')
      + ' title="归档：只追加一条用户决策记录，不删任务、不改状态；可在「无日期」里恢复">归档</button>');
  }

  const proposalHtml = when
    ? '<div class="dl2-item-why"><span class="dl2-chip" data-state="inferred">系统建议 · ' + esc(conf || '未给置信度') + '</span>'
      + ' <b>' + esc(when) + '</b> ' + esc(p.rationale || '') + '</div>'
    : '<div class="dl2-item-why">' + esc(it.proposal_note || '系统没有给出建议时间（未来 72 小时没有空档），需要你给一个日期。') + '</div>';
  const basis = p ? asList(p.basis) : [];
  const basisHtml = basis.length
    ? '<details class="dl2-reasons"><summary>推断依据 · ' + basis.length + ' 条</summary><ul>'
      + basis.map((b) => '<li>' + esc(b) + '</li>').join('') + '</ul></details>'
    : '';

  return '<div class="dl2-item" data-undated="' + esc(id) + '" data-state="' + esc(String(it.state || 'triage')) + '">'
    + '<div class="dl2-item-side" style="align-items:flex-start">' + chip(st.label, st.chip) + '</div>'
    + '<div>'
    + '<div class="dl2-item-title">' + esc(it.title || '') + '</div>'
    + proposalHtml
    + basisHtml
    + '<div class="dl2-item-meta">' + meta.map((x) => '<span>' + esc(x) + '</span>').join('') + '</div>'
    + '<div class="dl2-actions">' + actions.join('') + '</div>'
    + '</div>'
    + '<div class="dl2-item-side">'
    + (it.priority !== undefined ? '<span class="dl2-mono" title="后端给的任务优先级（不是这一页算的）">P' + num(it.priority) + '</span>' : '')
    + '</div>'
    + '</div>';
}

export function renderUndated(undated, opts = {}) {
  const items = asList(undated && undated.items);
  if (!items.length) return '';
  const counts = (undated && undated.counts) || {};
  // R2：主列表只放"仍在活动面"的条目；stale / 已归档各自收进折叠子段（仍可查、仍能安排/恢复）。
  const activeItems = items.filter((it) => !it.archived && String(it.state || '') !== 'stale');
  const staleItems = items.filter((it) => !it.archived && String(it.state || '') === 'stale');
  const archivedItems = items.filter((it) => it.archived);
  const shown = activeItems.slice(0, MAX_UNDATED_ROWS);
  const hidden = activeItems.length - shown.length;
  return '<details class="dl2-sec" data-accent="calm" id="rn-undated">'
    + '<summary class="dl2-sec-h" style="cursor:pointer">'
    + '<span class="dl2-kicker">UNDATED</span>'
    + '<h2 class="dl2-h2">无日期的任务 ' + num(undated.total) + ' 条</h2>'
    + '<span class="dl2-sec-meta">' + num(counts.triage) + ' 刚进来 · ' + num(counts.needs_decision) + ' 等你决定 · '
    + num(counts.stale) + ' 已过时（默认移出活动面） · ' + num(counts.archived) + ' 已归档（可恢复）</span>'
    + '</summary>'
    + '<div class="dl2-sec-sub">没有日期 ≠ 永久保留：系统只给建议、不替你承诺，点「确认」才写进任务。'
    + '归档/恢复只追加一条用户决策记录（不删任务行、不改任务状态），归档后仍留在下面、可以恢复。</div>'
    + shown.map((it) => renderUndatedItem(it, opts)).join('')
    + (hidden > 0 ? '<div class="dl2-dim" style="margin:6px 0">活动中的无日期任务共 ' + activeItems.length + ' 条，这里先列 '
      + MAX_UNDATED_ROWS + ' 条（按后端给的存在天数排序）。</div>' : '')
    + (staleItems.length
      ? '<details class="dl2-reasons" data-undated-group="stale" style="margin-top:8px"><summary>已过时 '
        + staleItems.length + ' 条（默认移出活动面，仍可查 / 可安排日期）</summary>'
        + staleItems.map((it) => renderUndatedItem(it, opts)).join('') + '</details>'
      : '')
    + (archivedItems.length
      ? '<details class="dl2-reasons" data-undated-group="archived" style="margin-top:8px"><summary>已归档 '
        + archivedItems.length + ' 条（行不删，可恢复）</summary>'
        + archivedItems.map((it) => renderUndatedItem(it, opts)).join('') + '</details>'
      : '')
    + '</details>';
}

// ---------------------------------------------------------------------------
// 10 · 决策日志（只在降级模式下能拿到：/api/recommended 自带 decisions）
// ---------------------------------------------------------------------------
export const OUTCOME_LABEL = {
  observed: '观察到', surfaced: '推给了你', pending: '攒着待确认', deferred: '这次没推',
  suppressed: '压住了', served: '被这一页取走', delivered: '推送成功', failed: '失败',
  unknown: '说不清',
};
const OUTCOME_CLS = {
  observed: 'pending', surfaced: 'p0', delivered: 'p0', pending: 'pending',
  deferred: 'off', suppressed: 'off', served: 'status', failed: 'p0', unknown: 'off',
};
export const KIND_LABEL = {
  source: '来源', relevance: '相关度', priority: '重要性', autopush: '自动推送',
  notification: '通知', delivery: '送达', unknown: '其它',
};

function shortTime(ms) {
  const d = new Date(Number(ms) || 0);
  if (Number.isNaN(d.getTime()) || !ms) return '';
  const p2 = (n) => String(n).padStart(2, '0');
  return p2(d.getMonth() + 1) + '-' + p2(d.getDate()) + ' ' + p2(d.getHours()) + ':' + p2(d.getMinutes());
}

export function renderDecisions(payload = null) {
  const items = (payload && Array.isArray(payload.items)) ? payload.items : [];
  const summary = (payload && payload.summary) || { total: 0, by_kind: {}, by_outcome: {} };
  const counts = Object.entries(summary.by_outcome || {})
    .map(([k, n]) => (OUTCOME_LABEL[k] || k) + ' ' + n).join(' · ');
  if (!items.length) {
    return '<div class="card mt" id="rn-decisions"><h3 style="margin:0">🧾 决策记录 <span class="muted">系统当时怎么决定的</span></h3>'
      + '<div class="dim" style="margin-top:6px">还没有记录。下一次数据源同步 / 自动推送 / 打开这一页时就会开始记（只记结论与依据，不记正文）。</div></div>';
  }
  return '<div class="card mt" id="rn-decisions">'
    + '<div class="between" style="flex-wrap:wrap;gap:8px"><h3 style="margin:0">🧾 决策记录 <span class="muted">系统当时怎么决定的</span></h3>'
    + '<span class="dim">最近 ' + items.length + ' 条 · ' + (counts || '（无分类计数）') + '</span></div>'
    + '<div class="dim" style="margin:6px 0 8px">每条都带原因与发生次数；同一个判断反复发生只累加次数（表不会被刷屏撑爆）。</div>'
    + items.map((d) => '<div class="list-item">'
      + '<div class="flex" style="gap:6px;flex-wrap:wrap;align-items:center">'
      + '<span class="pill ' + (OUTCOME_CLS[d.outcome] || 'off') + '">' + (OUTCOME_LABEL[d.outcome] || d.outcome) + '</span>'
      + '<span class="pill off">' + (KIND_LABEL[d.kind] || d.kind) + '</span>'
      + (Number(d.seen_count) > 1 ? '<span class="dim">×' + esc(d.seen_count) + '</span>' : '')
      + '</div>'
      + '<div class="title">' + esc(d.describe || d.subject || '') + '</div>'
      + '<div class="meta">' + [shortTime(d.last_at || d.at), d.source, d.reason_code].filter(Boolean).map(esc).join(' · ') + '</div>'
      + '</div>').join('')
    + '</div>';
}

export function renderDegradedExtras(recommended) {
  const thresholds = renderThresholds(recommended && recommended.cfg, recommended && recommended.describe);
  const decisions = renderDecisions(recommended && recommended.decisions);
  return '<div class="dl2-col">' + thresholds
    + '<details class="dl2-sec" data-accent="calm" id="rn-decisions-wrap">'
    + '<summary class="dl2-sec-h" style="cursor:pointer"><span class="dl2-kicker">可观测</span>'
    + '<h2 class="dl2-h2">系统当时怎么决定的</h2>'
    + '<span class="dl2-sec-meta">决策日志随 /api/recommended 返回</span></summary>'
    + decisions + '</details></div>';
}

// ---------------------------------------------------------------------------
// 11 · 整页渲染（纯函数，mount 只用它画）
// ---------------------------------------------------------------------------
export function renderPage(state = {}) {
  const mode = state.mode || 'attention';
  const payload = state.payload || null;
  const now = state.now || Date.now();
  const busy = state.busy instanceof Set ? state.busy.size > 0 : Boolean(state.busy);
  const stage = state.stage || 'action';
  const wrap = (inner) => '<div class="dl2 dl3i" id="recommend-notifications" data-mode="' + esc(mode) + '" data-stage="' + esc(stage) + '">' + inner + '</div>';
  if (mode === 'loading') {
    return wrap('<div class="dl2-empty dl3i-loading"><b>正在读取注意力投影…</b><div class="dl3-muted">先画这一帧：数据源慢时也不会整页空白。</div></div>');
  }
  if (mode === 'offline' || !payload) {
    return wrap(renderEmpty('offline', { attentionError: state.attentionError, fallbackError: state.fallbackError, lastOk: state.lastOk }));
  }
  if (mode === 'degraded' || !isAttentionPayload(payload)) {
    return wrap(renderDegraded(payload, { now, busy, attentionError: state.attentionError }));
  }
  return wrap(
    renderHeader(payload, { now, compact: true })
    + renderSourceBanner(payload, { now })
    + renderLifecycleNav3(payload, { active: stage })
    + renderAttentionStage(payload, { stage, now, busy })
    + renderUndated(payload.undated, { now, confirmAccept: state.confirmAccept, confirmDefer: state.confirmDefer, busy })
    + renderContractGaps(payload)
    + renderNotes()
  );
}

// ---------------------------------------------------------------------------
// 12 · mount：取数 + 归档/恢复 + 无日期任务写回（用户确认才写）
// ---------------------------------------------------------------------------
/**
 * 幂等引入 L3 样式：Lead 会在 index.html 加 link；这里再兜底一次（同一文件已存在就跳过），
 * 这样模块单独挂载/截图时样式不会丢。不改 index.html。
 */
function ensureInboxCss() {
  if (typeof document === 'undefined' || !document.head) return;
  const files = ['/display-layer-3.css?v=20261023a', '/display-layer-3-inbox.css?v=20261023a'];
  const links = Array.from(document.querySelectorAll('link[rel="stylesheet"]'));
  for (const href of files) {
    const name = href.split('?')[0].split('/').pop();
    const exists = links.some((l) => String(l.getAttribute('href') || '').split('?')[0].endsWith(name));
    if (exists) continue;
    const link = document.createElement('link');
    link.rel = 'stylesheet';
    link.href = href;
    link.setAttribute('data-dl3-owner', 'recommend-notifications');
    document.head.appendChild(link);
  }
}

export async function mount(el, ctx = {}) {
  const { api, toast = () => {}, nav = null } = ctx;
  const LAST_OK_KEY = 'cairn.inbox3.lastOk';
  const readLastOk = () => {
    try { const raw = window.localStorage.getItem(LAST_OK_KEY); return raw ? JSON.parse(raw) : null; } catch (e) { return null; }
  };
  const rememberOk = (p) => {
    try {
      window.localStorage.setItem(LAST_OK_KEY, JSON.stringify({ at: Date.now(), generated_at: (p && p.generated_at) || null }));
    } catch (e) { /* localStorage 不可用就算了：只是“上次成功读取”的提示 */ }
  };
  const state = {
    mode: 'loading', payload: null, stage: 'action', lifecycle: 'ACTIVE', tier: 'all',
    busy: new Set(), attentionError: null, fallbackError: null, lastOk: readLastOk(),
    confirmAccept: '', confirmDefer: '',
  };

  const draw = () => { el.innerHTML = renderPage({ ...state, now: Date.now() }); bind(); };
  const setBusy = (id, on) => { if (on) state.busy.add(String(id)); else state.busy.delete(String(id)); };

  ensureInboxCss();
  draw();   // 先画 loading 帧：/api/attention 实测可能 8s+，旧实现会整页空白

  async function load() {
    state.attentionError = null;
    state.fallbackError = null;
    try {
      const p = await api('GET', '/api/attention');
      if (!isAttentionPayload(p)) throw new Error('返回不是 attention.v1');
      state.payload = p;
      state.mode = 'attention';
      rememberOk(p);
      state.lastOk = readLastOk();
    } catch (e1) {
      state.attentionError = (e1 && e1.message) || String(e1);
      try {
        const p2 = await api('GET', '/api/recommended');
        state.payload = p2;
        state.mode = 'degraded';
      } catch (e2) {
        state.payload = null;
        state.mode = 'offline';
        state.fallbackError = (e2 && e2.message) || String(e2);
        state.lastOk = readLastOk();
      }
    }
    state.busy.clear();
    draw();
  }

  // 普通通知的归档/恢复：PATCH /api/notifications/:id {is_deleted:1|0}（软归档，行保留）。
  // 成功后**重新拉一遍 /api/attention**再画（不靠只改本地数组，避免和后端不一致）。
  async function archive(id, want) {
    if (state.busy.has(String(id))) return;
    setBusy(id, true);
    draw();
    try {
      const res = await api('PATCH', '/api/notifications/' + encodeURIComponent(id), { is_deleted: want ? 1 : 0 });
      const persisted = want ? Number(res && res.is_deleted) === 1 : Number(res && res.is_deleted) === 0;
      if (!persisted) {
        toast('服务端没有确认' + (want ? '归档' : '恢复') + '（返回的 is_deleted 不是 ' + (want ? 1 : 0) + '）', 'red');
        setBusy(id, false);
        draw();
        return;
      }
      toast(want ? '已归档（没删；到「已归档」里可恢复）' : '已恢复');
      await load();
    } catch (e) {
      toast((want ? '归档' : '恢复') + '失败：' + ((e && e.message) || e), 'red');
      setBusy(id, false);
      draw();
    }
  }

  // 无日期任务的归档/恢复：POST /api/attention/disposition（只追加用户决策记录，不删任务行）。
  async function disposition(ref, want) {
    const key = 'disposition:' + ref;
    if (!ref || state.busy.has(key)) return;
    setBusy(key, true);
    draw();
    try {
      const res = await api('POST', '/api/attention/disposition', {
        task_id: ref, action: want ? 'archive' : 'restore',
      });
      const outcome = String((res && res.outcome) || '');
      if (want ? outcome !== 'archived' : outcome !== 'restored') {
        toast('服务端没有确认' + (want ? '归档' : '恢复') + '（outcome=' + (outcome || '空') + '）', 'red');
        setBusy(key, false);
        draw();
        return;
      }
      toast(want ? '已归档（任务行还在；在「无日期」里可恢复）' : '已恢复');
      await load();
    } catch (e) {
      toast((want ? '归档' : '恢复') + '失败：' + ((e && e.message) || e), 'red');
      setBusy(key, false);
      draw();
    }
  }

  async function writeTaskDue(ref, dueAt) {
    try {
      await api('PATCH', '/api/tasks/' + encodeURIComponent(ref), { due_at: dueAt });
      toast('已写进任务：' + fmtLocal(dueAt) + '（以后端为准）');
      state.confirmAccept = '';
      state.confirmDefer = '';
      await load();
    } catch (e) {
      toast('写入失败：' + ((e && e.message) || e), 'red');
    }
  }

  function bind() {
    // L3 生命周期导航（默认 action = 需要我处理）
    el.querySelectorAll('[data-dl3-stage]').forEach((b) => {
      b.onclick = () => {
        state.stage = b.getAttribute('data-dl3-stage') || 'action';
        state.tier = 'all';
        draw();
      };
    });
    el.querySelectorAll('[data-rn-life]').forEach((b) => {
      b.onclick = () => {
        state.lifecycle = b.getAttribute('data-rn-life') || 'ACTIVE';
        state.tier = 'all';
        draw();
      };
    });
    el.querySelectorAll('[data-rn-tier]').forEach((b) => {
      b.onclick = () => { state.tier = b.getAttribute('data-rn-tier') || 'all'; draw(); };
    });
    el.querySelectorAll('[data-rn-archive]').forEach((b) => {
      b.onclick = () => archive(b.getAttribute('data-rn-archive'), true).catch(() => {});
    });
    el.querySelectorAll('[data-rn-restore]').forEach((b) => {
      b.onclick = () => archive(b.getAttribute('data-rn-restore'), false).catch(() => {});
    });
    el.querySelectorAll('[data-rn-retry]').forEach((b) => {
      b.onclick = () => { state.mode = 'loading'; draw(); load().catch(() => {}); };
    });
    el.querySelectorAll('[data-rn-nav-tasks]').forEach((b) => {
      b.onclick = () => {
        if (typeof nav === 'function') nav('tasks');
        else toast('从左侧导航进「任务」页，就能给这条任务定日期', '');
      };
    });
    el.querySelectorAll('[data-rn-undated-archive]').forEach((b) => {
      b.onclick = () => disposition(b.getAttribute('data-rn-undated-archive'), true).catch(() => {});
    });
    el.querySelectorAll('[data-rn-undated-restore]').forEach((b) => {
      b.onclick = () => disposition(b.getAttribute('data-rn-undated-restore'), false).catch(() => {});
    });
    el.querySelectorAll('[data-rn-undated-accept]').forEach((b) => {
      b.onclick = () => {
        const id = b.getAttribute('data-rn-undated-accept');
        const ref = b.getAttribute('data-ref');
        const time = b.getAttribute('data-time');
        if (state.confirmAccept !== id) {
          state.confirmAccept = id;
          state.confirmDefer = '';
          draw();
          return;
        }
        writeTaskDue(ref, time).catch(() => {});
      };
    });
    el.querySelectorAll('[data-rn-undated-defer]').forEach((b) => {
      b.onclick = () => {
        const id = b.getAttribute('data-rn-undated-defer');
        const ref = b.getAttribute('data-ref');
        const time = b.getAttribute('data-time');
        if (state.confirmDefer !== id) {
          state.confirmDefer = id;
          state.confirmAccept = '';
          draw();
          return;
        }
        writeTaskDue(ref, time).catch(() => {});
      };
    });
    const again = el.querySelector('#rn-refresh');
    if (again) again.onclick = () => { again.disabled = true; load().catch(() => {}); };
  }

  await load();
  return { rerender: draw, reload: load };
}