// 「推荐通知 / 收件箱」页的验证（纯渲染 + 接线守卫）。
//
//   node tests/recommend-page.test.mjs
//
// 这一页原来的验收点：**页面上的结论必须能追溯到来源与依据**。
// Display Layer 2.0 之后它变成"收件箱生命周期"页，所以这里改断言目标、不删意图：
//   * 每条都能看到来源、后端给的 why/reasons（可展开）、数据生成时间；
//   * 档位 / 生命周期 / 顺序只用后端字段，前端没有任何排序或重新算分；
//   * 归档 = 软归档（PATCH is_deleted），无日期事项的归档 = POST disposition，
//     两者都先成功后重新拉 /api/attention（不靠只改本地数组）；
//   * 降级路径（/api/recommended）仍在，并且保留服务端阈值与决策日志的可见性。

import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

import * as view from '../modules/recommend-notifications/view.js';
import { scanModules } from '../lib/modules.mjs';

let failures = 0;
const ok = (label, cond, detail = '') => {
  if (cond) console.log('  PASS ' + label);
  else {
    failures += 1;
    console.log('  FAIL ' + label + (detail ? ' -- ' + detail : ''));
  }
};

console.log('recommend-page.test.mjs');

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const NOW = new Date('2026-10-21T12:00:00+08:00').getTime();
const VIEW_SRC = readFileSync(join(ROOT, 'modules', 'recommend-notifications', 'view.js'), 'utf8');

// 固定 payload：形状照抄 attention.v1 契约（不是从生产数据里抠出来的样例）。
const ITEM = {
  id: 'n1', tier: 'p1', lifecycle: 'ACTIVE', title: '一条需要你处理的通知',
  message: '正文', source: 'canvas', source_raw: 'connector:canvas', age_hours: 3,
  created_at: NOW - 3 * 3600000, trigger_at: '2026-10-22T09:00', has_deadline: true, days_left: 1,
  quadrant: 'urgent_important', quadrant_label: '紧急且重要', score: 88, band: 'high',
  why: '明天内到期（+35） · 和你在上的课有关（+30）',
  reasons: [
    { code: 'due-1d', label: '明天内到期', delta: 35 },
    { code: 'plan-hit', label: '和你在上的课有关', delta: 30 },
  ],
  superseded_by: null, url: 'https://example.edu/item', enabled: true, actions: ['open', 'archive', 'defer'],
};
const ATTENTION = {
  schema: 'attention.v1', generated_at: '2026-10-21T04:00:00.000Z',
  inbox: {
    total: 1, active: 1,
    counts: { ACTIVE: 1, SCHEDULED: 0, WAITING: 0, RESOLVED: 0, ARCHIVED: 0 },
    levels: undefined, tiers: { p0: 0, p1: 1, p2: 0, p3: 0 }, items: [ITEM],
  },
  undated: { total: 0, counts: { triage: 0, needs_decision: 0, stale: 0, archived: 0 }, items: [] },
  system: { state: 'warn', counts: { ok: 1, stale: 1, down: 0, unknown: 0 }, sources: [{ id: 'canvas' }, { id: 'ddl' }] },
};
const RECOMMENDED = {
  schema: 'recommended-notifications.v1', total: 1,
  counts: { urgent_important: 1, urgent: 0, important: 0, other: 0 },
  cfg: { important_min: 70, urgent_days: 3, overdue_days: 7, updated_at: null },
  describe: '分数 ≥ 70 算「重要」；3 天内到点算「紧急」。',
  items: [{ ...ITEM, quadrant_label: '紧急且重要' }],
  decisions: {
    total: 1, summary: { by_kind: { notification: 1 }, by_outcome: { served: 1 } },
    items: [{ at: NOW, kind: 'notification', outcome: 'served', reason_code: 'served-page', describe: '1 条通知被这一页取走展示（不等于你看过）' }],
  },
};

// ---------------- 1. 模块描述符 ----------------
{
  const me = scanModules(join(ROOT, 'modules')).find((m) => m.id === 'recommend-notifications');
  ok('模块被扫描到且描述符合法', !!me && !me.error, JSON.stringify(me && me.error));
  ok('是独立的一页（kind=view，不挂在别的页上）', me.kind === 'view' && !me.mount_into && !!me.entry.view);
  ok('声明了要读哪些数据（含 notifications）', (me.data.reads || []).includes('notifications'), JSON.stringify(me.data.reads));
  ok('会写通知/任务，所以 data.writes 如实声明（不再自称"只读"）',
    (me.data.writes || []).includes('notifications') && (me.data.writes || []).includes('tasks'), JSON.stringify(me.data.writes));
}

