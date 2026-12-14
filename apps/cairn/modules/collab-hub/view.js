// Multi-Agent 协同中枢：直投 / 审批 / 轨迹 / 自检（暗色高对比，嵌入 Today）。

const esc = (s) => String(s === null || s === undefined ? '' : s).replace(/[&<>"']/g, (m) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[m]));

const STAGES = ['intake_received', 'decomposed', 'handler_proposal', 'validator', 'applied'];
const STAGE_LABEL = {
  intake_received: 'Intake 已入队',
  decomposed: 'Decomposer 拆解',
  handler_proposal: 'Handler 提案',
  validator: 'Validator 校验',
  applied: 'Applied / AwaitingApproval',
};

const STYLE = `
  <style>
    .chub { background:#11151d; border:1px solid #2a3140; border-radius:10px; padding:12px; color:#e8ecf4; }
    .chub h3 { margin:0 0 8px; font-size:14px; color:#9db8ff; }
    .chub h4 { margin:12px 0 4px; font-size:12px; color:#9db8ff; }
    .chub input, .chub select, .chub textarea { background:#0b0f16; border:1px solid #2a3140; color:#e8ecf4; border-radius:6px; padding:6px 8px; width:100%; box-sizing:border-box; font-size:12px; }
    .chub .btn { background:#1d2635; color:#e8ecf4; border:1px solid #35415a; border-radius:6px; padding:6px 10px; cursor:pointer; font-size:12px; }
    .chub .btn.primary { background:#7aa2ff; color:#0b1220; border-color:#7aa2ff; }
    .chub .row { display:flex; gap:6px; margin-top:6px; }
    .chub .dim { color:#8b95a8; font-size:11px; }
    .chub ul { list-style:none; margin:4px 0; padding:0; }
    .chub li { padding:4px 0; border-bottom:1px solid #1b2230; font-size:12px; }
    .chub .stage { display:flex; justify-content:space-between; gap:8px; }
    .chub .stage.ok { color:#6ee7a8; } .chub .stage.wait { color:#8b95a8; } .chub .stage.fail { color:#ff8a8a; }
    .chub .tag { padding:1px 6px; border-radius:4px; font-size:10px; background:#26324a; color:#9db8ff; }
    .chub .diff-add { color:#6ee7a8; } .chub .diff-del { color:#ff8a8a; } .chub .diff-move { color:#f3c46b; }
  </style>`;

function stageStatus(run) {
  const seen = new Set((run.stages || []).map((s) => s.stage));
  const applied = seen.has('applied');
  const waiting = seen.has('awaiting_approval');
  return STAGES.map((stage) => {
    if (stage === 'applied') {
      if (applied) return { stage, cls: 'ok', label: 'Applied' };
      if (waiting) return { stage, cls: 'ok', label: 'AwaitingApproval' };
      return { stage, cls: 'wait', label: '等待中' };
    }
    if (seen.has(stage)) return { stage, cls: 'ok', label: STAGE_LABEL[stage] };
    return { stage, cls: 'wait', label: '等待中' };
  });
}

function runStagesHtml(run) {
  return stageStatus(run).map((s) => `
    <li class="stage ${s.cls}"><span>${esc(s.label)}</span><span class="dim">${run.total_ms ?? 0} ms</span></li>`).join('');
}

function diffRows(diff) {
  const rows = [];
  for (const b of diff.added || []) rows.push(`<li class="diff-add">+ ${esc(b.start_time || '')}–${esc(b.end_time || '')} ${esc(b.task_title || b.block_id || '')}</li>`);
  for (const id of diff.removed || []) rows.push(`<li class="diff-del">− ${esc(id)}</li>`);
  for (const m of diff.moved || []) rows.push(`<li class="diff-move">~ ${esc(m.block_id)} → ${esc(m.to?.start_time || '')}–${esc(m.to?.end_time || '')}</li>`);
  return rows.join('');
}

function inboxHtml(view) {
  const cs = view.pending_changesets || [];
  if (!cs.length) return '<div class="dim">没有待审批变更单。</div>';
  return cs.map((c) => `
    <div class="chub-cs" data-cs="${esc(c.changeset_id)}">
      <div class="stage"><span class="tag">${esc(c.risk_level)}</span><b>${esc(c.changeset_id)}</b><span class="dim">${esc(c.proposed_by)}</span></div>
      <ul>${diffRows(c.diff || {})}</ul>
      <div class="row">
        <button class="btn primary" data-act="approve">批准</button>
        <button class="btn" data-act="edit">编辑后批准</button>
        <button class="btn" data-act="reject">驳回</button>
      </div>
      <textarea class="chub-edit" style="display:none">${esc(JSON.stringify(c.diff || {}, null, 2))}</textarea>
    </div>`).join('');
}

function render(el, view, trace, smoke) {
  el.innerHTML = `${STYLE}
    <div class="chub">
      <h3>🧭 Multi-Agent 协同中枢</h3>
      <div class="row">
        <select id="chub-domain"><option value="schedule">schedule</option><option value="research">research</option></select>
        <input id="chub-input" type="text" placeholder="投递一条任务 / 通知（如：明天 18:00 前完成英语听力）" />
        <button class="btn primary" id="chub-send">投递</button>
      </div>
      <div id="chub-life" class="dim" style="margin-top:6px"></div>
      <h4>待审批变更单</h4>
      ${inboxHtml(view)}
      <h4>最近执行轨迹</h4>
      ${(trace.runs || []).length ? `<ul>${(trace.runs || []).slice(0, 10).map((r) => `<li><div class="stage"><b>${esc(r.task_type)}</b><span class="dim">${esc(r.run_id)}</span><span>${r.total_ms ?? 0} ms</span></div>${runStagesHtml(r)}</li>`).join('')}</ul>` : '<div class="dim">暂无轨迹。</div>'}
      <h4>一键链路自检</h4>
      <div class="row"><button class="btn" id="chub-smoke">运行沙箱自检</button></div>
      <div id="chub-smoke-out" class="dim" style="margin-top:6px"></div>
    </div>`;

  el.querySelector('#chub-send').addEventListener('click', async () => {
    const objective = el.querySelector('#chub-input').value.trim();
    if (!objective) return;
    const taskType = el.querySelector('#chub-domain').value;
    try {
      const res = await fetch('/api/schedule-loop/envelope', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ objective, task_type: taskType }),
      });
      const data = await res.json().catch(() => ({}));
      if (!data.ok) { el.querySelector('#chub-life').textContent = `投递失败：${data.error || res.status}`; return; }
      pollLifecycle(el, data.run_id);
    } catch (e) {
      el.querySelector('#chub-life').textContent = `投递失败：${e.message}`;
    }
  });

  el.querySelector('#chub-smoke').addEventListener('click', async () => {
    el.querySelector('#chub-smoke-out').textContent = '自检中…';
    try {
      const res = await fetch('/api/schedule-loop/smoke', { method: 'POST' });
      const data = await res.json().catch(() => ({}));
      const rows = (data.stages || []).map((s) => `${s.ok ? '✔' : '✘'} ${esc(s.stage)} ${s.duration_ms}ms`).join(' · ');
      el.querySelector('#chub-smoke-out').textContent = `${data.ok ? 'PASS' : 'FAIL'}：${rows}`;
    } catch (e) {
      el.querySelector('#chub-smoke-out').textContent = `自检失败：${e.message}`;
    }
  });

  el.querySelectorAll('[data-act]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const card = btn.closest('.chub-cs');
      const cs = card.getAttribute('data-cs');
      const act = btn.getAttribute('data-act');
      if (act === 'edit') {
        const ta = card.querySelector('.chub-edit');
        ta.style.display = ta.style.display === 'none' ? 'block' : 'none';
        return;
      }
      let payload = { decision: act, changeset_id: cs };
      if (act === 'edit') payload.decision = 'approve';
      if (card.querySelector('.chub-edit').style.display !== 'none') {
        try { payload = { decision: 'approve', changeset_id: cs, edited_diff: JSON.parse(card.querySelector('.chub-edit').value) }; }
        catch { el.querySelector('#chub-life').textContent = 'diff JSON 解析失败'; return; }
      }
      try {
        const res = await fetch('/api/schedule-loop/decision', {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
        });
        const data = await res.json().catch(() => ({}));
        el.querySelector('#chub-life').textContent = data.ok ? '决策已写入 inbox。' : `失败：${data.error}`;
      } catch (e) {
        el.querySelector('#chub-life').textContent = `决策失败：${e.message}`;
      }
    });
  });
}

