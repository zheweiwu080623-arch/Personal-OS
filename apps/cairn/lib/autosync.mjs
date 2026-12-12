// 每日自动同步：把"开着的那些数据源"挨个拉一遍，按画像裁决，再决定推不推到日程/任务。
//
// 2026-09-26 从 server.mjs 里整块搬出来（两个原因）：
//   1) 主程序有行数上限的结构闸门，实例化那批改动把它顶爆了；
//   2) 它本来就只依赖"传进来的那几样东西"，挪出来反而更好读。
//
// 依赖全部从 ctx 注入，这个文件自己不 import 任何运行时单例。

import { instanceType } from './connectors/instances.mjs';
import { createDecisionLog } from './decision-log.mjs';
import { notificationFingerprint } from './notification-events.mjs';
import { redactText } from './redaction.mjs';

export function classifyConnectorFailure(error) {
  const text = String((error && (error.message || error.code)) || error || '');
  if (/(连接超时|timed?\s*out|ETIMEDOUT|timeout)/i.test(text)) return 'timeout';
  if (/(AUTHENTICATION|AUTHENTICATIONFAILED|LOGIN failed|\b(?:401|403|535)\b|invalid credentials|授权|认证失败)/i.test(text)) return 'auth';
  if (/(disabled|停用)/i.test(text)) return 'disabled';
  if (/(ENOTFOUND|EAI_AGAIN|ECONNRESET|ECONNREFUSED|getaddrinfo|fetch failed|network|网络)/i.test(text)) return 'network';
  return 'interface';
}

function notifyConnectorFailure(store, target, failureKind, reason, at) {
  if (!store || typeof store.createNotification !== 'function') return false;
  const externalId = `sync-failure:${target}:${failureKind}`;
  const key = notificationFingerprint({
    source: 'system:connector-health', event: 'sync-failure',
    operation: 'connector-sync', accountRef: target, errorCode: failureKind,
    targetRef: externalId,
  });
  const before = typeof store.getNotificationByKey === 'function'
    ? store.getNotificationByKey(key)
    : store.listNotifications?.().find((n) => n.notification_key === key || n.external_id === externalId);
  const row = {
    notification_key: key,
    title: `数据源同步失败：${target}`,
    message: `类型：${failureKind}\n原因：${redactText(String(reason || '').slice(0, 500))}`,
    trigger_at: at,
    repeat: 'none',
    source: 'system:connector-health',
    external_id: externalId,
    priority: failureKind === 'auth' ? 2 : 1,
    severity: failureKind === 'auth' ? 'error' : 'warn',
    retry_state: ['timeout', 'network'].includes(failureKind) ? 'SCHEDULED' : 'MANUAL_REQUIRED',
  };
  if (typeof store.upsertNotificationEvent === 'function') store.upsertNotificationEvent(row);
  else if (!before) store.createNotification(row);
  else return false;
  return !before;
}

