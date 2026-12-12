// 模块：今日优先（today-priority）——「今日」页第一屏的优先区。
//
// 只做一件事：按注意力价值排序，把「现在要做什么」放在第一眼。
// 判断全部来自服务端或 University OS；这里只展示、分组和注明依据。

const esc = (s) => String(s === null || s === undefined ? '' : s).replace(/[&<>"']/g, (m) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[m]));

export const NEW_WINDOW_HOURS = 24;
export const UPDATE_EPSILON_MS = 60 * 1000;
export const NOW_TOP = 3;
export const CHANGES_TOP = 3;
export const OTHER_ROWS = 3;
export const ORDINARY_SOURCES = 4;
// University OS implements `task_supervision`; `task_completion` was only a
// proposed view and always failed closed.
export const COMPLETION_VIEW = 'task_supervision';

// 结论已经有属主：assistant 不再摊一个遮挡页头的浮动面板。
if (typeof window !== 'undefined') window.__todayPriorityBand = true;

function num(v) {
  const n = Number(v);
  return Number.isFinite(n) ? n : 0;
}

function finiteOrNull(v) {
  if (v === null || v === undefined || v === '') return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}

/** 接受毫秒数、Date、ISO 字符串或可解析日期；返回毫秒或 null。 */
export function timestampMs(value) {
  if (value instanceof Date) {
    const t = value.getTime();
    return Number.isFinite(t) ? t : null;
  }
  if (typeof value === 'number') return Number.isFinite(value) && value > 0 ? value : null;
  const raw = String(value === null || value === undefined ? '' : value).trim();
  if (!raw) return null;
  if (/^\d{10,}$/.test(raw)) {
    const n = Number(raw);
    return Number.isFinite(n) && n > 0 ? n : null;
  }
  const t = Date.parse(raw);
  return Number.isFinite(t) && t > 0 ? t : null;
}

export function clock(ms) {
  const parsed = timestampMs(ms);
  if (parsed === null) return '';
  const d = new Date(parsed);
  const p = (n) => String(n).padStart(2, '0');
  return p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
}

export function spanLabel(ms) {
  const m = Math.max(0, num(ms)) / 60000;
  if (m < 1) return '不到 1 分钟';
  if (m < 60) return Math.round(m) + ' 分钟';
  const h = m / 60;
  if (h < 24) return Math.round(h) + ' 小时';
  return Math.round(h / 24) + ' 天';
}

export function whenLabel(days, hasDeadline) {
  if (days === null || days === undefined || hasDeadline === false) return '无截止';
  const d = num(days);
  if (d < 0) return '已逾期 ' + Math.abs(d) + ' 天';
  if (d === 0) return '今天截止';
  if (d === 1) return '明天截止';
  return d + ' 天后截止';
}

export function shortRef(ref) {
  const s = String(ref === null || ref === undefined ? '' : ref);
  return s.length > 14 ? s.slice(0, 9) + '…' + s.slice(-4) : s;
}

export function firstList(obj, keys) {
  const o = obj || {};
  for (const key of keys) {
    const v = o[key];
    if (Array.isArray(v) && v.length) return v;
  }
  return [];
}

export function indexNotifications(rows) {
  const map = {};
  (rows || []).forEach((n) => { if (n && n.id) map[String(n.id)] = n; });
  return map;
}

function stripPrefix(id) {
  return String(id === null || id === undefined ? '' : id).replace(/^notification:/, '');
}

/**
 * 一条通知的状态。`first_seen_at` 是系统首次捕获，不是用户已读。
 * 后端没有 user-read 字段时，这里绝不声称「已看过」。
 */
export function deriveStatus(n, now, opts) {
  const row = n || {};
  const at = timestampMs(now) || Date.now();
  const o = opts || {};
  const newHours = Number.isFinite(o.newHours) ? o.newHours : NEW_WINDOW_HOURS;
  const created = timestampMs(row.created_at);
  const updated = timestampMs(row.updated_at);
  const firstSeen = timestampMs(row.first_seen_at);
  const out = [];
  if (num(row.is_deleted) === 1) {
    out.push({ key: 'deleted', label: '已撤下', cls: 'off', title: '后端 is_deleted = 1' });
  }
  if (created !== null && updated !== null && (updated - created) > UPDATE_EPSILON_MS) {
    out.push({
      key: 'updated', label: '有更新', cls: 'pending',
      title: '后端 updated_at 比 created_at 晚 ' + spanLabel(updated - created) + '：创建之后这条被改过',
    });
  }
  if (created !== null && created <= at && (at - created) <= newHours * 3600000) {
    out.push({ key: 'new', label: '新增', cls: 'status', title: '后端 created_at 在最近 ' + newHours + ' 小时内' });
  }
  if (firstSeen !== null) {
    out.push({
      key: 'captured', label: '系统已捕获', cls: 'off',
      title: 'first_seen_at 只表示系统首次捕获/入库，不代表用户已读',
    });
  } else if (row.last_fired_at) {
    out.push({
      key: 'fired', label: '已提醒', cls: 'off',
      title: '这个提醒已经触发过（last_fired_at）——「触发过」不等于「你看过」',
    });
  }
  return out;
}

const KIND_LABEL = { task_due: '截止临近', task_overdue: '已逾期', deadline: '截止临近', risk: '风险', goal: '目标相关' };

export function readNow(uos, priority) {
  const fallback = () => {
    const ranked = (priority && Array.isArray(priority.ranked)) ? priority.ranked : [];
    if (!ranked.length) {
      return {
        ok: false, kind: 'none', sourceLabel: '', items: [],
        error: '现在读不到 University OS，Cairn 的重要性排序也还没回来',
      };
    }
    return {
      ok: true, kind: 'cairn', sourceLabel: '来源：Cairn 重要性引擎（/api/priority）',
      items: ranked.slice(0, NOW_TOP).map((r) => ({
        title: r.title || '(未命名)', why: r.why || '',
        kindLabel: r.daysLeft < 0 ? '已逾期' : (r.daysLeft === 0 ? '今天到期' : '截止临近'),
        sourceLabel: r.source || '', when: whenLabel(r.daysLeft, true),
        confidence: '', basis: [], ref: r.id || '', taskRef: '',
      })),
      error: '',
    };
  };
  if (priority && priority.__tp_error) {
    const f = fallback();
    f.error = priority.error || f.error;
    f.note = '推荐排序请求失败；页面会保留其他已成功的区块，并允许重新读取。';
    return f;
  }
  if (!uos || uos.ok !== true) {
    const f = fallback();
    if (uos && uos.error) f.note = 'University OS：' + String(uos.error);
    else if (!uos) f.note = 'University OS 的摘要还没回来（它由 public/uos-assistant.js 单独取一次）';
    return f;
  }
  const payload = uos.data || {};
  const data = payload.data || payload || {};
  const rows = firstList(data, ['focus', 'items', 'today_focus', 'top_items']);
  const items = rows.slice(0, NOW_TOP).map((r) => {
    const ext = String(r.external_id || r.ref || r.id || '');
    const when = whenLabel(r.days_left, true);
    const why = r.why || r.reason || r.why_now || '';
    return {
      title: r.title || r.label || r.text || r.name || '(未命名)',
      why: (why && when !== '无截止' && why.indexOf(when) >= 0) ? '' : why,
      kindLabel: (r.days_left === null || r.days_left === undefined) ? (KIND_LABEL[r.kind] || '需要行动')
        : (r.days_left < 0 ? '已逾期' : (r.days_left === 0 ? '今天到期' : '明天截止')),
      sourceLabel: r.source || '',
      when,
      confidence: String(r.confidence || ''),
      basis: Array.isArray(r.basis) ? r.basis : [],
      ref: ext,
      taskRef: ext.indexOf('cairn:') === 0 ? ext.slice(6) : '',
    };
  });
  if (!items.length) {
    const f = fallback();
    f.note = 'University OS 这次没有给出可判断的重点';
    return f;
  }
  return {
    ok: true, kind: 'uos',
    sourceLabel: '来源：University OS · today_summary（只读、确定性，不烧 token）',
    items, fetchedAt: payload.fetched_at || uos.at || 0, error: '',
  };
}

/**
 * 「自上次查看」窗口。后端没有 user-read / 上次查看时间字段，
 * 所以固定使用最近 N 小时，并在返回模型里明确披露。
 */
export function readChanges(state, recommended, now, opts) {
  const at = timestampMs(now) || Date.now();
  const o = opts || {};
  const hours = Number.isFinite(o.windowHours) ? o.windowHours : NEW_WINDOW_HOURS;
  const from = at - hours * 3600000;
  const rows = (state && Array.isArray(state.notifications)) ? state.notifications : null;
  if (!rows) {
    return {
      ok: false, windowHours: hours, newCount: 0, updatedCount: 0, doneToday: 0,
      items: [], total: 0, error: '读不到 /api/state 的通知表（「自上次查看以来」要它来算）',
    };
  }
  const fresh = [];
  let newCount = 0;
  let updatedCount = 0;
  rows.forEach((n) => {
    const created = timestampMs(n.created_at);
    const updated = timestampMs(n.updated_at);
    const isNew = created !== null && created >= from && created <= at;
    const isUpdated = created !== null && updated !== null
      && updated >= from && updated <= at && (updated - created) > UPDATE_EPSILON_MS;
    if (isNew) newCount += 1;
    if (isUpdated) updatedCount += 1;
    if (isNew || isUpdated) {
      fresh.push({
        title: n.title || '(无标题)',
        source: String(n.source || '').replace(/^connector:/, ''),
        at: isUpdated ? updated : created,
        chips: deriveStatus(n, at, { newHours: hours }),
        url: n.url || '',
      });
    }
  });
  fresh.sort((a, b) => b.at - a.at);
  const doneToday = finiteOrNull(state && state.insights && state.insights.tasks
    && state.insights.tasks.doneToday);
  return {
    ok: true, windowHours: hours, newCount, updatedCount, doneToday,
    items: fresh.slice(0, CHANGES_TOP), total: fresh.length,
    doneTodayScope: '服务器本地日期（自然日），不是滚动 24 小时窗口',
    error: '',
  };
}

function briefOf(report) {
  return report && report.brief && typeof report.brief === 'object' ? report.brief : null;
}

function compareDates(a, b) {
  const left = String(a || '');
  const right = String(b || '');
  if (!/^\d{4}-\d{2}-\d{2}$/.test(left) || !/^\d{4}-\d{2}-\d{2}$/.test(right)) return 0;
  return left < right ? -1 : (left > right ? 1 : 0);
}

/**
 * 两份报告都存在时选 generation timestamp 最新的一份。
 * 只有一份有时间时选有时间的；两份都缺时间时先比 date，日期也相同才按早报优先，
 * 并返回 selectionWarning，供界面明确披露「无法判断哪份更新」。
 */
export function readBriefing(morning, evening) {
  const m = briefOf(morning);
  const e = briefOf(evening);
  if (!m && !e) {
    const errors = [morning?.__tp_error && morning.error, evening?.__tp_error && evening.error]
      .filter(Boolean);
    return { ok: false, error: errors.length ? errors.join('；') : '还没生成早报 / 晚报（/api/digest）' };
  }
  const mAt = m ? timestampMs(m.generated_at) : null;
  const eAt = e ? timestampMs(e.generated_at) : null;
  let pick = null;
  let kind = '';
  let selectionWarning = '';

  if (mAt !== null || eAt !== null) {
    if (mAt !== null && eAt !== null) {
      if (eAt > mAt) { pick = e; kind = 'evening'; } else { pick = m; kind = 'morning'; }
    } else if (mAt !== null) {
      pick = m; kind = 'morning';
      selectionWarning = '晚报缺少可解析的生成时间，因此显示有时间的早报。';
    } else {
      pick = e; kind = 'evening';
      selectionWarning = '早报缺少可解析的生成时间，因此显示有时间的晚报。';
    }
  } else {
    const dateOrder = compareDates(m && m.date, e && e.date);
    if (dateOrder < 0) { pick = e; kind = 'evening'; }
    else { pick = m || e; kind = m ? 'morning' : 'evening'; }
    selectionWarning = '两份报告都缺少可解析的生成时间；已按日期/早报顺序稳定选择，但不能判断真实新旧。';
  }

  if (m && e && m.date && e.date && m.date !== e.date) {
    selectionWarning = [selectionWarning, '早报与晚报日期不同；选择依据以生成时间优先，缺失时才比较日期。']
      .filter(Boolean).join(' ');
  }
  const advice = Array.isArray(pick.advice) && pick.advice.length ? pick.advice[0] : null;
  const stats = pick.stats || {};
  const counts = pick.counts || {};
  return {
    ok: true,
    kind,
    generatedAt: kind === 'morning' ? mAt : eAt,
    paragraph: (advice && advice.text) || '',
    paragraphSource: advice ? (pick.advice_source === 'agent' ? 'agent 版建议' : '规则版建议') : '',
    stats: { done: num(stats.today_done), due: num(stats.today_due), overdue: num(stats.overdue) },
    counts: { high: num(counts.high), normal: num(counts.normal), low: num(counts.low) },
    date: pick.date || '', weekday: pick.weekday || '',
    morning: !!m, evening: !!e,
    selectionWarning,
    error: '',
  };
}

export function readVerdicts(probe) {
  const out = (probe && (probe.output || probe)) || null;
  if (!out) return { ok: false, available: false, reason: '还没有探测过 ' + COMPLETION_VIEW + ' 只读视图' };
  const supervision = out.data && out.data.supervision
    ? out.data.supervision
    : (out.schema === 'uos.task_supervision.v1' ? out : null);
  const data = supervision && supervision.data && typeof supervision.data === 'object'
    ? supervision.data : null;
  if (out.ok === true && data) {
    const by = data.by_verdict || data.counts || {};
    const c = {
      done: num(by.DONE ?? by.done),
      partial: num(by.PARTIAL ?? by.partial),
      blocked: num(by.BLOCKED ?? by.blocked),
      unknown: num(by.UNKNOWN ?? by.unknown),
    };
    return {
      ok: true, available: true,
      counts: c,
      items: Array.isArray(data.rows) ? data.rows : (Array.isArray(data.items) ? data.items : []),
      generatedAt: supervision.generated_at || out.generated_at || out.fetched_at || '',
      taskSource: data.task_source || null,
      reason: '',
    };
  }
  return {
    ok: false, available: false,
    reason: out.error || '这个只读视图没有返回可用数据',
    hint: out.hint || '',
  };
}

export function readProgress(state, verdicts, bridge) {
  const t = (state && state.insights && state.insights.tasks) || null;
  if (!t) return { ok: false, error: '读不到 /api/state 的 insights.tasks（完成度由服务端算）' };
  const undone = (state.student_view && Array.isArray(state.student_view.undone))
    ? state.student_view.undone.length : null;
  return {
    ok: true,
    total: num(t.total), done: num(t.done), open: num(t.open),
    completion: num(t.completion), doneToday: num(t.doneToday), doneWeek: num(t.doneWeek),
    undoneHomework: undone,
    verdicts: verdicts || { ok: false, available: false, reason: '还没有探测' },
    bridge: bridge || null,
  };
}

export function readBridge(uos) {
  const payload = (uos && uos.ok) ? (uos.data || {}) : null;
  const data = payload ? (payload.data || payload) : null;
  const ext = data && data.task_sources && data.task_sources.external;
  if (!ext) return null;
  return {
    label: ext.label || 'Cairn 任务只读快照',
    available: ext.available === true,
    count: num(ext.count),
    freshness: ext.freshness || '',
    queriedAt: ext.queried_at || '',
    reason: ext.reason || '',
  };
}

function categoryCounts(recommended) {
  const c = recommended && recommended.counts && typeof recommended.counts === 'object'
    ? recommended.counts : null;
  const urgentImportant = c ? finiteOrNull(c.urgent_important) : null;
  const urgent = c ? finiteOrNull(c.urgent) : null;
  const important = c ? finiteOrNull(c.important) : null;
  const other = c ? finiteOrNull(c.other) : null;
  const total = recommended ? finiteOrNull(recommended.total) : null;
  if ([urgentImportant, urgent, important, other, total].every((v) => v !== null)) {
    return {
      need: urgentImportant + urgent,
      important,
      ordinary: other,
      total,
      complete: true,
    };
  }
  return null;
}

/**
 * 分类总数优先使用服务端 `recommended.counts` / `total`；`items` 只用于可见行。
 * 所以即使响应里的 items 被截断，页签仍显示完整总数。
 */
export function readOther(recommended, state, now) {
  if (!recommended || !Array.isArray(recommended.items)) {
    return {
      ok: false, needCount: 0, importantCount: 0, ordinaryCount: 0, total: 0,
      countsComplete: false,
      buckets: { need: [], important: [], ordinary: [], all: [] }, sources: [],
      error: (recommended && recommended.__tp_error && recommended.error)
        || '读不到 /api/recommended —— 重要 / 紧急的标注在服务端（lib/recommended.mjs）',
    };
  }
  const at = timestampMs(now) || Date.now();
  const rows = indexNotifications((state && state.notifications) || []);
  const buckets = { need: [], important: [], ordinary: [] };
  recommended.items.forEach((it) => {
    if (it.quadrant === 'urgent_important' || it.quadrant === 'urgent') buckets.need.push(it);
    else if (it.quadrant === 'important') buckets.important.push(it);
    else buckets.ordinary.push(it);
  });
  const decorate = (it) => {
    const n = rows[stripPrefix(it.id)] || rows[String(it.id)] || null;
    return {
      id: it.id, title: it.title || '', source: it.source || '',
      when: whenLabel(it.days_left, it.has_deadline), why: it.why || '',
      quadrantLabel: it.quadrant_label || '', score: num(it.score),
      chips: deriveStatus(n || {}, at), url: it.url || '',
      at: n ? Math.max(num(n.created_at), num(n.updated_at)) : 0,
    };
  };
  const visible = { need: [], important: [], ordinary: [] };
  Object.keys(buckets).forEach((k) => { visible[k] = buckets[k].map(decorate); });

  // 来源聚合只能覆盖本次响应仍返回的「一般」条目；明确披露它不等于全量。
  const bySource = {};
  visible.ordinary.forEach((it) => {
    const k = it.source || '(无来源)';
    if (!bySource[k]) bySource[k] = { name: k, count: 0, sample: it.title };
    bySource[k].count += 1;
  });
  const sources = Object.keys(bySource).map((k) => bySource[k])
    .sort((a, b) => b.count - a.count).slice(0, ORDINARY_SOURCES);
  const all = recommended.items.map(decorate);
  const server = categoryCounts(recommended);
  return {
    ok: true,
    needCount: server ? server.need : visible.need.length,
    importantCount: server ? server.important : visible.important.length,
    ordinaryCount: server ? server.ordinary : visible.ordinary.length,
    total: server ? server.total : (finiteOrNull(recommended.total) ?? all.length),
    countsComplete: !!server,
    visibleCounts: {
      need: visible.need.length,
      important: visible.important.length,
      ordinary: visible.ordinary.length,
      all: all.length,
    },
    buckets: { ...visible, all },
    sources,
    error: '',
  };
}

export function buildBand(input, now) {
  const i = input || {};
  const at = timestampMs(now) || Date.now();
  const uos = i.uos || null;
  const verdicts = readVerdicts(i.completion);
  return {
    generatedAt: at,
    now: readNow(uos, i.priority),
    changes: readChanges(i.state, i.recommended, at),
    briefing: readBriefing(i.morning, i.evening),
    progress: readProgress(i.state, verdicts, readBridge(uos)),
    other: readOther(i.recommended, i.state, at),
  };
}

function tile(value, label, cls, title) {
  return '<div class="tp-tile' + (cls ? ' ' + cls : '') + '"'
    + (title ? ' title="' + esc(title) + '"' : '') + '>'
    + '<b>' + esc(String(value)) + '</b><span>' + esc(label) + '</span></div>';
}

function chips(list) {
  return (list || []).map((c) => '<span class="pill ' + esc(c.cls) + '" title="' + esc(c.title) + '">'
    + esc(c.label) + '</span>').join('');
}

function secHead(n, title, sub, right) {
  return '<div class="tp-sh">'
    + '<span class="tp-num">' + esc(String(n)) + '</span>'
    + '<b class="tp-sh-t">' + esc(title) + '</b>'
    + (sub ? '<span class="tp-sh-s">' + esc(sub) + '</span>' : '')
    + (right || '')
    + '</div>';
}

function moreBtn(label, tab) {
  return '<button type="button" class="tp-more" data-tp-go="' + esc(tab) + '">' + esc(label) + ' →</button>';
}

function secNow(s, ui) {
  if (!s.ok) {
    return '<div class="tp-sec">' + secHead(1, '现在需要行动', '', '')
      + '<div class="dim tp-none">' + esc(s.error || '暂时取不到') + '</div>'
      + (s.note ? '<div class="dim tp-none">' + esc(s.note) + '</div>' : '') + '</div>';
  }
  const rows = s.items.map((it, idx) => {
    const open = ui.basis === idx;
    const action = ((it.basis && it.basis.length)
      ? '<button type="button" class="btn small" data-tp-basis="' + idx + '" title="这条判断的依据（可追溯）">依据</button>' : '')
      + (it.taskRef
        ? '<button type="button" class="btn small" data-tp-go="tasks" title="去「任务」页看这一条">查看任务 →</button>' : '');
    const basis = (open && it.basis && it.basis.length)
      ? '<div class="tp-basis dim">' + it.basis.map((b) => esc(b)).join('<br>') + '</div>' : '';
    return '<div class="tp-row' + (open ? ' open' : '') + '">'
      + '<span class="tp-ico">' + (idx + 1) + '</span>'
      + '<div class="tp-row-main">'
      + '<div class="tp-row-title">' + esc(it.title) + '</div>'
      + '<div class="tp-row-meta"><span class="pill p0">' + esc(it.kindLabel) + '</span> '
      + '<span class="dim">' + esc(it.sourceLabel || '') + (it.when ? ' · ' + esc(it.when) : '')
      + (it.confidence ? ' · 置信度 ' + esc(it.confidence) : '')
      + (it.why ? ' · ' + esc(it.why) : '') + '</span></div>'
      + basis
      + '</div>'
      + '<div class="tp-row-act">' + action + '</div>'
      + '</div>';
  }).join('');
  return '<div class="tp-sec tp-sec-now">'
    + secHead(1, '现在需要行动', s.items.length + ' 项', '<span class="tp-tag">优先区域</span>')
    + '<div class="dim tp-sec-sub">先处理有明确要求、临近截止或错过代价高的事项。</div>'
    + rows
    + '<div class="dim tp-src">' + esc(s.sourceLabel || '') + '</div>'
    + '</div>';
}

function secChanges(c) {
  if (!c.ok) {
    return '<div class="tp-sec">' + secHead(2, '自上次查看以来', '', moreBtn('全部变化', 'notifications'))
      + '<div class="dim tp-none">' + esc(c.error || '') + '</div></div>';
  }
  const rows = c.items.length ? c.items.map((it) => '<div class="tp-row tp-row-sm">'
    + '<span class="tp-dot"></span>'
    + '<div class="tp-row-main"><div class="tp-row-title">' + esc(it.title) + '</div>'
    + '<div class="tp-row-meta"><span class="dim">' + esc(it.source || '') + ' · ' + esc(clock(it.at))
    + '</span> ' + chips(it.chips) + '</div></div>'
    + '</div>').join('') : '<div class="dim tp-none">这个窗口里没有新内容。</div>';
  const doneValue = c.doneToday === null ? '—' : c.doneToday;
  return '<div class="tp-sec">'
    + secHead(2, '自上次查看以来', '', moreBtn('全部变化', 'notifications'))
    + '<div class="dim tp-sec-sub">只列新出现或发生实质变化的内容。</div>'
    + '<div class="tp-tiles">'
    + tile(c.newCount, '新增信息', 'ok')
    + tile(c.updatedCount, '内容更新', 'warn')
    + tile(doneValue, '今天完成', 'info', c.doneTodayScope)
    + '</div>'
    + rows
    + '<div class="dim tp-src">窗口：最近 ' + esc(String(c.windowHours)) + ' 小时。后端没有「上次查看时间」这个字段，'
    + '所以这里用固定窗口，不假装知道你看到哪了。「今天完成」按' + esc(c.doneTodayScope || '服务端自然日') + '统计。</div>'
    + '</div>';
}

function secBriefing(b) {
  if (!b.ok) {
    return '<div class="tp-sec">' + secHead(3, '今日简报', '', '')
      + '<div class="dim tp-none">' + esc(b.error || '') + '</div></div>';
  }
  const kinds = (b.morning ? '早报' : '') + (b.evening ? ((b.morning ? ' / ' : '') + '晚报') : '');
  return '<div class="tp-sec">'
    + secHead(3, '今日简报', kinds,
      '<button type="button" class="tp-more" data-tp-scroll="daily-brief">查看完整报告 →</button>')
    + '<div class="dim tp-sec-sub">由实际任务、同步信息与证据记录生成'
    + (b.date ? ' · ' + esc(b.date + ' ' + b.weekday) : '') + '</div>'
    + (b.paragraph ? '<div class="tp-para">' + esc(b.paragraph) + '</div>'
      : '<div class="dim tp-none">这一份还没有结论段。</div>')
    + '<div class="tp-tiles">'
    + tile(b.stats.done, '今天已完成', 'ok')
    + tile(b.stats.due, '今天到期', 'warn')
    + tile(b.stats.overdue, '逾期', 'bad')
    + '</div>'
    + '<div class="tp-sec-foot">'
    + '<button type="button" class="btn small" data-tp-brief="morning">早报</button>'
    + '<button type="button" class="btn small" data-tp-brief="evening">晚报</button>'
    + '<button type="button" class="tp-more" data-tp-scroll="priority-feed">依据与来源 →</button>'
    + '</div>'
    + (b.selectionWarning ? '<div class="dim tp-src">选择说明：' + esc(b.selectionWarning) + '</div>' : '')
    + (b.paragraphSource ? '<div class="dim tp-src">结论来源：' + esc(b.paragraphSource)
      + '（服务端 lib/digest.mjs 生成）</div>' : '')
    + '</div>';
}

function secProgress(p) {
  if (!p.ok) {
    return '<div class="tp-sec">' + secHead(4, '学习与项目进度', '', moreBtn('查看全部', 'tasks'))
      + '<div class="dim tp-none">' + esc(p.error || '') + '</div></div>';
  }
  const v = p.verdicts || { ok: false, available: false, reason: '还没有探测' };
  const pct = Math.max(0, Math.min(100, Math.round(p.completion)));
  const body = v.ok
    ? '<div class="tp-tiles">'
      + tile(v.counts.done, 'DONE 已确认完成', 'ok')
      + tile(v.counts.partial, 'PARTIAL 可能完成', 'warn')
      + tile(v.counts.blocked, 'BLOCKED 卡住', 'bad')
      + tile(v.counts.unknown, 'UNKNOWN 无法判断', 'muted')
      + '</div>'
    : '<div class="tp-tiles">'
      + tile(p.done, '已完成（任务状态）', 'ok')
      + tile(p.doneToday, '今天完成', 'info')
      + tile(p.open, '未完成', 'warn')
      + tile('—', '无法判断', 'muted', '完成判据不可用：' + (v.reason || ''))
      + '</div>';
  const bridge = p.bridge
    ? '<div class="dim tp-src">任务来源桥接（University OS 只读）：' + esc(p.bridge.label)
      + ' · available=' + esc(String(p.bridge.available)) + ' · ' + esc(String(p.bridge.count)) + ' 条'
      + (p.bridge.freshness ? ' · ' + esc(p.bridge.freshness) : '')
      + (p.bridge.queriedAt ? ' · 查询于 ' + esc(String(p.bridge.queriedAt).slice(0, 16).replace('T', ' ')) : '')
      + '</div>'
    : '';
  const why = v.ok
    ? '<div class="dim tp-src">完成判据来自 University OS 的只读视图 ' + esc(COMPLETION_VIEW) + '</div>'
    : '<div class="dim tp-src"><b>无法判断 不等于 未完成</b>：权威判据（DONE / PARTIAL / BLOCKED / UNKNOWN）'
      + '还没有暴露给 Cairn 的只读视图（探测：' + esc(String(v.reason || '不可用')) + '）。'
      + '这里只显示能核实的两档，其余不猜。</div>';
  return '<div class="tp-sec">'
    + secHead(4, '学习与项目进度', '', moreBtn('查看全部', 'tasks'))
    + '<div class="dim tp-sec-sub">状态来自证据，不靠标题猜测</div>'
    + body
    + '<div class="tp-bar"><span style="width:' + pct + '%"></span></div>'
    + '<div class="tp-prog-nums"><b>' + p.done + '</b> / ' + p.total + ' 已完成 · ' + pct
    + '% · 未完成 ' + p.open + (p.undoneHomework === null ? '' : ' · 未交作业 ' + p.undoneHomework)
    + '</div>'
    + why + bridge
    + '</div>';
}

function secOther(o, ui) {
  if (!o.ok) {
    return '<div class="tp-sec">' + secHead(5, '通知与信息', '', moreBtn('通知中心', 'notifications'))
      + '<div class="fn-warn tp-none">' + esc(o.error || '') + '</div>'
      + '<div class="dim tp-none">推荐信息请求失败；上方「重新读取」会显示加载状态，成功后恢复内容，不会清空其他已加载的区块。</div>'
      + '</div>';
  }
  const tab = o.buckets[ui.tab] ? ui.tab : 'need';
  const labels = { need: '需要行动', important: '重要（不急）', ordinary: '普通信息', all: '全部' };
  const counts = { need: o.needCount, important: o.importantCount, ordinary: o.ordinaryCount, all: o.total };
  const tabs = ['need', 'important', 'ordinary', 'all'].map((k) => '<button type="button" class="tp-tab'
    + (k === tab ? ' on' : '') + '" data-tp-tab="' + k + '">'
    + esc(labels[k]) + ' <b>' + counts[k] + '</b></button>').join('');
  const all = o.buckets[tab] || [];
  const rows = all.length ? all.slice(0, OTHER_ROWS).map((it) => '<div class="tp-row tp-row-sm">'
    + '<span class="tp-dot' + (it.quadrantLabel === '紧急且重要' ? ' hot' : '') + '"></span>'
    + '<div class="tp-row-main"><div class="tp-row-title">' + esc(it.title) + '</div>'
    + '<div class="tp-row-meta"><span class="dim">' + esc(it.source || '') + ' · ' + esc(it.when)
    + (it.why ? ' · ' + esc(it.why).slice(0, 52) : '') + '</span> ' + chips(it.chips) + '</div></div>'
    + '<span class="tp-time dim">' + esc(it.at ? clock(it.at) : '') + '</span>'
    + '</div>').join('') : '<div class="dim tp-none">这一档现在没有条目。</div>';
  return '<div class="tp-sec">'
    + secHead(5, '通知与信息', o.total + ' 条', moreBtn('通知中心', 'notifications'))
    + '<div class="dim tp-sec-sub">重要信息与普通资讯分区展示，不再混成一条长列表。</div>'
    + '<div class="tp-tabs">' + tabs + '</div>'
    + rows
    + (all.length > OTHER_ROWS
      ? '<div class="dim tp-src">当前列表还隐藏 ' + (all.length - OTHER_ROWS) + ' 条可见条目 —— 去「推荐通知」按象限看全部。</div>'
      : '')
    + (!o.countsComplete
      ? '<div class="dim tp-src">服务端没有给出完整 counts；页签数字只统计本次响应里的可见条目，不能当作全量。</div>'
      : '<div class="dim tp-src">页签总数来自服务端 counts；下面只展示本次响应的可见行样本。</div>')
    + '</div>';
}

function secOrdinary(o) {
  if (!o.ok || !o.sources.length) return '';
  const cards = o.sources.map((s) => '<div class="tp-mini">'
    + '<div class="tp-mini-h"><b>' + esc(s.name) + '</b><span class="tp-mini-n">' + s.count + '</span></div>'
    + '<div class="dim tp-mini-s">' + esc(s.sample) + '</div></div>').join('');
  return '<div class="tp-sec">'
    + secHead(6, '普通信息与兴趣推荐', '', moreBtn('浏览全部', 'notifications'))
    + '<div class="dim tp-sec-sub">不抢占紧急事项的位置。</div>'
    + '<div class="tp-minis">' + cards + '</div>'
    + '<div class="dim tp-src">聚合口径：只统计 /api/recommended 本次响应里可见的「一般」条目，按来源计数，不新排序，也不冒充全量。</div>'
    + '</div>';
}

export function renderBand(vm, ui) {
  const v = vm || {};
  const u = ui || { tab: 'need', basis: null };
  const n = v.now || { ok: false, error: '还没有数据' };
  const c = v.changes || { ok: false, error: '还没有数据' };
  const b = v.briefing || { ok: false, error: '还没有数据' };
  const p = v.progress || { ok: false, error: '还没有数据' };
  const o = v.other || { ok: false, error: '还没有数据' };
  const incomplete = !n.ok || !c.ok || !b.ok || !p.ok || !o.ok;
  return '<div class="card tp-band" id="today-priority">'
    + '<div class="tp-inner">'
    + '<div class="tp-head">'
    + '<h3 class="tp-title">🎯 今日优先<span class="tp-badge">优先区域</span>'
    + '<span class="muted">先看结论，再看详情；重要内容不再埋在普通信息里。</span></h3>'
    + '<span class="dim tp-stamp">' + esc(clock(v.generatedAt)) + ' · 只读，不改任务 / 日历'
    + (incomplete ? ' <button type="button" class="btn small" data-tp-retry'
      + (u.retrying ? ' disabled aria-busy="true"' : '') + '>'
      + (u.retrying ? '重新读取中…' : '重新读取') + '</button>' : '') + '</span>'
    + '</div>'
    + '<div class="tp-cols">'
    + '<div class="tp-col">' + secNow(n, u) + secBriefing(b) + secOther(o, u) + '</div>'
    + '<div class="tp-col">' + secChanges(c) + secProgress(p) + secOrdinary(o) + '</div>'
    + '</div>'
    + '<div class="tp-foot-line"><span class="dim">系统状态可追溯 · 来源、更新时间与判断依据均可查看</span></div>'
    + '</div></div>';
}

let observer = null;
let moves = [];
let currentPaint = null;
let listening = false;

export function keepFirst(box) {
  const view = box && box.parentNode;
  if (!view || view.id !== 'view-today') return false;
  if (view.firstElementChild === box) return false;
  const now = Date.now();
  moves = moves.filter((t) => now - t < 5000);
  if (moves.length > 40) return false;
  moves.push(now);
  view.insertBefore(box, view.firstElementChild);
  return true;
}

function ensureObserver() {
  if (observer || typeof window === 'undefined' || !window.MutationObserver || typeof document === 'undefined') return;
  const view = document.getElementById('view-today');
  if (!view) return;
  observer = new MutationObserver(() => {
    const box = document.getElementById('module-today-priority');
    if (box) keepFirst(box);
  });
  observer.observe(view, { childList: true });
}

function listenConclusion(paint) {
  currentPaint = paint;
  if (listening || typeof document === 'undefined') return;
  listening = true;
  document.addEventListener('cairn:uos-conclusion', () => {
    if (currentPaint) {
      try { currentPaint(); } catch { /* 重画失败不影响已显示内容 */ }
    }
  });
}

const CACHE = { at: 0, data: null };
const TTL_MS = 60 * 1000;
const PROBE = { at: 0, data: null };
const PROBE_TTL_MS = 10 * 60 * 1000;
const REQUEST_TIMEOUT_MS = 8000;
let LOAD_INFLIGHT = null;

function requestFailure(label, error) {
  return {
    __tp_error: true,
    error: `${label}失败：${(error && error.message) || error || '未知错误'}`,
  };
}

/**
 * Request timeout adapter. The app's api() accepts an optional fetch options
 * argument; older test doubles ignore it safely.
 */
export function requestWithTimeout(ctx, method, path, body, timeoutMs = REQUEST_TIMEOUT_MS) {
  const controller = typeof AbortController === 'function' ? new AbortController() : null;
  let timer = null;
  const request = Promise.resolve().then(() => ctx.api(method, path, body, controller ? { signal: controller.signal } : undefined));
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => {
      try { controller?.abort(); } catch { /* ignore */ }
      reject(new Error(`超过 ${Math.round(timeoutMs / 1000)} 秒未返回`));
    }, Math.max(20, Number(timeoutMs) || REQUEST_TIMEOUT_MS));
  });
  return Promise.race([request, timeout]).finally(() => {
    if (timer) clearTimeout(timer);
  });
}