async function pollLifecycle(el, runId) {
  const box = el.querySelector('#chub-life');
  const deadline = Date.now() + 20000;
  const tick = async () => {
    try {
      const res = await fetch(`/api/schedule-loop/trace?run=${encodeURIComponent(runId)}`);
      const data = await res.json().catch(() => ({}));
      const run = (data.runs || []).find((r) => r.run_id === runId || r.idempotency_key === runId);
      if (run) {
        box.innerHTML = runStagesHtml(run);
        if ((run.stages || []).some((s) => s.stage === 'applied' || s.stage === 'awaiting_approval')) return;
      } else {
        box.textContent = '已入队，等待处理…';
      }
    } catch (e) { box.textContent = `轮询失败：${e.message}`; return; }
    if (Date.now() < deadline) setTimeout(tick, 1500);
  };
  box.textContent = '已投递，等待 Intake…';
  setTimeout(tick, 1500);
}

export async function mount(el) {
  el.innerHTML = '<div class="chub"><div class="dim">读取协同中枢…</div></div>';
  try {
    const [view, trace] = await Promise.all([
      fetch('/api/schedule-loop').then((r) => r.json()),
      fetch('/api/schedule-loop/trace').then((r) => r.json()),
    ]);
    render(el, (view && view.view) || {}, trace || {}, null);
  } catch (e) {
    el.innerHTML = `<div class="chub"><div class="dim">读取失败：${esc(e.message)}</div></div>`;
  }
}
