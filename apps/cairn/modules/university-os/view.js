// 模块：University OS（university-os）—— Display Layer 3 · SYSTEM（状态判断 / 证据链 / 来源健康）
//
// 这页回答一个问题：**“我现在处于什么状态、凭什么、哪里不可信？”**
// 它**不是**第二个 Today，也**不是**任务表：
//   * 首屏不再平铺 P0/P1 / 今日截止 / 逾期 KPI，也不再逐条列出任务；
//   * 今天怎么安排只保留“去日程页”的入口（ONE 个链接），逐条内容留在 TODAY；
//   * 首屏是状态判断卡：state / 新鲜度 / 缺口 / 为什么 UNKNOWN / 缺什么证据 / 下一步怎么核实；
//   * 然后是证据链（每个判断的来源·时间·置信度·原始值）、来源健康与同步失败、
//     未决推断、系统最近动作及原因。
//
// 三条纪律（沿用 Display Layer 2，不放松）：
//   * 只读：本页不批准、不改任务、不发通知、不写任何数据；按钮只有“重新读取”和“去别的页”。
//   * 不造数据：所有条目/数字都来自接口；拿不到就写“不可用 / 未接入”，绝不当成 0 / false。
//   * 不造判定：新鲜度、verdict、完成条件、置信度一律用后端字段；前端只做展示与分组。
//
// 数据来源（全部只读）：
//   POST /api/capabilities/invoke { id:'uos.read', input:{ view } }
//     status_snapshot / health_snapshot / task_supervision / projects_overview / evidence_list
//   GET  /api/attention                     —— Cairn 只读注意力投影（system.sources / generated_at）
//   window.CairnAttention3                  —— Lead 提供的共享字段判定 helper（缺失 → “未接入”）
//
// 为什么不再读 today_summary：那是 TODAY 的权威内容；这页只做“去看日程”的入口，
// 少读一个视图既能避免重复，也能缩短 University OS 侧排队时间（实测 6 视图并行 ≈ 15s）。
//
// 已知契约缺口（前端只能如实标注，不改后端；详见本页 04/05 与 work/display3/notes/uos.md）：
//   * task_supervision 的 row 缺 completion_contract / 证据关联（evidence_refs）→ UNKNOWN 只能是 UNKNOWN；
//   * projects_overview 的 tasks.open/done 全为 0、last_update 为空 → 进度不可计算；
//   * health_snapshot.failed_sessions 只有 id/status/request，没有失败原因/重试次数；
//   * 系统动作没有 reason/rationale/trigger/receipt → “为什么做”未接入；
//   * 来源只有 last_pull / last_sync，没有 last_successful_sync / last_attempt 的区分。

export const CAPABILITY_ID = 'uos.read';
export const RECOVERY_CAPABILITY_ID = 'uos.workflow.recover';

/// 五个区：id / 编号 / 标题 / 权威 / 这页回答什么。
export const SECTIONS = [
  { id: 'state', n: '01', kicker: 'STATE', title: '状态判断：我现在处于什么状态', authority: 'University OS（权威）+ Cairn 投影', source: 'status_snapshot + health_snapshot + task_supervision' },
  { id: 'evidence', n: '02', kicker: 'EVIDENCE', title: '证据链：每个判断凭什么', authority: 'University OS', source: 'task_supervision.basis + evidence_list + freshness' },
  { id: 'sources', n: '03', kicker: 'SOURCES', title: '来源健康与同步失败', authority: 'University OS + Cairn', source: 'health_snapshot.sources + /api/attention.system' },
  { id: 'inferences', n: '04', kicker: 'INFERENCES', title: '未决推断：哪些结论还不能下', authority: 'University OS', source: 'task_supervision + projects_overview + unknowns' },
  { id: 'actions', n: '05', kicker: 'ACTIONS', title: '系统最近做了什么、为什么', authority: 'University OS', source: 'health_snapshot.sessions + events' },
];

// 只读视图：这个页面只读这 5 个（today_summary 留给 TODAY 页，不再重复读）。
const VIEW_DEFS = [
  { key: 'status', label: 'status_snapshot', what: '状态快照' },
  { key: 'health', label: 'health_snapshot', what: '来源与健康' },
  { key: 'supervision', label: 'task_supervision', what: '完成判据' },
  { key: 'projects', label: 'projects_overview', what: '项目进度' },
  { key: 'evidence', label: 'evidence_list', what: '证据条目' },
];

// University OS 对并发视图是排队的（实测 5 个视图并行时最后返回的约 8–18s，偶发更久），
// 所以单视图超时必须大于排队时间；30s 后还没回来就明确失败 + 重试，不留“永远读取中”。
const TIMEOUT_MS = 30000;
const SLOW_MS = 12000;             // 超过这个时间就在加载面板里显式说“慢”，并给出重试

const p2 = (n) => String(n).padStart(2, '0');

// ---------------------------------------------------------------------------
// 共享 helper（window.CairnAttention3）：字段缺失判定、时间格式、来源状态、转义
// 读不到 helper 时退回本文件最小实现——**不复制**它的“缺失即未接入”语义之外的东西。
// ---------------------------------------------------------------------------
const A3 = () => (typeof globalThis !== 'undefined' ? globalThis.CairnAttention3 : null);