/**
 * Load independent sections in parallel, reporting each settled result. A
 * failed recommended request must not erase a successful priority/briefing
 * section, and the caller can paint partial state immediately.
 */
export async function loadAll(ctx, onPartial = null, timeoutMs = REQUEST_TIMEOUT_MS) {
  const c = ctx || {};
  const snapshot = {
    priority: null, recommended: null, morning: null, evening: null, completion: null,
  };
  const jobs = [
    ['priority', '/api/priority', '推荐排序'],
    ['recommended', '/api/recommended', '推荐信息'],
    ['morning', '/api/digest?kind=morning', '早报'],
    ['evening', '/api/digest?kind=evening', '晚报'],
  ];
  await Promise.all(jobs.map(async ([key, path, label]) => {
    try {
      snapshot[key] = await requestWithTimeout(c, 'GET', path, undefined, timeoutMs);
    } catch (e) {
      snapshot[key] = requestFailure(label, e);
    }
    if (onPartial) {
      try { onPartial({ ...snapshot }); } catch { /* a paint failure must not stop other requests */ }
    }
  }));

  let probeOut = PROBE.data;
  if (probeOut === null || (Date.now() - PROBE.at) > PROBE_TTL_MS) {
    try {
      const r = await requestWithTimeout(c, 'POST', '/api/capabilities/invoke',
        { id: 'uos.read', input: { view: COMPLETION_VIEW } }, timeoutMs);
      probeOut = (r && r.output) || r || null;
    } catch (e) {
      probeOut = { ok: false, error: `完成判据读取失败：${String((e && e.message) || e)}` };
    }
    PROBE.at = Date.now();
    PROBE.data = probeOut;
  }
  snapshot.completion = probeOut;
  if (onPartial) {
    try { onPartial({ ...snapshot }); } catch { /* ignore */ }
  }
  return snapshot;
}

