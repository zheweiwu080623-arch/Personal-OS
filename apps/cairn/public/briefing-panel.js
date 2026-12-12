// briefing-panel.js —— Display Layer 4 · 简报优先首页（briefing-dev 维护）
//
// 目标（GOAL visible-briefings-and-action-oriented-home-ui §2/§3A/§3F）：
//   首屏主体 = 本日简报（早报/晚报），回答“今天最重要的是哪三件事、为什么、下一步去哪”。
//   全部内容来自只读 GET /api/digest?kind=both（后端契约 digest.v1），**不 mock、不编造**：
//     · 后端没有 state/status 字段 → 状态由本文件按 API 事实推导，并在 UI 里写明契约缺口；
//     · top[] 只有 source 字符串、没有 evidence_refs/related_task_ref/next_action
//       → 证据/关联任务显式标“未接入”，不拿来源字符串冒充证据；
//     · brief.lines 是后端原文，完整简报原样展示（前端不再二次总结）。
//
// 接口（Lead 的 attention-band.js 调用）：
//   window.CairnBriefing = {
//     fetchBriefs(opts), deriveState(brief, nowMs), mountHero(el, ctx), mountEvening(el, ctx),
//     openFull(kind), closeFull(),
//     pure: { pickTop3, summarizeBrief, stateLabel, buildBriefActions, formatGenerated, ... }
//   }
// 注意：mountHero/mountEvening 可被重复调用（首页每 5 分钟刷新一次），必须幂等。
(() => {
  'use strict';

  const API_URL = '/api/digest?kind=both';
  const SCHEMA = 'digest.v1';
  const STALE_HOURS = 18;
  const CACHE_MS = 45000;
  const AUTO_REFRESH_MS = 180000;
  const LAST_SUCCESS_KEY = 'planner-briefing-last-success';

  const KIND_LABEL = { morning: '早报', evening: '晚报' };
  const KIND_ICON = { morning: '🌅', evening: '🌙' };
  const BAND_LABEL = { high: '重要', normal: '普通', low: '低', urgent: '紧急' };
  const LEVEL_LABEL = { high: '风险', warn: '注意', info: '建议', low: '提示' };
  const STATE_LABEL = {
    READY: '就绪 · 核心字段齐全',
    PARTIAL: '部分核心字段缺失',
    STALE: '不是最新',
    FAILED: '读取失败',
    NOT_GENERATED: '本日尚未生成',
  };
  const STATE_TONE = { READY: 'ok', PARTIAL: 'warn', STALE: 'warn', FAILED: 'bad', NOT_GENERATED: 'unknown' };
  const CONTRACT_NOTE = '状态由前端按 API 字段推导；后端 digest.v1 没有 state/status 字段（契约缺口）。';
  const STAT_DEFS = [
    ['open_tasks', '未完成', ''],
    ['overdue', '逾期', 'bad'],
    ['today_due', '今日到期', ''],
    ['today_done', '今日完成', 'ok'],
    ['today_open', '今日未完成', 'warn'],
  ];

  /* ------------------------------ 小工具 ------------------------------ */

  const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (m) => ESC[m]);
  const pad2 = (n) => String(n).padStart(2, '0');

  function localDateKey(ms) {
    const d = new Date(Number(ms));
    if (Number.isNaN(d.getTime())) return '';
    return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate());
  }

  function stateLabel(state) { return STATE_LABEL[state] || String(state || '未知'); }
  function stateTone(state) { return STATE_TONE[state] || 'unknown'; }

  function formatGenerated(iso, nowMs) {
    if (!iso) return '生成时间未知（后端未给 generated_at）';
    const t = Date.parse(String(iso));
    const now = Number.isFinite(Number(nowMs)) ? Number(nowMs) : Date.now();
    if (!Number.isFinite(t)) return '生成时间无法解析：' + String(iso);
    const d = new Date(t);
    const hm = pad2(d.getHours()) + ':' + pad2(d.getMinutes());
    let day;
    if (localDateKey(t) === localDateKey(now)) day = '今天';
    else {
      const y = new Date(now); y.setDate(y.getDate() - 1);
      day = localDateKey(t) === localDateKey(y.getTime()) ? '昨天' : (pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()));
    }
    const diff = now - t;
    let rel;
    if (diff < 0) rel = '时间在未来（本机与后端时钟不一致）';
    else if (diff < 60e3) rel = '刚刚';
    else if (diff < 3600e3) rel = Math.round(diff / 60e3) + ' 分钟前';
    else if (diff < 24 * 3600e3) rel = Math.round(diff / 3600e3) + ' 小时前';
    else rel = Math.round(diff / (24 * 3600e3)) + ' 天前';
    return day + ' ' + hm + ' 生成 · ' + rel;
  }

  function daysLabel(daysLeft) {
    const n = Number(daysLeft);
    if (!Number.isFinite(n)) return '';
    if (n < 0) return '已逾期 ' + Math.abs(n) + ' 天';
    if (n === 0) return '今天';
    if (n === 1) return '明天';
    return n + ' 天后';
  }

  function lastSuccessMs() {
    try {
      const v = Number(localStorage.getItem(LAST_SUCCESS_KEY));
      return Number.isFinite(v) && v > 0 ? v : null;
    } catch { return null; }
  }
  function rememberSuccess(ms) {
    try { localStorage.setItem(LAST_SUCCESS_KEY, String(ms)); } catch { /* ignore */ }
  }

  /* ------------------------------ 纯函数：状态推导 ------------------------------ */

  /**
   * briefingState(brief, now) —— 只按 API 事实推导，不假装是后端状态。
   * 优先级：FAILED（读取失败对象）> NOT_GENERATED（无简报/无 generated_at）
   *        > STALE（date 不是本机今天，或生成超过 18h）> PARTIAL（top/schedule/advice 缺失）> READY。
   * FAILED 通过 { __fetchError } 标记传入（fetch 失败时没有 brief 对象可看）。
   */
  function deriveState(brief, nowMs) {
    const now = Number.isFinite(Number(nowMs)) ? Number(nowMs) : Date.now();
    const reasons = [];
    if (brief && typeof brief === 'object' && brief.__fetchError) {
      return {
        state: 'FAILED',
        reasons: [
          '读取简报失败：' + String(brief.__fetchError),
          '读取失败 ≠ 本日没有简报；任务/日程/收件箱各自页面仍然可用',
        ],
      };
    }
    if (!brief || typeof brief !== 'object') {
      return { state: 'NOT_GENERATED', reasons: ['后端没有返回本日简报对象（brief 缺失）'] };
    }
    if (!brief.generated_at) {
      return { state: 'NOT_GENERATED', reasons: ['brief 缺少 generated_at：无法确认生成时间（契约缺口）'] };
    }
    const gen = Date.parse(String(brief.generated_at));
    if (!Number.isFinite(gen)) reasons.push('generated_at 无法解析：' + String(brief.generated_at));
    else {
      const ageH = (now - gen) / 3600e3;
      if (ageH > STALE_HOURS) reasons.push('生成于约 ' + Math.round(ageH) + ' 小时前（超过 ' + STALE_HOURS + ' 小时阈值）');
    }
    const today = localDateKey(now);
    if (brief.date && brief.date !== today) reasons.push('brief.date=' + brief.date + '，本机今天=' + today + '（不是本日简报）');
    if (reasons.length) return { state: 'STALE', reasons };

    const missing = [];
    if (!Array.isArray(brief.top) || brief.top.length === 0) missing.push('top 为空（后端没有给出 Top3）');
    if (!brief.schedule || !Array.isArray(brief.schedule.lines) || brief.schedule.lines.length === 0) missing.push('schedule.lines 为空（没有日程摘要）');
    if (!Array.isArray(brief.advice) || brief.advice.length === 0) missing.push('advice 为空（后端没有给建议/风险）');
    if (missing.length) return { state: 'PARTIAL', reasons: missing };
    return { state: 'READY', reasons: [] };
  }

  /* ------------------------------ 纯函数：简报摘要 ------------------------------ */

  function pickTop3(brief) {
    const raw = brief && Array.isArray(brief.top) ? brief.top : [];
    return raw.filter((it) => it && typeof it === 'object').slice(0, 3);
  }

  /** 后端 brief.lines 里 “【xxx】” 之后的真实正文行（到下一个标题为止）。 */
  function sectionLines(lines, header) {
    const arr = Array.isArray(lines) ? lines : [];
    const idx = arr.findIndex((l) => String(l).trim().indexOf(header) === 0);
    if (idx < 0) return [];
    const out = [];
    for (let i = idx + 1; i < arr.length; i += 1) {
      const t = String(arr[i]).trim();
      if (/^【.+】/.test(t)) break;
      if (t) out.push(t);
    }
    return out;
  }

  /** 标题与分隔线之后、第一个【小节】之前的真实摘要行（后端给的，不是前端编的）。 */
  function preHeaderLines(lines, kindLabel) {
    const arr = Array.isArray(lines) ? lines : [];
    const out = [];
    for (const raw of arr) {
      const t = String(raw).trim();
      if (!t) continue;
      if (t.indexOf('【') === 0) break;
      if (/^=+$/.test(t)) continue;
      if (kindLabel && t.indexOf('· ' + kindLabel + ' ·') >= 0) continue;
      out.push(t);
    }
    return out;
  }

  function statsOf(brief) {
    const raw = (brief && brief.stats && typeof brief.stats === 'object') ? brief.stats : {};
    const values = {};
    const missing = [];
    for (const [k] of STAT_DEFS) {
      const v = raw[k];
      if (v === null || v === undefined || v === '' || !Number.isFinite(Number(v))) {
        values[k] = null;
        missing.push(k);
      } else values[k] = Number(v);
    }
    return { values, missing };
  }

  function buildConclusions(brief, kind) {
    const lines = (brief && Array.isArray(brief.lines)) ? brief.lines : [];
    const lk = KIND_LABEL[kind] || '';
    const pre = preHeaderLines(lines, lk);
    return pre;
  }

  function summarizeBrief(brief) {
    const b = (brief && typeof brief === 'object') ? brief : {};
    const kind = b.kind === 'evening' ? 'evening' : 'morning';
    const stats = statsOf(b);
    const schedule = (b.schedule && typeof b.schedule === 'object') ? b.schedule : null;
    const scheduleLines = schedule && Array.isArray(schedule.lines) ? schedule.lines.filter((l) => String(l).trim()) : [];
    const advice = Array.isArray(b.advice) ? b.advice.filter((a) => a && String(a.text || '').trim()) : [];
    const lines = Array.isArray(b.lines) ? b.lines : [];
    return {
      kind,
      label: b.label || KIND_LABEL[kind],
      icon: b.icon || KIND_ICON[kind],
      focus: b.focus || '',
      title: b.title || KIND_LABEL[kind],
      date: b.date || '',
      weekday: b.weekday || '',
      dateLabel: [b.date, b.weekday].filter(Boolean).join(' ') || '日期未提供（契约缺口）',
      generated_at: b.generated_at || null,
      stats: stats.values,
      missingStats: stats.missing,
      top: pickTop3(b),
      topTotal: Array.isArray(b.top) ? b.top.length : 0,
      advice,
      risk: advice.filter((a) => String(a.level) === 'high' || String(a.level) === 'warn'),
      schedule: schedule ? { date: schedule.date || '', weekday: schedule.weekday || '', lines: scheduleLines } : null,
      scheduleLines,
      lines,
      conclusions: buildConclusions(b, kind),
      counts: (b.counts && typeof b.counts === 'object') ? b.counts : null,
    };
  }

  /* ------------------------------ 纯函数：Top 条目动作 ------------------------------ */

  /**
   * digest.v1 的 top[] 没有 next_action / action / related_task_ref / evidence_refs，
   * 所以这里只能给“按 ref id 前缀跳转到对应列表”的入口 + 明确写出契约缺口。
   */
  function buildBriefActions(topItem) {
    const it = (topItem && typeof topItem === 'object') ? topItem : {};
    const id = String(it.id || '');
    const prefix = id.indexOf(':') > 0 ? id.slice(0, id.indexOf(':')) : '';
    const TAB = {
      notification: 'recommend-notifications',
      observation: 'recommend-notifications',
      task: 'tasks',
      event: 'calendar',
      course: 'calendar',
      conflict: 'calendar',
      approval: 'university-os',
    };
    const LABEL = {
      notification: '看这条信息',
      observation: '去复核',
      task: '打开任务列表',
      event: '看日程',
      course: '看日程',
      conflict: '看日程',
      approval: '去确认',
    };
    const tab = TAB[prefix] || 'recommend-notifications';
    return {
      kind: prefix || 'unknown',
      next: {
        label: LABEL[prefix] || '看相关列表',
        tab,
        ref: id || null,
        note: 'digest.v1 top[] 没有 next_action 字段（契约缺口）；这里只是跳转到对应列表',
      },
      source: it.source ? { label: String(it.source), ref: String(it.source) } : null,
      sourceNote: it.source ? '' : 'top[] 没有 source 字段（契约缺口）',
      evidence: {
        present: false,
        gap: 'digest.v1 top[] 没有 evidence_refs / related_task_ref（契约缺口，不能编造证据）',
      },
      band: String(it.band || ''),
      importance: (it.importance === null || it.importance === undefined || it.importance === '') ? null : (Number.isFinite(Number(it.importance)) ? Number(it.importance) : null),
      daysLeft: (it.daysLeft === null || it.daysLeft === undefined || it.daysLeft === '') ? null : (Number.isFinite(Number(it.daysLeft)) ? Number(it.daysLeft) : null),
    };
  }

  /* ------------------------------ 渲染片段 ------------------------------ */

  const chip = (text, tone, title) => '<span class="dl4b-chip" data-tone="' + esc(tone || '') + '"' + (title ? ' title="' + esc(title) + '"' : '') + '>' + esc(text) + '</span>';
  const gapChip = (text, title) => '<span class="dl4b-gap" title="' + esc(title || text) + '">' + esc(text) + '</span>';

  function stateChip(d) {
    // READY 只代表 digest.v1 的“核心字段”齐全（top/schedule/advice/generated_at）；
    // evidence_refs / related_task_ref / next_action 后端本来就没有，统一写在 footer 的契约缺口里，
    // 状态 chip 不写“完整”，避免和“证据未接入”并列产生矛盾。
    const note = d.reasons.length
      ? d.reasons.join('；')
      : 'digest.v1 核心字段（top / schedule / advice / generated_at）齐全；证据/关联任务字段后端未接入（契约缺口）';
    return '<span class="dl4b-state" data-tone="' + esc(stateTone(d.state)) + '" title="' + esc(note) + '">'
      + esc(d.state + ' · ' + stateLabel(d.state)) + '</span>';
  }

  function tabsHtml(activeKind, briefs) {
    const has = { morning: !!briefs.morning, evening: !!briefs.evening };
    if (!has.morning && !has.evening) return '<span class="dl4b-kicker">A / BRIEFING</span>';
    return '<div class="dl4b-tabs" role="tablist">'
      + ['morning', 'evening'].map((k) => {
        const on = k === activeKind;
        const disabled = !has[k] ? ' disabled title="后端本次没有返回' + esc(KIND_LABEL[k]) + '"' : '';
        return '<button type="button" class="dl4b-tab' + (on ? ' is-active' : '') + '" data-brief-kind="' + esc(k) + '" role="tab" aria-selected="' + (on ? 'true' : 'false') + '"' + disabled + '>'
          + esc(KIND_ICON[k]) + ' ' + esc(KIND_LABEL[k]) + '</button>';
      }).join('') + '</div>';
  }

  function topItemHtml(item, idx) {
    const it = (item && typeof item === 'object') ? item : {};
    const act = buildBriefActions(it);
    const title = String(it.title || '（未命名条目）');
    const band = String(it.band || '').toLowerCase();
    const why = String(it.why || '').trim();
    const bandChip = band
      ? '<span class="dl4b-band" data-band="' + esc(band) + '">' + esc(BAND_LABEL[band] || band) + (act.importance != null ? ' ' + act.importance : '') + '</span>'
      : (act.importance != null ? '<span class="dl4b-band" data-band="unknown">重要度 ' + act.importance + '</span>' : '');
    // 两行：① 标题 + band/importance + 剩余天数；② why（单行省略）+ 下一步 + 来源入口。
    // 证据引用不是 digest.v1 字段，统一写在 footer/完整简报的契约缺口里，不在每条里重复占宽。
    return '<li class="dl4b-top-item" data-band="' + esc(band || 'unknown') + '">'
      + '<span class="dl4b-rank" aria-hidden="true">' + (idx + 1) + '</span>'
      + '<div class="dl4b-top-main">'
      + '<div class="dl4b-top-row">'
      + '<span class="dl4b-top-title" title="' + esc(title) + '">' + esc(title) + '</span>'
      + bandChip
      + (act.daysLeft != null ? '<span class="dl4b-days">' + esc(daysLabel(act.daysLeft)) + '</span>' : '')
      + '</div>'
      + '<div class="dl4b-top-line">'
      + '<span class="dl4b-why" title="' + esc(why || '后端未给 why（契约缺口）') + '"><b>为什么：</b>' + esc(why || '后端未给 why（契约缺口）') + '</span>'
      + '<span class="dl4b-top-actions">'
      + '<button type="button" class="btn small" data-goto="' + esc(act.next.tab) + '" title="' + esc(act.next.note) + '">' + esc(act.next.label) + '</button>'
      + (act.source
        ? '<button type="button" class="btn small dl4b-src" data-brief-source="1" title="后端只给来源字符串：' + esc(act.source.ref) + '；来源健康见本页底部「数据源状态」；证据引用/关联任务字段后端未接入（契约缺口）">来源：' + esc(act.source.label) + '</button>'
        : gapChip('来源 未接入', act.sourceNote))
      + '</span>'
      + '</div></div></li>';
  }

  function metricsHtml(s) {
    return '<div class="dl4b-metrics">' + STAT_DEFS.map(([k, label, tone]) => {
      const v = s.stats[k];
      if (v == null) return '<span class="dl4b-metric" data-tone="gap"' + ' title="stats.' + esc(k) + ' 缺失（契约缺口）"><b>未接入</b>' + esc(label) + '</span>';
      return '<span class="dl4b-metric"' + (tone ? ' data-tone="' + esc(tone) + '"' : '') + '><b>' + v + '</b>' + esc(label) + '</span>';
    }).join('') + '</div>';
  }

  /** 一行摘要：今天/明日安排 + 建议/风险；完整内容进完整简报（首屏不为它花一块高度）。 */
  function summaryLineHtml(s, kind) {
    const k = kind === 'evening' ? 'evening' : 'morning';
    const planTitle = k === 'evening' ? '明日安排' : '今天安排';
    const planDate = s.schedule ? [s.schedule.date, s.schedule.weekday].filter(Boolean).join(' ') : '';
    const planRows = s.scheduleLines.filter((l) => !/^…还有/.test(String(l).trim()));
    const planBody = planRows.slice(0, 2).map((l) => String(l).trim()).join(' · ');
    const planFull = s.scheduleLines.slice(0, 8).map((l) => String(l).trim()).join(' · ');
    const risk = s.risk[0] || s.advice[0] || null;
    const riskLabel = risk && (String(risk.level) === 'warn' || String(risk.level) === 'high') ? '风险' : '建议';
    return '<div class="dl4b-briefline">'
      + '<span class="dl4b-briefline-part" title="' + esc(planTitle + (planDate ? ' ' + planDate : '') + '：' + (planFull || '后端没有返回 schedule.lines（契约缺口）')) + '"><b>' + planTitle + '</b> '
      + (planBody ? esc(planBody) + (planRows.length > 2 ? ' …' : '') : gapChip('schedule.lines 未接入（契约缺口）')) + '</span>'
      + '<span class="dl4b-briefline-part" title="' + esc(risk ? ('后端 advice：' + risk.text) : '后端 advice 为空（契约缺口）') + '"><b>' + riskLabel + '</b> '
      + (risk ? esc(risk.text) : gapChip('advice 未接入（契约缺口）')) + (s.advice.length > 1 ? ' <span class="dl4b-muted">等 ' + s.advice.length + ' 条</span>' : '') + '</span>'
      + '<button type="button" class="dl4b-link" data-brief-open="' + esc(s.kind || k) + '">完整安排与建议 →</button>'
      + '</div>';
  }

  function lastSuccessLine(nowMs) {
    const ms = lastSuccessMs();
    if (!ms) return '本机还没有成功读取记录（localStorage 无记录）';
    return '本机上次成功读取：' + formatGenerated(new Date(ms).toISOString(), nowMs) + '（客户端事实，不是后端状态）';
  }

  /** STALE/PARTIAL 的内容仍可展示，但必须先给一条显眼的“不是最新 / 缺字段”标注。 */
  function stateBannerHtml(d) {
    if (d.state === 'STALE') {
      return '<div class="dl4b-banner" data-tone="warn"><b>⚠ 不是最新</b> · ' + esc(d.reasons.join('；'))
        + '。以下内容来自这份简报，<b>不是本日最新内容</b>。</div>';
    }
    if (d.state === 'PARTIAL') {
      return '<div class="dl4b-banner" data-tone="warn"><b>⚠ 部分核心字段缺失</b> · ' + esc(d.reasons.join('；'))
        + '。以下只展示后端已返回的部分。</div>';
    }
    return '';
  }

  /**
   * NOT_GENERATED / FAILED：只显示状态、原因、最近成功读取时间、重试/入口；
   * 绝不渲染 top/stats/schedule/advice/完整简报内容（避免把旧简报/缓存当成本日最新）。
   */
  function heroStateOnlyHtml(kind, d, nowMs) {
    const failed = d.state === 'FAILED';
    const title = failed ? '读不到 /api/digest' : '本日简报尚未生成';
    const note = failed
      ? '读取失败 ≠ 本日没有简报。这里不展示任何旧简报内容，避免把旧数据当最新；任务/日程/收件箱各自页面仍然可用。'
      : '后端没有返回本日简报（brief 缺失或 generated_at 缺失）。这里不展示任何旧简报内容，避免把历史简报当成本日最新。';
    return '<section class="dl4b-hero" data-state="' + esc(d.state) + '">'
      + '<header class="dl4b-head"><span class="dl4b-icon" aria-hidden="true">' + esc(KIND_ICON[kind] || '🌅') + '</span>'
      + '<div class="dl4b-head-main"><span class="dl4b-kicker">A / BRIEFING</span>'
      + '<div class="dl4b-meta">' + esc(KIND_LABEL[kind] || '简报') + ' · 本机今天 ' + esc(localDateKey(nowMs)) + '</div></div>'
      + '<div class="dl4b-head-right">' + stateChip(d) + '</div></header>'
      + '<div class="dl4b-empty" data-tone="' + (failed ? 'bad' : 'warn') + '">'
      + '<b>' + esc(title) + '</b>'
      + '<ul class="dl4b-reason-list">' + d.reasons.map((r) => '<li>' + esc(r) + '</li>').join('') + '</ul>'
      + '<div class="dl4b-empty-note">' + esc(lastSuccessLine(nowMs)) + '</div>'
      + '<div class="dl4b-empty-actions"><button type="button" class="btn small" data-dl4b-retry="1">重试</button>'
      + '<button type="button" class="btn small" data-goto="recommend-notifications">先看收件箱</button>'
      + '<button type="button" class="btn small" data-goto="tasks">全部任务</button></div>'
      + '<div class="dl4b-empty-note">' + esc(note) + '</div>'
      + contractFootHtml()
      + '</div></section>';
  }

  function contractFootHtml() {
    const title = CONTRACT_NOTE + ' 数据来自只读 GET /api/digest?kind=both（本机 Cairn 即时生成，digest.v1）；'
      + 'top[] 只有 source 字符串，后端没有 evidence_refs / related_task_ref / next_action。';
    return '<div class="dl4b-contract" title="' + esc(title) + '">'
      + esc('状态由前端按 API 字段推导 · 后端 digest.v1 无 state 字段；top[] 无 evidence_refs / 关联任务 / next_action（契约缺口）')
      + '</div>';
  }

  function heroHeadHtml(kind, s, d, briefs, opts) {
    const o = opts || {};
    const openLabel = '查看完整' + (KIND_LABEL[kind] || '简报') + ' →';
    return '<header class="dl4b-head">'
      + '<span class="dl4b-icon" aria-hidden="true">' + esc(s.icon) + '</span>'
      + '<div class="dl4b-head-main">'
      + tabsHtml(kind, briefs)
      + '<div class="dl4b-meta">' + esc(s.dateLabel) + ' · ' + esc(formatGenerated(s.generated_at, Date.now()))
      + ' <span class="dl4b-muted">· 共 ' + (s.topTotal || 0) + ' 条候选，展示 Top ' + s.top.length + '</span></div>'
      + '</div>'
      + '<div class="dl4b-head-right">'
      + stateChip(d)
      + '<button type="button" class="btn small" data-dl4b-refresh="1" title="重新读取 /api/digest">刷新</button>'
      + '<button type="button" class="btn primary small" data-brief-open="' + esc(kind) + '"' + (s.generated_at ? '' : ' disabled') + '>' + esc(openLabel) + '</button>'
      + '</div></header>';
  }

  function heroHtml(kind, briefs, error, nowMs) {
    const b = (briefs && typeof briefs === 'object') ? briefs[kind] : null;
    const errorBrief = (!b && error) ? { __fetchError: error } : (b && error ? Object.assign({}, b, { __fetchError: error }) : b);
    const d = deriveState(errorBrief, nowMs);
    // 状态不可展示内容：只给状态/原因/最近成功读取/入口，不渲染旧简报内容。
    if (d.state === 'FAILED' || d.state === 'NOT_GENERATED') return heroStateOnlyHtml(kind, d, nowMs);
    const s = summarizeBrief(b || {});
    return '<section class="dl4b-hero" data-state="' + esc(d.state) + '">'
      + heroHeadHtml(kind, s, d, briefs || {})
      + stateBannerHtml(d)
      + '<div class="dl4b-conclusion">' + esc(s.conclusions[0] || s.title) + '</div>'
      + (s.top.length
        ? '<ol class="dl4b-top">' + s.top.map((it, i) => topItemHtml(it, i)).join('') + '</ol>'
        : gapChip('top 为空：后端没有给出 Top3（契约缺口）'))
      + metricsHtml(s)
      + summaryLineHtml(s, kind)
      + contractFootHtml()
      + '</section>';
  }

  function heroLoadingHtml() {
    return '<section class="dl4b-hero" data-state="LOADING"><div class="dl4b-loading">正在读取本日简报（GET /api/digest?kind=both）…</div></section>';
  }
  function heroErrorHtml(msg) {
    return '<section class="dl4b-hero" data-state="FAILED"><div class="dl4b-empty" data-tone="bad"><b>简报面板渲染失败</b>'
      + '<div class="dl4b-empty-note">' + esc(String(msg)) + '</div>'
      + '<div class="dl4b-empty-actions"><button type="button" class="btn small" data-dl4b-retry="1">重试</button></div></div></section>';
  }

  /* ------------------------------ 晚间复盘 ------------------------------ */

  function eveningSummaryHtml(brief, d, nowMs) {
    const s = summarizeBrief(brief || {});
    const stats = s.stats;
    const statBits = [];
    if (stats.today_done != null) statBits.push('<b>' + stats.today_done + '</b> 完成');
    if (stats.today_open != null) statBits.push('<b>' + stats.today_open + '</b> 未完成');
    if (stats.overdue != null) statBits.push('<b class="dl4b-bad">' + stats.overdue + '</b> 逾期');
    const statsLine = statBits.length
      ? '<div class="dl4b-ev-stats">今日：' + statBits.join(' · ') + '</div>'
      : '<div class="dl4b-ev-stats">' + gapChip('today_done / today_open / overdue 未接入（契约缺口）') + '</div>';

    // 结论 1：后端 lines 里「今天做完 / 没做完」的真实结论行（没有就写缺口，不编）
    const doneLines = sectionLines(s.lines, '【今天做完 / 没做完】');
    const realConclusion = doneLines[0] || s.conclusions[0] || '';
    const conclLine = realConclusion
      ? '<div class="dl4b-ev-row" data-tone="info" title="后端 brief.lines 原文"><span class="dl4b-ev-ico">📌</span><div class="dl4b-ev-text">' + esc(realConclusion) + '</div></div>'
      : '<div class="dl4b-ev-row" data-tone="gap"><span class="dl4b-ev-ico">?</span><div class="dl4b-ev-text">' + gapChip('后端原文没有「今天做完 / 没做完」结论行（契约缺口）') + '</div></div>';

    // 结论 2：明日风险（后端 advice 的 high/warn；没有就明说没有，不编风险）
    const risk = s.risk;
    const riskLine = risk.length
      ? '<div class="dl4b-ev-row" data-tone="warn" title="后端 advice 原文"><span class="dl4b-ev-ico">⚠️</span><div class="dl4b-ev-text"><b>明日风险：</b>' + esc(risk[0].text) + (risk.length > 1 ? ' <span class="dl4b-muted">（另 ' + (risk.length - 1) + ' 条）</span>' : '') + '</div></div>'
      : '<div class="dl4b-ev-row" data-tone="calm"><span class="dl4b-ev-ico">⚠️</span><div class="dl4b-ev-text">明日风险：后端 advice 没有 high/warn 级别（不编造；digest.v1 无 risk 字段）</div></div>';

    // 明日安排一行（后端 schedule.lines 前 2 条），完整安排进完整晚报
    const sch = s.scheduleLines.filter((l) => !/^…还有/.test(String(l).trim()));
    const schHead = s.schedule ? [s.schedule.weekday].filter(Boolean).join(' ') : '';
    const schLine = sch.length
      ? '<div class="dl4b-ev-row" data-tone="calm" title="后端 schedule.lines 原文"><span class="dl4b-ev-ico">📅</span><div class="dl4b-ev-text"><b>明日安排' + (schHead ? '（' + esc(schHead) + '）' : '') + '：</b>' + esc(sch.slice(0, 2).map((l) => String(l).trim()).join(' · ')) + (sch.length > 2 ? ' …' : '') + '</div></div>'
      : '<div class="dl4b-ev-row" data-tone="gap"><span class="dl4b-ev-ico">?</span><div class="dl4b-ev-text">' + gapChip('schedule.lines 未接入（契约缺口）') + '</div></div>';

    return '<header class="dl4b-ev-head">'
      + '<span class="dl4b-ev-icon" aria-hidden="true">🌙</span>'
      + '<div class="dl4b-ev-title"><span class="dl4b-kicker">F / EVENING</span><div class="dl4b-ev-name">晚间复盘</div></div>'
      + '<div class="dl4b-ev-head-right">' + stateChip(d) + '</div>'
      + '</header>'
      + '<div class="dl4b-ev-meta">' + esc(s.dateLabel) + ' · ' + esc(formatGenerated(s.generated_at, nowMs)) + '</div>'
      + stateBannerHtml(d)
      + statsLine + conclLine + riskLine + schLine
      + '<footer class="dl4b-ev-foot">'
      + '<button type="button" class="btn small" data-brief-open="evening"' + (s.generated_at ? '' : ' disabled') + '>查看完整晚报 →</button>'
      + '<span class="dl4b-muted">真实晚报 digest.v1 · 不是通知列表</span>'
      + '</footer>';
  }
  function eveningHtml(nowMs) {
    const b = store.briefs.evening;
    const error = store.error;
    const brief = b ? (error ? Object.assign({}, b, { __fetchError: error }) : b) : (error ? { __fetchError: error } : null);
    const d = deriveState(brief, nowMs);
    if (d.state === 'FAILED' || d.state === 'NOT_GENERATED') {
      const title = d.state === 'FAILED' ? '晚报读取失败' : '本日晚报尚未生成';
      return '<section class="dl4b-evening" data-state="' + esc(d.state) + '">'
        + '<header class="dl4b-ev-head"><span class="dl4b-ev-icon" aria-hidden="true">🌙</span>'
        + '<div class="dl4b-ev-title"><span class="dl4b-kicker">F / EVENING</span><div class="dl4b-ev-name">晚间复盘</div></div>'
        + '<div class="dl4b-ev-head-right">' + stateChip(d) + '</div></header>'
        + '<div class="dl4b-empty" data-tone="' + (d.state === 'FAILED' ? 'bad' : 'warn') + '"><b>' + esc(title) + '</b>'
        + '<ul class="dl4b-reason-list">' + d.reasons.map((r) => '<li>' + esc(r) + '</li>').join('') + '</ul>'
        + '<div class="dl4b-empty-note">' + esc(lastSuccessLine(nowMs)) + '</div>'
        + '<div class="dl4b-empty-actions"><button type="button" class="btn small" data-dl4b-retry="1">重试</button></div>'
        + '<div class="dl4b-empty-note">这里不展示任何旧晚报内容，避免把旧数据当成今晚结论。</div>'
        + '</div></section>';
    }
    return '<section class="dl4b-evening" data-state="' + esc(d.state) + '">' + eveningSummaryHtml(b, d, nowMs) + '</section>';
  }

  /* ------------------------------ 完整简报（body 级 overlay） ------------------------------ */

  function modalTopItemHtml(item, idx) {
    const it = (item && typeof item === 'object') ? item : {};
    const act = buildBriefActions(it);
    return '<li class="dl4b-modal-item">'
      + '<div class="dl4b-modal-item-head"><span class="dl4b-rank">' + (idx + 1) + '</span>'
      + '<b>' + esc(it.title || '（未命名条目）') + '</b>'
      + (act.band ? ' ' + chip((BAND_LABEL[act.band] || act.band) + (act.importance != null ? ' ' + act.importance : ''), act.band === 'high' ? 'bad' : '') : '')
      + (act.daysLeft != null ? ' <span class="dl4b-days">' + esc(daysLabel(act.daysLeft)) + '</span>' : '')
      + '</div>'
      + '<div class="dl4b-why"><b>为什么：</b>' + esc(it.why || '后端未给 why（契约缺口）') + '</div>'
      + '<div class="dl4b-modal-item-foot">来源：' + esc(it.source || '未接入') + ' · 条目 ID：' + esc(it.id || '未提供')
      + ' · 证据引用：' + esc('未接入（digest.v1 top[] 没有 evidence_refs）') + '</div>'
      + '</li>';
  }

  function buildFullHtml(brief, opts) {
    const o = opts || {};
    const b = (brief && typeof brief === 'object') ? brief : null;
    const kind = o.kind || (b && b.kind === 'evening' ? 'evening' : 'morning');
    const nowMs = Number.isFinite(Number(o.now)) ? Number(o.now) : Date.now();
    const errorBrief = b ? (o.fetchError ? Object.assign({}, b, { __fetchError: o.fetchError }) : b) : (o.fetchError ? { __fetchError: o.fetchError } : null);
    const d = deriveState(errorBrief, nowMs);
    const s = summarizeBrief(b || {});
    const head = '<header class="dl4b-modal-head">'
      + '<span class="dl4b-icon" aria-hidden="true">' + esc(s.icon) + '</span>'
      + '<div class="dl4b-modal-title"><div class="dl4b-modal-name">' + esc(s.title) + '</div>'
      + '<div class="dl4b-meta">' + esc(s.dateLabel) + ' · ' + esc(formatGenerated(s.generated_at, nowMs)) + '</div></div>'
      + '<div class="dl4b-modal-head-right">' + stateChip(d) + '<button type="button" class="dl4b-modal-close" data-dl4b-close="1" aria-label="关闭完整简报">✕</button></div>'
      + '</header>';

    const renderable = d.state === 'READY' || d.state === 'STALE' || d.state === 'PARTIAL';
    const body = [];
    if (!b || !renderable) {
      // 未生成 / 读取失败：完整简报也不渲染任何旧内容，只给状态、原因与最近成功读取。
      body.push('<div class="dl4b-empty" data-tone="' + (d.state === 'FAILED' ? 'bad' : 'warn') + '">'
        + '<b>' + esc(d.state === 'FAILED' ? '读不到 /api/digest' : '本日简报尚未生成') + '</b>'
        + '<ul class="dl4b-reason-list">' + d.reasons.map((r) => '<li>' + esc(r) + '</li>').join('') + '</ul>'
        + '<div class="dl4b-empty-note">' + esc(lastSuccessLine(nowMs)) + '</div>'
        + '<div class="dl4b-empty-note">当前状态为 ' + esc(d.state) + '：这里不展示任何旧简报/缓存内容，避免把历史简报当本日最新。</div>'
        + '</div>');
      body.push('<div class="dl4b-contract">' + esc(CONTRACT_NOTE) + '</div>');
    } else {
      body.push(stateBannerHtml(d));
      body.push('<div class="dl4b-modal-concl">' + (s.conclusions.length ? s.conclusions.map((l) => '<div>' + esc(l) + '</div>').join('') : esc(s.title)) + '</div>');
      body.push('<div class="dl4b-modal-stats">' + STAT_DEFS.map(([k, label]) => {
        const v = s.stats[k];
        return '<span><b>' + (v == null ? '未接入' : v) + '</b>' + esc(label) + '</span>';
      }).join('') + '</div>');
      if (s.top.length) body.push('<section class="dl4b-modal-sec"><h3>最值得先看的 Top ' + s.top.length + '（后端排序）</h3><ol class="dl4b-modal-list">' + s.top.map((it, i) => modalTopItemHtml(it, i)).join('') + '</ol></section>');
      else body.push('<section class="dl4b-modal-sec"><h3>最值得先看的 Top 3</h3>' + gapChip('top 为空（契约缺口）') + '</section>');
      body.push('<section class="dl4b-modal-sec"><h3>' + (kind === 'evening' ? '明日安排' : '今天安排') + (s.schedule ? ' · ' + esc([s.schedule.date, s.schedule.weekday].filter(Boolean).join(' ')) : '') + '</h3>'
        + (s.scheduleLines.length ? '<ul class="dl4b-modal-lines">' + s.scheduleLines.map((l) => '<li>' + esc(String(l).trim()) + '</li>').join('') + '</ul>' : gapChip('schedule.lines 未接入（契约缺口）'))
        + '</section>');
      body.push('<section class="dl4b-modal-sec"><h3>建议 / 风险（后端 advice）</h3>'
        + (s.advice.length
          ? '<ul class="dl4b-modal-advice">' + s.advice.map((a) => {
            const lvl = String(a.level || 'info');
            const refs = Array.isArray(a.refs) ? a.refs : [];
            return '<li><span class="dl4b-level" data-level="' + esc(lvl) + '">' + esc(LEVEL_LABEL[lvl] || lvl) + '</span>' + esc(a.text)
              + ' <span class="dl4b-muted">回指：' + (refs.length ? refs.map((r) => esc(r)).join('、') : '无 refs（后端未给）') + '</span></li>';
          }).join('') + '</ul>'
          : gapChip('advice 未接入（契约缺口）'))
        + '</section>');
      const rawLines = s.lines.length ? s.lines : [];
      body.push('<section class="dl4b-modal-sec"><h3>完整简报原文（后端 brief.lines）</h3>'
        + (rawLines.length ? '<pre class="dl4b-raw">' + esc(rawLines.join('\n')) + '</pre>'
          : (b.text ? '<div class="dl4b-gap">后端没有 lines 字段，下面是 text 字段（契约缺口）</div><pre class="dl4b-raw">' + esc(String(b.text)) + '</pre>' : gapChip('brief.lines 未接入（契约缺口）')))
        + '</section>');
      body.push('<div class="dl4b-contract">' + esc(CONTRACT_NOTE) + ' 完整简报原文由后端生成；前端只做展示与转义，不改写内容。evidence_refs / related_task_ref / state 字段后端未提供（契约缺口）。</div>');
    }
    return '<div class="dl4b-modal" role="dialog" aria-modal="true" aria-label="完整' + esc(KIND_LABEL[kind] || '简报') + '" tabindex="-1">'
      + head
      + '<div class="dl4b-modal-body">' + body.join('') + '</div>'
      + '</div>';
  }

  /* ------------------------------ 数据获取与状态 ------------------------------ */

  const store = {
    briefs: { morning: null, evening: null },
    error: null,
    fetched_at: 0,
    inflight: null,
    heroEl: null,
    eveningEl: null,
    ctx: {},
    kind: 'morning',
    timer: null,
  };

  async function fetchBriefs(opts) {
    const o = opts || {};
    const timeoutMs = Math.max(1000, Number(o.timeoutMs) || 12000);
    const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
    let timer = null;
    if (ctrl) timer = setTimeout(() => { try { ctrl.abort(); } catch { /* ignore */ } }, timeoutMs);
    const now = () => Date.now();
    const fail = (msg, extra) => Object.assign({ ok: false, briefs: { morning: null, evening: null }, error: msg, fetched_at: now() }, extra || {});
    try {
      const res = await fetch(API_URL, { cache: 'no-store', headers: { Accept: 'application/json' }, signal: ctrl ? ctrl.signal : undefined });
      const raw = await res.text();
      if (!res.ok) return fail('HTTP ' + res.status + (raw ? ' · ' + raw.slice(0, 120) : ''), { status: res.status });
      let data;
      try { data = JSON.parse(raw); } catch { return fail('响应不是 JSON（期望 digest.v1）'); }
      if (!data || typeof data !== 'object') return fail('响应为空');
      if (data.ok !== true) return fail('ok !== true（' + String(data.ok) + '）');
      if (data.schema !== SCHEMA) return fail('schema=' + String(data.schema) + '（期望 ' + SCHEMA + '）');
      const briefsRaw = (data.briefs && typeof data.briefs === 'object') ? data.briefs : null;
      if (!briefsRaw) return fail('payload 缺少 briefs（契约缺口）');
      const morning = briefsRaw.morning && typeof briefsRaw.morning === 'object' ? briefsRaw.morning : null;
      const evening = briefsRaw.evening && typeof briefsRaw.evening === 'object' ? briefsRaw.evening : null;
      if (!morning && !evening) return fail('briefs 里既没有早报也没有晚报（契约缺口）');
      return { ok: true, briefs: { morning, evening }, error: null, fetched_at: now(), schema: data.schema };
    } catch (e) {
      const msg = (e && e.name === 'AbortError')
        ? '请求超时（>' + timeoutMs + 'ms）'
        : '读取 /api/digest 失败：' + String(e && e.message ? e.message : e);
      return fail(msg);
    } finally {
      if (timer) clearTimeout(timer);
    }
  }

  function ensureBriefs(force) {
    if (store.inflight) return store.inflight;
    if (!force && store.fetched_at && (Date.now() - store.fetched_at) < CACHE_MS) return Promise.resolve(store);
    store.inflight = fetchBriefs({ timeoutMs: 12000 }).then((r) => {
      if (r.ok) {
        store.briefs = r.briefs;
        store.error = null;
        store.fetched_at = r.fetched_at;
        rememberSuccess(r.fetched_at);
      } else {
        store.error = r.error;
        store.fetched_at = Date.now();
      }
      return store;
    }).finally(() => { store.inflight = null; });
    return store.inflight;
  }

  /* ------------------------------ 挂载：Hero ------------------------------ */

  function activeKind() {
    const k = store.kind === 'evening' ? 'evening' : 'morning';
    if (store.briefs[k]) return k;
    if (store.briefs.morning) return 'morning';
    if (store.briefs.evening) return 'evening';
    return k;
  }

  function renderHeroInto(el) {
    const kind = activeKind();
    el.dataset.briefKind = kind;
    el.innerHTML = heroHtml(kind, store.briefs, store.error, Date.now());
    bindHero(el);
  }

  /** 下一步入口：当前这版 app 首页没有 .nav-item（全局 data-goto 委托依赖它），
   *  所以面板自己调 switchTab，保证按钮真的能跳转（不是装饰）。 */
  function bindGoto(el) {
    el.querySelectorAll('[data-goto]').forEach((btn) => {
      btn.onclick = (e) => {
        if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
        const tab = btn.getAttribute('data-goto');
        if (!tab) return;
        try { if (typeof window.switchTab === 'function') window.switchTab(tab); } catch { /* ignore */ }
      };
    });
  }

  function bindHero(el) {
    bindGoto(el);
    el.querySelectorAll('[data-brief-kind]').forEach((btn) => {
      btn.onclick = () => {
        const k = btn.getAttribute('data-brief-kind');
        if (!store.briefs[k]) return;
        store.kind = k;
        renderHeroInto(el);
      };
    });
    el.querySelectorAll('[data-brief-open]').forEach((btn) => {
      btn.onclick = () => openFromCtx(btn.getAttribute('data-brief-open'));
    });
    el.querySelectorAll('[data-dl4b-refresh]').forEach((btn) => {
      btn.onclick = () => refreshAll(true);
    });
    el.querySelectorAll('[data-dl4b-retry]').forEach((btn) => {
      btn.onclick = () => refreshAll(true);
    });
    el.querySelectorAll('[data-brief-source]').forEach((btn) => {
      btn.onclick = () => gotoSources();
    });
  }

  async function mountHero(el, ctx) {
    if (!el || el.nodeType !== 1) return store;
    store.heroEl = el;
    if (ctx && typeof ctx === 'object') store.ctx = ctx;
    el.classList.add('dl4b-hero-host');
    if (!el.querySelector('.dl4b-hero') && !el.querySelector('.dl4b-loading')) el.innerHTML = heroLoadingHtml();
    try {
      await ensureBriefs(false);
      renderHeroInto(el);
    } catch (e) {
      el.innerHTML = heroErrorHtml(e && e.message ? e.message : String(e));
    }
    startTimer();
    return store;
  }

  /* ------------------------------ 挂载：晚间复盘 ------------------------------ */

  function renderEveningInto(el) {
    el.innerHTML = eveningHtml(Date.now());
    bindEvening(el);
  }

  function bindEvening(el) {
    bindGoto(el);
    el.querySelectorAll('[data-brief-open]').forEach((btn) => {
      btn.onclick = () => openFromCtx(btn.getAttribute('data-brief-open'));
    });
    el.querySelectorAll('[data-dl4b-refresh]').forEach((btn) => {
      btn.onclick = () => refreshAll(true);
    });
    el.querySelectorAll('[data-dl4b-retry]').forEach((btn) => {
      btn.onclick = () => refreshAll(true);
    });
    el.querySelectorAll('[data-brief-source]').forEach((btn) => {
      btn.onclick = () => gotoSources();
    });
  }

  async function mountEvening(el, ctx) {
    if (!el || el.nodeType !== 1) return store;
    store.eveningEl = el;
    if (ctx && typeof ctx === 'object') store.ctx = ctx;
    el.classList.add('dl4b-evening-host');
    try {
      await ensureBriefs(false);
      renderEveningInto(el);
    } catch (e) {
      el.innerHTML = '<section class="dl4b-evening" data-state="FAILED"><div class="dl4b-empty" data-tone="bad"><b>晚间复盘渲染失败</b><div class="dl4b-empty-note">' + esc(e && e.message ? e.message : String(e)) + '</div></div></section>';
    }
    startTimer();
    return store;
  }

  /* ------------------------------ 刷新 / 定时 / 跳转 ------------------------------ */

  function renderAll() {
    const now = Date.now();
    if (store.heroEl) {
      try { renderHeroInto(store.heroEl); } catch (e) { store.heroEl.innerHTML = heroErrorHtml(e && e.message ? e.message : String(e)); }
    }
    if (store.eveningEl) {
      try { renderEveningInto(store.eveningEl); } catch (e) { store.eveningEl.innerHTML = '<div class="dl4b-empty" data-tone="bad">晚间复盘渲染失败：' + esc(e && e.message ? e.message : String(e)) + '</div>'; }
    }
    return now;
  }

  function refreshAll(force) {
    return ensureBriefs(force).then(() => { renderAll(); return store; });
  }

  function startTimer() {
    if (store.timer) return;
    store.timer = setInterval(() => {
      if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return;
      refreshAll(false);
    }, AUTO_REFRESH_MS);
  }

  function gotoSources() {
    const strip = document.getElementById('source-strip');
    if (strip && typeof strip.scrollIntoView === 'function') {
      strip.scrollIntoView({ block: 'center', behavior: 'smooth' });
      return;
    }
    try { if (typeof window.switchTab === 'function') window.switchTab('university-os'); } catch { /* ignore */ }
  }

  /* ------------------------------ 完整简报 overlay ------------------------------ */

  let keyHandler = null;

  function openFromCtx(kind) {
    const ctx = store.ctx || {};
    if (typeof ctx.onOpenFull === 'function') {
      try { ctx.onOpenFull(kind); return null; } catch { /* fall back to built-in modal */ }
    }
    return openFull(kind);
  }

  function openFull(kind) {
    const k = kind === 'evening' ? 'evening' : 'morning';
    closeFull();
    const b = store.briefs[k];
    const wrap = document.createElement('div');
    wrap.id = 'dl4-brief-modal';
    wrap.className = 'dl4b-modal-backdrop';
    wrap.innerHTML = buildFullHtml(b, { kind: k, fetchError: store.error, now: Date.now() });
    document.body.appendChild(wrap);
    wrap.addEventListener('click', (e) => { if (e.target === wrap) closeFull(); });
    const closeBtn = wrap.querySelector('[data-dl4b-close]');
    if (closeBtn) closeBtn.onclick = () => closeFull();
    keyHandler = (e) => {
      if (e && e.key === 'Escape') {
        if (typeof e.stopPropagation === 'function') e.stopPropagation();
        closeFull();
      }
    };
    document.addEventListener('keydown', keyHandler, true);
    const panel = wrap.querySelector('.dl4b-modal');
    if (panel && typeof panel.focus === 'function') { try { panel.focus(); } catch { /* ignore */ } }
    return wrap;
  }

  function closeFull() {
    if (keyHandler) { document.removeEventListener('keydown', keyHandler, true); keyHandler = null; }
    const el = document.getElementById('dl4-brief-modal');
    if (el && el.parentNode) el.parentNode.removeChild(el);
    return true;
  }

  /* ------------------------------ 对外接口 ------------------------------ */

  window.CairnBriefing = {
    SCHEMA,
    fetchBriefs,
    deriveState,
    mountHero,
    mountEvening,
    openFull,
    closeFull,
    refresh: () => refreshAll(true),
    debugState: () => store,
    pure: {
      pickTop3,
      summarizeBrief,
      stateLabel,
      stateTone,
      buildBriefActions,
      formatGenerated,
      buildFullHtml,
      buildHeroHtml: heroHtml,
      buildEveningHtml: eveningHtml,
      heroStateOnlyHtml,
      stateBannerHtml,
      lastSuccessLine,
      sectionLines,
      preHeaderLines,
      statsOf,
      buildConclusions,
      localDateKey,
      daysLabel,
      CONTRACT_NOTE,
    },
  };
})();