const ESC_MAP = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
export function esc(s) {
  const a = A3();
  if (a && typeof a.esc === 'function') return a.esc(s);
  return String(s == null ? '' : s).replace(/[&<>"']/g, (m) => ESC_MAP[m]);
}
const safeRuntimeText = (s) => String(s == null ? '' : s)
  .replace(/[A-Za-z]:\\[^\s"'<>]+/g, '<本机路径>')
  .replace(/(api[_ -]?key|token|password|secret)\s*[:=]\s*\S+/gi, '$1=<已隐藏>');

const hasNum = (x) => typeof x === 'number' && Number.isFinite(x);

function toDate(v) {
  if (v === null || v === undefined || v === '') return null;
  const d = v instanceof Date ? v : new Date(v);
  return Number.isNaN(d.getTime()) ? null : d;
}
export function shortTime(v) {
  const d = toDate(v);
  if (!d) return '—';
  return p2(d.getMonth() + 1) + '-' + p2(d.getDate()) + ' ' + p2(d.getHours()) + ':' + p2(d.getMinutes());
}
function relTime(v) {
  const d = toDate(v);
  if (!d) return '';
  const a = A3();
  if (a && typeof a.relTime === 'function' && typeof v === 'number') return a.relTime(v);
  const mins = Math.round((Date.now() - d.getTime()) / 60000);
  if (Math.abs(mins) < 1) return '刚刚';
  const future = mins < 0;
  const m = Math.abs(mins);
  const text = m < 60 ? m + ' 分钟' : m < 1440 ? Math.round(m / 60) + ' 小时' : Math.round(m / 1440) + ' 天';
  return future ? text + '后' : text + '前';
}
function timeCell(v) {
  if (!toDate(v)) return '<span class="uos3-dim">时间未给出</span>';
  return '<b>' + esc(shortTime(v)) + '</b><i>' + esc(relTime(v)) + '</i>';
}

// 状态标签：只翻译后端给的 state，不新增/推算状态；缺失 → UNKNOWN。
const STATE_LABEL = {
  fresh: '新鲜', stale: '过期', unavailable: '不可用', down: '不可用',
  error: '错误', ok: '正常', unknown: '未知/未同步', warn: '告警',
};
const STATE_TONE = {
  fresh: 'ok', ok: 'ok', stale: 'warn', warn: 'warn',
  unavailable: 'bad', down: 'bad', error: 'bad', unknown: 'unknown',
};
const stateTone = (s) => STATE_TONE[String(s || '').toLowerCase()] || 'unknown';
function stateChip(state, text) {
  if (state === null || state === undefined || state === '') {
    return '<span class="uos3-state" data-tone="unknown" title="后端没有给出这个状态字段">UNKNOWN</span>';
  }
  const k = String(state).toLowerCase();
  return '<span class="uos3-state" data-tone="' + stateTone(k) + '" title="后端权威字段：' + esc(state) + '">'
    + esc(text || (STATE_LABEL[k] || state)) + '</span>';
}
function verdictStateChip(v) {
  const k = String(v || '').toUpperCase();
  const tone = k === 'UNKNOWN' ? 'unknown' : /MACHINE|VERIFIED|DONE|PASSED/.test(k) ? 'ok' : 'warn';
  return '<span class="uos3-state" data-tone="' + tone + '">' + esc(v || 'UNKNOWN') + '</span>';
}
function confChip(conf) {
  if (conf === null || conf === undefined || conf === '') return gapChip('confidence');
  const k = String(conf).toUpperCase();
  const tone = k === 'HIGH' ? 'ok' : k === 'MEDIUM' ? 'warn' : 'unknown';
  return '<span class="uos3-conf" data-tone="' + tone + '">置信 ' + esc(conf) + '</span>';
}

// 契约缺口 chip：统一走 Lead 的 helper（字段名对得上就用它的中文标签与说明）。
function gapChip(field) {
  const a = A3();
  if (a && typeof a.gapChip === 'function' && a.FIELD_MAP && a.FIELD_MAP[field]) return a.gapChip(field);
  return gapRaw(field, '');
}
function gapRaw(label, why) {
  const tip = why || (label + '：后端目前没有这个字段');
  return '<span class="dl3-gap" data-missing="1" title="' + esc(tip) + '">未接入 · ' + esc(label) + '</span>';
}

// Chip / 小工具
function chip(state, label, title) {
  const a = state ? ' data-state="' + esc(state) + '"' : '';
  const t = title ? ' title="' + esc(title) + '"' : '';
  return '<span class="dl2-chip"' + a + t + '>' + esc(label) + '</span>';
}
function note(html) { return '<div class="dl3-sub uos3-note">' + html + '</div>'; }
function dim(html) { return '<span class="uos3-dim">' + html + '</span>'; }

// 空 / 不可用 / 读取中：三种状态必须长得不一样，并且都不留白。
function emptyBox(title, body, tone) {
  return '<div class="dl3-empty"' + (tone ? ' data-tone="' + esc(tone) + '"' : '') + '><b>' + esc(title) + '</b>'
    + (body ? '<div>' + esc(body) + '</div>' : '') + '</div>';
}
function unavailableBox(title, err, hint) {
  return '<div class="dl3-empty" data-tone="bad"><b>' + esc(title) + '</b><div>'
    + esc(String(err || '接口没有给出原因')) + (hint ? '<br>' + esc(hint) : '') + '</div>'
    + '<div class="uos3-dim">「不可用」≠「没有」：这块数据没读到，不代表对应的事不存在。</div></div>';
}
function pendingBox(label) {
  return '<div class="dl3-empty" data-pending="1"><b>还在读取</b>'
    + '<div>' + esc(label) + '（真实 University OS 只读调用；单视图超时 30s，不会无限等待）</div></div>';
}
const isPending = (x) => Boolean(x && x.loading);
const viewLabel = (key) => {
  const d = VIEW_DEFS.find((x) => x.key === key);
  return d ? d.label : key;
};
function retryViewButton(key, label) {
  return '<button class="btn small" type="button" data-uos-retry-view="' + esc(key) + '">'
    + '只重试 ' + esc(label || viewLabel(key)) + '</button>';
}

// ---------------------------------------------------------------------------
// 取数：每个视图独立失败，互不拖垮；超时/错误都要留下时间与原因。
// ---------------------------------------------------------------------------
function withTimeout(promise, ms) {
  let timer = null;
  return Promise.race([
    promise.finally(() => { if (timer) clearTimeout(timer); }),
    new Promise((_, reject) => { timer = setTimeout(() => reject(new Error('读取超时（' + ms + 'ms）')), ms); }),
  ]);
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function loadView(callApi, view, input) {
  const t0 = Date.now();
  let last = null;
  for (let attempt = 1; attempt <= 2; attempt += 1) {
    try {
      const r = await withTimeout(callApi('POST', '/api/capabilities/invoke',
        { id: CAPABILITY_ID, input: Object.assign({ view: view }, input || {}) }), TIMEOUT_MS);
      const out = (r && r.output) || null;
      if (!out) return { ok: false, error: '返回里没有 output（Cairn 适配器没有给出结果）', ms: Date.now() - t0 };
      if (out.ok === false) return { ok: false, error: out.error || 'University OS 没有给出结果', hint: out.hint || '', ms: Date.now() - t0 };
      return { ok: true, payload: out, ms: Date.now() - t0 };
    } catch (e) {
      const msg = String((e && e.message) || e);
      last = msg;
      if (attempt === 1 && !/超时/.test(msg)) await sleep(700);
      else break;   // 超时不再重试：再排一次队只会更慢
    }
  }
  return { ok: false, error: last + (last && /超时/.test(last) ? '' : '（已重试 1 次）'), ms: Date.now() - t0 };
}

async function loadAttention(callApi) {
  const t0 = Date.now();
  const a = A3();
  try {
    const r = await withTimeout(
      (a && typeof a.getAttention === 'function')
        ? a.getAttention({ timeoutMs: 8000 })
        : callApi('GET', '/api/attention'),
      TIMEOUT_MS,
    );
    if (!r || r.schema !== 'attention.v1') {
      return { ok: false, error: '返回结构不是 attention.v1（投影接口可能尚未上线）', ms: Date.now() - t0 };
    }
    return { ok: true, data: r, ms: Date.now() - t0 };
  } catch (e) {
    return { ok: false, error: String((e && e.message) || e), ms: Date.now() - t0 };
  }
}

function viewLoaders(callApi) {
  return {
    status: loadView(callApi, 'status_snapshot'),
    health: loadView(callApi, 'health_snapshot'),
    supervision: loadView(callApi, 'task_supervision', { limit: 60 }),
    projects: loadView(callApi, 'projects_overview'),
    evidence: loadView(callApi, 'evidence_list', { limit: 12 }),
    attention: loadAttention(callApi),
  };
}

// ---------------------------------------------------------------------------
// 数据读取（全部 null-safe：缺字段返回 null，不默认 0/false）
// ---------------------------------------------------------------------------
const payloadOf = (v, key) => (v[key] && v[key].ok ? v[key].payload : null);
const dataOf = (v, key) => {
  const p = payloadOf(v, key);
  return p && p.data && typeof p.data === 'object' ? p.data : null;
};
const FAILED = (v, key) => v[key] && v[key].ok === false;
const LOADING = (v, key) => !v[key] || v[key].loading === true;

function supervisionOf(v) {
  const p = payloadOf(v, 'supervision');
  if (!p) return null;
  const sup = p.data && p.data.supervision;
  return (sup && sup.data) || p.data || null;
}
function supervisionWrap(v) { return payloadOf(v, 'supervision'); }

function sourceCounts(sources) {
  const list = Array.isArray(sources) ? sources : [];
  const unavailable = list.filter((s) => s && (s.available === false || s.freshness === 'unavailable'));
  const stale = list.filter((s) => s && s.available !== false && s.freshness === 'stale');
  const fresh = list.filter((s) => s && s.available !== false && s.freshness === 'fresh');
  const unknown = list.filter((s) => s && s.available !== false && !s.freshness);
  return { total: list.length, unavailable, stale, fresh, unknown };
}
function maxDate(values) {
  let best = null;
  for (const x of Array.isArray(values) ? values : []) {
    const d = toDate(x);
    if (d && (!best || d.getTime() > best.getTime())) best = d;
  }
  return best;
}

/** 页头/判断共用的元信息：全部来自后端字段或数组长度，不做加权、不做总分。 */
function metaOf(v) {
  const stWrap = payloadOf(v, 'status');
  const hWrap = payloadOf(v, 'health');
  const st = dataOf(v, 'status');
  const h = dataOf(v, 'health');
  const supWrap = supervisionWrap(v);
  const sup = supervisionOf(v);
  const pr = dataOf(v, 'projects');
  const ev = dataOf(v, 'evidence');
  const a = v.attention && v.attention.ok ? v.attention.data : null;
  const fresh = (stWrap && stWrap.freshness) || (hWrap && hWrap.freshness) || null;
  const uosSources = (h && Array.isArray(h.sources)) ? h.sources : [];
  const attnSystem = a && a.system ? a.system : null;
  const connSources = attnSystem && Array.isArray(attnSystem.sources) ? attnSystem.sources : [];
  const byVerdict = (sup && sup.by_verdict) || null;
  const unknownVerdict = byVerdict && hasNum(byVerdict.UNKNOWN) ? byVerdict.UNKNOWN : null;
  const checked = sup && hasNum(sup.checked) ? sup.checked : (sup && Array.isArray(sup.rows) ? sup.rows.length : null);
  const generated = (stWrap && stWrap.generated_at) || (hWrap && hWrap.generated_at) || '';
  return {
    st, stWrap, h, hWrap, sup, supWrap, pr, ev, a,
    fresh,
    freshState: fresh && fresh.state ? String(fresh.state) : null,
    lastRebuilt: (fresh && fresh.last_rebuilt) || (st && st.last_state_build) || null,
    staleSources: (fresh && Array.isArray(fresh.stale_sources)) ? fresh.stale_sources : null,
    unavailableSources: (fresh && Array.isArray(fresh.unavailable_sources)) ? fresh.unavailable_sources : null,
    uosSources,
    uosCounts: sourceCounts(uosSources),
    uosLastPull: maxDate(uosSources.map((s) => s && s.last_pull)),
    attnSystem,
    connSources,
    cairnCounts: attnSystem && attnSystem.counts ? attnSystem.counts : null,
    cairnLastSync: maxDate(connSources.map((s) => s && s.last_sync)),
    generated,
    unknownVerdict, checked,
    byVerdict,
    needsContract: sup && hasNum(sup.needs_contract) ? sup.needs_contract : null,
  };
}

// ---------------------------------------------------------------------------
// 判断（Judgments）：每个判断 = state + claim + 依据 + 为什么 UNKNOWN + 缺什么 + 怎么核实
// 依据只引用接口里真实存在的字段；没有的写“未接入”。
// ---------------------------------------------------------------------------
function buildJudgments(v, m) {
  const list = [];

  // A. 数据新鲜度
  {
    const basis = [];
    if (m.hWrap || m.stWrap) {
      const nStale = m.staleSources ? m.staleSources.length : null;
      const nUn = m.unavailableSources ? m.unavailableSources.length : null;
      basis.push({
        system: 'University OS',
        source: 'status_snapshot.freshness / health_snapshot.freshness',
        time: m.generated,
        confidence: null,
        text: 'state=' + (m.freshState || '未给出')
          + '；last_rebuilt=' + (m.lastRebuilt ? shortTime(m.lastRebuilt) + '（' + relTime(m.lastRebuilt) + '）' : '未给出')
          + '；stale_sources=' + (nStale === null ? '未给出' : nStale + ' 个')
          + '；unavailable_sources=' + (nUn === null ? '未给出' : nUn + ' 个'),
      });
    }
    if (m.attnSystem) {
      const c = m.cairnCounts;
      basis.push({
        system: 'Cairn',
        source: '/api/attention · system.sources',
        time: m.a && m.a.generated_at,
        confidence: null,
        text: '连接器整体=' + (m.attnSystem.state || '未给出')
          + '；ok=' + (c && hasNum(c.ok) ? c.ok : '未给出')
          + ' · stale=' + (c && hasNum(c.stale) ? c.stale : '未给出')
          + ' · down=' + (c && hasNum(c.down) ? c.down : '未给出')
          + ' · unknown=' + (c && hasNum(c.unknown) ? c.unknown : '未给出')
          + '；最近 last_sync=' + (m.cairnLastSync ? shortTime(m.cairnLastSync) + '（' + relTime(m.cairnLastSync) + '）' : '未给出'),
      });
    }
    if (m.uosSources.length) {
      basis.push({
        system: 'University OS',
        source: 'health_snapshot.sources[].last_pull',
        time: m.uosLastPull,
        confidence: null,
        text: m.uosSources.length + ' 个来源；最近一次成功拉取=' + (m.uosLastPull ? shortTime(m.uosLastPull) + '（' + relTime(m.uosLastPull) + '）' : '未给出')
          + '；不可用：' + (m.uosCounts.unavailable.length ? m.uosCounts.unavailable.map((s) => s.id).join('、') : '无'),
      });
    }
    const stale = m.freshState === 'stale';
    list.push({
      id: 'fresh', n: 'A', title: '数据新鲜度',
      state: m.freshState || 'UNKNOWN',
      stateText: m.freshState ? (STATE_LABEL[m.freshState] || m.freshState) : 'UNKNOWN',
      tone: stateTone(m.freshState),
      claim: m.freshState === 'stale'
        ? 'University OS 的状态是旧快照（' + (m.lastRebuilt ? relTime(m.lastRebuilt) + '重建' : '重建时间未给出') + '），不是“现在”。'
        : m.freshState
          ? '后端 freshness.state=' + m.freshState + '（按后端字段展示，不额外打分）。'
          : '后端没有给出 freshness.state，本页保留 UNKNOWN，不猜测“新鲜”。',
      whyUnknown: [
        m.freshState ? '后端 freshness.state=' + m.freshState + '（权威状态，前端不改写）' : 'freshness.state 字段未接入 → UNKNOWN',
        m.checked !== null ? '完成判定 ' + (m.unknownVerdict === null ? '未给出 UNKNOWN 数' : m.unknownVerdict + '/' + m.checked + ' 行是 UNKNOWN') : '完成判定数量未给出',
        m.cairnCounts
          ? 'Cairn 连接器：正常 ' + (hasNum(m.cairnCounts.ok) ? m.cairnCounts.ok : '未给出')
            + ' · 过期 ' + (hasNum(m.cairnCounts.stale) ? m.cairnCounts.stale : '未给出')
            + ' · 不可用 ' + (hasNum(m.cairnCounts.down) ? m.cairnCounts.down : '未给出')
            + ' · 未知 ' + (hasNum(m.cairnCounts.unknown) ? m.cairnCounts.unknown : '未给出')
          : 'Cairn 连接器状态未接入',
        stale ? '“过期”只说明数据旧，不说明“没有新变化”；两者必须分开读。' : '',
      ].filter(Boolean),
      missing: [
        { label: 'last_successful_sync / last_attempt', why: '接口只有 last_pull / last_sync，无法区分“上次成功”与“上次尝试”' },
        { label: 'freshness.confidence', why: '新鲜度没有置信度字段，前端不编一个' },
      ],
      next: [
        '打开 Cairn 数据源页核对 email:export（本机唯一明确“不可用”的来源）',
        '在 University OS 侧重跑观察循环（本页只读，不执行；不要用本页按钮触发写操作）',
        '点“重新读取”只刷新读取，不改变后端任何状态',
      ],
      confidence: null,
      basis,
    });
  }

  // B. 完成判定是否可信
  {
    const sup = m.sup;
    const rows = (sup && Array.isArray(sup.rows)) ? sup.rows : [];
    const sample = rows[0] || null;
    const basis = [];
    if (sup) {
      basis.push({
        system: 'University OS',
        source: 'task_supervision',
        time: (m.supWrap && m.supWrap.generated_at) || (sup && sup.generated_at),
        confidence: sample && sample.confidence ? sample.confidence : null,
        text: 'checked=' + (m.checked === null ? '未给出' : m.checked)
          + '；by_verdict=' + (m.byVerdict ? JSON.stringify(m.byVerdict) : '未给出')
          + '；needs_contract=' + (m.needsContract === null ? '未给出' : m.needsContract),
      });
    }
    if (sample) {
      basis.push({
        system: 'University OS',
        source: 'task_supervision.rows[0].why / basis',
        time: sample.evaluated_at,
        confidence: sample.confidence || null,
        text: 'why=「' + (sample.why || '未给出') + '」；basis=' + (Array.isArray(sample.basis) && sample.basis.length ? '「' + sample.basis.join('；') + '」' : '未给出')
          + '；has_contract=' + (sample.has_contract === true ? 'true' : sample.has_contract === false ? 'false' : '未给出')
          + '；evidence_hits=' + (hasNum(sample.evidence_hits) ? sample.evidence_hits : '未给出'),
      });
    }
    if (m.ev) {
      basis.push({
        system: 'University OS',
        source: 'evidence_list / health_snapshot.evidence',
        time: (payloadOf(v, 'evidence') || {}).generated_at || null,
        confidence: null,
        text: '证据总数=' + (m.ev && hasNum(m.ev.count) ? m.ev.count : '未给出')
          + '；本页按后端 by_confidence 展示，不做加权。',
      });
    }
    const verdictState = m.byVerdict && Object.keys(m.byVerdict).length
      ? Object.keys(m.byVerdict).join(' / ')
      : null;
    list.push({
      id: 'verdict', n: 'B', title: '完成判定',
      state: m.unknownVerdict !== null ? 'UNKNOWN ' + m.unknownVerdict + '/' + (m.checked === null ? '?' : m.checked) : 'UNKNOWN',
      stateText: m.unknownVerdict !== null ? 'UNKNOWN ' + m.unknownVerdict + '/' + (m.checked === null ? '?' : m.checked) : 'UNKNOWN',
      tone: 'unknown',
      claim: m.unknownVerdict !== null
        ? m.unknownVerdict + '/' + (m.checked === null ? '?' : m.checked) + ' 个任务 verdict=UNKNOWN：后端明确说“没有完成条件，任何结论都是猜的”。'
        : '完成判定数据未接入 → 本页只能标 UNKNOWN。',
      whyUnknown: [
        m.needsContract !== null ? m.needsContract + ' 行缺完成条件（needs_contract），has_contract=false' : 'needs_contract 未给出',
        '每行 basis 是“按标题词匹配的弱线索”，不是证据关联',
        verdictState ? '后端 verdict 分布：' + verdictState : 'by_verdict 未给出',
        'completion_authority 在样本行里是 null（未指定谁有权判定完成）',
      ].filter(Boolean),
      missing: [
        { label: 'completion_contract / criteria', why: '没有完成条件就无法判定完成；后端明确列为缺项' },
        { label: 'evidence_refs（任务 ↔ 证据）', why: '只有标题词弱线索，无法把具体证据绑定到任务' },
        { label: 'completion_authority', why: '样本行给出 null，谁有权判定完成未接入' },
      ],
      next: [
        '在 University OS 侧为任务补上完成条件（本页只读，不能写入）',
        '补完条件后重跑 task_supervision，再看 verdict 是否变化',
        '在那之前：去任务页按真实状态人工核对，不要把 UNKNOWN 当“没完成”或“完成”',
      ],
      confidence: sample && sample.confidence ? sample.confidence : null,
      basis,
    });
  }

  // C. 项目进度是否可计算
  {
    const projects = (m.pr && Array.isArray(m.pr.projects)) ? m.pr.projects : [];
    const noUpdate = projects.filter((p) => !p.last_update).length;
    const zeroOpen = projects.filter((p) => p.tasks && hasNum(p.tasks.open) && p.tasks.open === 0).length;
    const basis = [];
    if (m.pr) {
      basis.push({
        system: 'University OS',
        source: 'projects_overview',
        time: (m.hWrap && m.hWrap.generated_at) || m.generated,
        confidence: null,
        text: 'projects=' + projects.length
          + '；tasks.open=0 的项目=' + zeroOpen
          + '；last_update 为空的项目=' + noUpdate,
      });
      const ts = m.pr.task_sources || null;
      if (ts) {
        basis.push({
          system: 'University OS',
          source: 'projects_overview.task_sources',
          time: ((ts.external || {}).queried_at) || null,
          confidence: null,
          text: '本地任务 ' + (((ts.local || {}).count) ?? '未给出')
            + '；' + ((ts.external || {}).label || 'Cairn 任务') + ' available='
            + ((ts.external || {}).available === false ? 'false（不可用）' : (ts.external || {}).available === true ? 'true' : '未给出')
            + ' count=' + (((ts.external || {}).count) ?? '未给出'),
        });
      }
    }
    list.push({
      id: 'project', n: 'C', title: '项目进度',
      state: 'UNKNOWN',
      stateText: 'UNKNOWN · 进度不可计算',
      tone: 'unknown',
      claim: projects.length
        ? projects.length + ' 个项目全部没有可计算的进度：后端 tasks.open/done 都是 0，last_update 全空。'
        : '项目数据未接入或为空 → 不能判断进度。',
      whyUnknown: [
        '任务没有关联到项目（projects_overview 的 tasks.open/done 全为 0）',
        'last_update 字段为空 → “最近更新”不可得',
        '本页不伪造百分比：0/0 不是 0%，是“不可计算”',
      ],
      missing: [
        { label: 'task → project 关联', why: '没有关联就无法统计项目进度' },
        { label: 'projects_overview.last_update', why: '接口当前给 null / 空，最近更新不可得' },
      ],
      next: [
        '在 University OS 侧把任务关联到项目（本页只读，不执行）',
        '直接去任务页看任务真实状态（本页不重复任务清单）',
        '把 0/0 视为“未接入”，不要在报告里写成 0%',
      ],
      confidence: null,
      basis,
    });
  }

  // D. 来源可用性 / 同步失败
  {
    const counts = m.uosCounts;
    const basis = [];
    if (m.uosSources.length) {
      basis.push({
        system: 'University OS',
        source: 'health_snapshot.sources',
        time: (m.hWrap && m.hWrap.generated_at) || m.generated,
        confidence: null,
        text: '来源 ' + counts.total + ' 个：正常 ' + counts.fresh.length + ' · 过期 ' + counts.stale.length
          + ' · 不可用 ' + counts.unavailable.length + ' · 状态未知 ' + counts.unknown.length,
      });
      basis.push({
        system: 'University OS',
        source: 'health_snapshot.sources[].last_pull',
        time: m.uosLastPull,
        confidence: null,
        text: '最近成功拉取=' + (m.uosLastPull ? shortTime(m.uosLastPull) + '（' + relTime(m.uosLastPull) + '）' : '未给出')
          + '；不可用来源=' + (counts.unavailable.length ? counts.unavailable.map((s) => s.id).join('、') : '无'),
      });
    }
    if (m.attnSystem) {
      basis.push({
        system: 'Cairn',
        source: '/api/attention · system.sources',
        time: m.a && m.a.generated_at,
        confidence: null,
        text: '连接器 ' + m.connSources.length + ' 个；' + (m.attnSystem.state || '状态未给出')
          + '；last_sync 最近=' + (m.cairnLastSync ? shortTime(m.cairnLastSync) + '（' + relTime(m.cairnLastSync) + '）' : '未给出'),
      });
    }
    if (m.h && Array.isArray(m.h.failed_sessions)) {
      basis.push({
        system: 'University OS',
        source: 'health_snapshot.failed_sessions',
        time: (m.hWrap && m.hWrap.generated_at) || m.generated,
        confidence: null,
        text: '非正常结束会话 ' + m.h.failed_sessions.length + ' 个'
          + (m.h.failed_sessions.length ? '：' + m.h.failed_sessions.map((s) => s.id).join('、') : ''),
      });
    }
    const bad = counts.unavailable.length;
    list.push({
      id: 'sources', n: 'D', title: '来源可用性',
      state: bad ? 'UNAVAILABLE ' + bad : (counts.stale.length ? 'STALE ' + counts.stale.length : 'OK'),
      stateText: bad ? '不可用 ' + bad : (counts.stale.length ? '过期 ' + counts.stale.length : (m.uosSources.length ? '正常' : 'UNKNOWN')),
      tone: bad ? 'bad' : (counts.stale.length ? 'warn' : 'ok'),
      claim: m.uosSources.length
        ? counts.unavailable.length + ' 个来源拿不到，' + counts.stale.length + ' 个只有旧数据；只有 ' + counts.fresh.length + ' 个来源标记为新鲜。'
        : '来源健康数据未接入 → 无法判断哪里不可信。',
      whyUnknown: [
        '“过期”= 拿得到但旧；“不可用”= 拿不到；“未知”= 从没同步过。三者不能混。',
        '失败会话只有 id / status / request，没有失败原因（reason/error）',
        '“没有新内容”不是一种来源状态；本页不会把不可用写成“没有新内容”',
      ],
      missing: [
        { label: 'failed_sessions.reason / error', why: '只有 id/status/request，失败原因未接入' },
        { label: 'sync.last_attempt', why: '只有 last_pull / last_sync，不能区分尝试与成功' },
      ],
      next: [
        '逐个看 03 区：不可用来源在前，过期来源在后，各自带 last_pull',
        '打开 Cairn 数据源页检查连接器（本页不触发同步）',
        '需要重新取数时点页头“重新读取”',
      ],
      confidence: null,
      basis,
    });
  }

  return list;
}

// ---------------------------------------------------------------------------
// 渲染基元
// ---------------------------------------------------------------------------
function section(def, body, meta, attrs, accent) {
  return '<section class="dl2-sec uos3-sec" id="uos-sec-' + esc(def.id) + '" data-accent="' + esc(accent || 'calm') + '" ' + (attrs || '') + '>'
    + '<div class="dl2-sec-h"><span class="dl2-kicker">' + esc(def.n) + ' / ' + esc(def.kicker) + '</span>'
    + '<h2 class="dl2-h2">' + esc(def.title) + '</h2>'
    + '<span class="dl2-sec-meta">' + (meta || '') + '</span></div>'
    + body + '</section>';
}
function metaChips(list) {
  return (list || []).filter(Boolean).join(' ');
}

function basisRows(basis) {
  if (!basis.length) return emptyBox('没有可引用的依据', '接口没有为这个判断给出任何依据字段。', 'bad');
  return '<div class="uos3-basis">'
    + '<div class="uos3-basis-head"><span>系统</span><span>接口 / 字段</span><span>时间</span><span>置信</span><span>读到的值</span></div>'
    + basis.map((b) => '<div class="uos3-basis-row">'
      + '<span class="uos3-basis-sys">' + esc(b.system) + '</span>'
      + '<span class="uos3-basis-src">' + esc(b.source) + '</span>'
      + '<span class="uos3-basis-time" data-empty="' + (!toDate(b.time) ? '1' : '0') + '">' + timeCell(b.time) + '</span>'
      + '<span class="uos3-basis-conf">' + confChip(b.confidence) + '</span>'
      + '<span class="uos3-basis-text">' + esc(b.text) + '</span>'
      + '</div>').join('')
    + '</div>';
}

function chainCard(j) {
  return '<article class="uos3-chain" id="uos-judge-' + esc(j.id) + '" data-tone="' + esc(j.tone) + '">'
    + '<header class="uos3-chain-h">'
    + '<span class="uos3-chain-n">' + esc(j.n) + '</span>'
    + '<h3 class="uos3-chain-title">' + esc(j.title) + '</h3>'
    + stateChip(j.state, j.stateText)
    + '<span class="uos3-chain-claim">' + esc(j.claim) + '</span>'
    + '</header>'
    + basisRows(j.basis)
    + '<div class="uos3-chain-grid">'
    + '<div class="uos3-chain-col"><h4>为什么 UNKNOWN / 不可信</h4><ul>' + j.whyUnknown.map((x) => '<li>' + esc(x) + '</li>').join('') + '</ul></div>'
    + '<div class="uos3-chain-col"><h4>缺什么证据</h4>' + (j.missing.length
      ? j.missing.map((x) => '<div class="uos3-gap-row">' + gapRaw(x.label, x.why) + '<span>' + esc(x.why) + '</span></div>').join('')
      : '<div class="uos3-dim">后端没有报告缺证据字段（这不等于证据齐全）</div>') + '</div>'
    + '<div class="uos3-chain-col"><h4>下一步怎么核实</h4><ul>' + j.next.map((x) => '<li>' + esc(x) + '</li>').join('') + '</ul></div>'
    + '</div></article>';
}

// 读取状态条：哪个视图好了、哪个慢/失败，一眼看到（错误可见、可重试）
function viewStatusBar(v) {
  const defs = VIEW_DEFS.slice();
  const items = defs.map((d) => {
    const r = v[d.key] || { loading: true };
    const st = r.loading ? 'loading' : r.ok ? 'ok' : 'fail';
    const ms = hasNum(r.ms) ? ' ' + (r.ms / 1000).toFixed(1) + 's' : '';
    const label = st === 'loading' ? '读取中' : st === 'ok' ? '完成' + ms : '失败';
    return '<span class="uos3-vstat" data-s="' + st + '" title="' + esc(d.label + ' · ' + d.what
      + (st === 'fail' ? '：' + (r.error || '') : '')) + '">' + esc(d.what) + ' · ' + esc(label) + '</span>';
  });
  const ra = v.attention || { loading: true };
  const rst = ra.loading ? 'loading' : ra.ok ? 'ok' : 'fail';
  items.push('<span class="uos3-vstat" data-s="' + rst + '" title="GET /api/attention'
    + (rst === 'fail' ? '：' + esc(ra.error || '') : '') + '">注意力投影 · '
    + (rst === 'loading' ? '读取中' : rst === 'ok' ? '完成' : '失败') + '</span>');
  return '<div class="uos3-vstatus" data-failed="' + items.filter((x) => x.indexOf('data-s="fail"') >= 0).length + '">' + items.join('') + '</div>';
}

// ---------------------------------------------------------------------------
// 页头
// ---------------------------------------------------------------------------
function renderHeader(v, m, js) {
  const state = m.freshState;
  const title = state
    ? '状态：' + (STATE_LABEL[state] || state) + '（' + state + '）—— 我现在处于什么状态、凭什么、哪里不可信'
    : '状态：UNKNOWN —— 状态字段未接入，本页不猜';
  const gapLabels = [];
  for (const j of js || []) for (const x of j.missing) if (!gapLabels.includes(x.label)) gapLabels.push(x.label);
  const verdictLine = LOADING(v, 'supervision')
    ? '读取中'
    : (m.unknownVerdict === null ? dim('未给出') : 'UNKNOWN ' + m.unknownVerdict + '/' + (m.checked === null ? '?' : m.checked));
  return '<div class="uos3-head">'
    + '<div class="uos3-head-main">'
    + '<div class="dl2-kicker">UNIVERSITY OS · SYSTEM / L3</div>'
    + '<h1 class="uos3-h1">' + esc(title) + '</h1>'
    + '<p class="uos3-lead">这页回答：<b>我现在处于什么状态、凭什么、哪里不可信</b>。不是第二个 TODAY，也不重复任务清单。</p>'
    + '<div class="uos3-meta">'
    + '<span>范围：<b>University OS</b>（5 个只读视图）＋ <b>Cairn</b>（/api/attention 只读投影）</span>'
    + '<span>生成于 ' + esc(shortTime(m.generated)) + '</span>'
    + '<span>状态重建于 ' + (m.lastRebuilt ? '<b>' + esc(shortTime(m.lastRebuilt)) + '</b>（' + esc(relTime(m.lastRebuilt)) + '）' : dim('未给出')) + '</span>'
    + '<span>上次成功同步：UOS ' + (m.uosLastPull ? esc(shortTime(m.uosLastPull)) + '（' + esc(relTime(m.uosLastPull)) + '）' : dim('未给出'))
    + ' · Cairn ' + (m.cairnLastSync ? esc(shortTime(m.cairnLastSync)) + '（' + esc(relTime(m.cairnLastSync)) + '）' : dim('未给出')) + '</span>'
    + '<span>缺口：不可用来源 <b>' + (m.unavailableSources ? m.unavailableSources.length : dim('未给出')) + '</b>'
    + ' · 完成判定 <b>' + verdictLine + '</b>'
    + ' · 契约缺口 <b>' + gapLabels.length + '</b> 类（见 02/04/05）</span>'
    + '</div>'
    + viewStatusBar(v)
    + '</div>'
    + '<div class="uos3-head-actions">'
    + chip('unknown', '只读 · 不写任何数据') + chip('unknown', '不自动执行')
    + '<button class="btn small" data-nav="calendar">去日程页</button>'
    + '<button class="btn small" data-uos-retry>重新读取</button>'
    + '</div>'
    + '</div>';
}

// ---------------------------------------------------------------------------
// 01 · 状态判断
// ---------------------------------------------------------------------------
function renderState(v, m, js) {
  const pendingParts = [];
  if (LOADING(v, 'status') && LOADING(v, 'health')) pendingParts.push('status_snapshot / health_snapshot');
  if (LOADING(v, 'supervision')) pendingParts.push('task_supervision');
  if (LOADING(v, 'projects')) pendingParts.push('projects_overview');
  if (!m.fresh && !m.st) {
    return section(SECTIONS[0], pendingBox('状态判断需要 status_snapshot + health_snapshot + task_supervision + projects_overview')
      + (pendingParts.length ? '' : unavailableBox('状态判断不可用', 'status_snapshot 与 health_snapshot 都没有给出数据结构。')), chip('unknown', '读取中'));
  }
  const why = [...new Set(js.flatMap((j) => j.whyUnknown))].slice(0, 5);
  const missing = [];
  for (const j of js) for (const x of j.missing) if (!missing.some((y) => y.label === x.label)) missing.push(x);
  const next = [...new Set(js.flatMap((j) => j.next))].slice(0, 6);
  const stateLabel = m.freshState ? (STATE_LABEL[m.freshState] || m.freshState) : 'UNKNOWN';
  const verdict = m.unknownVerdict !== null
    ? '完成判定 ' + m.unknownVerdict + '/' + (m.checked === null ? '?' : m.checked) + ' 是 UNKNOWN'
    : '完成判定数量未给出';

  const judgeRows = js.map((j) => '<a class="uos3-judge-row" href="#uos-judge-' + esc(j.id) + '" data-tone="' + esc(j.tone) + '">'
    + '<span class="uos3-chain-n">' + esc(j.n) + '</span>'
    + '<b>' + esc(j.title) + '</b>'
    + stateChip(j.state, j.stateText)
    + '<span class="uos3-judge-claim">' + esc(j.claim) + '</span>'
    + '<span class="uos3-jump">证据链 ↓</span>'
    + '</a>').join('');

  const body = '<div class="uos3-verdict" data-tone="' + esc(stateTone(m.freshState)) + '">'
    + '<div class="uos3-verdict-top">'
    + '<div class="uos3-verdict-state"><span class="uos3-state-big" data-tone="' + esc(stateTone(m.freshState)) + '">'
    + esc(m.freshState ? String(m.freshState).toUpperCase() : 'UNKNOWN') + '</span>'
    + '<div class="uos3-verdict-state-label">' + esc(stateLabel) + '<i>后端 freshness.state，原样展示</i></div></div>'
    + '<div class="uos3-verdict-claim"><b>判断：</b>' + esc(js[0] ? js[0].claim : '状态未知')
    + '<div class="uos3-verdict-facts">'
    + '<span>状态重建 <b>' + (m.lastRebuilt ? esc(shortTime(m.lastRebuilt)) : dim('未给出')) + '</b></span>'
    + '<span>过期来源 <b>' + (m.staleSources ? m.staleSources.length : dim('未给出')) + '</b></span>'
    + '<span>不可用来源 <b>' + (m.unavailableSources ? m.unavailableSources.length : dim('未给出')) + '</b></span>'
    + '<span>' + esc(verdict) + '</span>'
    + '</div></div>'
    + '<div class="uos3-verdict-links">' + chip('unknown', '只读') + '</div>'
    + '</div>'
    + '<div class="uos3-verdict-grid">'
    + '<div class="uos3-vcard"><h4>为什么 UNKNOWN / 不可信</h4><ul>' + why.map((x) => '<li>' + esc(x) + '</li>').join('') + '</ul></div>'
    + '<div class="uos3-vcard"><h4>缺什么证据（未接入）</h4>' + missing.slice(0, 6).map((x) => '<div class="uos3-gap-row">' + gapRaw(x.label, x.why) + '<span>' + esc(x.why) + '</span></div>').join('') + '</div>'
    + '<div class="uos3-vcard"><h4>下一步怎么核实</h4><ul>' + next.map((x) => '<li>' + esc(x) + '</li>').join('') + '</ul>'
    + '<div class="uos3-vcard-actions">'
    + '<button class="btn small" data-nav="tasks">去任务页核对</button>'
    + '<button class="btn small" data-nav="calendar">去看日程</button>'
    + '</div></div>'
    + '</div>'
    + '</div>'
    + '<div class="uos3-judge-list">' + judgeRows + '</div>';

  return section(SECTIONS[0], body,
    metaChips([chip('unknown', '权威 University OS'), chip('unknown', 'Cairn 投影只读'), chip('unknown', '只读')]),
    'data-judge-count="' + js.length + '" data-state="' + esc(m.freshState || 'UNKNOWN') + '"',
    'hot');
}

// ---------------------------------------------------------------------------
// 02 · 证据链
// ---------------------------------------------------------------------------
function evidenceCounts(m) {
  const e = m.h && m.h.evidence ? m.h.evidence : null;
  if (!e) return null;
  const num = (x) => (hasNum(x) ? String(x) : null);
  return {
    total: num(e.total), active: num(e.active), superseded: num(e.superseded),
    stale: num(e.stale), conflicted: num(e.conflicted),
    byConfidence: e.by_confidence || null,
    bySourceType: e.by_source_type || null,
  };
}

function renderEvidence(v, m, js) {
  const pending = LOADING(v, 'supervision') || LOADING(v, 'evidence');
  const chain = js.map(chainCard).join('');
  const ec = evidenceCounts(m);

  // 最近证据（evidence_list）：只做证据展示，不把它绑定到某个任务（没有 evidence_refs）。
  let evBlock;
  if (LOADING(v, 'evidence')) evBlock = pendingBox('证据条目需要 evidence_list');
  else if (FAILED(v, 'evidence')) evBlock = unavailableBox('证据条目不可用（evidence_list）', v.evidence.error, '不可用 ≠ 没有证据。本页不拿其它字段补一个“证据”。');
  else {
    const items = (m.ev && Array.isArray(m.ev.items)) ? m.ev.items.slice(0, 6) : [];
    evBlock = items.length
      ? '<div class="uos3-ev-list">' + items.map((e) => '<div class="uos3-ev-row">'
        + '<span class="uos3-ev-when">' + timeCell(e.timestamp) + '</span>'
        + confChip(e.confidence)
        + '<span class="uos3-ev-src">' + esc(e.source_type || '') + '/' + esc(e.source || '') + '</span>'
        + '<span class="uos3-ev-text">' + esc(e.event || '') + (e.subject ? ' · ' + esc(String(e.subject).slice(0, 120)) : '') + '</span>'
        + (e.trace && e.trace.id ? '<span class="uos3-code">' + esc(e.trace.id) + '</span>' : '')
        + '</div>').join('') + '</div>'
      + '<div class="uos3-dim">显示 evidence_list 最近 ' + items.length + ' / ' + (m.ev && hasNum(m.ev.count) ? m.ev.count : '未给出') + ' 条；证据的权威在 University OS。</div>'
      : emptyBox('证据列表为空', 'evidence_list 返回 0 条（这是接口的真实结果，不是本页过滤掉的）。');
  }

  const stats = ec
    ? '<div class="uos3-stats">'
      + '<span>总数 <b>' + (ec.total ?? dim('未给出')) + '</b></span>'
      + '<span>活动 <b>' + (ec.active ?? dim('未给出')) + '</b></span>'
      + '<span>被替代 <b>' + (ec.superseded ?? dim('未给出')) + '</b></span>'
      + '<span>陈旧 <b>' + (ec.stale ?? dim('未给出')) + '</b></span>'
      + '<span>冲突 <b>' + (ec.conflicted ?? dim('未给出')) + '</b></span>'
      + '</div>'
      + '<div class="uos3-stat-chips"><span class="uos3-stat-label">后端 by_confidence：</span>'
      + (ec.byConfidence
        ? Object.entries(ec.byConfidence).map(([k, n]) => '<span class="uos3-stat-chip">' + esc(k) + ' <b>' + esc(String(n)) + '</b></span>').join('')
        : dim('未给出'))
      + '</div>'
      + '<div class="uos3-stat-chips"><span class="uos3-stat-label">后端 by_source_type：</span>'
      + (ec.bySourceType
        ? Object.entries(ec.bySourceType).map(([k, n]) => '<span class="uos3-stat-chip">' + esc(k) + ' <b>' + esc(String(n)) + '</b></span>').join('')
        : dim('未给出'))
      + '</div>'
      + '<div class="uos3-dim">本页不做加权、不做评分：这些只是后端计数原样展示。</div>'
    : unavailableBox('证据统计不可用', 'health_snapshot.evidence 没有给出统计。');

  const notes = [];
  for (const p of [m.stWrap, m.hWrap]) {
    for (const n of ((p && p.notes) || [])) notes.push(String(n));
  }
  const notesBlock = notes.length
    ? '<details class="dl3-details uos3-notes"><summary>后端说明（notes，原样引用）</summary><ul class="dl3-reasons">'
      + notes.slice(0, 6).map((n) => '<li>' + esc(n) + '</li>').join('') + '</ul></details>'
    : '';

  // attention.v1 可选字段状态：用 Lead 的 helper 判定（present / missing）
  let attnContract = '';
  {
    const a = A3();
    const sample = m.a && ((m.a.now && m.a.now.items && m.a.now.items[0]) || (m.a.inbox && m.a.inbox.items && m.a.inbox.items[0]));
    if (!a || typeof a.contractSummary !== 'function') {
      attnContract = '<div class="uos3-dim">共享 helper window.CairnAttention3 未加载 → 无法判定字段缺口（不是“字段齐全”）。</div>';
    } else if (!sample) {
      attnContract = '<div class="uos3-dim">没有可检查的 attention 条目样本（now / inbox 为空）→ 无法判定字段是否接入。</div>';
    } else {
      const cs = a.contractSummary(sample);
      const present = cs.present.map((f) => '<span class="uos3-fpresent">' + esc(f.label) + '</span>').join('');
      const missing = cs.missing.map((f) => a.gapChip(f.key)).join('');
      attnContract = '<div class="uos3-dim">样本：<span class="uos3-code">' + esc(String(sample.id || '').slice(0, 40)) + '</span>'
        + '（now/inbox 条目，不是任务清单）· 已接入 ' + cs.present.length + ' 项 · 未接入 ' + cs.missing.length + ' 项</div>'
        + (present ? '<div class="uos3-field-line">已接入：' + present + '</div>' : '')
        + (missing ? '<div class="dl3-gaps">' + missing + '</div>' : '');
    }
  }

  const body = '<div class="uos3-chain-head">'
    + '<div class="uos3-chain-explain">每个判断都列出：依据来自哪个接口/字段、时间、置信度、读到的原始值；缺失的字段统一标“未接入”。</div>'
    + '<div class="uos3-chain-legend">' + confChip('HIGH') + confChip('MEDIUM') + confChip('LOW') + gapChip('confidence') + '</div>'
    + '</div>'
    + chain
    + '<div class="uos3-evidence">'
    + '<h3 class="uos3-h3">最近证据 · evidence_list（证据 ≠ FACT）</h3>'
    + evBlock
    + '<div class="uos3-evidence-foot">' + stats + '</div>'
    + '</div>'
    + '<div class="uos3-attn-contract"><h3 class="uos3-h3">Cairn 投影字段状态 · attention.v1（共享 helper 判定）</h3>' + attnContract + '</div>'
    + notesBlock
    + note('证据纪律：<b>Evidence ≠ FACT</b>。证据条目只说明“观察到过什么 / 谁说的 / 什么时候”；后端没有 evidence_refs 时，本页不会把某条证据硬绑到某个判断上。');

  return section(SECTIONS[1], pending ? pendingBox('证据链需要 task_supervision + evidence_list') + chain : body,
    metaChips([chip('unknown', '权威 University OS'), chip('unknown', '只读')]),
    'data-chain-count="' + js.reduce((n, j) => n + j.basis.length, 0) + '"',
    'calm');
}

// ---------------------------------------------------------------------------
// 03 · 来源健康与同步失败
// ---------------------------------------------------------------------------
function renderSources(v, m) {
  if (LOADING(v, 'health') && LOADING(v, 'attention')) {
    return section(SECTIONS[2], pendingBox('来源健康需要 health_snapshot + /api/attention'), chip('unknown', '读取中'));
  }
  const counts = m.uosCounts;
  const runtime = (m.h && m.h.workflow_runtime) || null;
  const runtimeStatus = runtime && runtime.status ? String(runtime.status) : '';
  const runtimeLabel = {
    RUNNING: '运行中', RETRY_WAIT: '等待重试', FAILED: '失败',
    INTERRUPTED: '已中断', STALE: '状态过期', CIRCUIT_OPEN: '熔断已打开',
    TERMINATION_UNCONFIRMED: '终止未确认', RECOVERY_PENDING: '恢复中',
    SUCCEEDED: '上次成功', IDLE: '暂无执行',
  }[runtimeStatus] || '未接入';
  const runtimeReceipt = (runtime && runtime.last_receipt) || {};
  const runtimeBlock = runtime
    ? '<div class="uos3-src-group" data-workflow-runtime="' + esc(runtimeStatus) + '">'
      + '<h4>世界观察运行控制 · health_snapshot.workflow_runtime</h4>'
      + '<div class="uos3-sync-row"><b>状态</b><span>' + stateChip(runtimeStatus.toLowerCase(), runtimeLabel)
      + '</span><span class="uos3-dim">熔断 ' + esc(runtime.circuit_state || 'CLOSED')
      + ' · 连续失败 ' + esc(runtime.consecutive_failures ?? 0)
      + (runtime.next_retry_at ? ' · 下次重试 ' + esc(shortTime(runtime.next_retry_at)) : '') + '</span></div>'
      + (runtime.active ? '<div class="uos3-sync-row"><b>当前执行</b><span>'
        + esc(runtime.active.session_ref || '') + ' · ' + esc(runtime.active.attempt_ref || '')
        + ' · PID ' + esc(runtime.active.pid || '—') + '</span><span class="uos3-dim">容器 '
        + esc(runtime.active.containment || '—') + '</span></div>' : '')
      + (runtime.last_failure_code ? '<div class="uos3-sync-row"><b>上次失败</b><span>'
        + esc(runtime.last_failure_code) + ' · 可重试 ' + (runtime.retryable ? '是' : '否')
        + ' · 进程 ' + esc(runtime.process_termination || '未知') + '</span><span class="uos3-dim">'
        + esc(safeRuntimeText(runtime.failure_summary || '')) + '</span></div>' : '')
      + (runtimeReceipt.receipt_ref ? '<div class="uos3-sync-row"><b>最后 Receipt</b><span>'
        + esc(runtimeReceipt.receipt_ref) + ' · ' + esc(runtimeReceipt.status || '')
        + '</span><span class="uos3-dim">' + esc(runtimeReceipt.termination_state || '') + '</span></div>' : '')
      + (runtime.failure_summary ? '<div class="dl3-empty" data-tone="bad">' + esc(safeRuntimeText(runtime.failure_summary)) + '</div>' : '')
      + (runtime.manual_recovery_available
        ? '<button class="btn primary small" type="button" data-uos-runtime-recover>手动恢复世界观察</button>'
          + '<span class="uos3-dim" id="uos-runtime-recover-status">恢复会建立新的 generation，旧失败历史保留。</span>'
        : '<div class="uos3-dim">有活动执行或终止未确认时，不提供恢复按钮。</div>')
      + '</div>'
    : '';
  const rows = [];
  const uosRow = (s) => {
    const state = s.available === false || s.freshness === 'unavailable' ? 'unavailable'
      : s.freshness === 'stale' ? 'stale' : s.freshness === 'fresh' ? 'fresh' : 'unknown';
    return '<div class="uos3-src-row" data-s="' + esc(state) + '">'
      + '<span class="uos3-src-name">' + esc(s.id || '?') + '<i>' + esc(s.source_type || '') + '</i></span>'
      + stateChip(state, state === 'unavailable' ? '不可用（拿不到）' : state === 'stale' ? '过期（旧数据）' : state === 'fresh' ? '新鲜' : '未同步')
      + '<span class="uos3-src-time">' + timeCell(s.last_pull) + '</span>'
      + '<span class="uos3-src-detail">' + esc(s.phrase || '') + (s.detail ? ' · ' + esc(String(s.detail).slice(0, 90)) : '') + '</span>'
      + '</div>';
  };
  const connRow = (s) => {
    const a = A3();
    const info = a && typeof a.sourceState === 'function'
      ? a.sourceState(s.state)
      : { label: STATE_LABEL[String(s.state || 'unknown').toLowerCase()] || s.state, tone: stateTone(s.state) };
    const tone = info.tone === 'warn' ? 'warn' : info.tone === 'bad' ? 'bad' : info.tone === 'ok' ? 'ok' : 'unknown';
    return '<div class="uos3-src-row" data-s="' + esc(tone) + '">'
      + '<span class="uos3-src-name">' + esc(s.label || s.id || '?') + '<i>Cairn 连接器</i></span>'
      + stateChip(tone, info.label)
      + '<span class="uos3-src-time">' + timeCell(s.last_sync) + '</span>'
      + '<span class="uos3-src-detail">' + (hasNum(s.age_hours) ? esc(a && typeof a.sourceAge === 'function' ? a.sourceAge(s.age_hours) : s.age_hours + ' 小时前') : '从未同步')
      + (s.detail ? ' · ' + esc(String(s.detail).slice(0, 80)) : '') + '</span>'
      + '</div>';
  };

  if (m.uosSources.length) {
    rows.push('<div class="uos3-src-group"><h4>University OS 来源（health_snapshot.sources）</h4>'
      + '<div class="uos3-src-head"><span>来源 / 类型</span><span>状态</span><span>上次成功拉取</span><span>说明</span></div>'
      + m.uosSources.slice().sort((a, b) => {
        const rank = (s) => (s.available === false || s.freshness === 'unavailable' ? 0 : s.freshness === 'stale' ? 1 : s.freshness === 'fresh' ? 2 : 3);
        return rank(a) - rank(b);
      }).map(uosRow).join('')
      + '</div>');
  }
  if (m.connSources.length) {
    rows.push('<div class="uos3-src-group"><h4>Cairn 连接器（/api/attention · system.sources）</h4>'
      + '<div class="uos3-src-head"><span>连接器</span><span>状态</span><span>上次同步</span><span>说明</span></div>'
      + m.connSources.slice().sort((a, b) => {
        const rank = (s) => (s.state === 'down' || s.state === 'error' ? 0 : s.state === 'stale' ? 1 : s.state === 'ok' ? 2 : 3);
        return rank(a) - rank(b);
      }).map(connRow).join('')
      + '</div>');
  }
  if (!rows.length) rows.push(unavailableBox('来源列表不可用', 'health_snapshot.sources 与 /api/attention system.sources 都没有给出列表。'));

  const failed = (m.h && Array.isArray(m.h.failed_sessions)) ? m.h.failed_sessions : null;
  const open = (m.h && Array.isArray(m.h.open_sessions)) ? m.h.open_sessions : null;
  const recent = (m.h && Array.isArray(m.h.recent_sessions)) ? m.h.recent_sessions : null;
  const failBlock = failed === null
    ? '<div class="uos3-dim">失败会话字段未给出（health_snapshot.failed_sessions 缺失）—— 这不等于没有失败。</div>'
    : failed.length
      ? '<div class="uos3-fail-list">' + failed.map((f) => '<div class="uos3-fail-row">'
        + '<span class="uos3-state" data-tone="bad">' + esc(f.status || 'failed') + '</span>'
        + '<span class="uos3-code">' + esc(f.id || '') + '</span>'
        + '<span>' + esc(f.request || '请求未给出') + '</span>'
        + '<span class="uos3-fail-why">' + gapRaw('失败原因 reason/error', 'failed_sessions 只有 id/status/request') + '</span>'
        + '</div>').join('') + '</div>'
      : emptyBox('没有非正常结束的会话', 'health_snapshot.failed_sessions 为空（这是接口的结果，不是本页隐藏）。', 'ok');

  const syncBlock = '<div class="uos3-sync">'
    + '<div class="uos3-sync-row"><b>上次成功同步 · University OS</b>'
    + (m.uosLastPull ? '<span>' + esc(shortTime(m.uosLastPull)) + '（' + esc(relTime(m.uosLastPull)) + '）</span>' : dim('未给出'))
    + '<span class="uos3-dim">字段：health_snapshot.sources[].last_pull 的最大值</span></div>'
    + '<div class="uos3-sync-row"><b>上次成功同步 · Cairn 连接器</b>'
    + (m.cairnLastSync ? '<span>' + esc(shortTime(m.cairnLastSync)) + '（' + esc(relTime(m.cairnLastSync)) + '）</span>' : dim('未给出'))
    + '<span class="uos3-dim">字段：/api/attention system.sources[].last_sync 的最大值</span></div>'
    + '<div class="uos3-sync-row"><b>状态重建 · University OS</b>'
    + (m.lastRebuilt ? '<span>' + esc(shortTime(m.lastRebuilt)) + '（' + esc(relTime(m.lastRebuilt)) + '）</span>' : dim('未给出'))
    + '<span class="uos3-dim">字段：freshness.last_rebuilt</span></div>'
    + '<div class="uos3-sync-row"><b>会话</b>'
    + '<span>最近 ' + (recent === null ? dim('未给出') : recent.length) + ' · 未结束 ' + (open === null ? dim('未给出') : open.length)
    + ' · 非正常结束 ' + (failed === null ? dim('未给出') : failed.length) + '</span>'
    + '<span class="uos3-dim">字段：health_snapshot.recent_sessions / open_sessions / failed_sessions</span></div>'
    + '</div>';

  const legend = '<div class="uos3-legend">'
    + '<span><i data-tone="ok"></i>新鲜：拿到了，且后端标记 fresh</span>'
    + '<span><i data-tone="warn"></i>过期：拿得到但是旧数据（≠ 没有新变化）</span>'
    + '<span><i data-tone="bad"></i>不可用：拿不到（≠ 没有内容）</span>'
    + '<span><i data-tone="unknown"></i>未知：从没同步过 / 状态字段缺失</span>'
    + '<span class="uos3-legend-note">“没有新内容”不是一种来源状态；来源状态只有这四种（后端字段）。</span>'
    + '</div>';

  const body = '<div class="uos3-src-summary">'
    + '<span>UOS 来源 <b>' + counts.total + '</b></span>'
    + '<span>正常 <b class="uos3-ok">' + counts.fresh.length + '</b></span>'
    + '<span>过期 <b class="uos3-warn">' + counts.stale.length + '</b></span>'
    + '<span>不可用 <b class="uos3-bad">' + counts.unavailable.length + '</b></span>'
    + '<span>状态未知 <b>' + counts.unknown.length + '</b></span>'
    + '<span class="uos3-dim">Cairn：' + (m.cairnCounts
      ? '正常 ' + (hasNum(m.cairnCounts.ok) ? m.cairnCounts.ok : '未给出')
        + ' · 过期 ' + (hasNum(m.cairnCounts.stale) ? m.cairnCounts.stale : '未给出')
        + ' · 不可用 ' + (hasNum(m.cairnCounts.down) ? m.cairnCounts.down : '未给出')
        + ' · 未知 ' + (hasNum(m.cairnCounts.unknown) ? m.cairnCounts.unknown : '未给出')
      : '未接入') + '</span>'
    + '</div>'
    + legend
    + runtimeBlock
    + (LOADING(v, 'health') || LOADING(v, 'attention') ? pendingBox('来源健康需要 health_snapshot + /api/attention') : '')
    + rows.join('')
    + '<div class="uos3-sub-h">同步失败 · health_snapshot.failed_sessions</div>'
    + failBlock
    + '<div class="uos3-sub-h">同步时间</div>'
    + syncBlock
    + note('权威：来源健康在 University OS（health_snapshot）；Cairn 连接器状态在 /api/attention.system。两套来源本页分开显示，不合并成“整体健康度”。');

  return section(SECTIONS[2], body,
    metaChips([chip('unknown', '权威 University OS'), chip('unknown', 'Cairn 连接器只读')]),
    'data-source-count="' + counts.total + '" data-conn-count="' + m.connSources.length + '"',
    'warm');
}

// ---------------------------------------------------------------------------
// 04 · 未决推断
// ---------------------------------------------------------------------------
function renderInferences(v, m) {
  if (LOADING(v, 'supervision') || LOADING(v, 'projects')) {
    return section(SECTIONS[3], pendingBox('未决推断需要 task_supervision + projects_overview'), chip('unknown', '读取中'));
  }
  const sup = m.sup;
  const rows = (sup && Array.isArray(sup.rows)) ? sup.rows : [];
  const unknownRows = rows.filter((r) => String(r.verdict || '').toUpperCase() === 'UNKNOWN');
  const verdictRows = m.byVerdict
    ? Object.entries(m.byVerdict).map(([k, n]) => '<span class="uos3-stat-chip">' + verdictStateChip(k) + ' <b>' + esc(String(n)) + '</b></span>').join('')
    : dim('by_verdict 未给出');

  const sampleRows = unknownRows.slice(0, 3).map((r) => '<div class="uos3-infer-row">'
    + '<div class="uos3-infer-main">'
    + '<span class="uos3-infer-title">' + esc(r.title || '') + '</span>'
    + verdictStateChip(r.verdict)
    + (r.has_contract === false ? gapRaw('完成条件 contract', 'has_contract=false') : (r.has_contract === true ? chip('confirmed', '有完成条件') : gapRaw('has_contract')))
    + '</div>'
    + '<div class="uos3-infer-why">后端 why：' + esc(r.why || '未给出') + '</div>'
    + '<div class="uos3-infer-basis">后端 basis：' + esc(Array.isArray(r.basis) && r.basis.length ? r.basis.join('；') : '未给出') + '</div>'
    + '<div class="uos3-infer-meta">' + (r.ref ? '<span class="uos3-code">' + esc(r.ref) + '</span>' : '')
    + (hasNum(r.evidence_hits) ? '<span>证据命中 ' + esc(String(r.evidence_hits)) + '</span>' : gapRaw('evidence_hits'))
    + (r.due_at ? '<span>截止 ' + esc(r.due_at) + '</span>' : '')
    + (r.confidence ? confChip(r.confidence) : gapChip('confidence'))
    + '</div></div>').join('');

  const projects = (m.pr && Array.isArray(m.pr.projects)) ? m.pr.projects : [];
  const projectLine = projects.length
    ? '<div class="uos3-dim">projects_overview 共 ' + projects.length + ' 个项目（逐条列出真实字段，不伪造百分比）：</div>'
      + projects.map((p) => '<div class="uos3-infer-project">· ' + esc(p.title || '未命名项目')
        + ' —— open=' + (p.tasks && hasNum(p.tasks.open) ? p.tasks.open : gapRaw('tasks.open'))
        + ' / done=' + (p.tasks && hasNum(p.tasks.done) ? p.tasks.done : gapRaw('tasks.done'))
        + '，last_update=' + (p.last_update ? esc(p.last_update) : gapRaw('last_update')) + '</div>').join('')
    : dim('项目列表未给出或为空');

  const unknowns = [];
  for (const p of [m.stWrap, m.hWrap]) for (const u of ((p && p.unknowns) || [])) unknowns.push(String(u));
  const unknownBlock = unknowns.length
    ? '<ul class="uos3-infer-unknown-list">' + unknowns.map((u) => '<li>' + esc(u) + '</li>').join('') + '</ul>'
    : '<div class="uos3-dim">University OS 的 unknowns 为空 —— 这是“没有报告未知项”，<b>不等于“全都知道”</b>。</div>';

  const conflicts = (m.h && Array.isArray(m.h.unresolved_conflicts)) ? m.h.unresolved_conflicts : null;
  const conflictBlock = conflicts === null
    ? gapRaw('unresolved_conflicts')
    : conflicts.length
      ? conflicts.map((c) => '<div class="uos3-dim">· ' + esc(typeof c === 'string' ? c : (c.text || c.content || JSON.stringify(c))) + '</div>').join('')
      : '<div class="uos3-dim">unresolved_conflicts 为空（没有未裁决冲突）。</div>';

  const pendingPerms = (m.h && Array.isArray(m.h.pending_permissions)) ? m.h.pending_permissions : null;
  const permsBlock = pendingPerms === null
    ? gapRaw('pending_permissions')
    : pendingPerms.length
      ? pendingPerms.map((p) => '<div class="uos3-dim">· ' + esc(p.title || p.action || p.tool || '有一个动作等你批准') + '</div>').join('')
      : '<div class="uos3-dim">University OS 权限队列为空（没有等你批准的动作）—— 这不代表 Cairn 收件箱里没有等你确认的信息。</div>';

  const body = '<div class="uos3-stats">'
    + '<span>检查任务 <b>' + (m.checked === null ? dim('未给出') : m.checked) + '</b></span>'
    + '<span>缺完成条件 <b>' + (m.needsContract === null ? dim('未给出') : m.needsContract) + '</b></span>'
    + '<span>UNKNOWN <b>' + (m.unknownVerdict === null ? dim('未给出') : m.unknownVerdict) + '</b></span>'
    + '<span class="uos3-stat-label">后端 by_verdict：</span>' + verdictRows
    + '</div>'
    + (v.projects && v.projects.ok === false
      ? '<div class="dl3-empty" data-tone="bad"><b>项目视图读取失败</b><div>'
        + esc(v.projects.error || '未给出错误') + '</div>' + retryViewButton('projects', 'projects_overview') + '</div>'
      : '')
    + '<div class="uos3-infer-grid">'
    + '<div class="uos3-block"><h4 class="uos3-h4">未决推断的样本（不是待办清单）</h4>'
    + '<div class="uos3-dim">只展示前 ' + unknownRows.slice(0, 3).length + ' 条 UNKNOWN，用来说明“为什么 UNKNOWN”；完整判据在 University OS。</div>'
    + (sampleRows || emptyBox('没有 UNKNOWN 行', 'task_supervision.rows 为空或全部不是 UNKNOWN。'))
    + '</div>'
    + '<div class="uos3-block"><h4 class="uos3-h4">项目进度（不可计算）</h4>'
    + '<div class="uos3-infer-project">' + projectLine + '</div>'
    + '<div class="uos3-dim">任务没有关联到项目 + last_update 为空 ⇒ 0/0 不是 0%，是本页拒绝伪造百分比。</div>'
    + '</div>'
    + '<div class="uos3-block"><h4 class="uos3-h4">University OS 报告的 unknowns</h4>' + unknownBlock + '</div>'
    + '<div class="uos3-block"><h4 class="uos3-h4">未裁决冲突</h4>' + conflictBlock + '</div>'
    + '<div class="uos3-block"><h4 class="uos3-h4">权限队列（UOS）</h4>' + permsBlock + '</div>'
    + '</div>'
    + note('未决推断的纪律：后端 verdict=UNKNOWN 就显示 UNKNOWN；不把“缺完成条件”翻译成“未完成”，也不把空数组翻译成“没有问题”。');

  return section(SECTIONS[3], body,
    metaChips([chip('unknown', '权威 University OS'), chip('inferred', '推断/判据由后台给出')]),
    'data-unknown-verdicts="' + (m.unknownVerdict === null ? '' : m.unknownVerdict) + '" data-checked="' + (m.checked === null ? '' : m.checked) + '"',
    'calm');
}

// ---------------------------------------------------------------------------
// 05 · 系统最近做了什么、为什么
// ---------------------------------------------------------------------------
const ACTION_FIELDS = [
  ['action_id', '每次动作的唯一 ID（现在只有 session id，不是动作 id）'],
  ['actor', '谁做的：哪个 agent / workflow / 适配器'],
  ['action_type', '动作类型（同步/写入/合并/重试…）'],
  ['target_ref', '作用对象（任务/来源/文件）'],
  ['reason / rationale', '为什么做这一步（本页最缺的字段）'],
  ['trigger', '触发方式：定时 / 手动 / 事件'],
  ['started_at / finished_at', '起止时间（现在只有 started_at）'],
  ['outcome / status', '结果与影响（现在只有 done/failed）'],
  ['evidence_refs', '支撑这次动作的证据'],
  ['receipt_ref', '执行回执（ExecutionReceipt；Cairn 侧目前没有接收方）'],
  ['retry_count / last_error', '重试次数与最后一次错误（失败会话现在没有原因）'],
];

function renderActions(v, m) {
  if (LOADING(v, 'health')) {
    return section(SECTIONS[4], pendingBox('系统动作需要 health_snapshot（sessions / events）'), chip('unknown', '读取中'));
  }
  const h = m.h;
  const events = h && h.events ? h.events : null;
  const byType = events && events.by_type ? events.by_type : null;
  const topTypes = byType
    ? Object.entries(byType).sort((a, b) => Number(b[1]) - Number(a[1])).slice(0, 8)
    : [];
  const eventsBlock = events
    ? '<div class="uos3-stats">'
      + '<span>事件总数 <b>' + (hasNum(events.count) ? events.count : dim('未给出')) + '</b></span>'
      + '<span>最早 <b>' + (events.first ? esc(shortTime(events.first)) : dim('未给出')) + '</b></span>'
      + '<span>最近 <b>' + (events.last ? esc(shortTime(events.last)) + '（' + esc(relTime(events.last)) + '）' : dim('未给出')) + '</b></span>'
      + '</div>'
      + (topTypes.length
        ? '<div class="uos3-stat-chips"><span class="uos3-stat-label">按类型（后端 by_type，前 8）：</span>'
          + topTypes.map(([k, n]) => '<span class="uos3-stat-chip">' + esc(k) + ' <b>' + esc(String(n)) + '</b></span>').join('') + '</div>'
          + '<div class="uos3-dim">按次数的前 8 类；完整分布见 health_snapshot.events.by_type。本页不评价好坏。</div>'
        : dim('by_type 未给出'))
    : unavailableBox('系统事件不可用', 'health_snapshot.events 缺失');

  const sessionRow = (s, tone) => '<div class="uos3-session-row">'
    + '<span class="uos3-state" data-tone="' + esc(tone) + '">' + esc(s.status || (tone === 'bad' ? 'failed' : 'done')) + '</span>'
    + '<span class="uos3-session-agent">' + esc(s.agent || 'agent 未给出') + '</span>'
    + '<span class="uos3-session-request">' + esc(s.request || '请求未给出') + '</span>'
    + '<span class="uos3-session-time">' + timeCell(s.started_at) + '</span>'
    + '<span class="uos3-session-why">' + gapRaw('reason', '动作/会话没有 reason 字段') + '</span>'
    + '</div>';

  const recent = (h && Array.isArray(h.recent_sessions)) ? h.recent_sessions : null;
  const failed = (h && Array.isArray(h.failed_sessions)) ? h.failed_sessions : null;
  const open = (h && Array.isArray(h.open_sessions)) ? h.open_sessions : null;

  const sessionsBlock = (recent === null && failed === null)
    ? '<div class="uos3-dim">会话字段未给出（recent_sessions / failed_sessions 缺失）。</div>'
    : '<div class="uos3-session-list">'
      + (recent || []).slice(0, 6).map((s) => sessionRow(s, 'ok')).join('')
      + (failed || []).map((s) => sessionRow(s, 'bad')).join('')
      + (open || []).map((s) => sessionRow(s, 'warn')).join('')
      + '</div>'
      + '<div class="uos3-dim">最近 ' + (recent === null ? dim('未给出') : recent.length)
      + ' 个会话 · 未结束 ' + (open === null ? dim('未给出') : open.length)
      + ' · 非正常结束 ' + (failed === null ? dim('未给出') : failed.length) + '（health_snapshot）</div>';

  const missingFields = ACTION_FIELDS.map(([k, why]) => '<div class="uos3-gap-row">' + gapRaw(k, why) + '<span>' + esc(why) + '</span></div>').join('');

  const body = '<div class="uos3-block"><h4 class="uos3-h4">系统事件（数量，不是“做过什么”的语义）</h4>' + eventsBlock + '</div>'
    + '<div class="uos3-block"><h4 class="uos3-h4">最近会话（University OS 自己报告的 agent / workflow）</h4>' + sessionsBlock + '</div>'
    + '<div class="uos3-block uos3-why-gap"><h4 class="uos3-h4">为什么做这些动作？—— 未接入</h4>'
    + '<div class="uos3-dim">现有 health_snapshot 只给出 <b>id / status / request / started_at</b>（failed_sessions 连 started_at 都没有）。'
    + '它能回答“跑过什么”，<b>不能</b>回答“为什么跑、依据什么、影响了什么”。本页不编造理由。</div>'
    + '<div class="uos3-gap-list">' + missingFields + '</div>'
    + '</div>'
    + note('系统动作的权威在 University OS 审计 / 会话；本页只读。回执（ExecutionReceipt）在 Cairn 侧目前没有接收方，所以这里也不显示“已执行”的假回执。');

  return section(SECTIONS[4], body,
    metaChips([chip('unknown', '权威 University OS'), chip('unknown', '只读')]),
    'data-event-count="' + (events && hasNum(events.count) ? events.count : '') + '" data-action-gaps="' + ACTION_FIELDS.length + '"',
    'calm');
}

// ---------------------------------------------------------------------------
// 06 · 入口（TODAY 只留入口，不重复逐条任务）
// ---------------------------------------------------------------------------
function renderEntry(v, m) {
  return '<section class="dl2-sec uos3-sec uos3-entry-sec" id="uos-sec-entry" data-accent="calm">'
    + '<div class="dl2-sec-h"><span class="dl2-kicker">06 / ENTRY</span><h2 class="dl2-h2">去别的页看细节</h2>'
    + '<span class="dl2-sec-meta">' + chip('unknown', '本页不重复 TODAY') + '</span></div>'
    + '<div class="uos3-entry">'
    + '<div class="uos3-entry-today"><b>TODAY · 今天怎么安排</b>'
    + '<span class="uos3-dim">今天的时间轴、日程块、冲突都在 Cairn 日程页（本页不复制，也不列任务）。</span></div>'
    + '<div class="uos3-entry-actions">'
    + '<button class="btn small" data-nav="calendar">打开 Cairn 日程</button>'
    + '<button class="btn small" data-nav="tasks">去任务页核对</button>'
    + '<button class="btn small" data-nav="recommend-notifications">去收件箱页</button>'
    + '</div>'
    + '</div>'
    + '<div class="uos3-note">权威边界：<b>University OS</b> 回答“我现在处于什么状态”（快照/判据/证据/来源健康）；'
    + '<b>Cairn</b> 回答“外部世界发生了什么”（任务/日程/通知）。本页只读，不替你做决定。'
    + '状态标签全部来自后端权威字段；<b>UNKNOWN 不写成 0 / false / “没有”</b>。</div>'
    + '</section>';
}

// ---------------------------------------------------------------------------
// 组装 / 挂载
// ---------------------------------------------------------------------------
function renderPage(v) {
  let m, js;
  try {
    m = metaOf(v);
    js = buildJudgments(v, m);
  } catch (e) {
    return renderFatal(e, '读取到的数据在计算状态判断时出错');
  }
  const allFailed = VIEW_DEFS.every((d) => FAILED(v, d.key)) && FAILED(v, 'attention');
  if (allFailed) {
    return '<div id="uos-root" class="dl3 uos3" data-uos-state="UNKNOWN" data-uos-all-failed="1">'
      + '<div class="uos3-head"><div class="uos3-head-main"><div class="dl2-kicker">UNIVERSITY OS · SYSTEM / L3</div>'
      + '<h1 class="uos3-h1">状态：UNKNOWN —— 所有只读视图都失败了</h1>'
      + '<p class="uos3-lead">这不是“没有状态”，而是<b>取不到状态</b>。下面是每个视图的真实错误，可重试。</p></div>'
      + '<div class="uos3-head-actions"><button class="btn small" data-uos-retry>重新读取</button></div></div>'
      + '<div class="uos3-fatal-body">' + VIEW_DEFS.map((d) => unavailableBox(d.label + ' · ' + d.what, v[d.key] && v[d.key].error)).join('')
      + unavailableBox('GET /api/attention', v.attention && v.attention.error) + '</div></div>';
  }
  const root = '<div id="uos-root" class="dl3 uos3" data-uos-state="' + esc(m.freshState || 'UNKNOWN') + '"'
    + ' data-uos-stale-sources="' + (m.staleSources ? m.staleSources.length : '') + '"'
    + ' data-uos-unavailable-sources="' + (m.unavailableSources ? m.unavailableSources.length : '') + '"'
    + ' data-uos-unknown-verdicts="' + (m.unknownVerdict === null ? '' : m.unknownVerdict) + '"'
    + ' data-uos-checked="' + (m.checked === null ? '' : m.checked) + '"'
    + ' data-uos-contract-gaps="' + (js.reduce((n, j) => n + j.missing.length, 0)) + '"'
    + ' data-uos-readonly="1">'
    + renderHeader(v, m, js)
    + renderState(v, m, js)
    + renderEvidence(v, m, js)
    + renderSources(v, m)
    + renderInferences(v, m)
    + renderActions(v, m)
    + renderEntry(v, m)
    + '</div>';
  return root;
}

function renderFatal(e, hint) {
  return '<div id="uos-root" class="dl3 uos3" data-uos-fatal="1">'
    + '<div class="uos3-head"><div class="uos3-head-main"><div class="dl2-kicker">UNIVERSITY OS · SYSTEM / L3</div>'
    + '<h1 class="uos3-h1">本页渲染失败（前端错误）</h1>'
    + '<p class="uos3-lead">' + esc(hint || '') + '：' + esc(String((e && e.message) || e)) + '</p>'
    + '<p class="uos3-dim">数据可能已经读到，但渲染时出错。点“重新读取”会重新取数；如果反复失败，把这条错误告诉维护者。本页没有写任何数据。</p>'
    + '</div><div class="uos3-head-actions"><button class="btn small" data-uos-retry>重新读取</button></div></div></div>';
}

function freshLoadState() {
  const v = { attention: { loading: true } };
  for (const d of VIEW_DEFS) v[d.key] = { loading: true };
  return v;
}

function renderLoading(v, elapsedMs) {
  const rows = VIEW_DEFS.map((d) => {
    const r = v[d.key] || { loading: true };
    const st = r.loading ? 'loading' : r.ok ? 'ok' : 'fail';
    const detail = r.loading ? '读取中…' : r.ok ? '完成 · ' + ((r.ms || 0) / 1000).toFixed(1) + 's' : '失败 · ' + (r.error || '未知错误');
    return '<div class="uos3-load-row" data-s="' + st + '"><span class="uos3-load-name">' + esc(d.label) + '<i>' + esc(d.what) + '</i></span>'
      + '<span class="uos3-load-detail">' + esc(detail) + '</span></div>';
  }).join('');
  const ra = v.attention || { loading: true };
  const rst = ra.loading ? 'loading' : ra.ok ? 'ok' : 'fail';
  const rdetail = ra.loading ? '读取中…' : ra.ok ? '完成 · ' + ((ra.ms || 0) / 1000).toFixed(1) + 's' : '失败 · ' + (ra.error || '未知错误');
  return '<div id="uos-root" class="dl3 uos3" data-uos-loading="1">'
    + '<div class="uos3-head"><div class="uos3-head-main">'
    + '<div class="dl2-kicker">UNIVERSITY OS · SYSTEM / L3</div>'
    + '<h1 class="uos3-h1">正在读取 University OS 的状态…</h1>'
    + '<p class="uos3-lead">真实只读调用（5 个 UOS 视图 + /api/attention；UOS 侧排队时约 8–18s）。已经等待 <b data-uos-elapsed>' + Math.round(elapsedMs / 1000) + '</b> 秒；单视图超时 30 秒，不会无限转圈。</p>'
    + '<p class="uos3-slow" data-uos-slow' + (elapsedMs > SLOW_MS ? '' : ' hidden') + '>读取较慢：University OS 对并发视图是排队的（实测 2–15s）。可以继续等，或点“重新读取”。</p>'
    + '</div><div class="uos3-head-actions">' + chip('unknown', '只读') + '<button class="btn small" data-uos-retry>重新读取</button></div></div>'
    + '<div class="uos3-load">'
    + '<div class="uos3-load-head">每个视图独立失败、独立重试；错误与耗时会留在页面上。</div>'
    + rows
    + '<div class="uos3-load-row" data-s="' + rst + '"><span class="uos3-load-name">GET /api/attention<i>注意力投影</i></span>'
    + '<span class="uos3-load-detail">' + esc(rdetail) + '</span></div>'
    + '</div>'
    + '<div class="uos3-load-foot">' + dim('本页不写任何数据；「正在读取」是真实调用，不是占位。失败后会显示具体错误 + 重试按钮。') + '</div>'
    + '</div>';
}

export async function mount(el, ctx) {
  const callApi = (ctx && typeof ctx.api === 'function')
    ? ctx.api
    : async (method, path, body) => {
      const opts = { method, headers: {} };
      if (body) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
      const res = await fetch(path, opts);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || ('HTTP ' + res.status));
      return data;
    };
  const nav = (tab) => {
    try {
      if (ctx && typeof ctx.nav === 'function') ctx.nav(tab);
      else if (typeof globalThis.switchTab === 'function') globalThis.switchTab(tab);
    } catch { /* 导航失败不影响本页 */ }
  };

  let alive = true;
  let runToken = 0;
  let timer = null;
  let v = freshLoadState();

  const bind = () => {
    el.querySelectorAll('[data-nav]').forEach((btn) => {
      btn.onclick = () => nav(btn.getAttribute('data-nav'));
    });
    el.querySelectorAll('[data-uos-retry]').forEach((btn) => {
      btn.onclick = () => { start(); };
    });
    el.querySelectorAll('[data-uos-runtime-recover]').forEach((btn) => {
      btn.onclick = async () => {
        if (btn.disabled) return;
        btn.disabled = true;
        const noteEl = el.querySelector('#uos-runtime-recover-status');
        if (noteEl) noteEl.textContent = '已提交恢复请求，等待后台接受…';
        try {
          const r = await callApi('POST', '/api/capabilities/invoke', {
            id: RECOVERY_CAPABILITY_ID,
            input: { workflow_ref: 'world_observation_loop' },
          });
          if (!r || r.ok === false || (r.output && r.output.ok === false)) {
            throw new Error((r && (r.error || (r.output || {}).error)) || '恢复请求未被接受');
          }
          if (noteEl) noteEl.textContent = '恢复已接受；正在刷新运行状态…';
          if (ctx && typeof ctx.toast === 'function') ctx.toast('世界观察恢复已接受', 'green');
          setTimeout(() => start(), 600);
        } catch (e) {
          btn.disabled = false;
          if (noteEl) noteEl.textContent = '恢复失败：' + String((e && e.message) || e);
          if (ctx && typeof ctx.toast === 'function') {
            ctx.toast('恢复请求失败：' + String((e && e.message) || e), 'red');
          }
        }
      };
    });
    el.querySelectorAll('[data-uos-retry-view]').forEach((btn) => {
      btn.onclick = async () => {
        if (btn.disabled) return;
        btn.disabled = true;
        const key = btn.getAttribute('data-uos-retry-view');
        const def = VIEW_DEFS.find((x) => x.key === key);
        if (!def) return;
        v[key] = { loading: true };
        paint();
        const result = await loadView(callApi, def.label);
        v[key] = result;
        paint();
      };
    });
  };

  const applyAttrs = (m) => {
    try {
      el.setAttribute('data-generated-local', new Date().toISOString());
      el.setAttribute('data-uos-sections', SECTIONS.map((s) => s.id).join(','));
      const pendingCount = VIEW_DEFS.filter((d) => LOADING(v, d.key)).length + (LOADING(v, 'attention') ? 1 : 0);
      // 属性写到真正渲染出来的 #uos-root 上（验收/截图脚本读它判断“是否全部 settle”），
      // 同时保留在模块容器上，便于 app.js 侧排查。
      const root = el.querySelector('#uos-root') || el;
      for (const host of root === el ? [el] : [root, el]) {
        host.setAttribute('data-uos-pending', String(pendingCount));
        host.setAttribute('data-uos-complete', pendingCount === 0 ? '1' : '0');
      }
      if (m) {
        el.setAttribute('data-uos-state', m.freshState || 'UNKNOWN');
        el.setAttribute('data-uos-unknown-verdicts', m.unknownVerdict === null ? '' : String(m.unknownVerdict));
        el.setAttribute('data-uos-checked', m.checked === null ? '' : String(m.checked));
      }
    } catch { /* 属性只为验收/排查，不影响显示 */ }
  };

  const paint = () => {
    if (!alive) return;
    let m = null;
    try {
      m = metaOf(v);
      el.innerHTML = renderPage(v);
      bind();
      applyAttrs(m);
    } catch (e) {
      el.innerHTML = renderFatal(e, '渲染时出错');
      bind();
      applyAttrs(null);
    }
  };

  async function start() {
    runToken += 1;
    const token = runToken;
    if (timer) { clearInterval(timer); timer = null; }
    v = freshLoadState();
    const t0 = Date.now();
    el.innerHTML = renderLoading(v, 0);
    bind();
    applyAttrs(null);

    timer = setInterval(() => {
      if (!alive || token !== runToken) return;
      const secs = Math.round((Date.now() - t0) / 1000);
      el.querySelectorAll('[data-uos-elapsed]').forEach((n) => { n.textContent = String(secs); });
      const slow = el.querySelector('[data-uos-slow]');
      if (slow && Date.now() - t0 > SLOW_MS) slow.hidden = false;
    }, 1000);

    const pending = viewLoaders(callApi);
    await Promise.all(Object.keys(pending).map((key) => pending[key].then((res) => {
      if (!alive || token !== runToken) return;
      v[key] = res;
      if (key === 'status' || key === 'health') paint();
      else paint();
    }).catch((e) => {
      if (!alive || token !== runToken) return;
      v[key] = { ok: false, error: String((e && e.message) || e), ms: Date.now() - t0 };
      paint();
    })));
    if (!alive || token !== runToken) return;
    if (timer) { clearInterval(timer); timer = null; }
    paint();
  }

  el.setAttribute('data-uos-l3', '1');
  await start();
  return { rerender: start };
}
