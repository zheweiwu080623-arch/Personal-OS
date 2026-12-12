// 收件箱生命周期页（recommend-notifications）的纯渲染测试。
//
//   node tests/inbox-view.test.mjs
//
// 固定 payload（形状照抄 attention.v1 真实契约）→ 断言渲染与过滤语义：
//   * 默认只看 ACTIVE，ACTIVE 里不含 ARCHIVED / RESOLVED / WAITING / SCHEDULED；
//   * P0/P1 的 DOM 带对应 data-tier（视觉优先级可被 CSS 接住）；
//   * 没有 deadline 的条目一个字都不写截止；
//   * 「没有需要你现在处理的通知」与「读不到注意力投影」是两种不同状态；
//   * 归档 = 软归档：只给「恢复」入口，ARCHIVED 分段仍能看到被归档的条目。

import { join } from 'node:path';
import { dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  MAX_ROWS, MAX_UNDATED_ROWS,
  ageLabel, conclusionText, deadlineLabel, groupByTier, headlineText,
  isAttentionPayload, lifecycleOf, renderEmpty, renderInbox, renderItem,
  renderLifecycleTabs, renderPage, renderUndated, summarize, tierOf,
} from '../modules/recommend-notifications/view.js';
import { scanModules } from '../lib/modules.mjs';

let failures = 0;
const ok = (label, cond, detail = '') => {
  if (cond) console.log('  PASS ' + label);
  else {
    failures += 1;
    console.log('  FAIL ' + label + (detail ? ' -- ' + detail : ''));
  }
};

console.log('inbox-view.test.mjs');

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const NOW = new Date('2026-10-21T12:00:00+08:00').getTime();

// ---------------- 0. 模块描述符 ----------------
{
  const me = scanModules(join(ROOT, 'modules')).find((m) => m.id === 'recommend-notifications');
  ok('模块被扫描到且描述符合法', !!me && !me.error, JSON.stringify(me && me.error));
  ok('是独立的一页（kind=view，entry.view 存在）', me.kind === 'view' && !!me.entry.view);
  ok('声明读 notifications（注意力投影的数据来源）', (me.data.reads || []).includes('notifications'));
}

