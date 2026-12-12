// activity-panel.js —— Display Layer 4 · 系统活动（系统运行 / 最近变化 / 数据源状态）
//
// 边界（见 work/briefing/DESIGN_HANDOFF.md §四）：
//   · 只读：/api/job-runs?days=2、/api/pending、/api/status；attention 由首页控制器传入，
//     这里不重复请求 /api/attention（一屏四份投影会互相打架）。
//   · 字段缺失写“未接入”，不猜 0/false、不用 mock 冒充真实。summary 原样展示，不重写。
//   · 系统跑过 job / 看过来源 ≠ 替你完成任务：Cairn 没有 ExecutionReceipt 接收方，
//     面板必须显式写出“执行回执未接入”，不能把检查/排序/建议说成完成。
//   · 纯函数挂在 window.CairnActivity.pure，测试：node --test tests/activity-panel.test.mjs
//     （测试 fixture 是按 2026-10-26 真实响应裁剪的，仅测试用，不写业务数据）。
(() => {
  'use strict';

  const A = window.CairnAttention3 || null;
  const esc = (A && A.esc) || function (s) {
    const M = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
    return String(s == null ? '' : s).replace(/[&<>"']/g, (m) => M[m]);
  };
  const relTime = (A && A.relTime) || function (ms) { return ms ? new Date(ms).toLocaleString() : ''; };
  const absTime = (A && A.absTime) || function (v) { return v ? new Date(v).toLocaleString() : '时间未知'; };
  const gapChip = (A && A.gapChip) || function (field) {
    return '<span class="dl3-gap" data-missing="1">未接入 · ' + esc(field) + '</span>';
  };
  const sourceState = (A && A.sourceState) || function (st) {
    const m = { ok: ['正常', 'ok'], stale: ['过期', 'warn'], down: ['不可用', 'bad'], error: ['错误', 'bad'], unknown: ['未知/未同步', 'unknown'] }[String(st || 'unknown')];
    return m ? { label: m[0], tone: m[1] } : { label: '未知/未同步', tone: 'unknown' };
  };
  const sourceAge = (A && A.sourceAge) || function (h) {
    const n = Number(h);
    if (!Number.isFinite(n)) return '从未同步';
    if (n < 24) return Math.round(n) + ' 小时前';
    return (n / 24).toFixed(1) + ' 天前';
  };

  const STRIP_TTL_MS = 20000;

  /* --------------------------- 标签 / 工具 --------------------------- */

  // job_id 是后端真实值；这里只做人类可读标签，未登记的 job 原样显示 id。
  const JOB_LABELS = {
    'lab-deadlines': '讲义扫描',
    'schedule-audit': '课表核对',
    'icloud': 'iCloud 日历同步',
    'canvas-watch': 'Canvas 巡检',
    'autosync': '外部数据同步',
    'email-digest': '邮件摘要',
    'notify-tick': '提醒检查',
  };
  function jobLabel(id) { return JOB_LABELS[String(id || '')] || String(id || '未知任务'); }

  const SOURCE_LABELS = {
    'cairn:canvas': 'Canvas',
    'cairn:email': '邮箱',
    'cairn:email_sjtu': '交大邮箱',
    'cairn:localfile': '本地文件',
    'cairn:icloud': 'iCloud 日历',
    'cairn:webpage': '网页',
    'cairn:arxiv': 'arXiv',
    'cairn:feishu': '飞书',
  };
  function sourceLabel(src) {
    const s = String(src || '').trim();
    if (!s) return '来源未知';
    return SOURCE_LABELS[s] || s.replace(/^cairn:/, '');
  }

  // 只用于「status=ok 但 summary 里说了失败」的识别（真实样例：icloud）。
  // 不能改掉后端 status，也不能把 summary 藏起来——只额外标出来。
  const FAIL_TEXT = /(失败|错误|异常|没跑成|未成功|无法|超时|timeout|timed out|error|failed|ENOTFOUND|ECONNREFUSED|ETIMEDOUT)/i;

  const CHANGE_TYPES = {
    created: { label: '新增', tone: 'external' },
    source_created: { label: '来源新增', tone: 'external' },
    status_changed: { label: '状态变化', tone: 'inferred' },
    file_modified: { label: '文件修改', tone: 'inferred' },
    file_created: { label: '文件新增', tone: 'external' },
    updated: { label: '更新', tone: 'external' },
    resolved: { label: '已解决', tone: 'resolved' },
    completed: { label: '完成（来源侧）', tone: 'resolved' },
    deleted: { label: '移除', tone: 'unknown' },
  };
  function changeTypeLabel(ct) {
    const raw = String(ct == null ? '' : ct).trim();
    if (!raw) return { label: '未接入 · 变化类型', tone: 'unknown', raw: '', missing: true };
    const m = CHANGE_TYPES[raw];
    return m ? { label: m.label, tone: m.tone, raw: raw } : { label: raw, tone: 'unknown', raw: raw };
  }

  const FEED_STATUS = {
    ACTIONABLE: { label: '需处理（候选）', tone: 'inferred' },
    RESOLVED: { label: '已解决（来源侧）', tone: 'resolved' },
    NEW: { label: '新发现', tone: 'external' },
    PROCESSED: { label: '已处理', tone: 'confirmed' },
    IGNORED: { label: '已忽略', tone: 'unknown' },
    UPDATED: { label: '已更新', tone: 'confirmed' },
  };
  function feedStatus(status) {
    const raw = String(status == null ? '' : status).trim().toUpperCase();
    if (!raw) return { label: '未接入 · 判断状态', tone: 'unknown', raw: '', missing: true };
    const m = FEED_STATUS[raw];
    return m ? { label: m.label, tone: m.tone, raw: raw } : { label: raw, tone: 'unknown', raw: raw };
  }

  // 后端 next_action 是动作 id（例如 review_observation_candidate），不是人话；
  // 这里只做展示标签，原始 id 仍放在 details 里。
  const NEXT_LABELS = {
    review_observation: '复核这条观察（人工判断）',
    review_observation_candidate: '复核这条观察（人工判断）',
    open_task: '打开关联任务',
    confirm_event: '确认为日程',
    ignore: '可忽略',
  };
  function nextActionLabel(next) {
    const raw = String(next == null ? '' : next).trim();
    if (!raw) return null;
    return NEXT_LABELS[raw] || raw;
  }

  // related_task_ref 真实格式：ext:cairn:task:<uuid>。只认后端给的 ref，不按标题猜。
  function linkTaskRef(ref) {
    if (ref == null) return null;
    const raw = String(ref).trim();
    if (!raw) return null;
    const m = raw.match(/(?:^|:)task:([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/i);
    if (m) return { kind: 'task', id: m[1], ref: raw };
    return { kind: 'unknown', id: null, ref: raw };
  }

  const hasNum = (v) => v != null && v !== '' && Number.isFinite(Number(v));
  function toMs(v) {
    if (v == null || v === '') return null;
    if (typeof v === 'number') {
      if (!Number.isFinite(v) || v <= 0) return null;
      return v < 1e12 ? Math.round(v * 1000) : Math.round(v);
    }
    const n = Number(v);
    if (Number.isFinite(n) && n > 0) return n < 1e12 ? Math.round(n * 1000) : Math.round(n);
    const t = Date.parse(String(v));
    return Number.isNaN(t) ? null : t;
  }
  function fmtDuration(ms) {
    const n = Number(ms);
    if (!Number.isFinite(n) || n < 0) return '—';
    if (n < 1000) return n + ' ms';
    if (n < 60000) return (n / 1000).toFixed(1) + ' s';
    return Math.round(n / 60000) + ' 分钟';
  }
  function fmtWhen(ms, nowMs) {
    if (ms == null) return '时间未知';
    return relTime(ms, nowMs) + ' / ' + absTime(ms);
  }

  /* --------------------------- 运行记录 --------------------------- */

  function classifyRun(raw) {
    const run = raw || {};
    const rawStatus = String(run.status == null ? '' : run.status).trim().toLowerCase();
    const summary = run.summary == null ? '' : String(run.summary);
    const error = run.error == null ? '' : String(run.error);
    const started = toMs(run.started_at);
    const finished = toMs(run.finished_at);
    const at = finished != null ? finished : started;
    let status = 'unknown';
    let reason = '';
    if (rawStatus === 'failed') { status = 'failed'; reason = '后端 status=failed'; }
    else if (error) { status = 'failed'; reason = '后端 error 非空'; }
    else if (rawStatus === 'ok') {
      if (FAIL_TEXT.test(summary)) { status = 'degraded'; reason = 'status=ok，但 summary 报告失败'; }
      else { status = 'ok'; reason = ''; }
    }
    return {
      id: run.id || null,
      job_id: run.job_id || run.job || '未知任务',
      job_label: jobLabel(run.job_id || run.job),
      trigger: run.trigger || null,
      raw_status: rawStatus || null,
      status: status,
      reason: reason,
      summary: summary,
      error: error,
      started_at: started,
      finished_at: finished,
      at: at,
      duration_ms: hasNum(run.duration_ms) ? Number(run.duration_ms) : null,
      session_id: run.session_id || null,
    };
  }

  /** 把 /api/job-runs 响应（或裸 runs 数组）分类；绝不修改后端 status/summary/error。 */
  function classifyRuns(payload) {
    const runs = Array.isArray(payload) ? payload
      : (payload && Array.isArray(payload.runs) ? payload.runs : null);
    const out = {
      available: false,
      error: null,
      rows: [],
      total: 0,
      ok: 0,
      failed: 0,
      degraded: 0,
      unknown: 0,
      last_success_at: null,
      last_failure_at: null,
      failed_rows: [],
      days: (!Array.isArray(payload) && payload && hasNum(payload.days)) ? Number(payload.days) : null,
      last_by_job: (!Array.isArray(payload) && payload && payload.last_by_job) || null,
    };
    if (!runs) {
      out.error = payload == null
        ? '未接入：/api/job-runs 没有返回（请求失败或接口未接入）'
        : '未接入：/api/job-runs 没有 runs 数组';
      return out;
    }
    out.available = true;
    out.rows = runs.map(classifyRun).sort((a, b) => (b.at || 0) - (a.at || 0));
    out.total = out.rows.length;
    for (const r of out.rows) {
      if (r.status === 'failed') { out.failed++; out.failed_rows.push(r); }
      else if (r.status === 'degraded') { out.degraded++; out.failed_rows.push(r); }
      else if (r.status === 'ok') out.ok++;
      else out.unknown++;
      if (r.at == null) continue;
      if (r.status === 'ok' && (out.last_success_at == null || r.at > out.last_success_at)) out.last_success_at = r.at;
      if ((r.status === 'failed' || r.status === 'degraded') && (out.last_failure_at == null || r.at > out.last_failure_at)) out.last_failure_at = r.at;
    }
    return out;
  }

  /* --------------------------- 观察与归并 --------------------------- */

  function summarizeObservations(attention) {
    const obs = attention && attention.observations;
    const feed = attention && attention.meta && attention.meta.observation_feed;
    const out = {
      available: !!(obs && typeof obs === 'object'),
      error: obs && obs.error ? String(obs.error) : null,
      total: obs && hasNum(obs.total) ? Number(obs.total) : null,
      itemsCount: obs && Array.isArray(obs.items) ? obs.items.length : 0,
      feedAvailable: !!(feed && Array.isArray(feed.items)),
      feedError: feed && feed.error ? String(feed.error) : null,
      feedTotal: feed && Array.isArray(feed.items) ? feed.items.length : null,
      byStatus: {},
      actionable: 0,
      resolved: 0,
      needsReview: 0,
      actionRequired: 0,
      feedCanonicalPresent: 0,
      obsCanonicalPresent: 0,
      obsDedupPresent: 0,
      mergeGroups: 0,
      mergeRows: 0,
      // 后端没有“归并条数/去重条数”字段；这里只能按 canonical 前端实算，不能冒充后端计数。
      dedupCountAvailable: false,
    };
    const feedItems = (feed && Array.isArray(feed.items)) ? feed.items : [];
    const groups = new Map();
    for (const it of feedItems) {
      if (!it || typeof it !== 'object') continue;
      const st = String(it.status == null ? '' : it.status).trim().toUpperCase() || 'UNKNOWN';
      out.byStatus[st] = (out.byStatus[st] || 0) + 1;
      if (st === 'ACTIONABLE') out.actionable++;
      if (st === 'RESOLVED') out.resolved++;
      if (String(it.processing_status || '') === 'needs_review') out.needsReview++;
      if (it.action_required === true) out.actionRequired++;
      const canon = typeof it.canonical_item_id === 'string' ? it.canonical_item_id.trim() : '';
      if (canon) {
        out.feedCanonicalPresent++;
        if (!groups.has(canon)) groups.set(canon, 0);
        groups.set(canon, groups.get(canon) + 1);
      }
    }
    for (const n of groups.values()) {
      if (n > 1) { out.mergeGroups++; out.mergeRows += n; }
    }
    const obsItems = (obs && Array.isArray(obs.items)) ? obs.items : [];
    for (const it of obsItems) {
      if (!it || typeof it !== 'object') continue;
      if (typeof it.canonical_item_id === 'string' && it.canonical_item_id.trim()) out.obsCanonicalPresent++;
      if (it.dedup_reason != null && String(it.dedup_reason).trim()) out.obsDedupPresent++;
    }
    return out;
  }

  function buildObsIndex(attention) {
    const items = (attention && attention.observations && Array.isArray(attention.observations.items))
      ? attention.observations.items : [];
    const byCanon = new Map();
    for (const o of items) {
      if (!o || typeof o !== 'object') continue;
      if (typeof o.canonical_item_id === 'string' && o.canonical_item_id.trim()) byCanon.set(o.canonical_item_id, o);
    }
    return byCanon;
  }

  function buildChange(raw, idx, obsIndex) {
    const it = raw || {};
    const canon = typeof it.canonical_item_id === 'string' ? it.canonical_item_id.trim() : '';
    const obs = canon ? obsIndex.get(canon) : null;
    const observed = toMs(it.observed_at);
    const changed = toMs(it.last_changed_at);
    const status = feedStatus(it.status);
    const change = changeTypeLabel(it.change_type);
    const nextRaw = it.next_action || (obs && obs.next_action) || '';
    const nextFrom = it.next_action ? 'feed' : (obs && obs.next_action ? 'observations' : null);
    const related = it.related_task_ref || (obs && obs.related_task_ref) || '';
    return {
      id: it.id || null,
      __idx: idx,
      canonical_item_id: canon || null,
      canonical_reliable: !!canon,
      possible_duplicate: !canon,
      summary: it.summary == null ? '' : String(it.summary),
      source: it.source || '',
      source_label: sourceLabel(it.source),
      source_type: it.source_type || '',
      change_type: it.change_type || '',
      change_label: change.label,
      change_tone: change.tone,
      observed_at: observed,
      observed_ms: observed,
      last_changed_at: changed,
      status: status.raw,
      status_label: status.label,
      status_tone: status.tone,
      processing_status: it.processing_status || '',
      action_required: it.action_required === true,
      related_task_ref: related || null,
      next_action: nextRaw || null,
      next_action_label: nextActionLabel(nextRaw),
      next_action_from: nextFrom,
      evidence_refs: Array.isArray(it.evidence_refs) ? it.evidence_refs : [],
      possible_task: it.possible_task || null,
      relevance: it.relevance || null,
      merged: { count: 0, extras: [] },
      value: changeValue(it),
    };
  }

  /** 低价值：来源侧已解决且不需要动作（只是“信息性”变化），默认不占前 3。 */
  function changeValue(it) {
    if (it && it.action_required === true) return 'normal';
    const st = String((it && it.status) || '').trim().toUpperCase();
    const relevance = it && it.relevance && typeof it.relevance === 'object' ? String(it.relevance.label || '').toLowerCase() : '';
    if (st === 'RESOLVED' || st === 'PROCESSED' || st === 'IGNORED') return 'low';
    if (relevance === 'low' || relevance === 'none') return 'low';
    return 'normal';
  }

  /**
   * 最近变化：meta.observation_feed 按 observed_at 倒序；同 canonical_item_id 且可靠时才归并。
   * 默认取前 limit 条“非低价值”变化（低价值只计数 + 折叠明细），这样“最近变化”不会被
   * 一串“已解决（来源侧）”信息性事件占满；排序本身仍是时间倒序，不按相关性重排。
   */
  function pickChanges(attention, limit) {
    const max = hasNum(limit) && Number(limit) > 0 ? Math.min(20, Math.floor(Number(limit))) : 3;
    const feed = attention && attention.meta && attention.meta.observation_feed;
    const out = {
      available: false,
      error: null,
      total: 0,
      items: [],
      folded: { low: 0, other: 0, total: 0, items: [] },
      source: 'meta.observation_feed',
    };
    if (!feed || !Array.isArray(feed.items)) {
      out.error = feed && feed.error
        ? '未接入：变化流错误（' + String(feed.error) + '）'
        : '未接入：meta.observation_feed 没有返回 items';
      return out;
    }
    out.available = true;
    const obsIndex = buildObsIndex(attention);
    const rows = feed.items.map((raw, idx) => buildChange(raw, idx, obsIndex));
    rows.sort((a, b) => {
      const ta = a.observed_ms == null ? -1 : a.observed_ms;
      const tb = b.observed_ms == null ? -1 : b.observed_ms;
      if (tb !== ta) return tb - ta;
      return a.__idx - b.__idx;
    });
    out.total = rows.length;
    const groups = new Map();
    for (const r of rows) {
      const key = r.canonical_reliable ? 'c:' + r.canonical_item_id : 'i:' + (r.id || ('idx-' + r.__idx));
      if (!groups.has(key)) groups.set(key, { rep: r, extras: [] });
      else groups.get(key).extras.push(r);
    }
    const list = Array.from(groups.values());
    for (const g of list) {
      if (!g.extras.length) continue;
      g.rep.merged = {
        count: g.extras.length,
        extras: g.extras.map((x) => ({
          id: x.id,
          summary: x.summary,
          observed_ms: x.observed_ms,
          change_label: x.change_label,
          status_label: x.status_label,
          source_label: x.source_label,
        })),
      };
    }
    const shown = [];
    const rest = [];
    for (const g of list) {
      const low = changeValue(g.rep) === 'low';
      if (!low && shown.length < max) shown.push(g);
      else rest.push({ g: g, low: low });
    }
    out.items = shown.map((g) => g.rep);
    for (const item of rest) {
      const n = 1 + item.g.extras.length;
      if (item.low) out.folded.low += n;
      else out.folded.other += n;
      out.folded.items.push({
        id: item.g.rep.id,
        summary: item.g.rep.summary,
        source_label: item.g.rep.source_label,
        observed_ms: item.g.rep.observed_ms,
        change_label: item.g.rep.change_label,
        status_label: item.g.rep.status_label,
        low: item.low,
        merged_count: item.g.extras.length,
      });
    }
    out.folded.total = out.folded.low + out.folded.other;
    if (out.folded.items.length > 40) out.folded.items = out.folded.items.slice(0, 40);
    return out;
  }

  /* --------------------------- 来源健康 --------------------------- */

  function sourceSummary(attention, runsPayload) {
    const sys = attention && attention.system;
    const sources = sys && Array.isArray(sys.sources) ? sys.sources : null;
    const runs = classifyRuns(runsPayload);
    const out = {
      available: false,
      error: null,
      sources: [],
      counts: { ok: 0, stale: 0, down: 0, error: 0, unknown: 0 },
      countsFromBackend: false,
      total: 0,
      unhealthy: [],
      last_sync_at: null,
      last_sync_source: null,
      runs: runs,
      failed_runs: runs.failed,
      degraded_runs: runs.degraded,
      latest_failure: null,
    };
    if (!sources) {
      out.error = sys ? '未接入：attention.system.sources 不是数组' : '未接入：attention 投影缺少 system';
      return out;
    }
    out.available = true;
    out.total = sources.length;
    const stated = sys.counts && typeof sys.counts === 'object' ? sys.counts : null;
    if (stated) {
      out.counts = {
        ok: Number(stated.ok) || 0,
        stale: Number(stated.stale) || 0,
        down: Number(stated.down) || 0,
        error: Number(stated.error) || 0,
        unknown: Number(stated.unknown) || 0,
      };
      out.countsFromBackend = true;
    } else {
      for (const s of sources) {
        const k = String((s && s.state) || 'unknown');
        if (k === 'ok' || k === 'stale' || k === 'down' || k === 'error' || k === 'unknown') out.counts[k]++;
        else out.counts.unknown++;
      }
    }
    const order = { down: 0, error: 0, unknown: 1, stale: 2, ok: 3 };
    out.sources = sources.slice().sort((a, b) => {
      const oa = order[String((a && a.state) || 'unknown')];
      const ob = order[String((b && b.state) || 'unknown')];
      return (oa == null ? 9 : oa) - (ob == null ? 9 : ob);
    });
    out.unhealthy = out.sources.filter((s) => {
      const k = String((s && s.state) || 'unknown');
      return k === 'down' || k === 'error' || k === 'stale' || k === 'unknown';
    });
    for (const s of sources) {
      const at = toMs(s && s.last_sync);
      if (at == null) continue;
      if (out.last_sync_at == null || at > out.last_sync_at) {
        out.last_sync_at = at;
        out.last_sync_source = (s.label || s.id || '未知来源');
      }
    }
    out.latest_failure = runs.failed_rows.length ? runs.failed_rows[0] : null;
    return out;
  }

  function pickCanvasWatch(status) {
    const sections = status && Array.isArray(status.sections) ? status.sections : null;
    if (!sections) return null;
    const sec = sections.find((s) => s && (s.id === 'canvas_watch' || s.id === 'canvas-watch'));
    if (!sec) return null;
    return {
      state: sec.state || 'unknown',
      detail: sec.detail || '',
      last_run: toMs(sec.last_run),
      next_run: toMs(sec.next_run),
    };
  }

  /* --------------------------- 请求 --------------------------- */

  async function getJson(url, timeoutMs) {
    const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const timer = ctrl ? setTimeout(() => ctrl.abort(), timeoutMs) : null;
    try {
      const res = await fetch(url, { cache: 'no-store', signal: ctrl ? ctrl.signal : undefined });
      const text = await res.text();
      if (!res.ok) {
        const err = new Error('HTTP ' + res.status);
        err.status = res.status;
        throw err;
      }
      try { return JSON.parse(text); } catch (e) { throw new Error('响应不是 JSON（HTTP ' + res.status + '）'); }
    } finally {
      if (timer) clearTimeout(timer);
    }
  }

  function errText(e) {
    if (!e) return '未知错误';
    if (e.name === 'AbortError') return '请求超时';
    return String(e.message || e);
  }

  /**
   * 并行读取 3 个只读接口；attention 由首页控制器传入，这里绝不重复请求 /api/attention。
   * 每个接口独立失败：一个挂了不影响另外两个，但会写进 errors 并在 UI 里显式“未接入”。
   */
  async function fetchActivity(attention, opts) {
    const o = opts || {};
    const timeoutMs = hasNum(o.timeoutMs) && Number(o.timeoutMs) > 0 ? Number(o.timeoutMs) : 9000;
    const days = hasNum(o.days) && Number(o.days) > 0 ? Math.floor(Number(o.days)) : 2;
    const urls = {
      runs: '/api/job-runs?days=' + days,
      pending: '/api/pending',
      status: '/api/status',
    };
    const settled = await Promise.all(Object.keys(urls).map((key) => getJson(urls[key], timeoutMs)
      .then((value) => ({ key: key, value: value, error: null }))
      .catch((e) => ({ key: key, value: null, error: errText(e) }))));
    const out = {
      ok: true,
      fetched_at: Date.now(),
      attention_generated_at: (attention && attention.generated_at) || null,
      runs: null,
      pending: null,
      status: null,
      errors: {},
      error: null,
    };
    for (const r of settled) {
      if (r.error) { out.errors[r.key] = r.error; out.ok = false; }
      else out[r.key] = r.value;
    }
    if (!out.ok) out.error = Object.keys(out.errors).map((k) => k + ': ' + out.errors[k]).join('；');
    return out;
  }

  // 首页控制器先 mountPanels(null)（简报优先，不等 attention），拿到 /api/attention 后
  // 再 mountPanels(data) 一次。这里缓存最近一次 attention：没有传入时用上次投影并标注，
  // 绝不因为“还没到”就把观察/变化/来源误写成“未接入”，也不二次请求 /api/attention。
  let lastAttention = null;
  let lastAttentionAt = null;
  function pickAttention(c) {
    const att = c && c.attention;
    if (att != null && typeof att === 'object') {
      // 传了对象但字段缺失（例如 {}）→ 这是“投影已到但内容不完整”，交给渲染层写“未接入”，不是等待。
      if (att.schema || att.now || att.observations || att.system || att.meta) {
        lastAttention = att;
        lastAttentionAt = Date.now();
      }
      return { attention: att, waiting: false, stale: false };
    }
    return { attention: lastAttention, waiting: !lastAttention, stale: !!lastAttention };
  }

  // 3 个面板挂载时共享同一次请求，避免一次刷新打 3 份 job-runs。
  let shared = { at: 0, promise: null };
  function loadActivity(attention, opts) {
    const now = Date.now();
    if (shared.promise && now - shared.at < STRIP_TTL_MS) return shared.promise;
    shared.at = now;
    shared.promise = fetchActivity(attention, opts).catch((e) => ({
      ok: false,
      fetched_at: Date.now(),
      runs: null,
      pending: null,
      status: null,
      errors: { fetch: errText(e) },
      error: errText(e),
    }));
    return shared.promise;
  }
  function resetActivityCache() { shared = { at: 0, promise: null }; }

  /* --------------------------- 渲染：系统运行 --------------------------- */

  function chip(text, tone, title) {
    return '<span class="dl4a-chip" data-tone="' + esc(tone) + '"' + (title ? ' title="' + esc(title) + '"' : '') + '>' + esc(text) + '</span>';
  }

  function pickRunRows(runs, max) {
    if (!runs.available) return [];
    const picked = [];
    const seen = new Set();
    const push = (r) => {
      const key = r.id || (r.job_id + '@' + (r.at || '?'));
      if (seen.has(key) || picked.length >= max) return;
      seen.add(key);
      picked.push(r);
    };
    let bad = 0;
    for (const r of runs.failed_rows) { if (bad >= 2) break; push(r); bad++; }
    for (const r of runs.rows) { if (picked.length >= max) break; if (r.status === 'ok') push(r); }
    for (const r of runs.rows) push(r);
    return picked;
  }

  function runMessage(r) {
    if (r.status === 'failed' || r.status === 'degraded') return r.error || r.summary || '(后端没有 error/summary)';
    return r.summary || '(后端没有 summary)';
  }

  // 压缩版一行：job · 状态 · 失败/摘要原文（截断，title 给全文） · 相对时间
  function compactRunRow(r, nowMs) {
    const tone = (r.status === 'failed' || r.status === 'degraded') ? 'bad' : (r.status === 'ok' ? 'ok' : 'unknown');
    const statusText = r.status === 'failed' ? '失败' : r.status === 'degraded' ? 'summary 失败' : r.status === 'ok' ? '成功' : '未知';
    const msg = r.error || r.summary || '(后端没有 error/summary)';
    return '<div class="dl4a-line" data-status="' + esc(r.status) + '">'
      + '<span class="dl4a-line-name" title="job_id=' + esc(r.job_id) + '">' + esc(r.job_label) + '</span>'
      + chip(statusText, tone, r.reason || (r.raw_status ? '原始 status=' + r.raw_status : ''))
      + '<span class="dl4a-line-msg" title="' + esc(msg) + '">' + esc(msg) + '</span>'
      + '<span class="dl4a-line-time" title="' + esc(r.at != null ? absTime(r.at) : '没有时间') + '">' + esc(r.at != null ? relTime(r.at, nowMs) : '时间未知') + '</span>'
      + '</div>';
  }

  function runsDetailsHtml(runs) {
    if (!runs.available || !runs.total) return '';
    const rows = runs.rows.map((r) => '<div class="dl4a-run-all-row" data-status="' + esc(r.status) + '">'
      + '<span class="dl4a-ra-job" title="trigger=' + esc(r.trigger || '—') + '">' + esc(r.job_label) + '</span>'
      + '<span class="dl4a-ra-raw" title="后端原始 status">' + esc(r.raw_status || '—') + '</span>'
      + '<span class="dl4a-ra-time">' + esc(r.finished_at != null ? absTime(r.finished_at) : (r.started_at != null ? '开始 ' + absTime(r.started_at) : '时间未知')) + '</span>'
      + '<span class="dl4a-ra-dur">' + esc(fmtDuration(r.duration_ms)) + '</span>'
      + '<span class="dl4a-ra-msg" title="' + esc((r.summary || '') + (r.error ? ' / 错误：' + r.error : '')) + '">'
      + (r.summary ? 'summary：' + esc(r.summary) : '<span class="dl4a-dim">没有 summary</span>')
      + (r.error ? ' · 错误：' + esc(r.error) : '')
      + '</span></div>').join('');
    return '<details class="dl4a-details"><summary>全部 ' + runs.total + ' 条</summary>'
      + '<div class="dl4a-run-all">' + rows + '</div></details>';
  }

  function runsBoxHtml(runs, nowMs) {
    const head = runs.available
      ? '成功 ' + runs.ok + ' · 失败 ' + runs.failed + (runs.degraded ? ' · 摘要失败 ' + runs.degraded : '') + ' · ' + runs.total + ' 条'
      : '未接入';
    let body;
    if (!runs.available) {
      body = '<div class="dl4a-line" data-tone="bad" title="' + esc(runs.error) + '">' + esc(runs.error) + '</div>';
    } else if (runs.total === 0) {
      body = '<div class="dl4a-line">近 ' + (runs.days || 2) + ' 天无运行日志（≠ 没运行）</div>';
    } else {
      body = pickRunRows(runs, 2).map((r) => compactRunRow(r, nowMs)).join('');
    }
    return '<div class="dl4a-box" data-tone="' + (runs.failed || runs.degraded ? 'bad' : 'ok') + '">'
      + '<div class="dl4a-box-h"><span class="dl4a-box-title">① 运行记录</span><span class="dl4a-box-meta">' + esc(head) + '</span>'
      + (runs.available && runs.total ? runsDetailsHtml(runs) : '') + '</div>'
      + body + '</div>';
  }

  function obsBoxHtml(obs, waiting) {
    if (waiting) {
      return '<div class="dl4a-box" data-tone="calm">'
        + '<div class="dl4a-box-h"><span class="dl4a-box-title">② 观察与归并</span><span class="dl4a-box-meta">只读</span></div>'
        + '<div class="dl4a-line dl4a-line-dim" title="本面板不重复请求 /api/attention">等待注意力投影（/api/attention 由首页控制器传入）…</div>'
        + '</div>';
    }
    const feedOk = obs.feedAvailable;
    const counts = '<div class="dl4a-line dl4a-counts">'
      + '<span title="attention.observations.total">观察 <b>' + esc(obs.total != null ? obs.total : (obs.available ? '未接入' : '—')) + '</b></span>'
      + '<span title="meta.observation_feed.items 真实条数">变化流 <b>' + esc(feedOk ? obs.feedTotal : '未接入') + '</b></span>'
      + '<span data-tone="wait" title="feed status=ACTIONABLE">需处理 <b>' + esc(feedOk ? obs.actionable : '—') + '</b></span>'
      + '<span data-tone="ok" title="feed status=RESOLVED（来源侧）">已解决 <b>' + esc(feedOk ? obs.resolved : '—') + '</b></span>'
      + '</div>';
    let short;
    let detail;
    if (!feedOk) {
      short = '变化流未接入：' + (obs.feedError || 'meta.observation_feed 缺失');
      detail = short;
    } else {
      short = '归并 ' + obs.mergeGroups + ' 组（canonical 前端实算） · '
        + (obs.obsDedupPresent === 0 ? '去重依据未接入' : '去重依据 ' + obs.obsDedupPresent + '/' + obs.itemsCount)
        + ' · 后端无归并计数（未接入）';
      detail = '待复核 ' + obs.needsReview + '（processing_status=needs_review） · action_required ' + obs.actionRequired
        + ' · feed canonical ' + obs.feedCanonicalPresent + '/' + obs.feedTotal
        + ' · 观察 canonical ' + obs.obsCanonicalPresent + '/' + obs.itemsCount
        + ' · 去重依据 ' + obs.obsDedupPresent + '/' + obs.itemsCount
        + ' · 归并 ' + obs.mergeGroups + ' 组 ' + obs.mergeRows + ' 行（前端按 canonical_item_id 实算；后端没有“归并条数”字段）';
    }
    return '<div class="dl4a-box" data-tone="calm">'
      + '<div class="dl4a-box-h"><span class="dl4a-box-title">② 观察与归并</span><span class="dl4a-box-meta">只读</span>'
      + '<details class="dl4a-details"><summary>口径</summary><div class="dl4a-note">' + esc(detail) + '</div></details></div>'
      + counts
      + '<div class="dl4a-line dl4a-line-dim" title="' + esc(short) + '">' + esc(short) + '</div>'
      + '</div>';
  }

  const PENDING_KIND = { event: '日程', task: '任务', reminder: '提醒' };

  function pendingBoxHtml(pending, errors) {
    let head = '未接入';
    let body;
    let more = '';
    if (errors && errors.pending) {
      body = '<div class="dl4a-line" data-tone="bad" title="不能把“读不到”当成“没有待批准”">/api/pending 请求失败：' + esc(errors.pending) + '</div>';
    } else if (!Array.isArray(pending)) {
      body = '<div class="dl4a-line" data-tone="bad">/api/pending 返回的不是数组</div>';
    } else if (!pending.length) {
      head = '0 条';
      body = '<div class="dl4a-line">0 条待批准（/api/pending 真实返回空数组）</div>';
    } else {
      head = pending.length + ' 条待批准';
      const first = pending[0] || {};
      const kind = PENDING_KIND[first.kind] || first.kind || '类型未知';
      body = '<div class="dl4a-line"><span class="dl4a-line-name" title="' + esc(first.title || '') + '">' + esc(first.title || '(无标题)') + '</span>'
        + '<span class="dl4a-line-dim">' + esc(sourceLabel(first.source)) + ' · ' + esc(kind) + (first.verdict ? ' · ' + esc(first.verdict) : '') + '</span>'
        + '<button class="dl4a-linkbtn" data-goto="connectors">去待批准</button></div>';
      if (pending.length > 1) {
        more = '<details class="dl4a-details"><summary>列表</summary><div class="dl4a-note">'
          + pending.map((p) => '· ' + esc((p && p.title) || '(无标题)') + '（' + esc(sourceLabel(p && p.source)) + ' · ' + esc(PENDING_KIND[p && p.kind] || (p && p.kind) || '类型未知') + '）').join('<br>')
          + '</div></details>';
      }
    }
    return '<div class="dl4a-box" data-tone="wait">'
      + '<div class="dl4a-box-h"><span class="dl4a-box-title">③ 等待批准</span><span class="dl4a-box-meta">' + esc(head) + '</span>' + more + '</div>'
      + body + '</div>';
  }

  function receiptHtml() {
    const short = 'Cairn 无 ExecutionReceipt 接收方：运行日志只证明跑过 job/读过来源，不能证明任何任务已被完成。';
    const full = 'Cairn 没有 ExecutionReceipt 接收方：上面只能证明系统跑过 job、读过外部来源（运行日志/观察），不能证明任何一件事已经被完成，也不会改任务完成状态。ActionProposal ≠ ExecutionReceipt ≠ Evidence。';
    return '<div class="dl4a-receipt" data-tone="gap">'
      + '<span class="dl4a-receipt-tag">执行回执 · 未接入</span>'
      + '<span class="dl4a-receipt-body" title="' + esc(full) + '">' + esc(short) + '</span>'
      + '</div>';
  }

  function renderSystem(attention, activity, waiting, stale) {
    const nowMs = Date.now();
    const runs = classifyRuns(activity && activity.runs);
    const obs = summarizeObservations(attention);
    const errors = (activity && activity.errors) || {};
    const pending = activity ? activity.pending : null;
    const mark = waiting ? ' · 等待注意力投影' : (stale ? ' · 用上次投影 ' + esc(absTime(attention && attention.generated_at)) : '');
    return '<section class="dl4-sec dl4a-sec" data-accent="calm" id="dl4a-system">'
      + '<div class="dl4-sec-h"><span class="dl4-kicker">C / SYSTEM RAN</span><h2 class="dl4-h2">系统刚刚运行</h2>'
      + '<span class="dl4-meta">只读 · 日志 ≠ 完成 · ' + esc(activity && activity.fetched_at ? absTime(activity.fetched_at) : '未接入') + mark + '</span></div>'
      + '<div class="dl4a-sys-grid">'
      + runsBoxHtml(runs, nowMs)
      + obsBoxHtml(obs, waiting)
      + pendingBoxHtml(pending, errors)
      + '</div>'
      + receiptHtml()
      + '</section>';
  }

  /* --------------------------- 渲染：最近变化 --------------------------- */

  function changeTaskHtml(it) {
    const t = linkTaskRef(it.related_task_ref);
    if (t && t.kind === 'task') {
      return '<span class="dl4a-chg-task"><a data-edit="task" data-id="' + esc(t.id) + '" title="' + esc(t.ref) + '">关联任务 #' + esc(t.id.slice(0, 8)) + '</a></span>';
    }
    if (it.related_task_ref) {
      return '<span class="dl4a-chg-task" title="' + esc(t.ref) + '">关联任务：' + esc(it.related_task_ref) + '（不是 Cairn 任务 ID）</span>';
    }
    return '<span class="dl4a-chg-task">' + gapChip('related_task_ref') + '</span>';
  }

  function changeNextHtml(it) {
    if (it.next_action_label) {
      const src = it.next_action_from === 'observations' ? '（来自 observations 投影）' : '';
      return '<span class="dl4a-chg-next" title="' + esc(it.next_action) + '">下一步：' + esc(it.next_action_label) + esc(src) + '</span>';
    }
    if (it.action_required) {
      return '<span class="dl4a-chg-next" data-tone="wait">下一步：需你处理（后端只标了 action_required，没有 next_action 文案）</span>';
    }
    return '<span class="dl4a-chg-next">' + gapChip('next_action') + '</span>';
  }

  function changeDetailsHtml(it) {
    const rows = [];
    rows.push(['来源', esc(it.source || '未接入') + (it.source_type ? ' · ' + esc(it.source_type) : '')]);
    rows.push(['observed_at', it.observed_ms != null ? esc(absTime(it.observed_ms)) + '（' + esc(relTime(it.observed_ms)) + '）' : '未接入']);
    rows.push(['last_changed_at', it.last_changed_at != null ? esc(absTime(it.last_changed_at)) : '未接入']);
    rows.push(['原始 change_type', esc(it.change_type || '未接入')]);
    rows.push(['canonical_item_id', it.canonical_item_id ? esc(it.canonical_item_id) : gapChip('canonical_item_id')]);
    rows.push(['processing_status', it.processing_status ? esc(it.processing_status) : '未接入']);
    rows.push(['原始 next_action', it.next_action ? esc(it.next_action) : '未接入']);
    rows.push(['证据引用', it.evidence_refs.length ? esc(it.evidence_refs.length + ' 条（展示用，无详情入口）') : gapChip('evidence_refs')]);
    if (it.relevance && typeof it.relevance === 'object') {
      const rel = [it.relevance.label, it.relevance.score != null ? 'score=' + it.relevance.score : ''].filter(Boolean).join(' · ');
      if (rel) rows.push(['相关性（后端）', esc(rel) + (Array.isArray(it.relevance.reasons) && it.relevance.reasons.length ? '（' + esc(it.relevance.reasons.join('；')) + '）' : '')]);
    }
    if (it.possible_task) {
      const pt = it.possible_task;
      rows.push(['候选任务（不代表完成状态）', esc(pt.title || '未命名') + (pt.confidence != null ? ' · 置信度 ' + esc(pt.confidence) : '') + ' · 权威 ' + esc(pt.authority || '未接入') + (pt.reason ? ' · ' + esc(pt.reason) : '')]);
    }
    if (it.merged.count) {
      rows.push(['同 canonical 归并', esc(it.merged.count + ' 条') + '<div class="dl4a-merge-list">' + it.merged.extras.map((x) => '<div>· ' + esc(x.summary) + '（' + esc(x.change_label) + ' / ' + esc(x.status_label) + ' / ' + esc(x.observed_ms != null ? absTime(x.observed_ms) : '时间未知') + '）</div>').join('') + '</div>']);
    }
    // 关联任务 / 下一步放进展开明细，保证 3 条各占一行（Lead 2026-10-27 压缩要求）。
    return '<details class="dl4a-chg-details"><summary>依据</summary>'
      + '<div class="dl4a-chg-extra">' + changeTaskHtml(it) + changeNextHtml(it)
      + (it.possible_duplicate ? '<span class="dl4a-chg-dup" title="后端没有给 canonical_item_id，无法确认是否重复">可能重复</span>' : '')
      + (it.merged.count ? '<span class="dl4a-chg-merged" title="同 canonical_item_id 的其它变化">同组 ' + (it.merged.count + 1) + ' 条</span>' : '')
      + '</div><dl class="dl4a-detail-grid">'
      + rows.map((r) => '<dt>' + r[0] + '</dt><dd>' + r[1] + '</dd>').join('')
      + '</dl></details>';
  }

  function changeRowHtml(it) {
    const flags = (it.possible_duplicate ? ' <span class="dl4a-chg-flag">可能重复</span>' : '')
      + (it.merged.count ? ' <span class="dl4a-chg-flag">同组 ' + (it.merged.count + 1) + ' 条</span>' : '');
    const title = (it.summary || '') + (it.related_task_ref ? ' · 关联任务 ' + it.related_task_ref : '') + (it.next_action ? ' · 下一步 ' + it.next_action : '');
    return '<div class="dl4a-chgrow" data-tone="' + esc(it.status_tone) + '">'
      + '<span class="dl4a-chg-src" title="' + esc(it.source || '来源未知') + '">' + esc(it.source_label) + '</span>'
      + '<span class="dl4a-chg-time" title="' + esc(it.observed_ms != null ? absTime(it.observed_ms) : '时间未知') + '">' + esc(it.observed_ms != null ? relTime(it.observed_ms) : '时间未知') + '</span>'
      + '<span class="dl4a-chg-sum" title="' + esc(title) + '">' + esc(it.summary || '(后端没有 summary)') + flags + '</span>'
      + '<span class="dl4a-chg-status" data-tone="' + esc(it.status_tone) + '" title="判断状态（后端 status）：' + esc(it.status || '未接入') + '">' + esc(it.status_label) + '</span>'
      + changeDetailsHtml(it)
      + '</div>';
  }

  function renderChanges(attention, waiting, stale) {
    const picked = pickChanges(attention, 3);
    const obs = summarizeObservations(attention);
    let body;
    if (waiting) {
      body = '<div class="dl4a-empty">等待注意力投影（/api/attention 由首页控制器传入，本面板不重复请求）…</div>';
    } else if (!picked.available) {
      body = '<div class="dl4a-empty" data-tone="bad">' + esc(picked.error) + '。没有变化流就无法说“最近没有变化”。</div>';
    } else if (!picked.total) {
      body = '<div class="dl4a-empty">变化流为空（meta.observation_feed 真实返回 0 条）。这不等于没有变化：可能来源未同步，先看底部数据源状态。</div>';
    } else {
      body = '<div class="dl4a-chg-list">' + picked.items.map(changeRowHtml).join('') + '</div>';
      const f = picked.folded;
      if (f.total) {
        body += '<div class="dl4a-chg-fold">还有 <b>' + f.total + '</b> 条已折叠'
          + (f.low ? '（低价值/已解决 ' + f.low + ' 条' : '（低价值/已解决 0 条')
          + (f.other ? ' · 其余 ' + f.other + ' 条' : '') + '）'
          + ' <details class="dl4a-fold-details"><summary>展开</summary><div class="dl4a-fold-list">'
          + f.items.map((x) => '<div class="dl4a-fold-row" data-low="' + (x.low ? '1' : '0') + '">'
            + '<span class="dl4a-dim">' + esc(x.observed_ms != null ? absTime(x.observed_ms) : '时间未知') + '</span>'
            + '<span>' + esc(x.source_label) + '</span>'
            + '<span class="dl4a-fold-sum">' + esc(x.summary || '(无 summary)') + '</span>'
            + '<span class="dl4a-dim">' + esc(x.change_label) + ' / ' + esc(x.status_label) + '</span>'
            + (x.merged_count ? '<span class="dl4a-dim">同组 ' + (x.merged_count + 1) + ' 条</span>' : '')
            + '</div>').join('')
          + '</div></details></div>';
      } else {
        body += '<div class="dl4a-chg-fold">全部变化已显示（共 ' + picked.total + ' 条）。</div>';
      }
      if (!obs.feedAvailable) {
        body += '<div class="dl4a-note">观察投影里变化流未接入；以上来自 meta.observation_feed。</div>';
      }
    }
    return '<section class="dl4-sec dl4a-sec" data-accent="warm" id="dl4a-changes">'
      + '<div class="dl4-sec-h"><span class="dl4-kicker">D / CHANGES</span><h2 class="dl4-h2">最近发现的变化</h2>'
      + '<span class="dl4-meta">最多 3 条 · 来源侧事实' + (stale ? ' · 用上次投影' : '') + '</span></div>'
      + body
      + '</section>';
  }

  /* --------------------------- 渲染：数据源状态 --------------------------- */

  function sourceRowHtml(s) {
    const st = sourceState(s && s.state);
    const at = toMs(s && s.last_sync);
    return '<div class="dl4a-src-row" data-tone="' + esc(st.tone) + '">'
      + '<span class="dl4a-src-name">' + esc((s && (s.label || s.id)) || '(未命名来源)') + '</span>'
      + '<span class="dl4a-src-state" data-tone="' + esc(st.tone) + '">' + esc(st.label) + '</span>'
      + '<span class="dl4a-src-age">' + esc(at != null ? absTime(at) : '从未同步') + (s && s.age_hours != null ? ' · ' + esc(sourceAge(s.age_hours)) : '') + '</span>'
      + '<span class="dl4a-src-detail">' + esc((s && s.detail) || '') + '</span>'
      + '</div>';
  }

  function failureText(runs) {
    const rows = runs.failed_rows.slice(0, 2);
    if (!rows.length) return '';
    return rows.map((r) => {
      const msg = r.error || r.summary || '没有 error/summary';
      return r.job_label + '：' + msg;
    }).join('；');
  }

  function renderSources(attention, activity, waiting, stale) {
    const s = sourceSummary(attention, activity && activity.runs);
    const errors = (activity && activity.errors) || {};
    const status = activity && activity.status;
    const cw = pickCanvasWatch(status);
    const badRuns = s.runs.available ? (s.runs.failed + s.runs.degraded) : 0;
    let tone = 'ok';
    if (s.available && (s.counts.down + s.counts.error) > 0) tone = 'bad';
    else if (s.runs.available && badRuns > 0) tone = 'bad';
    else if (s.available && (s.counts.stale + s.counts.unknown) > 0) tone = 'warn';

    let health;
    if (waiting) {
      health = '<span class="dl4a-src-health" data-tone="unknown">来源健康 等待投影</span>';
    } else if (!s.available) {
      health = '<span class="dl4a-src-health" data-tone="unknown">来源健康 未接入</span>';
    } else {
      health = '<span class="dl4a-src-health" data-tone="' + (s.counts.down + s.counts.error ? 'bad' : (s.counts.stale + s.counts.unknown ? 'warn' : 'ok')) + '" title="attention.system.counts（后端给）">'
        + '正常 ' + s.counts.ok + ' · 过期 ' + s.counts.stale + ' · 不可用 ' + (s.counts.down + s.counts.error) + ' · 未知 ' + s.counts.unknown
        + '</span>';
    }

    let sync;
    if (waiting) sync = '<span class="dl4a-src-sync">最近成功同步 等待投影</span>';
    else if (!s.available) sync = '<span class="dl4a-src-sync">最近成功同步 未接入</span>';
    else if (s.last_sync_at == null) sync = '<span class="dl4a-src-sync">最近成功同步 <b>未接入</b>（所有来源 last_sync 为空）</span>';
    else sync = '<span class="dl4a-src-sync" title="attention.system.sources[].last_sync（来源自报）">最近成功同步 <b>' + esc(absTime(s.last_sync_at)) + '</b> <span class="dl4a-dim">' + esc(s.last_sync_source || '') + '</span></span>';

    let fail;
    if (!s.runs.available) {
      fail = '<span class="dl4a-src-fail" data-tone="bad">失败运行 未接入（' + esc(errors.runs || s.runs.error || '/api/job-runs 不可用') + '）</span>';
    } else {
      const badOk = s.runs.failed + s.runs.degraded;
      fail = '<span class="dl4a-src-fail" data-tone="' + (badOk ? 'bad' : 'ok') + '" title="' + esc(failureText(s.runs) || '近 2 天没有失败运行') + '">'
        + '失败运行 <b>' + s.runs.failed + '</b> 次' + (s.runs.degraded ? '（另有 summary 报告失败 ' + s.runs.degraded + ' 条）' : '')
        + (badOk ? ' <span class="dl4a-dim">' + esc(failureText(s.runs)) + '</span>' : '')
        + '</span>';
    }

    let next;
    if (errors.status) next = '<span class="dl4a-src-next">下次检查 未接入（/api/status 失败）</span>';
    else if (!status) next = '<span class="dl4a-src-next">下次检查 未接入（/api/status 未返回）</span>';
    else if (!cw) next = '<span class="dl4a-src-next">下次检查 未接入（/api/status 无 canvas_watch 段）</span>';
    else if (cw.next_run == null) next = '<span class="dl4a-src-next">下次检查 <b>未接入</b>（canvas_watch.next_run 为空）</span>';
    else next = '<span class="dl4a-src-next" title="/api/status → canvas_watch.next_run">下次检查 <b>' + esc(absTime(cw.next_run)) + '</b> <span class="dl4a-dim">Canvas 巡检 · ' + esc(relTime(cw.next_run)) + '</span></span>';

    // 明细（details 展开后整行放下方；小标题和行放在同一个 flex 列里，避免标题与首行贴在一起）
    const rowsBlock = (title, inner) => '<div class="dl4a-src-rows"><div class="dl4a-src-rows-h">' + title + '</div>' + inner + '</div>';
    let panel = rowsBlock('来源（' + (s.available ? s.total : 0) + ' 个 · /api/attention.system）'
      + (s.available && !s.countsFromBackend ? ' <span class="dl4a-dim">（后端没给 system.counts，以上为前端按 state 实算）</span>' : ''),
      (s.available && s.sources.length) ? s.sources.map(sourceRowHtml).join('')
        : (waiting ? '<div class="dl4a-empty">等待 /api/attention 投影（本面板不重复请求）…</div>'
          : '<div class="dl4a-empty" data-tone="bad">' + esc(s.error || '没有来源数据') + '</div>'));

    panel += rowsBlock('失败运行（' + (s.runs.available ? s.runs.failed + s.runs.degraded : 0) + ' 次 · /api/job-runs?days=2）',
      !s.runs.available ? '<div class="dl4a-empty" data-tone="bad">' + esc(s.runs.error) + '</div>'
        : (!s.runs.failed_rows.length ? '<div class="dl4a-empty">近 2 天没有失败运行。</div>'
          : s.runs.failed_rows.map((r) => '<div class="dl4a-src-row" data-tone="bad">'
            + '<span class="dl4a-src-name">' + esc(r.job_label) + '</span>'
            + '<span class="dl4a-src-state" data-tone="bad">' + esc(r.status === 'degraded' ? 'summary 报告失败' : '失败') + '</span>'
            + '<span class="dl4a-src-age">' + esc(r.at != null ? absTime(r.at) : '时间未知') + '</span>'
            + '<span class="dl4a-src-detail">' + esc(r.error || r.summary || '没有 error/summary') + '</span></div>').join('')));

    panel += rowsBlock('应用 / 巡检（/api/status）',
      !status ? '<div class="dl4a-empty" data-tone="bad">' + esc(errors.status || '/api/status 未接入') + '</div>'
        : '<div class="dl4a-src-row"><span class="dl4a-src-name">Cairn</span><span class="dl4a-src-state" data-tone="' + (status.state === 'ok' ? 'ok' : 'warn') + '">' + esc(status.state || '未知') + '</span><span class="dl4a-src-age">' + esc(status.app || '') + ' ' + esc(status.version || '') + '</span><span class="dl4a-src-detail">心跳 ' + esc(status.heartbeat_at ? absTime(toMs(status.heartbeat_at)) : '未接入') + '</span></div>'
          + (cw ? '<div class="dl4a-src-row"><span class="dl4a-src-name">Canvas 巡检</span><span class="dl4a-src-state" data-tone="' + (cw.state === 'ok' ? 'ok' : 'warn') + '">' + esc(cw.state) + '</span><span class="dl4a-src-age">下次 ' + esc(cw.next_run != null ? absTime(cw.next_run) : '未接入') + '</span><span class="dl4a-src-detail">' + esc(cw.detail || '') + '</span></div>' : ''));
    panel += '<div class="dl4a-src-note">说明：来源状态来自 /api/attention.system；运行失败来自 /api/job-runs；下次检查来自 /api/status 的 canvas_watch 段。失败运行不是 ExecutionReceipt，不能证明任务完成。</div>';

    return '<div class="dl4a-src" data-tone="' + tone + '" id="dl4a-sources">'
      + '<span class="dl4a-src-kicker">数据源状态</span>'
      + health
      + '<span class="dl4a-src-sep">·</span>'
      + sync
      + '<span class="dl4a-src-sep">·</span>'
      + fail
      + '<span class="dl4a-src-sep">·</span>'
      + next
      + '<details class="dl4a-src-details"><summary>明细</summary>' + panel + '</details>'
      + '</div>';
  }

  /* --------------------------- 挂载 --------------------------- */

  function setHtml(el, html, seq) {
    if (!el) return;
    if (seq != null && el.__dl4aSeq !== seq) return;
    el.innerHTML = html;
  }

  async function mountSystem(el, ctx) {
    if (!el) return null;
    const c = ctx || {};
    const seq = (el.__dl4aSeq = (el.__dl4aSeq || 0) + 1);
    el.innerHTML = '<section class="dl4-sec dl4a-sec"><div class="dl4a-loading">正在读取系统运行记录（/api/job-runs · /api/pending · /api/status）…</div></section>';
    const activity = c.activity || await loadActivity(c.attention, c.opts);
    const a = pickAttention(c);
    const html = renderSystem(a.attention, activity, a.waiting, a.stale);
    if (el.__dl4aSeq !== seq) return null;
    el.innerHTML = html;
    return { attention: a.attention, activity: activity };
  }

  async function mountChanges(el, ctx) {
    if (!el) return null;
    const c = ctx || {};
    const seq = (el.__dl4aSeq = (el.__dl4aSeq || 0) + 1);
    const a = pickAttention(c);
    const html = renderChanges(a.attention, a.waiting, a.stale);
    setHtml(el, html, seq);
    return { attention: a.attention };
  }

  async function mountSources(el, ctx) {
    if (!el) return null;
    const c = ctx || {};
    const seq = (el.__dl4aSeq = (el.__dl4aSeq || 0) + 1);
    const activity = c.activity || await loadActivity(c.attention, c.opts);
    const a = pickAttention(c);
    const html = renderSources(a.attention, activity, a.waiting, a.stale);
    if (el.__dl4aSeq !== seq) return null;
    el.innerHTML = html;
    return { attention: a.attention, activity: activity };
  }

  window.CairnActivity = {
    version: 'dl4a-1',
    fetchActivity: fetchActivity,
    mountSystem: mountSystem,
    mountChanges: mountChanges,
    mountSources: mountSources,
    resetCache: resetActivityCache,
    pure: {
      classifyRuns: classifyRuns,
      classifyRun: classifyRun,
      summarizeObservations: summarizeObservations,
      pickChanges: pickChanges,
      changeValue: changeValue,
      sourceSummary: sourceSummary,
      changeTypeLabel: changeTypeLabel,
      linkTaskRef: linkTaskRef,
      nextActionLabel: nextActionLabel,
      feedStatus: feedStatus,
      pickCanvasWatch: pickCanvasWatch,
      renderSystem: renderSystem,
      renderChanges: renderChanges,
      renderSources: renderSources,
      jobLabel: jobLabel,
      sourceLabel: sourceLabel,
    },
  };
})();
