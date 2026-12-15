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

function triggerSettings(cfg) {
  const t = cfg.triggers || {};
  const ev = t.event || {};
  const sch = t.schedule || {};
  const patrol = sch.schedule_patrol || {};
  const triage = sch.literature_triage || {};
  const limits = t.limits || {};
  const canvas = ev.canvas_ddl === null || ev.canvas_ddl === undefined ? 'auto' : (ev.canvas_ddl ? 'on' : 'off');
  return `
    <h4>自驱触发器</h4>
    <label class="cfg-row"><input type="checkbox" id="cfg-trg-enabled" ${t.enabled !== false ? 'checked' : ''} /> 启用触发器总开关</label>
    <div class="cfg-row"><b>事件触发</b>
      <select id="cfg-trg-canvas">
        <option value="auto" ${canvas === 'auto' ? 'selected' : ''}>Canvas/DDL：自动（跟随 SCHEDULE_LOOP_BRIDGE）</option>
        <option value="on" ${canvas === 'on' ? 'selected' : ''}>Canvas/DDL：开启</option>
        <option value="off" ${canvas === 'off' ? 'selected' : ''}>Canvas/DDL：关闭</option>
      </select>
    </div>
    <label class="cfg-row"><input type="checkbox" id="cfg-trg-topic" ${ev.research_topic_created ? 'checked' : ''} /> 新建 Research Topic 时投递研究任务（默认关）</label>
    <label class="cfg-row"><input type="checkbox" id="cfg-trg-lit" ${ev.literature_imported ? 'checked' : ''} /> 导入新文献时投递整理任务（默认关）</label>
    <label class="cfg-row"><input type="checkbox" id="cfg-trg-learn-canvas" ${ev.learning_canvas_change ? 'checked' : ''} /> Canvas 作业 / 课程变化时生成学习提案（默认关）</label>
    <label class="cfg-row"><input type="checkbox" id="cfg-trg-learn-material" ${ev.learning_material_changed ? 'checked' : ''} /> 新课程资料入库时生成学习提案（默认关）</label>
    <h4>定时巡检（默认关，所有提案经 Validator + 审批收件箱）</h4>
    <label class="cfg-row"><input type="checkbox" id="cfg-trg-patrol" ${patrol.enabled ? 'checked' : ''} /> 每日日程巡检（未来未排程任务）</label>
    <div class="cfg-row"><b>巡检时间</b><input id="cfg-trg-patrol-times" type="text" value="${esc((patrol.times || ['08:00', '20:00']).join(', '))}" placeholder="08:00, 20:00" /></div>
    <div class="cfg-row"><b>前瞻小时</b><input id="cfg-trg-horizon" type="number" min="6" max="168" value="${esc(patrol.horizon_hours ?? 48)}" /></div>
    <label class="cfg-row"><input type="checkbox" id="cfg-trg-triage" ${triage.enabled ? 'checked' : ''} /> 定期整理未处理文献</label>
    <div class="cfg-row"><b>整理间隔(h)</b><input id="cfg-trg-interval" type="number" min="1" max="168" value="${esc(triage.interval_hours ?? 24)}" /></div>
    <div class="cfg-row"><b>每批文献数</b><input id="cfg-trg-batch" type="number" min="1" max="20" value="${esc(triage.batch_limit ?? 10)}" /></div>
    <div class="cfg-row"><b>每日提案上限</b><input id="cfg-trg-daily" type="number" min="0" max="50" value="${esc(limits.max_proposals_per_day ?? 10)}" /></div>
    <div class="dim">触发器只生成 TaskEnvelope / 提案；LOW 按既有策略自动应用并记 Event Ledger，MEDIUM/HIGH 进入人工审批收件箱。时区 ${esc(t.timezone || '+08:00')}。</div>`;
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
      ${triggerSettings(cfg)}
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
    const canvasValue = el.querySelector('#cfg-trg-canvas').value;
    next.triggers = {
      enabled: el.querySelector('#cfg-trg-enabled').checked,
      event: {
        canvas_ddl: canvasValue === 'auto' ? null : canvasValue === 'on',
        research_topic_created: el.querySelector('#cfg-trg-topic').checked,
        literature_imported: el.querySelector('#cfg-trg-lit').checked,
        learning_canvas_change: el.querySelector('#cfg-trg-learn-canvas').checked,
        learning_material_changed: el.querySelector('#cfg-trg-learn-material').checked,
      },
      schedule: {
        schedule_patrol: {
          enabled: el.querySelector('#cfg-trg-patrol').checked,
          times: el.querySelector('#cfg-trg-patrol-times').value.split(/[,，\s]+/).map((item) => item.trim()).filter(Boolean),
          horizon_hours: Number(el.querySelector('#cfg-trg-horizon').value) || 48,
        },
        literature_triage: {
          enabled: el.querySelector('#cfg-trg-triage').checked,
          interval_hours: Number(el.querySelector('#cfg-trg-interval').value) || 24,
          batch_limit: Number(el.querySelector('#cfg-trg-batch').value) || 10,
        },
      },
      limits: {
        max_proposals_per_day: Number(el.querySelector('#cfg-trg-daily').value) || 0,
        max_runs_per_tick: (cfg.triggers && cfg.triggers.limits && cfg.triggers.limits.max_runs_per_tick) || 5,
      },
      timezone: (cfg.triggers && cfg.triggers.timezone) || '+08:00',
    };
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