// ---------------- 1. 固定 payload ----------------
const BASE = {
  source: 'canvas', source_raw: 'connector:canvas', has_deadline: true, days_left: 2,
  quadrant: 'urgent_important', quadrant_label: '紧急且重要', score: 80, band: 'high',
  why: '3 天内到期（+25）', reasons: [{ code: 'due-3d', label: '3 天内到期', delta: 25 }],
  superseded_by: null, url: null, enabled: true, actions: ['open', 'archive', 'defer'],
};
const ITEMS = [
  { ...BASE, id: 'a-p0', tier: 'p0', lifecycle: 'ACTIVE', title: 'P0 截止今晚', score: 100, days_left: 0, age_hours: 2,
    message: '教务处：今晚 23:59 前提交', url: 'https://example.edu/x',
    reasons: [{ code: 'due-today', label: '今天截止', delta: 35 }] },
  { ...BASE, id: 'a-p1', tier: 'p1', lifecycle: 'ACTIVE', title: 'P1 重要但可安排', score: 78, days_left: 3, age_hours: 30 },
  { ...BASE, id: 'a-p2', tier: 'p2', lifecycle: 'ACTIVE', title: 'P2 普通信息', score: 60, has_deadline: false, days_left: null, age_hours: 26 },
  { ...BASE, id: 'a-p3', tier: 'p3', lifecycle: 'ACTIVE', title: 'P3 背景条目', score: 40, has_deadline: false, days_left: null, age_hours: 80 },
  { ...BASE, id: 's-p0', tier: 'p0', lifecycle: 'SCHEDULED', title: '已排期的 P0' },
  { ...BASE, id: 'w-p3', tier: 'p3', lifecycle: 'WAITING', title: '等待中的补录条目', has_deadline: false, days_left: null },
  { ...BASE, id: 'r-p3', tier: 'p3', lifecycle: 'RESOLVED', title: '已解决的旧通知' },
  { ...BASE, id: 'arch-sup', tier: 'p3', lifecycle: 'ARCHIVED', title: '被替代的归档条目', superseded_by: 'newer-id' },
  { ...BASE, id: 'arch-soft', tier: 'p2', lifecycle: 'ARCHIVED', title: '手工归档的条目', superseded_by: null },
];
const PAYLOAD = {
  schema: 'attention.v1',
  generated_at: '2026-10-21T04:00:00.000Z',
  system: { state: 'warn', counts: { ok: 0, stale: 10, down: 0, unknown: 1 }, sources: [{}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}] },
  inbox: {
    total: 9, active: 4,
    counts: { ACTIVE: 4, SCHEDULED: 1, WAITING: 1, RESOLVED: 1, ARCHIVED: 2 },
    tiers: { p0: 2, p1: 1, p2: 1, p3: 1 },
    items: ITEMS,
  },
  undated: {
    total: 3,
    counts: { triage: 1, needs_decision: 1, stale: 0, archived: 1 },
    items: [
      {
        id: 'undated:u1', ref_id: 'u1', title: '需要定日期的任务', priority: 2, age_days: 12,
        state: 'needs_decision', source: 'connector:email_sjtu',
        reasons: [{ code: 'undecided', label: '已 12 天没有日期，需要你决定' }],
        proposal: {
          start: '2026-10-22T09:00', end: '2026-10-22T10:00', confidence: 'MEDIUM',
          basis: ['未来 72 小时内 09:00–22:00 有空档', '该任务没有截止日期，任何日期都需要你确认'],
          rationale: '按日程空档排的，不是你的承诺；点了确认才会写进任务。',
        },
        proposal_note: '', actions: ['schedule_accept', 'schedule_edit', 'defer', 'archive', 'open_task'],
        disposition: null, archived: false, active: true,
      },
      {
        id: 'undated:u2', ref_id: 'u2', title: '没有空档的任务', priority: 2, age_days: 41,
        state: 'stale', source: 'winter-projects', reasons: [],
        proposal: null, proposal_note: '已超过 14 天没有日期：默认移出活动面，但行不删。',
        actions: ['schedule_accept', 'schedule_edit', 'defer', 'archive', 'open_task'],
        disposition: null, archived: false, active: true,
      },
      {
        id: 'undated:u3', ref_id: 'u3', title: '用户已归档的任务', priority: 2, age_days: 20,
        state: 'needs_decision', source: 'app', reasons: [],
        proposal: null, proposal_note: '你已归档：不在活动注意力面，任务行仍在，可随时恢复。',
        actions: ['schedule_accept', 'schedule_edit', 'defer', 'archive', 'open_task'],
        disposition: { outcome: 'archived', at: NOW }, archived: true, active: false,
      },
    ],
  },
};
const EMPTY_PAYLOAD = {
  ...PAYLOAD,
  inbox: { total: 5, active: 0, counts: { ACTIVE: 0, SCHEDULED: 0, WAITING: 0, RESOLVED: 2, ARCHIVED: 3 }, tiers: { p0: 0, p1: 0, p2: 0, p3: 0 }, items: [] },
};