export function openBrief(ctx, kind) {
  if (typeof document === 'undefined') return false;
  const card = document.getElementById('daily-brief');
  if (!card) {
    if (ctx && ctx.toast) ctx.toast('首页上没有「日报 / 晚报」卡：可以在首页卡片设置里把它加回来', 'warn');
    return false;
  }
  const btn = card.querySelector(kind === 'evening' ? '#db-evening' : '#db-morning');
  if (btn) btn.click();
  const fresh = document.getElementById('daily-brief') || card;
  if (fresh.scrollIntoView) fresh.scrollIntoView({ behavior: 'smooth', block: 'center' });
  fresh.classList.add('tp-flash');
  setTimeout(() => fresh.classList.remove('tp-flash'), 1700);
  return true;
}

function scrollToCard(ctx, id) {
  if (typeof document === 'undefined') return false;
  const el = document.getElementById(id);
  if (!el) {
    if (ctx && ctx.nav) ctx.nav(id === 'daily-brief' ? 'today' : 'notifications');
    return false;
  }
  if (el.scrollIntoView) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
  el.classList.add('tp-flash');
  setTimeout(() => el.classList.remove('tp-flash'), 1700);
  return true;
}

function bind(el, ctx, ui) {
  el.querySelectorAll('[data-tp-go]').forEach((b) => {
    b.onclick = () => { if (ctx && ctx.nav) ctx.nav(b.getAttribute('data-tp-go')); };
  });
  el.querySelectorAll('[data-tp-brief]').forEach((b) => {
    b.onclick = () => openBrief(ctx, b.getAttribute('data-tp-brief'));
  });
  el.querySelectorAll('[data-tp-scroll]').forEach((b) => {
    b.onclick = () => scrollToCard(ctx, b.getAttribute('data-tp-scroll'));
  });
  el.querySelectorAll('[data-tp-tab]').forEach((b) => {
    b.onclick = () => { ui.tab = b.getAttribute('data-tp-tab'); repaint(el, ctx, ui); };
  });
  el.querySelectorAll('[data-tp-basis]').forEach((b) => {
    b.onclick = () => {
      const i = Number(b.getAttribute('data-tp-basis'));
      ui.basis = (ui.basis === i) ? null : i;
      repaint(el, ctx, ui);
    };
  });
  const retry = el.querySelector('[data-tp-retry]');
  if (retry) retry.onclick = async () => {
    if (LOAD_INFLIGHT || ui.retrying) return;
    ui.retrying = true;
    retry.disabled = true;
    retry.setAttribute('aria-busy', 'true');
    retry.textContent = '重新读取中…';
    CACHE.at = 0;
    CACHE.data = null;
    PROBE.at = 0;
    try {
      await refreshAll(el, ctx, ui);
    } finally {
      ui.retrying = false;
      if (state && state.el === el) repaint(el, ctx, ui);
    }
  };
}

