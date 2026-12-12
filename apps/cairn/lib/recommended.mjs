// recommended.mjs —— 把「通知」按 **重要 / 紧急** 两个维度重新标注，供「推荐通知」页使用。
//
// 为什么单独一个纯函数：页面只负责画，判断逻辑要能离线测；而且**复用**
// lib/priority.mjs 的 scoreImportance（它已经算了"重要性分"与"还剩几天"），不新造第三套评分。
//
// 用户的要求：每条通知都标出「是否重要」「是否紧急」。两个维度**互相独立**：
//   * 重要 = **这条自己**的重要性分落在高档（score ≥ 70）
//   * 紧急 = 需要现在动手：**有真实截止时间**、且 3 天内（含今天）到点，或待办逾期 ≤ 7 天
// 四象限：紧急且重要 / 紧急 / 重要 / 一般。
//
// 2026-10-15 收紧口径（有实测数据支撑，见 work/ops/47·48·49 三个只读探针）：
//   ① 走宽松版（"有截止就 ≤3 天就算紧急"）时，371 条通知里 351 条被判「紧急」——
//      因为几周前同步进来的旧通知，提醒时间都是过去时。旧通知不算"紧急"。
//   ② "来源是重点来源（priority=1）就算重要"：实测 249/371 条来自重点来源，照旧口径
//      有 263/371 条（71%）会挂上「重要」，这一页就失去区分力了。
//      重点来源这个信号仍在（payload 里有 priority_source），
//      界面另给一枚「重点来源」小标，但**不冒充**「重要」。
//   ③ 外部同步进来的公告，"提醒时间"是同步那一刻顺手填的（见 lib/connector-notify.mjs）。
//      不排掉它们，教务处那 19 条公告一进来就全是「紧急」。
import { scoreImportance } from './priority.mjs';
import { isBackfilledConnectorNotification } from './connector-notify.mjs';
import { createDecisionLog } from './decision-log.mjs';

export const RECOMMENDED_SCHEMA = 'recommended-notifications.v1';
export const URGENT_DAYS = 3;
/** 待办逾期多少天以内还算"紧急"（更久就是单纯积压，不再天天提示你）。 */
export const OVERDUE_GRACE_DAYS = 7;

/** 「推荐方式」存哪儿：与"我的未来规划"同一张 sync_state 表，纯文本键值，不用改表。 */
export const RECOMMENDED_CFG_KEY = 'recommended_cfg_json';

/**
 * 推荐方式的默认值（＝用户没调过时的行为，与收紧口径后的实测结果一致）。
 * 四个旋钮都有人话解释，页面上「⚙ 推荐设置」直接改的就是它们：
 *   important_min  分数 ≥ 它才算「重要」（默认 70）
 *   urgent_days    几天内到点算「紧急」（默认 3）
 *   overdue_days   待办逾期几天内还算「紧急」（默认 7）
 *   default_filter 打开页面默认看哪一档
 */
export const DEFAULT_RECOMMENDED_CFG = Object.freeze({
  important_min: 70,
  urgent_days: URGENT_DAYS,
  overdue_days: OVERDUE_GRACE_DAYS,
  default_filter: 'all',
});

export const FILTER_KEYS = ['all', 'urgent_important', 'urgent', 'important', 'other'];

/** 用户填什么都别崩：越界的数字夹回范围，认不出的视图回落到 all。 */
export function normalizeRecommendedCfg(raw) {
  const c = raw && typeof raw === 'object' ? raw : {};
  const num = (v, d, lo, hi) => {
    const n = Math.round(Number(v));
    if (!Number.isFinite(n)) return d;
    return Math.min(hi, Math.max(lo, n));
  };
  return {
    important_min: num(c.important_min, DEFAULT_RECOMMENDED_CFG.important_min, 30, 100),
    urgent_days: num(c.urgent_days, DEFAULT_RECOMMENDED_CFG.urgent_days, 0, 30),
    overdue_days: num(c.overdue_days, DEFAULT_RECOMMENDED_CFG.overdue_days, 0, 60),
    default_filter: FILTER_KEYS.includes(c.default_filter) ? c.default_filter : 'all',
    updated_at: Number(c.updated_at) || null,
  };
}

/** 把设置说成人话（页面上显示，避免"改了什么我自己看不懂"）。 */
export function describeRecommendedCfg(raw) {
  const c = normalizeRecommendedCfg(raw);
  return `分数 ≥ ${c.important_min} 算「重要」；${c.urgent_days} 天内到点算「紧急」；`
    + `待办逾期 ${c.overdue_days} 天内仍算「紧急」；打开时默认看「${QUADRANT_LABEL[c.default_filter] || '全部'}」。`;
}

export const QUADRANT = Object.freeze({
  BOTH: 'urgent_important',
  URGENT: 'urgent',
  IMPORTANT: 'important',
  OTHER: 'other',
});

export const QUADRANT_LABEL = Object.freeze({
  urgent_important: '紧急且重要',
  urgent: '紧急',
  important: '重要',
  other: '一般',
});

const ORDER = { urgent_important: 0, urgent: 1, important: 2, other: 3 };