// ---------------- 2. 结论条：数字来自后端字段，标题是结论不是原始计数 ----------------
{
  const s = summarize(PAYLOAD);
  ok('active 只取 counts.ACTIVE（后端口径）', s.active === 4, String(s.active));
  ok('P0/P1（现在处理）只数 ACTIVE 条目', s.hot === 2, String(s.hot));
  ok('P2/P3（可以等）只数 ACTIVE 条目', s.calm === 2, String(s.calm));
  ok('生命周期计数原样透传', s.waiting === 1 && s.scheduled === 1 && s.resolved === 1 && s.archived === 2);
  ok('已移出活动面的数量 = RESOLVED + ARCHIVED', s.movedOut === 3, String(s.movedOut));
  ok('标题是结论式文案（不是"9 条通知"）', headlineText(s) === '2 条需要你现在处理，2 条可以等。', headlineText(s));
  ok('结论文案带"没有删除"的归档语义', conclusionText(s).includes('没有删除'), conclusionText(s));
  ok('isAttentionPayload 只认 attention.v1', isAttentionPayload(PAYLOAD) && !isAttentionPayload({ schema: 'x', inbox: {} }) && !isAttentionPayload(null));
  // 后端升级（2026-10-21）：新增 inbox.tiers_active（只数 ACTIVE）；有它就用它，不再从条目数。
  const withActive = { ...PAYLOAD, inbox: { ...PAYLOAD.inbox, active: 6, tiers_active: { p0: 5, p1: 1, p2: 0, p3: 0 } } };
  const s2 = summarize(withActive);
  ok('后端给了 inbox.tiers_active 就以它为准（现在处理 = 6 条）',
    s2.hot === 6 && s2.calm === 0 && headlineText(s2) === '6 条需要你现在处理，0 条可以等。',
    JSON.stringify({ hot: s2.hot, calm: s2.calm }));
  const activeChips = renderInbox(withActive, { lifecycle: 'ACTIVE' });
  ok('ACTIVE 页签的档位数字也取 tiers_active',
    activeChips.includes('P0 <span class="n">5</span>') && activeChips.includes('P1 <span class="n">1</span>'));
  ok('没有 tiers_active 的旧 payload 仍能退回按条目计数（兼容重启窗口）',
    summarize(PAYLOAD).hot === 2 && summarize(PAYLOAD).calm === 2);
}

// ---------------- 3. 默认只看 ACTIVE：别的生命周期一条都不许混进来 ----------------
{
  const html = renderInbox(PAYLOAD, { lifecycle: 'ACTIVE' });
  ok('ACTIVE 的 4 条都在', ['P0 截止今晚', 'P1 重要但可安排', 'P2 普通信息', 'P3 背景条目'].every((t) => html.includes(t)));
  ok('ACTIVE 视图不含 SCHEDULED / WAITING / RESOLVED / ARCHIVED',
    !html.includes('已排期的 P0') && !html.includes('等待中的补录条目')
    && !html.includes('已解决的旧通知') && !html.includes('被替代的归档条目') && !html.includes('手工归档的条目'));
  ok('生命周期页签默认选中 ACTIVE', html.includes('data-rn-life="ACTIVE" aria-pressed="true"'));
  ok('其它生命周期页签未选中', html.includes('data-rn-life="ARCHIVED" aria-pressed="false"'));
  ok('页签带后端计数（已归档 2）', html.includes('已归档 <span class="n">2</span>'));
  ok('ACTIVE 下按档位分组：P0 在最前', html.indexOf('id="rn-group-p0"') < html.indexOf('id="rn-group-p1"'));
  ok('组内顺序 = 后端给的顺序（不重排）', html.indexOf('P0 截止今晚') < html.indexOf('P1 重要但可安排'));
  ok('P0/P1 的 DOM 带 data-tier', html.includes('data-tier="p0"') && html.includes('data-tier="p1"'));
  ok('档位过滤按钮带 data 属性', html.includes('data-rn-tier="all"') && html.includes('data-rn-tier="p0"'));
  const onlyP1 = renderInbox(PAYLOAD, { lifecycle: 'ACTIVE', tier: 'p1' });
  ok('档位过滤 P1 只剩那一条', onlyP1.includes('P1 重要但可安排') && !onlyP1.includes('P0 截止今晚'));
  const archived = renderInbox(PAYLOAD, { lifecycle: 'ARCHIVED' });
  ok('ARCHIVED 分段仍能看到被归档的条目（没有删数据）',
    archived.includes('手工归档的条目') && archived.includes('被替代的归档条目'));
  ok('手工归档的条目给「恢复」入口、不再给「归档」',
    archived.includes('data-rn-restore="arch-soft"') && !archived.includes('data-rn-archive="arch-soft"'));
  ok('被替代（superseded）的条目不假装能恢复（不是用户归档动作）',
    !archived.includes('data-rn-restore="arch-sup"') && archived.includes('已被同族更新条目替代'));
  const waiting = renderInbox(PAYLOAD, { lifecycle: 'WAITING' });
  ok('WAITING 分段只显示等待条目', waiting.includes('等待中的补录条目') && !waiting.includes('P0 截止今晚'));
  // R1：已归档两种语义（手动归档可恢复 / 同族替代只读）不能混成一句"随时恢复"。
  const archivedHint = (renderInbox(PAYLOAD, { lifecycle: 'ARCHIVED' }).match(/data-rn-life-hint="ARCHIVED">([^<]*)</) || [])[1] || '';
  ok('已归档 hint 区分"手动归档可恢复"与"同族历史只读"',
    archivedHint.includes('1 条是你手动归档的') && archivedHint.includes('同族历史替代'), archivedHint);
  const allHistory = { ...PAYLOAD, inbox: { ...PAYLOAD.inbox, counts: { ...PAYLOAD.inbox.counts, ARCHIVED: 1 }, items: PAYLOAD.inbox.items.filter((x) => x.id !== 'arch-soft') } };
  const historyHint = renderInbox(allHistory, { lifecycle: 'ARCHIVED' });
  ok('全部是历史替代时不再承诺"可恢复"',
    historyHint.includes('都是同族历史替代') && !historyHint.includes('可在这里恢复'));
  ok('页头不再笼统承诺"归档区可恢复"',
    renderPage({ mode: 'attention', payload: PAYLOAD, now: NOW }).includes('手动归档的条目可恢复')
    && !renderPage({ mode: 'attention', payload: PAYLOAD, now: NOW }).includes('归档区可恢复'));
}