export function createAutoSync(ctx = {}) {
  const {
    store, getConnector, normalizeForStore, scoreItem, summarizeVerdicts,
    effectiveProfile, pushItemToPlanner, getAutoSync, setAutoSync,
  } = ctx;
  // 决策日志（可观测性闭环 Phase 3）：**只记已有决策**，不引入新评分。
  // 传进来的 store 没有 appendDecision 时（测试里的假 store）自动关闭记录。
  const decisions = ctx.decisionLog
    || (store && typeof store.appendDecision === 'function' ? createDecisionLog({ store }) : null);
  const note = (rec) => { if (decisions) { try { decisions.record(rec); } catch { /* 记不上不影响同步 */ } } };

  /**
   * 跑一轮自动同步。
   *
   * 一个**类型**可能在库里有多条实例（`rss` / `rss@2`）：开关是按类型给的，
   * 真跑的时候每条实例各跑各的、数据也各归各的；结果的键是**实例 id**
   *（只有一条时它就等于类型 id，历史和界面都没变）。
   */
  async function runAutoSync(cfg = getAutoSync()) {
    const profile = effectiveProfile();   // 手填画像 + 学到 的规则
    const results = {};
    let total = 0;
    let pushed = 0;
    const nowMs = Date.now();
    const nowIso = new Date(nowMs).toISOString();
    const allInstances = store.listConnectors().map((c) => c.source);
    for (const [id, on] of Object.entries(cfg.connectors || {})) {
      if (!on) continue;
      const conn = getConnector(id);
      if (!conn) continue;
      const targets = allInstances.filter((x) => instanceType(x) === id);
      if (!targets.length) targets.push(id);   // 还没配过也照样走一遍（历史行为：至少报个错）
      for (const target of targets) {
        try {
          const stored = store.getConnector(target);
          const result = cfg.demo
            ? conn.fromSample()
            : await conn.fetchAll(JSON.parse((stored && stored.config_json) || '{}'));
          store.clearConnectorData(target);
          let inserted = 0;
          const verdicts = [];
          for (const it of result.items) {
            const norm = normalizeForStore(it, target);
            const acquisitionOnly = norm.kind === 'information' || norm.payload?.acquisition === 'information_only';
            const scored = scoreItem({
              source: target, title: norm.title, notes: norm.notes,
              sender: norm.sender || norm.from || '',
              due_at: norm.due_at, start_at: norm.start_at, kind: norm.kind,
            }, profile);
            // 画像启用 → 由裁决决定；未启用 → 沿用历史的 auto_approve 开关（行为完全不变）
            // 邮件等 acquisition-only 信息永远只落信息区；它们必须先经过认知评估，
            // 再由明确的 ActionProposal + 授权创建任务/提醒。
            const autoPush = !acquisitionOnly && (profile.enabled
              ? scored.verdict === 'push' : Boolean(cfg.auto_approve));
            if (autoPush) pushed += pushItemToPlanner({ ...norm, source: target });
            store.insertConnectorData(target, norm, autoPush ? 1 : 0,
              { score: scored.score, verdict: scored.verdict, reasons: scored.reasons });
            verdicts.push({ verdict: scored.verdict, reasons: scored.reasons });
            // 相关度裁决落成决策记录：为什么推 / 为什么攒着 / 为什么压住
            const top = (scored.reasons || []).find((r) => Number(r.delta) !== 0) || (scored.reasons || [])[0];
            note({
              kind: 'relevance',
              outcome: scored.verdict === 'push' ? 'surfaced' : (scored.verdict === 'review' ? 'pending' : 'suppressed'),
              reason_code: `relevance-${scored.verdict}`,
              reason: (top && top.note) || '',
              subject: norm.title,
              subject_id: String(norm.external_id || `${target}:${norm.title}`),
              source: target,
              score: scored.score,
              refs: (scored.reasons || []).slice(0, 5).map((r) => `${r.rule}(${r.delta > 0 ? '+' : ''}${r.delta})`),
              context: { profile_enabled: Boolean(profile.enabled), auto_approve: Boolean(cfg.auto_approve), auto_push: autoPush },
            });
            inserted++;
          }
          results[target] = { type: id, inserted, pushed, relevance: summarizeVerdicts(verdicts), raw: result.raw };
          total += inserted;
          if (typeof store.recordConnectorSuccess === 'function') {
            store.recordConnectorSuccess(target, nowMs);
          }
          note({
            kind: 'source', outcome: 'observed', reason_code: 'sync-ok',
            reason: `抓回 ${inserted} 条，按相关度裁决后自动推送 ${pushed} 条`,
            subject: target, subject_id: target, source: target,
            refs: [`inserted=${inserted}`, `pushed=${pushed}`],
            context: { relevance: summarizeVerdicts(verdicts), mode: cfg.demo ? 'demo' : 'live' },
          });
        } catch (e) {
          const failureKind = classifyConnectorFailure(e);
          const errorMessage = String((e && e.message) || e).slice(0, 1000);
          results[target] = { type: id, error: errorMessage, failure_kind: failureKind };
          if (typeof store.recordConnectorFailure === 'function') {
            store.recordConnectorFailure(target, failureKind, errorMessage, nowMs);
          }
          notifyConnectorFailure(store, target, failureKind, errorMessage, nowIso);
          // 来源失败也如实记一条：界面上要能回答"哪个源这会儿是坏的"
          note({
            kind: 'source', outcome: 'failed', reason_code: 'sync-failed',
            reason: String((e && e.message) || e).slice(0, 200),
            subject: target, subject_id: target, source: target,
          });
        }
      }
    }
    setAutoSync({ ...cfg, last_run: nowIso, last_result: { total, results } });
    return { total, pushed, results };
  }

  return { runAutoSync };
}
