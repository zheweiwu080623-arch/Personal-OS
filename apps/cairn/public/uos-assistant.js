// 「Personal OS 助理对话」—— 挂在 Cairn 真实前端上的常驻面板（Sprint §三·B）
//
// 为什么新开一个脚本，而不是改 modules/university-os/view.js：
//   2026-10-13 实测发现 **index.html 只加载 schedule-input / app / dashboard-cards / vm-bridge
//   四个脚本，谁都不引用 modules/*/view.js** —— 也就是说模块目录里的视图**不会被浏览器加载**。
//   所以"显示层没变化"不是缓存问题，是改错了文件。这里挂在真正会执行的地方。
//
// 数据通道（只读、白名单）：POST /api/capabilities/invoke { id:'uos.read', input:{ view:'ask', message } }
(() => {
  const CAPABILITY_ID = 'uos.read';
  const PANEL_ID = 'uos-assistant-panel';
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (m) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[m]));
  let conversationId = '';
  let mounted = false;

  function card() {
    const el = document.createElement('div');
    el.id = PANEL_ID;
    el.innerHTML = `
      <div class="uos-head">
        <b>🪶 助理对话</b>
        <span class="uos-status" id="uos-assist-status">只读 · 不改任务/日历</span>
        <button id="uos-assist-fold" title="收起/展开">–</button>
      </div>
      <div class="uos-body" id="uos-assist-body">
        <form id="uos-assist-form">
          <input id="uos-assist-input" type="text"
                 placeholder="问点你真关心的，例如：今天最值得做的三件事？" />
          <button id="uos-assist-send" type="submit">问</button>
        </form>
        <div class="uos-out dim" id="uos-assist-out">
          还没对话。提交后会显示：<b>回答 · 来源 · 证据 id · 用的哪个 Runtime</b>。
        </div>
      </div>`;
    return el;
  }

  function style() {
    const css = document.createElement('style');
    css.textContent = `
      #${PANEL_ID}{position:fixed;right:16px;bottom:16px;width:min(420px,92vw);z-index:9999;
        background:var(--card,#1b1b1f);color:inherit;border:1px solid rgba(128,128,128,.35);
        border-radius:12px;box-shadow:0 8px 30px rgba(0,0,0,.35);font-size:13px;
        backdrop-filter:blur(6px)}
      #${PANEL_ID} .uos-head{display:flex;align-items:center;gap:8px;padding:8px 10px;
        border-bottom:1px solid rgba(128,128,128,.25)}
      #${PANEL_ID} .uos-head .uos-status{opacity:.65;font-size:12px;flex:1}
      #${PANEL_ID} #uos-assist-fold{cursor:pointer;background:transparent;border:0;color:inherit;
        font-size:16px;line-height:1}
      #${PANEL_ID} .uos-body{padding:10px}
      #${PANEL_ID} form{display:flex;gap:6px;margin-bottom:8px}
      #${PANEL_ID} input{flex:1;padding:6px 8px;border-radius:8px;
        border:1px solid rgba(128,128,128,.4);background:rgba(0,0,0,.15);color:inherit}
      #${PANEL_ID} button[type=submit]{padding:6px 12px;border-radius:8px;cursor:pointer}
      #${PANEL_ID} .uos-out{max-height:38vh;overflow:auto;white-space:pre-wrap;line-height:1.5}
      #${PANEL_ID} .uos-out .badge{font-weight:600}
      #${PANEL_ID}.folded .uos-body{display:none}`;
    document.head.appendChild(css);
  }

  function renderAnswer(d) {
    const badge = d.status === 'ok' ? `✅ 模型回答（${esc(d.agent_runtime)}）`
      : d.status === 'deterministic' ? '⚙️ 规则摘要（非模型输出）'
      : '❌ Runtime 未连接';
    const out = [`<div class="badge">${badge}　<span style="opacity:.6">turn ${esc(d.turn_id)}</span></div>`];
    if (d.answer) out.push(`<div style="margin-top:6px">${esc(d.answer)}</div>`);
    if (d.error) out.push(`<div style="margin-top:6px;opacity:.75">${esc(d.error)}</div>`);
    if (d.fallback && d.fallback.answer) {
      out.push('<div style="margin-top:6px;opacity:.75">Runtime 不可用，下面是规则摘要'
        + '（不当成模型回答）：</div>'
        + `<div style="opacity:.75">${esc(d.fallback.answer)}</div>`);
    }
    out.push(`<div style="margin-top:6px;opacity:.65">来源：`
      + `${esc((d.relevant_sources || []).join('、') || '（无）')}　证据：`
      + `${esc((d.evidence_ids || []).join('、') || '（无）')}`
      + `　耗时 ${esc(String(d.duration_ms ?? ''))}ms</div>`);
    if (d.unknowns && d.unknowns.length) {
      out.push(`<div style="opacity:.65">未知：${esc(d.unknowns.join('；'))}</div>`);
    }
    return out.join('');
  }

  function mount() {
    if (mounted || document.getElementById(PANEL_ID)) return;
    mounted = true;
    style();
    const el = card();
    document.body.appendChild(el);
    const form = el.querySelector('#uos-assist-form');
    const input = el.querySelector('#uos-assist-input');
    const send = el.querySelector('#uos-assist-send');
    const out = el.querySelector('#uos-assist-out');
    const status = el.querySelector('#uos-assist-status');
    // Display Layer 2.0（2026-10-21）：默认收起。它是"想用的时候能用"的工具，
    // 不是常驻注意力对象——开着会一直压在任务列表右下角（用户截图反馈过）。
    const FOLD_KEY = 'planner-assistant-folded';
    try { if (localStorage.getItem(FOLD_KEY) !== '0') el.classList.add('folded'); } catch { el.classList.add('folded'); }
    el.querySelector('#uos-assist-fold').onclick = () => {
      el.classList.toggle('folded');
      try { localStorage.setItem(FOLD_KEY, el.classList.contains('folded') ? '1' : '0'); } catch { /* 忽略 */ }
    };

    form.onsubmit = async (ev) => {
      ev.preventDefault();
      const message = String(input.value || '').trim();
      if (!message) return;
      send.disabled = true;
      status.textContent = '正在等 Agent…';
      out.innerHTML = '<div style="opacity:.7">正在读你的任务与目标，再交给 Agent'
        + '（真实模型调用，通常十几到几十秒）…</div>';
      try {
        const resp = await fetch('/api/capabilities/invoke', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ id: CAPABILITY_ID,
            input: { view: 'ask', message, conversation_id: conversationId } }),
        });
        const raw = await resp.json();
        const d = (raw && raw.output) || raw || {};
        if (d.conversation_id) conversationId = d.conversation_id;
        if (!d || !d.status) {
          out.innerHTML = '<div>⚠️ 返回结构不对（没有 status）—— 看 Cairn 日志。</div>';
        } else {
          out.innerHTML = renderAnswer(d);
        }
        status.textContent = d.status === 'ok' ? '只读 · 上次是模型回答'
          : d.status === 'deterministic' ? '只读 · 上次是规则摘要' : '只读 · Runtime 未连接';
      } catch (err) {
        out.innerHTML = `<div>⚠️ 请求失败：${esc(String(err))}`
          + '（University OS 不可用时，Cairn 其余功能不受影响）</div>';
        status.textContent = '只读 · 请求失败';
      } finally {
        send.disabled = false;
      }
    };
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', mount);
  } else {
    mount();
  }
  // 暴露出来方便在控制台里手动打开/收起来（验收时用得上）
  window.__uosAssistant = { mount, panelId: PANEL_ID };

  // ---- 结论层：取数一次，先发布给「今日优先」；没有带子时才退回原浮动面板 ----
  const CONCL_ID = 'uos-conclusion';
  let conclusionLoaded = false;
  let conclusionPayload = null;

  function conclStyle() {
    if (document.getElementById(CONCL_ID + '-style')) return;
    const css = document.createElement('style');
    css.id = CONCL_ID + '-style';
    css.textContent = `
      #${CONCL_ID}{position:fixed;left:50%;transform:translateX(-50%);top:10px;z-index:9998;
        width:min(760px,94vw);background:var(--card,#1b1b1f);border:1px solid rgba(128,128,128,.35);
        border-radius:12px;box-shadow:0 8px 30px rgba(0,0,0,.35);font-size:13px;padding:10px 12px}
      #${CONCL_ID} .c-head{display:flex;align-items:center;gap:8px;font-weight:600}
      #${CONCL_ID} .c-head .sp{flex:1;font-weight:400;opacity:.6;font-size:12px}
      #${CONCL_ID} .c-head button{cursor:pointer;background:transparent;border:0;color:inherit;font-size:14px}
      #${CONCL_ID} ol{margin:6px 0 0 18px;padding:0}
      #${CONCL_ID} li{margin:3px 0}
      #${CONCL_ID} .c-why{margin-top:6px;opacity:.7;font-size:12px;white-space:pre-wrap;display:none}
      #${CONCL_ID}.show-why .c-why{display:block}
      #${CONCL_ID}.hidden{display:none}`;
    document.head.appendChild(css);
  }

  function pick(list, keys) {
    for (const k of keys) {
      const v = list && list[k];
      if (Array.isArray(v) && v.length) return v;
    }
    return [];
  }

  function renderConclusion(d) {
    const data = d.data || d || {};
    const focus = pick(data, ['focus', 'items', 'today_focus', 'top_items']);
    const unknowns = (data.unknowns || d.unknowns || []);
    const stamp = data.generated_at || d.fetched_at || '';
    const head = `<div class="c-head">🎯 今天最值得做的`
      + `<span class="sp">${focus.length ? focus.length + ' 项 · ' : ''}`
      + `${stamp ? '生成于 ' + String(stamp).slice(0, 16).replace('T', ' ') : ''}`
      + ` · 来源 University OS</span>`
      + `<button id="uos-concl-why" title="看依据">?</button>`
      + `<button id="uos-concl-hide" title="收起">–</button></div>`;
    if (!focus.length) {
      return head + `<div style="margin-top:6px;opacity:.75">`
        + `暂时没有可展示的结论（${esc(d.error || '来源为空或无数据')}）——`
        + `缺数据不等于你没有事要做。</div>`;
    }
    const items = focus.slice(0, 3).map((row) => {
      const title = row.title || row.label || row.text || row.name || '(未命名)';
      const why = row.why || row.reason || row.why_now || '';
      const ref = row.ref || row.external_id || row.source_id || row.id || '';
      return `<li>${esc(title)}`
        + (why ? `　<span style="opacity:.75">— ${esc(why)}</span>` : '')
        + (ref ? `　<span style="opacity:.5">[${esc(ref)}]</span>` : '') + '</li>';
    }).join('');
    const why = [`依据（可追溯）：${esc(data.source || 'University OS')}`,
      focus.map((r) => (r.ref || r.id || '')).filter(Boolean).join('、') || '（无 id）',
      unknowns.length ? '未知：' + unknowns.join('；') : '']
      .filter(Boolean).join('\n');
    return head + `<ol>${items}</ol><div class="c-why">${esc(why)}</div>`;
  }

  /**
   * 把今天摘要交给属主使用：写入 window，并广播一个事件。
   * 「今日优先」通过这条出口消费同一份结论，避免第二次能力调用。
   */
  function publishConclusion(payload) {
    conclusionPayload = payload;
    try { window.__uosConclusion = payload; } catch { /* 继续广播 */ }
    try {
      document.dispatchEvent(new CustomEvent('cairn:uos-conclusion', { detail: payload }));
    } catch { /* 老浏览器 */ }
  }

  async function fetchConclusion() {
    try {
      const resp = await fetch('/api/capabilities/invoke', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: CAPABILITY_ID, input: { view: 'today_summary' } }),
      });
      const raw = await resp.json();
      const envelope = raw && typeof raw === 'object' ? raw : {};
      const d = envelope.output || envelope;
      const payload = {
        at: Date.now(),
        ok: d.ok !== false && !envelope.error,
        data: d,
        error: String(d.error || envelope.error || ''),
      };
      publishConclusion(payload);
      return payload;
    } catch (err) {
      const payload = { at: Date.now(), ok: false, data: null, error: String(err) };
      publishConclusion(payload);
      return payload;
    }
  }

  /** 等模块加载器把「今日优先」挂上；避免模块和浮层各画一份。 */
  async function waitForBandOwner(ms) {
    const deadline = Date.now() + ms;
    while (Date.now() < deadline) {
      if (window.__todayPriorityBand) return true;
      await new Promise((r) => setTimeout(r, 150));
    }
    return !!window.__todayPriorityBand;
  }

  function hideFloating() {
    const el = document.getElementById(CONCL_ID);
    if (el) el.classList.add('hidden');
  }

  function showFloating(payload) {
    conclStyle();
    let el = document.getElementById(CONCL_ID);
    if (!el) {
      el = document.createElement('div');
      el.id = CONCL_ID;
      document.body.appendChild(el);
    }
    el.classList.remove('hidden');
    if (payload && payload.ok) {
      el.innerHTML = renderConclusion(payload.data || {});
    } else {
      el.innerHTML = '<div class="c-head">🎯 今天最值得做的'
        + '<span class="sp">⚠️ 读不到 University OS</span></div>'
        + `<div style="opacity:.75;margin-top:6px">${esc(String((payload && payload.error) || '未知原因'))}`
        + '　（Cairn 其余功能不受影响）</div>';
    }
    const hide = el.querySelector('#uos-concl-hide');
    if (hide) hide.onclick = () => el.classList.add('hidden');
    const whyBtn = el.querySelector('#uos-concl-why');
    if (whyBtn) whyBtn.onclick = () => el.classList.toggle('show-why');
    return el;
  }

  /**
   * 有「今日优先」时只发布结论；没有时保留原有浮动结论面板。
   * force=true 仍可手动强制显示浮层，供排障使用。
   */
  async function loadConclusion(force) {
    if (conclusionLoaded && !force) return conclusionPayload;
    conclusionLoaded = true;
    const payload = await fetchConclusion();
    const bandOwnsIt = await waitForBandOwner(2500);
    if (bandOwnsIt && !force) {
      hideFloating();
      return payload;
    }
    showFloating(payload);
    return payload;
  }

  window.__uosAssistant.loadConclusion = loadConclusion;
  window.__uosAssistant.getConclusion = () => conclusionPayload;
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => { loadConclusion(); });
  } else {
    loadConclusion();
  }
})();