// ---------------- 4. 单条：档位 / 新鲜度 / 截止 / 依据 / 动作 ----------------
{
  const p0 = renderItem(ITEMS[0]);
  ok('P0 带 data-tier="p0" 与 dl2-tier', p0.includes('data-tier="p0"') && p0.includes('class="dl2-tier" data-tier="p0"'));
  ok('P1 带 data-tier="p1"', renderItem(ITEMS[1]).includes('data-tier="p1"'));
  ok('标题、来源、相对新鲜度都显示', p0.includes('P0 截止今晚') && p0.includes('来源 canvas') && p0.includes('2 小时前'));
  ok('有 deadline 才渲染截止（今天截止）', p0.includes('今天截止'));
  ok('why + reasons 可展开（details/summary，含后端依据）',
    p0.includes('<details class="dl2-reasons">') && p0.includes('3 天内到期') && p0.includes('+25'));
  ok('非归档条目给「归档」，没有「恢复」', p0.includes('data-rn-archive="a-p0"') && !p0.includes('data-rn-restore="a-p0"'));
  ok('有 url 才有「打开来源」', p0.includes('打开来源') && !renderItem(ITEMS[1]).includes('打开来源'));
  ok('标题被转义（防注入）', !renderItem({ id: 'x', title: '<img src=x onerror=1>', tier: 'p0' }).includes('<img'));

  const noDeadline = renderItem(ITEMS[2]);
  ok('无 deadline：不显示任何截止文案',
    !noDeadline.includes('今天截止') && !noDeadline.includes('明天截止')
    && !noDeadline.includes('天后截止') && !noDeadline.includes('已逾期'));
  ok('无 deadline：如实标「无真实截止（同步补录）」', noDeadline.includes('无真实截止'));
  ok('同步补录的 days_left=0 也不冒充今天截止', !renderItem({ ...ITEMS[2], days_left: 0 }).includes('今天截止'));
  ok('归档条目带 lifecycle 与「已归档」chip', renderItem(ITEMS[8]).includes('data-archived="1"') && renderItem(ITEMS[8]).includes('已归档'));
}

