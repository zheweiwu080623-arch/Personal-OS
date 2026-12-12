// decision-log.mjs —— 「系统当时为什么这么做」的**只追加**记录（可观测性闭环 · Phase 3）
//
// 要回答的问题（按重要性排）：
//   这条信息为什么被推给你 / 被压住 / 被丢掉？当时依据是什么？它到底有没有送到你面前？
//
// 三条纪律：
//   1) **只记已有决策**，不引入新评分模型 —— 这里只做"把算好的结果记下来"；
//   2) **只追加**：同一个决策重复发生（同一天、同一条、同结果、同原因）只累加 `seen_count`，
//      不写第二行（幂等；刷新页面不会把表撑爆）；
//   3) **不知道就记不知道**：来源取不到、选项缺失时留空并写 `reason_code='unknown'`，
//      不编一个"大概是……"。
//
// 刻意**不记**：模型的隐藏思维链、正文内容、任何凭据。只记"结论 + 依据引用 + 结果"。

export const DECISION_SCHEMA = 'cairn.decision-log.v1';

/** 决策发生在哪一层。 */
export const KINDS = Object.freeze([
  'source',       // 来源：同步成功/失败/太旧
  'relevance',    // 相关度裁决：推给你 / 待确认 / 建议忽略
  'priority',     // 重要性排序
  'autopush',     // 自动推送：选中 / 跳过（含跳过原因）
  'notification', // 通知被展示（页面取数）
  'delivery',     // 送达结果：手机推送成功 / 失败
  'disposition',  // 用户处置：归档 / 恢复（Display Layer 2.0 的无日期事项生命周期；只追加，不删行）
]);

/** 一条决策最后落成了什么。 */
export const OUTCOMES = Object.freeze([
  'observed',    // 来源观察到了（同步成功，数据进了系统）
  'surfaced',    // 送到你面前了
  'pending',     // 攒着待你确认
  'deferred',    // 这次没推（下次可能推）
  'suppressed',  // 判为无关/重复，压住
  'served',      // 被取走展示（不等于你看了）
  'delivered',   // 推送确认成功
  'failed',      // 尝试了但失败
  'unknown',     // 数据不够，说不清
  'archived',    // 用户明确归档（从活动注意力面移出，记录保留）
  'restored',    // 用户把归档项恢复回活动面
]);

/** 跳过/压住的常见原因（人话），界面与文档都引用这里。 */
export const REASON_LABELS = Object.freeze({
  'relevance-push': '相关度裁决：推给你',
  'relevance-review': '相关度裁决：拿不准，待你确认',
  'relevance-drop': '相关度裁决：与你无关，建议忽略',
  'profile-disabled': '画像未启用，沿用原有行为',
  'below-threshold': '重要性没到自动推送阈值',
  'too-far': '还太远（超出推送窗口）',
  'expired': '已经过期',
  'cooldown': '冷却期内推过同一条',
  'already-pushed': '这条已经推过',
  'no-channel': '没开任何推送渠道',
  'autopush-disabled': '自动推送是关的（默认关）',
  'max-per-run': '这次已经推满上限',
  'sync-ok': '来源同步成功',
  'sync-failed': '来源同步失败',
  'autopush-selected': '被自动推送选中',
  'served-page': '被「推荐通知」页取走展示',
  'bark-ok': '手机推送成功',
  'bark-failed': '手机推送失败',
  'unknown': '数据不足，说不清（如实记为未知）',
  'user-archived': '你把它归档了（行保留，可恢复）',
  'user-restored': '你把它恢复到活动面',
});

const DAY = 86400000;
const clip = (v, n) => String(v == null ? '' : v).replace(/\s+/g, ' ').trim().slice(0, n);
/** 分数：**没有就留空**（不能把 null 变成 0 —— 那会凭空多出"0 分"这个结论）。 */
const numOrNull = (v) => {
  if (v === null || v === undefined || v === '') return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
};