// ---------------- 2. 纯渲染函数可测 ----------------
{
  ok('导出 mount（框架挂载入口）', typeof view.mount === 'function');
  ok('导出纯渲染函数：renderPage / renderHeader / renderItem / renderLifecycleTabs / renderInbox / groupByTier / summarize',
    ['renderPage', 'renderHeader', 'renderItem', 'renderLifecycleTabs', 'renderInbox', 'groupByTier', 'summarize', 'renderUndated'].every((k) => typeof view[k] === 'function'));
  const html = view.renderPage({ mode: 'attention', payload: ATTENTION, now: NOW });
  ok('整页能独立渲染（喂固定 payload → 一段 HTML）', html.includes('id="recommend-notifications"') && html.includes('一条需要你处理的通知'));
  ok('渲染结果里没有 undefined 这种漏字段痕迹', !html.includes('undefined'));
}

// ---------------- 3. 可追溯：来源 / 依据 / 生成时间 ----------------
{
  const html = view.renderPage({ mode: 'attention', payload: ATTENTION, now: NOW });
  ok('结论条写了数据来源（接口名）与生成时间', html.includes('数据来源') && html.includes('/api/attention') && html.includes('生成于'));
  ok('每条都显示来源（不是只在前端某处提一次）', html.includes('来源 canvas'));
  ok('后端给的 why/reasons 可展开（traceable，不是前端编的）',
    html.includes('<details class="dl2-reasons">') && html.includes('明天内到期') && html.includes('+35'));
  ok('相对新鲜度来自后端 age_hours', html.includes('3 小时前'));
  ok('截止只在 has_deadline 时显示', html.includes('明天截止'));
  const noDeadline = view.renderItem({ ...ITEM, has_deadline: false, days_left: 0, reasons: [] });
  ok('没有真实截止的条目不会画"今天截止"', !noDeadline.includes('今天截止') && noDeadline.includes('无真实截止'));
  const inference = view.renderUndated({
    total: 1, counts: { triage: 0, needs_decision: 1, stale: 0, archived: 0 },
    items: [{
      id: 'undated:x', ref_id: 'x', title: '无日期任务', age_days: 2, state: 'needs_decision', source: 'app',
      reasons: [], disposition: null, archived: false, active: true,
      proposal: { start: '2026-10-22T09:00', end: '2026-10-22T10:00', confidence: 'MEDIUM', basis: ['未来 72 小时有空档'], rationale: '按空档排的，不是承诺' },
      proposal_note: '', actions: ['schedule_accept'],
    }],
  });
  ok('系统推断的建议时间带置信度与依据（SYSTEM_PROPOSED 语义，不是用户承诺）',
    inference.includes('置信度 MEDIUM') && inference.includes('未来 72 小时有空档') && inference.includes('不是承诺'));
}