/** 一条通知 → 带标注的对象。纯函数；ctx 用 buildPlanContext 造，缺省也能跑（只是没有规划命中）。 */
export function annotate(notification = {}, ctx = {}, opts = {}) {
  const cfg = opts.cfg ? { ...DEFAULT_RECOMMENDED_CFG, ...opts.cfg } : DEFAULT_RECOMMENDED_CFG;
  const source = String(notification.source || '').replace(/^connector:/, '');
  const item = {
    title: notification.title || '',
    notes: notification.message || '',
    source,
    due_at: notification.trigger_at || null,
    // ddl 是"我该做的事"，过期了更该处理；其余按提醒/信息看
    kind: source === 'ddl' ? 'task' : 'reminder',
  };
  const r = scoreImportance(item, ctx, opts);
  const daysLeft = r.daysLeft;
  // 「补录型」同步条目没有真实截止时间：那个提醒时间只是同步时刻，不该算"紧急"
  const hasDeadline = !isBackfilledConnectorNotification(notification);
  const urgent = hasDeadline && daysLeft !== null
    && ((daysLeft >= 0 && daysLeft <= cfg.urgent_days)
      || (item.kind === 'task' && daysLeft < 0 && daysLeft >= -cfg.overdue_days));
  // 「重要」按用户设的门槛来（默认 70，等于原来的高档线）
  const important = r.score >= cfg.important_min;
  const quadrant = (urgent && important) ? QUADRANT.BOTH
    : urgent ? QUADRANT.URGENT
      : important ? QUADRANT.IMPORTANT : QUADRANT.OTHER;
  return {
    id: notification.id,
    title: notification.title || '',
    message: notification.message || '',
    source,                                   // 去掉 connector: 前缀，界面直接显示"canvas"
    source_raw: notification.source || '',
    priority_source: Number(notification.priority) === 1,   // 用户勾的"重点来源"
    url: notification.url || null,
    trigger_at: notification.trigger_at || null,
    days_left: daysLeft,
    has_deadline: hasDeadline,               // 界面据此把"今天截止"改成"无截止"
    important,
    urgent,
    quadrant,
    quadrant_label: QUADRANT_LABEL[quadrant],
    score: r.score,
    band: r.band,
    why: r.why,
    reasons: r.reasons,
  };
}

/** 一批通知 → 排序好的结果（先"又急又重要"，再按分数/时间）。 */
export function annotateAll(notifications = [], ctx = {}, opts = {}) {
  const items = (notifications || []).map((n) => annotate(n, ctx, opts));
  items.sort((a, b) => (ORDER[a.quadrant] - ORDER[b.quadrant])
    || (b.score - a.score)
    || String(a.trigger_at || '9999').localeCompare(String(b.trigger_at || '9999')));
  const counts = { urgent_important: 0, urgent: 0, important: 0, other: 0 };
  for (const it of items) counts[it.quadrant] += 1;
  const bySource = {};
  for (const it of items) bySource[it.source || '(无来源)'] = (bySource[it.source || '(无来源)'] || 0) + 1;
  return { schema: RECOMMENDED_SCHEMA, total: items.length, counts, counts_by_source: bySource, items };
}

/**
 * 「推荐通知」那一页的接口（GET 取数 / POST 存"推荐方式"）。
 * 放在 lib 里而不是主程序：主程序有 2100 行闸门，接线只留一行。
 */
export function createRecommendedRoutes(ctx = {}) {
  const { store, sendJson, readBody, context } = ctx;
  // 决策日志（可观测性闭环 Phase 3）：这一页**取数**就是一次"通知被展示"的决策，
  // 如实记下来（`served` ≠ 你看过了），并在返回里带上最近的决定，界面直接能读。
  const decisions = typeof store.appendDecision === 'function' ? createDecisionLog({ store }) : null;

  const getCfg = () => {
    try { return normalizeRecommendedCfg(JSON.parse(store.getSync(RECOMMENDED_CFG_KEY) || 'null')); }
    catch { return { ...DEFAULT_RECOMMENDED_CFG }; }
  };

  const setCfg = (patch) => {
    const next = normalizeRecommendedCfg({ ...getCfg(), ...(patch && typeof patch === 'object' ? patch : {}), updated_at: Date.now() });
    store.setSync(RECOMMENDED_CFG_KEY, JSON.stringify(next));
    return next;
  };

  const handles = (p, method) => p === '/api/recommended' && (method === 'GET' || method === 'POST');

  async function handle(req, res) {
    if (req.method === 'POST') {
      const body = await readBody(req).catch(() => ({}));
      const cfg = setCfg(body && body.cfg ? body.cfg : body);
      return sendJson(res, 200, { ok: true, cfg, describe: describeRecommendedCfg(cfg) });
    }
    const cfg = getCfg();
    const rows = store.listNotifications().filter((n) => !n.is_deleted);
    const payload = annotateAll(rows, context ? context() : {}, { cfg });
    if (decisions) {
      try {
        decisions.record({
          kind: 'notification', outcome: 'served', reason_code: 'served-page',
          subject: `${payload.total} 条通知被这一页取走展示（不等于你看过）`,
          subject_id: 'recommended-page', source: 'recommended',
          refs: [`urgent_important=${payload.counts.urgent_important}`, `total=${payload.total}`],
          context: { cfg, counts: payload.counts, describe: describeRecommendedCfg(cfg) },
        });
      } catch { /* 记不上不影响取数 */ }
    }
    return sendJson(res, 200, {
      ...payload,
      cfg,
      describe: describeRecommendedCfg(cfg),
      decisions: decisions ? decisions.list({ limit: 20 }) : null,
    });
  }

  return { handles, handle, getCfg, setCfg };
}