/** 补齐一条决策的全部字段（越界/缺失都收敛成安全值）。 */
export function normalizeDecision(rec = {}, { now = Date.now() } = {}) {
  const at = Number(rec.at) || now;
  return {
    at,
    kind: KINDS.includes(rec.kind) ? rec.kind : 'unknown',
    outcome: OUTCOMES.includes(rec.outcome) ? rec.outcome : 'unknown',
    reason_code: clip(rec.reason_code || 'unknown', 60),
    reason: clip(rec.reason || REASON_LABELS[rec.reason_code] || '', 300),
    subject: clip(rec.subject, 200),
    subject_id: clip(rec.subject_id, 120),
    source: clip(rec.source, 80),
    score: numOrNull(rec.score),
    band: rec.band ? clip(rec.band, 20) : null,
    quadrant: rec.quadrant ? clip(rec.quadrant, 30) : null,
    refs: Array.isArray(rec.refs) ? rec.refs.slice(0, 12).map((x) => clip(x, 160)) : [],
    context: rec.context && typeof rec.context === 'object' ? rec.context : null,
    actor: clip(rec.actor || 'system', 40),
  };
}

/**
 * 幂等键：同一天 + 同一层 + 同一个对象 + 同一结果 + 同一原因 = 同一条决策。
 * 页面一天被刷新 50 次，表里也只该有 1 行（`seen_count` 记 50）。
 */
export function decisionKey(rec = {}) {
  const day = new Date(Number(rec.at) || Date.now()).toISOString().slice(0, 10);
  return [rec.kind, rec.subject_id || rec.subject || '', rec.outcome, rec.reason_code || '', day]
    .join('|').slice(0, 300);
}

/** 一句话说清一条决策（界面与文档共用）。 */
export function describeDecision(rec = {}) {
  const label = REASON_LABELS[rec.reason_code] || rec.reason || '（没有记录原因）';
  const what = rec.subject ? `「${rec.subject}」` : '';
  const extra = [];
  if (rec.score !== null && rec.score !== undefined) extra.push(`${rec.score} 分`);
  if (rec.band) extra.push(rec.band);
  if (rec.quadrant) extra.push(rec.quadrant);
  const tail = (rec.reason && rec.reason !== label) ? `：${rec.reason}` : '';
  return `${what}${label}${extra.length ? `（${extra.join(' · ')}）` : ''}${tail}`.trim();
}

/** 一批决策 → 计数（按层与结果各来一份）+ 最近发生的几条。 */
export function summarizeDecisions(rows = []) {
  const byKind = {};
  const byOutcome = {};
  for (const r of rows) {
    byKind[r.kind] = (byKind[r.kind] || 0) + 1;
    byOutcome[r.outcome] = (byOutcome[r.outcome] || 0) + 1;
  }
  return { total: rows.length, by_kind: byKind, by_outcome: byOutcome };
}

/**
 * 绑定到 store 的决策日志。`store` 必须是 Cairn 自己的库（唯一存储层）——
 * 这一层不建平行数据库，也不写文件。
 */
export function createDecisionLog({ store, now = () => Date.now(), limit = 200 } = {}) {
  if (!store || typeof store.appendDecision !== 'function') {
    throw new Error('decision-log 需要一个带 appendDecision 的 store');
  }
  return {
    /** 记一条（幂等）。返回落库后的记录。 */
    record(rec) {
      const full = normalizeDecision(rec, { now: now() });
      full.dedup_key = decisionKey(full);
      return store.appendDecision(full);
    },
    /** 记一批（调用方给的关键决策点，通常一次几条）。 */
    recordAll(list = []) {
      const out = [];
      for (const rec of list) out.push(this.record(rec));
      return out;
    },
    /** 读最近若干条（只读，给界面/接口用）。 */
    list({ limit: n = 50, kind = null, outcome = null, since = null } = {}) {
      const rows = store.listDecisions({
        limit: Math.min(Math.max(1, Number(n) || 50), limit),
        kind, outcome, since,
      });
      return {
        schema: DECISION_SCHEMA,
        total: rows.length,
        summary: summarizeDecisions(rows),
        items: rows.map((r) => ({
          id: r.id,
          at: r.at,
          last_at: r.last_at,
          seen_count: r.seen_count,
          kind: r.kind,
          outcome: r.outcome,
          reason_code: r.reason_code,
          reason: r.reason,
          describe: describeDecision(r),
          subject: r.subject,
          subject_id: r.subject_id,
          source: r.source,
          score: r.score,
          band: r.band,
          quadrant: r.quadrant,
          refs: r.refs,
          context: r.context,
        })),
      };
    },
  };
}