// ---------------- 4. 前端不做排名：只用后端字段 ----------------
{
  ok('view.js 里没有任何 sort( ——不重排后端给的顺序', !VIEW_SRC.includes('.sort('), '发现 .sort(');
  ok('view.js 不重新算分（没有 score 的算术/赋值）', !/score\s*[+*\-/]=/.test(VIEW_SRC) && !/score\s*[+*\-/]\s*\d/.test(VIEW_SRC));
  ok('view.js 不用 age_hours 自己推导生命周期（如 >48 小时算 RESOLVED）', !/age_hours\s*[<>]/.test(VIEW_SRC));
  ok('档位/生命周期直接读后端字段', /item\.tier|tierOf\(/.test(VIEW_SRC) && /item\.lifecycle|lifecycleOf\(/.test(VIEW_SRC));
  const html = view.renderInbox(ATTENTION, { lifecycle: 'ACTIVE' });
  ok('渲染出的档位/生命周期与后端一致', html.includes('data-tier="p1"') && html.includes('data-lifecycle="ACTIVE"'));
}

// ---------------- 5. 归档语义：软归档 + disposition，成功后重新拉投影 ----------------
{
  ok('通知归档走 PATCH /api/notifications/:id {is_deleted:1|0}',
    VIEW_SRC.includes(`PATCH', '/api/notifications/`) && VIEW_SRC.includes('is_deleted: want ? 1 : 0'));
  ok('无日期任务归档/恢复走 POST /api/attention/disposition',
    VIEW_SRC.includes('/api/attention/disposition') && VIEW_SRC.includes("action: want ? 'archive' : 'restore'"));
  ok('这一页没有删除接口调用（不删数据）', !/DELETE/.test(VIEW_SRC) && !VIEW_SRC.includes('deleteNotification'));
  ok('归档/恢复成功后重新拉 /api/attention 再画（不靠只改本地数组）',
    VIEW_SRC.includes('await load();') && !VIEW_SRC.includes('applyLocalArchive'));
  ok('归档按钮是用户点击触发（页面只有 data-rn-archive / data-rn-restore 标记）',
    VIEW_SRC.includes('data-rn-archive') && VIEW_SRC.includes('data-rn-restore'));
  ok('归档的条目在 ARCHIVED 分段仍可查、可恢复（软归档，不是删除）',
    view.renderInbox({ inbox: { ...ATTENTION.inbox, counts: { ...ATTENTION.inbox.counts, ACTIVE: 0, ARCHIVED: 1 }, items: [{ ...ITEM, lifecycle: 'ARCHIVED' }] } }, { lifecycle: 'ARCHIVED' }).includes('data-rn-restore="n1"'));
}

// ---------------- 6. 空 vs 不可用：两种状态必须分开写 ----------------
{
  const empty = view.renderPage({ mode: 'attention', payload: { ...ATTENTION, inbox: { ...ATTENTION.inbox, total: 3, active: 0, counts: { ACTIVE: 0, SCHEDULED: 0, WAITING: 1, RESOLVED: 1, ARCHIVED: 1 }, items: [] } }, now: NOW });
  const offline = view.renderPage({ mode: 'offline', attentionError: '请求失败', fallbackError: '请求失败' });
  ok('"没有需要你处理" 与 "读不到" 是两段不同文案',
    empty.includes('没有需要你现在处理') && offline.includes('读不到') && !offline.includes('没有需要你现在处理'));
  ok('空状态解释"为什么空"（都归档/已解决，没删）', empty.includes('都已解决或归档') && empty.includes('没有删除'));
  ok('不可用状态明确说"这不是没有待处理事项"', offline.includes('这不是「没有待处理事项」'));
  ok('降级（/api/recommended）路径写在页面里', VIEW_SRC.includes("'/api/recommended'"));
}

// ---------------- 7. 降级页保留口径与决策日志 ----------------
{
  const html = view.renderPage({ mode: 'degraded', payload: RECOMMENDED, attentionError: '404' });
  ok('降级页仍显示服务端四象限（不重排）', html.includes('data-quadrant="urgent_important"'));
  ok('降级页保留服务端阈值口径（只读）', html.includes('id="rn-thresholds"') && html.includes('分数 ≥ 70'));
  ok('降级页保留决策日志（可追溯"系统当时怎么决定"）',
    html.includes('id="rn-decisions"') && html.includes('系统当时怎么决定的'));
  ok('降级页明确标注生命周期分段不可用', html.includes('生命周期分段') && html.includes('不可用'));
}

// ---------------- 8. 接线守卫（防"页面在、接口没挂"） ----------------
{
  const server = readFileSync(join(ROOT, 'server.mjs'), 'utf8');
  ok('主程序挂了 /api/attention（交给注意力路由工厂）',
    /attentionRoutes\.handles\(p, method\)/.test(server) && server.includes('attentionRoutes.handle(req, res)'));
  ok('注意力投影逻辑在 lib/attention.mjs（不是散在 server.mjs）',
    server.includes("from './lib/attention.mjs'") && server.includes('createAttentionRoutes('));
  const att = readFileSync(join(ROOT, 'lib', 'attention.mjs'), 'utf8');
  ok('投影只读：/api/attention 只接受 GET；写入口只有 disposition',
    att.includes("p === '/api/attention' && method === 'GET'") && att.includes("'/api/attention/disposition'"));
  ok('/api/attention 的 inbox 带 counts/tiers/items（这一页依赖的契约）',
    att.includes('inbox:') && att.includes('counts: lcCounts') && att.includes('tiers: inboxTiers'));
  ok('通知软归档接口存在（PATCH is_deleted），不是这一页自己造的',
    server.includes("['tasks', 'events', 'notifications']") && server.includes('store.updateNotification'));
  const store = readFileSync(join(ROOT, 'lib', 'store.mjs'), 'utf8');
  ok('store 真的持久化 is_deleted（软归档不是 no-op）',
    /UPDATE notifications SET[^;]*is_deleted/.test(store));
}

console.log('');
console.log(failures === 0 ? 'recommend-page.test: PASS' : 'recommend-page.test: FAIL (' + failures + ')');
process.exit(failures === 0 ? 0 : 1);