let state = null;

function paintData(el, ctx, ui, data) {
  const vm = buildBand(Object.assign({}, (data || {}), {
    uos: (typeof window !== 'undefined' ? window.__uosConclusion : null) || null,
    state: (ctx && ctx.DB) || {},
  }), Date.now());
  el.innerHTML = renderBand(vm, ui);
  bind(el, ctx, ui);
}

function repaint(el, ctx, ui) {
  paintData(el, ctx, ui, CACHE.data || {});
}

async function refreshAll(el, ctx, ui) {
  if (LOAD_INFLIGHT) return LOAD_INFLIGHT;
  LOAD_INFLIGHT = (async () => {
    const data = await loadAll(ctx, (partial) => {
      if (state && state.el === el && (!state.ctx || state.ctx === ctx)) {
        paintData(el, ctx, ui, partial);
      }
    });
    CACHE.at = Date.now();
    CACHE.data = data;
    if (state && state.el === el) repaint(el, ctx, ui);
    return data;
  })().finally(() => { LOAD_INFLIGHT = null; });
  return LOAD_INFLIGHT;
}

export async function mount(el, ctx) {
  const c = ctx || {};
  // Display Layer 3 会用高优先级选择器隐藏 TODAY 的非注意力子节点；本模块
  // 只在主应用明确挂载它时执行，因此仅对自己的容器恢复可见性。
  if (el && el.style && typeof el.style.setProperty === 'function') {
    el.style.setProperty('display', 'block', 'important');
  }
  ensureObserver();
  keepFirst(el);
  const ui = (state && state.el === el) ? state.ui : { tab: 'need', basis: null, retrying: false };
  state = { el, ctx: c, ui };

  const paint = () => repaint(el, c, ui);
  const fresh = CACHE.data && (Date.now() - CACHE.at) < TTL_MS;
  if (fresh) {
    paint();
    listenConclusion(paint);
    return;
  }

  el.innerHTML = '<div class="card tp-band" id="today-priority"><div class="tp-inner">'
    + '<div class="tp-head"><h3 class="tp-title">🎯 今日优先'
    + '<span class="muted">先看结论，再看详情；重要内容不再埋在普通信息里。</span></h3>'
    + '<span class="dim tp-stamp">正在读…</span></div>'
    + '<div class="dim tp-none">正在读重要性排序、通知的重要 / 紧急标注、早报晚报与任务进度…</div>'
    + '</div></div>';

  await refreshAll(el, c, ui);
  listenConclusion(paint);
}
