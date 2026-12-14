// 协作配置面板：读写 /api/collab-config（API Key 只显示槽位状态，不显示明文）。

const esc = (s) => String(s === null || s === undefined ? '' : s).replace(/[&<>"']/g, (m) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[m]));

const ROLES = ['ingest', 'planner', 'critic', 'researcher'];
const MODELS = ['deepseek', 'openai', 'gemini', 'claude'];

const STYLE = `
  <style>
    .ccfg { color:#e8ecf4; }
    .ccfg .cfg-row { display:flex; align-items:center; gap:8px; margin:6px 0; }
    .ccfg b { min-width:90px; font-size:12px; color:#9db8ff; }
    .ccfg input, .ccfg select, .ccfg textarea { background:#0b0f16; border:1px solid #2a3140; color:#e8ecf4; border-radius:6px; padding:6px 8px; font-size:12px; }
    .ccfg textarea { width:100%; min-height:48px; box-sizing:border-box; }
    .ccfg .btn { background:#7aa2ff; color:#0b1220; border:none; border-radius:6px; padding:6px 12px; cursor:pointer; }
    .ccfg .dim { color:#8b95a8; font-size:11px; }
  </style>`;

function roleRows(cfg) {
  return ROLES.map((role) => `
    <div class="cfg-row">
      <b>${esc(role)}</b>
      <select data-role="${role}" data-field="model">
        ${MODELS.map((m) => `<option value="${m}" ${cfg.roles[role] === m ? 'selected' : ''}>${m}</option>`).join('')}
      </select>
      <textarea data-role="${role}" data-field="prompt" placeholder="${esc(role)} 角色 Prompt（留空用内置）">${esc(cfg.role_prompts[role] || '')}</textarea>
    </div>`).join('');
}

function handlerRows(cfg) {
  return Object.keys(cfg.handlers).map((h) => `
    <label class="cfg-row"><input type="checkbox" data-handler="${esc(h)}" ${cfg.handlers[h] ? 'checked' : ''} /> ${esc(h)}</label>`).join('');
}

function renderPanel(el, cfg) {
  el.innerHTML = `
    ${STYLE}
    <div class="card ccfg">
      <h3>🧭 协作配置</h3>
      <div class="cfg-error dim"></div>
      <div class="cfg-row"><b>编排引擎</b>
        <select id="cfg-backend">
          ${['local', 'agno', 'langgraph'].map((b) => `<option value="${b}" ${cfg.backend === b ? 'selected' : ''}>${b}</option>`).join('')}
        </select>
      </div>
      <h4>角色模型与 Prompt</h4>
      ${roleRows(cfg)}
      <h4>领域处理器</h4>
      ${handlerRows(cfg)}
      <h4>风控阈值</h4>
      <div class="cfg-row"><b>自动放行风险档</b>
        <select id="cfg-risk">
          ${['LOW', 'MEDIUM', 'HIGH'].map((r) => `<option value="${r}" ${cfg.policy.auto_apply_risk === r ? 'selected' : ''}>${r}</option>`).join('')}
        </select>
      </div>
      <div class="cfg-row"><b>DDL 缓冲（分钟）</b><input id="cfg-buffer" type="number" value="${esc(cfg.policy.buffer_minutes)}" /></div>
      <h4>密钥槽位（仅状态）</h4>
      <div class="dim">${Object.entries(cfg.key_slots || {}).map(([k, v]) => `${esc(k)}: ${v ? '已配置' : '未配置'}`).join(' · ') || '无槽位'}</div>
      <div class="cfg-row"><button class="btn" id="cfg-save">保存</button><button class="btn" id="cfg-test">测试当前角色配置</button></div>
      <div id="cfg-test-out" class="dim"></div>
    </div>`;

  el.querySelector('#cfg-save').addEventListener('click', async () => {
    const next = {
      backend: el.querySelector('#cfg-backend').value,
      roles: {}, role_prompts: {}, handlers: {},
      policy: {
        auto_apply_risk: el.querySelector('#cfg-risk').value,
        buffer_minutes: Number(el.querySelector('#cfg-buffer').value) || 0,
      },
    };
    for (const role of ROLES) {
      next.roles[role] = el.querySelector(`[data-role="${role}"][data-field="model"]`).value;
      next.role_prompts[role] = el.querySelector(`[data-role="${role}"][data-field="prompt"]`).value;
    }
    el.querySelectorAll('[data-handler]').forEach((cb) => { next.handlers[cb.getAttribute('data-handler')] = cb.checked; });
    try {
      const res = await fetch('/api/collab-config', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(next),
      });
      const data = await res.json().catch(() => ({}));
      if (!data.ok) { el.querySelector('.cfg-error').textContent = `保存失败：${data.error || res.status}`; return; }
      el.querySelector('.cfg-error').textContent = '已保存；Agent Relay 将热加载（无需重启）。';
      renderPanel(el, data.config);
    } catch (error) {
      el.querySelector('.cfg-error').textContent = `保存失败：${error.message}`;
    }
  });

  el.querySelector('#cfg-test').addEventListener('click', async () => {
    el.querySelector('#cfg-test-out').textContent = '测试中…';
    try {
      const res = await fetch('/api/collab-config/test', { method: 'POST' });
      const data = await res.json().catch(() => ({}));
      if (!data.ok) { el.querySelector('#cfg-test-out').textContent = `测试失败：${data.error || ''}`; return; }
      const rows = (data.roles || []).map((r) => `${r.ok ? '✔' : '✘'} ${esc(r.role)}(${esc(r.provider)}) ${r.latency_ms}ms${r.format_ok ? '' : ' 格式异常'}`).join(' · ');
      el.querySelector('#cfg-test-out').textContent = rows;
    } catch (e) {
      el.querySelector('#cfg-test-out').textContent = `测试失败：${e.message}`;
    }
  });
}

export async function mount(el) {
  el.innerHTML = '<div class="card"><div class="dim">读取协作配置…</div></div>';
  try {
    const res = await fetch('/api/collab-config');
    const data = await res.json().catch(() => ({}));
    if (!data.ok || !data.config) { el.innerHTML = '<div class="card"><div class="dim">配置不可用</div></div>'; return; }
    renderPanel(el, data.config);
  } catch (error) {
    el.innerHTML = `<div class="card"><div class="dim">读取失败：${esc(error.message)}</div></div>`;
  }
}