// ---------------- 5. 字段翻译（纯函数） ----------------
{
  ok('ageLabel：分钟 / 小时 / 天 / 昨天 / 空',
    ageLabel(0.5) === '30 分钟前' && ageLabel(2) === '2 小时前'
    && ageLabel(72) === '3 天前' && ageLabel(30) === '昨天' && ageLabel(null) === '');
  ok('deadlineLabel：今天 / 明天 / N 天后 / 已逾期 / 没 deadline 返回 null',
    deadlineLabel({ has_deadline: true, days_left: 0 }).text === '今天截止'
    && deadlineLabel({ has_deadline: true, days_left: 1 }).text === '明天截止'
    && deadlineLabel({ has_deadline: true, days_left: 5 }).text === '5 天后截止'
    && deadlineLabel({ has_deadline: true, days_left: -2 }).text === '已逾期 2 天'
    && deadlineLabel({ has_deadline: false, days_left: 0 }) === null
    && deadlineLabel({ has_deadline: true, days_left: null }) === null);
  ok('tierOf 只认 p0–p3（认不出返回 null，不按分数猜）', tierOf({ tier: 'p2' }) === 'p2' && tierOf({ tier: 'high' }) === null && tierOf({}) === null);
  ok('lifecycleOf 只认五个值（缺省不推导）', lifecycleOf({ lifecycle: 'WAITING' }) === 'WAITING' && lifecycleOf({}) === 'ACTIVE' && lifecycleOf({ lifecycle: 'garbage' }) === 'ACTIVE');
  const g = groupByTier([{ id: 1, tier: 'p2' }, { id: 2, tier: 'p0' }, { id: 3, tier: 'p1' }, { id: 4, tier: 'p2' }]);
  ok('groupByTier：分组顺序 p0→p3，组内保持原顺序',
    g.map((x) => x.tier).join(',') === 'p0,p1,p2' && g[2].items.map((x) => x.id).join(',') === '1,4');
}

// ---------------- 6. 空状态 vs 读不到：两种状态必须分得开 ----------------
{
  const emptyPage = renderPage({ mode: 'attention', payload: EMPTY_PAYLOAD });
  ok('空状态说"没有需要你现在处理"', emptyPage.includes('没有需要你现在处理'));
  ok('空状态解释为什么空（都归档/已解决，没删）', emptyPage.includes('都已解决或归档') && emptyPage.includes('没有删除'));
  ok('空状态不冒充"读不到"', !emptyPage.includes('读不到注意力投影'));
  const offline = renderPage({ mode: 'offline', attentionError: '请求失败', fallbackError: '请求失败' });
  ok('不可用状态说"读不到"，并强调不是"没有待处理"',
    offline.includes('读不到注意力投影') && offline.includes('这不是「没有待处理事项」'));
  ok('不可用状态给重试入口', offline.includes('data-rn-retry="1"'));
  ok('不可用状态与空状态文案不同', offline !== emptyPage && !offline.includes('没有需要你现在处理'));
  ok('两种空状态带不同的 data-empty 标记', emptyPage.includes('data-empty="empty"') && offline.includes('data-empty="offline"'));
  const degradedEmpty = renderEmpty('degraded-empty');
  ok('降级且无数据时也说明原因', degradedEmpty.includes('注意力投影不可用') && degradedEmpty.includes('数据源'));
  ok('筛选到空分段时给的是"分段为空"，不是"全新安装"',
    renderInbox(PAYLOAD, { lifecycle: 'ACTIVE', tier: 'p1' }).includes('data-rn-tier="p1"')
    && renderInbox({ ...PAYLOAD, inbox: { ...PAYLOAD.inbox, items: PAYLOAD.inbox.items.filter((x) => x.lifecycle === 'SCHEDULED') } }, { lifecycle: 'ACTIVE' }).includes('这个分段暂时是空的'));
}

