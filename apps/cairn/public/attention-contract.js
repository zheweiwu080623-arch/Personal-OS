// attention-contract.js —— Display Layer 3 共享的 attention.v1 字段读取与缺口标注
//
// 为什么需要它：
//   L3 的首页/收件箱/University OS 都要读同一份 /api/attention。后端（另一个 Goal）目前
//   还没提供 canonical_item_id / related_task_ref / source_refs / evidence_refs / dedup_reason /
//   action_required / why_now / next_action / confidence / last_changed_at 等可选字段。
//   前端唯一正确的做法是：**能读到就展示，读不到就写“未接入”，绝不猜、绝不当 0/false**。
//   这里集中这份判定，避免三个页面各写一套（也避免有人顺手“补一个默认值”）。
//
// 边界：只读 /api/attention；不排序、不重算、不建第二套生命周期。
(function () {
  const FIELDS = [
    { key: 'canonical_item_id', label: '统一事项 ID', why: '把同一事项的通知/任务/证据归并到一个主对象' },
    { key: 'related_task_ref', label: '关联任务', why: '收件箱条目展开时指向现有 canonical task' },
    { key: 'source_refs', label: '来源引用', why: '列出这条事项汇总了哪些来源（Canvas 通知/任务/文件…）' },
    { key: 'evidence_refs', label: '证据引用', why: '展示支撑判断的证据条目而不是只给一句结论' },
    { key: 'dedup_reason', label: '去重依据', why: '说明为什么这些条目被归并（可审计，避免标题相似就合并）' },
    { key: 'action_required', label: '需动作', why: '明确这条是“要你做”还是“只是告知”' },
    { key: 'why_now', label: '为什么现在', why: '后端给出的时效/后果判据（前端不自造）' },
    { key: 'next_action', label: '下一步', why: '可直接执行的下一步描述' },
    { key: 'confidence', label: '置信度', why: '归并/推断的可信程度' },
    { key: 'last_changed_at', label: '最近变化', why: '来源侧最后一次真实变化时间' },
  ];
  const FIELD_MAP = Object.fromEntries(FIELDS.map((f) => [f.key, f]));

  const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (m) => ESC[m]);

  const isPresent = (v) => {
    if (v === undefined || v === null) return false;
    if (Array.isArray(v)) return v.length > 0;
    if (typeof v === 'string') return v.trim() !== '';
    if (typeof v === 'number') return Number.isFinite(v);
    return true;
  };

  function stateOf(item, field) {
    if (!item || typeof item !== 'object') return { state: 'missing' };
    if (!Object.prototype.hasOwnProperty.call(item, field)) return { state: 'missing' };
    const value = item[field];
    return isPresent(value) ? { state: 'present', value: value } : { state: 'missing' };
  }

  function missingFields(item) {
    return FIELDS.filter((f) => stateOf(item, f.key).state !== 'present');
  }

  function gapChip(field, extra) {
    const f = FIELD_MAP[field] || { label: field, why: '' };
    const title = f.why ? f.label + '：' + f.why : f.label;
    return '<span class="dl3-gap" data-missing="1" title="' + esc(title) + '">未接入 · ' + esc(f.label) + '</span>'
      + (extra ? '<span class="dl3-muted">' + esc(extra) + '</span>' : '');
  }

  /** 有值就返回 value，没有就返回缺口 chip 的 HTML（调用方保证 safe）。 */
  function valueOrGap(item, field, render) {
    const st = stateOf(item, field);
    if (st.state === 'present') return render ? render(st.value) : esc(st.value);
    return gapChip(field);
  }

  function relTime(ms, nowMs) {
    if (!ms) return '';
    const n = Number(ms);
    if (!Number.isFinite(n) || n <= 0) return '';
    const diff = (nowMs || Date.now()) - n;
    if (diff < 0) {
      const m = Math.round(-diff / 60000);
      if (m < 60) return m + ' 分钟后';
      const h = Math.round(m / 60);
      if (h < 24) return h + ' 小时后';
      return Math.round(h / 24) + ' 天后';
    }
    const m = Math.round(diff / 60000);
    if (m < 1) return '刚刚';
    if (m < 60) return m + ' 分钟前';
    const h = Math.round(m / 60);
    if (h < 24) return h + ' 小时前';
    return Math.round(h / 24) + ' 天前';
  }

  function absTime(value) {
    if (!value) return '时间未知';
    const d = new Date(value);
    if (Number.isNaN(d.getTime())) return String(value);
    const p = (n) => String(n).padStart(2, '0');
    return (d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
  }

  /** 来源状态：ok / stale / down / error / unknown（后端 system.sources[].state）。 */
  const SOURCE_STATE = {
    ok: { label: '正常', tone: 'ok' },
    stale: { label: '过期', tone: 'warn' },
    down: { label: '不可用', tone: 'bad' },
    error: { label: '错误', tone: 'bad' },
    unknown: { label: '未知/未同步', tone: 'unknown' },
  };
  function sourceState(state) {
    return SOURCE_STATE[String(state || 'unknown')] || SOURCE_STATE.unknown;
  }

  function sourceAge(ageHours) {
    const n = Number(ageHours);
    if (!Number.isFinite(n)) return '从未同步';
    if (n < 1) return '不到 1 小时前';
    if (n < 24) return Math.round(n) + ' 小时前';
    return (n / 24).toFixed(1) + ' 天前';
  }

  const KIND_LABEL = {
    task: '任务', notification: '通知', event: '日程', course: '课程',
    conflict: '冲突', approval: '待确认', undated: '无日期事项',
  };

  async function getAttention(opts) {
    const o = opts || {};
    const timeoutMs = Number(o.timeoutMs) || 8000;
    const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const timer = ctrl ? setTimeout(() => ctrl.abort(), timeoutMs) : null;
    try {
      const res = await fetch('/api/attention', { cache: 'no-store', signal: ctrl ? ctrl.signal : undefined });
      const text = await res.text();
      if (!res.ok) {
        const err = new Error('HTTP ' + res.status);
        err.status = res.status;
        throw err;
      }
      const data = JSON.parse(text);
      data.__httpMs = null;
      return data;
    } finally {
      if (timer) clearTimeout(timer);
    }
  }

  /** 组合一行的“字段状态”摘要，给任务详情/收件箱条目复用。 */
  function contractSummary(item) {
    const present = [];
    const missing = [];
    for (const f of FIELDS) {
      (stateOf(item, f.key).state === 'present' ? present : missing).push(f);
    }
    return { present: present, missing: missing };
  }

  window.CairnAttention3 = {
    SCHEMA: 'attention.v1',
    FIELDS: FIELDS,
    FIELD_MAP: FIELD_MAP,
    isPresent: isPresent,
    stateOf: stateOf,
    missingFields: missingFields,
    gapChip: gapChip,
    valueOrGap: valueOrGap,
    contractSummary: contractSummary,
    relTime: relTime,
    absTime: absTime,
    sourceState: sourceState,
    sourceAge: sourceAge,
    KIND_LABEL: KIND_LABEL,
    esc: esc,
    getAttention: getAttention,
  };
})();