// ---------------- 7. 降级模式：只显示后端四象限，明说生命周期不可用 ----------------
{
  const REC = {
    schema: 'recommended-notifications.v1', total: 3,
    counts: { urgent_important: 1, urgent: 1, important: 0, other: 1 },
    cfg: { important_min: 70, urgent_days: 3, overdue_days: 7 },
    describe: '分数 ≥ 70 算「重要」；3 天内到点算「紧急」。',
    items: [
      { id: 'rec-1', title: '四象限：紧急且重要', quadrant: 'urgent_important', quadrant_label: '紧急且重要', days_left: 1, has_deadline: true, score: 92, source: 'webpage', why: '明天内到期', reasons: [{ rule: 'due-1d', label: '明天内到期', delta: 35 }] },
      { id: 'rec-2', title: '四象限：紧急', quadrant: 'urgent', quadrant_label: '紧急', days_left: -2, has_deadline: true, score: 60, source: 'ddl' },
      { id: 'rec-3', title: '四象限：一般', quadrant: 'other', quadrant_label: '一般', days_left: null, has_deadline: false, score: 30, source: 'canvas' },
    ],
    decisions: { total: 1, summary: { by_kind: { source: 1 }, by_outcome: { failed: 1 } }, items: [{ at: NOW, kind: 'source', outcome: 'failed', reason_code: 'sync-failed', describe: '「feishu」来源同步失败' }] },
  };
  const html = renderPage({ mode: 'degraded', payload: REC, attentionError: '404 请求失败' });
  ok('降级页明说"降级"，不假装是正常页', html.includes('data-mode="degraded"') && html.includes('注意力投影不可用'));
  ok('降级页标题按 /api/recommended 的四象限给结论（不是"收件箱里还没有通知"）',
    html.includes('2 条需要尽快处理，1 条可以等。') && !html.includes('收件箱里还没有通知'));
  ok('降级页仍显示服务端四象限', html.includes('data-quadrant="urgent_important"') && html.includes('紧急且重要'));
  ok('降级页不显示生命周期页签（前端不重新推导）', !html.includes('data-rn-life='));
  ok('降级页保留"为什么/依据"可追溯', html.includes('明天内到期') && html.includes('<details class="dl2-reasons">'));
  ok('降级页保留服务端阈值口径（只读）', html.includes('id="rn-thresholds"') && html.includes('分数 ≥ 70'));
  ok('降级页保留决策日志（可追溯）', html.includes('id="rn-decisions"') && html.includes('系统当时怎么决定的'));
  ok('降级条目用象限做视觉层级（data-tier，仅 CSS）', html.includes('data-tier="p0"'));
  const bigger = { ...REC, total: 50, counts: { urgent_important: 30, urgent: 10, important: 7, other: 3 } };
  const bigHtml = renderPage({ mode: 'degraded', payload: bigger, attentionError: '404' });
  ok('R4：降级组头计数用后端 counts（不是本页截断后的条数）',
    bigHtml.includes('30 条（后端四象限计数）') && bigHtml.includes('本页展示 1 条，其余受 80 条上限约束'));
  ok('R4：本页没展开的象限也保留组头与后端计数',
    bigHtml.includes('data-quadrant="important"') && bigHtml.includes('这一档本页没有展开'));
}

// ---------------- 8. 无日期任务：建议时间 + 置信度 + 依据；归档/恢复 = 追加用户决策记录 ----------------
{
  const html = renderUndated(PAYLOAD.undated, { now: NOW });
  ok('无日期段显示三档计数 + 已归档（可恢复）',
    html.includes('1 刚进来') && html.includes('1 等你决定') && html.includes('0 已过时') && html.includes('1 已归档（可恢复）'));
  ok('建议时间与置信度都显示（系统推断，不是承诺）',
    html.includes('10-22 09:00') && html.includes('置信度 MEDIUM') && html.includes('不是你的承诺'));
  ok('推断依据可展开', html.includes('推断依据') && html.includes('未来 72 小时内 09:00–22:00 有空档'));
  ok('「确认并安排」只在有建议时间时出现', html.includes('data-rn-undated-accept="undated:u1"'));
  ok('没有建议时间时如实说明，不编日期',
    html.includes('已超过 14 天没有日期') && !html.includes('data-rn-undated-accept="undated:u2"'));
  ok('延后按钮写入的是更晚日期（+3 天）', html.includes('data-rn-undated-defer="undated:u1"') && html.includes('2026-10-25T09:00'));
  ok('活动中的无日期任务给「归档」（用户点击才调 disposition，不删任务行）',
    html.includes('data-rn-undated-archive="u1"') && html.includes('data-rn-undated-archive="u2"')
    && !html.includes('delete') && html.includes('只追加一条用户决策记录'));
  ok('已归档的无日期任务给「恢复」、不再给「归档」或排期',
    html.includes('data-rn-undated-restore="u3"') && !html.includes('data-rn-undated-archive="u3"')
    && !html.includes('data-rn-undated-accept="undated:u3"'));
  ok('已归档条目仍列出（行不删）且显示 disposition 时间',
    html.includes('用户已归档的任务') && html.includes('你归档于'));
  ok('R2：stale 不列在主列表，收进「已过时」折叠子段（仍可查）', (() => {
    const out = renderUndated(PAYLOAD.undated, { now: NOW });
    const marker = out.indexOf('data-undated-group="stale"');
    const title = out.indexOf('没有空档的任务');
    return marker > -1 && title > marker && out.includes('已过时 1 条（默认移出活动面');
  })());
  ok('R2：已归档的无日期任务收进独立子段（仍渲染、可恢复）',
    renderUndated(PAYLOAD.undated, { now: NOW }).includes('data-undated-group="archived"'));
  ok('无日期任务条数多时只列前 N 条并说明', (() => {
    const many = { total: MAX_UNDATED_ROWS + 5, counts: { triage: 17, needs_decision: 0, stale: 0 }, items: Array.from({ length: MAX_UNDATED_ROWS + 5 }, (_, i) => ({ id: 'undated:x' + i, ref_id: 'x' + i, title: '任务 ' + i, state: 'triage', age_days: 1, source: 'app', proposal: null, proposal_note: '无空档', actions: ['open_task'] })) };
    const out = renderUndated(many);
    return out.includes('这里先列 ' + MAX_UNDATED_ROWS + ' 条') && !out.includes('任务 ' + (MAX_UNDATED_ROWS + 4));
  })());
}

// ---------------- 9. 整页结构与上限 ----------------
{
  const page = renderPage({ mode: 'attention', payload: PAYLOAD, now: NOW });
  ok('整页容器与口径说明都在', page.includes('id="recommend-notifications"') && page.includes('id="rn-head"') && page.includes('id="rn-notes"'));
  ok('结论条带数据来源与生成时间', page.includes('/api/attention') && page.includes('生成于'));
  ok('数据源状态来自后端 system 段', page.includes('数据源 11 个') && page.includes('超期 10'));
  const many = {
    ...PAYLOAD,
    inbox: {
      ...PAYLOAD.inbox, total: MAX_ROWS + 5, active: MAX_ROWS + 5,
      counts: { ACTIVE: MAX_ROWS + 5, SCHEDULED: 0, WAITING: 0, RESOLVED: 0, ARCHIVED: 0 },
      items: Array.from({ length: MAX_ROWS + 5 }, (_, i) => ({ ...BASE, id: 'm' + i, tier: 'p3', lifecycle: 'ACTIVE', title: '通知 ' + i })),
    },
  };
  const capped = renderInbox(many, { lifecycle: 'ACTIVE' });
  ok('单次最多画 ' + MAX_ROWS + ' 条，并说明还有多少（不偷偷丢掉）',
    capped.includes('共 ' + (MAX_ROWS + 5) + ' 条') && capped.includes('最靠前的 ' + MAX_ROWS + ' 条') && !capped.includes('通知 ' + (MAX_ROWS + 4)));
}

console.log('');
console.log(failures === 0 ? 'inbox-view.test: PASS' : 'inbox-view.test: FAIL (' + failures + ')');
process.exit(failures === 0 ? 0 : 1);