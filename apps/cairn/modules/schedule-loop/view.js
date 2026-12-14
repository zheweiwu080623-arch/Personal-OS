// 模块：schedule-loop —— Mini Collaboration Loop 的人机接管视图。
// 只读投影 + 决策（approve / reject / rollback）写入 inbox 文件，不做其它写操作。

const esc = (s) => String(s === null || s === undefined ? '' : s).replace(/[&<>"']/g, (m) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[m]));

function riskBadge(risk) {
  const cls = risk === 'LOW' ? 'ok' : risk === 'MEDIUM' ? 'warn' : 'bad';
  return `<span class="tag ${cls}">${esc(risk || '?')}</span>`;
}

function blockSummary(block) {
  return `${esc(block.start_time || '')} - ${esc(block.end_time || '')} (${esc(block.block_id)})`;
}

function diffRows(changeset) {
  const diff = changeset.diff || {};
  const rows = [];
  for (const block of diff.added || []) rows.push(`<li class="add">+ ${blockSummary(block)}</li>`);
  for (const block of diff.removed || []) rows.push(`<li class="del">- ${esc(block)}</li>`);
  for (const move of diff.moved || []) {
    rows.push(`<li class="move">~ ${esc(move.block_id)} → ${esc(move.to?.start_time || '')} - ${esc(move.to?.end_time || '')}</li>`);
  }
  return rows.join('');
}

async function postDecision(el, payload) {
  try {
    const res = await fetch('/api/schedule-loop/decision', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json().catch(() => ({}));
    if (!data.ok) {
      el.querySelector('.sl-error').textContent = `决策未记录：${data.error || res.status}`;
      return;
    }
    el.querySelector('.sl-error').textContent = '决策已写入 inbox，等待循环侧应用。';
  } catch (error) {
    el.querySelector('.sl-error').textContent = `决策提交失败：${error.message}`;
  }
}

async function postCompletion(el, payload) {
  try {
    const res = await fetch('/api/schedule-loop/completion', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json().catch(() => ({}));
    if (!data.ok) {
      el.querySelector('.sl-error').textContent = `完成事件未记录：${data.error || res.status}`;
      return;
    }
    el.querySelector('.sl-error').textContent = '完成/延期事件已写入 inbox，等待循环侧应用。';
  } catch (error) {
    el.querySelector('.sl-error').textContent = `完成事件提交失败：${error.message}`;
  }
}

async function postEnvelope(el, text) {
  try {
    const res = await fetch('/api/schedule-loop/envelope', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ objective: text, source: 'cairn' }),
    });
    const data = await res.json().catch(() => ({}));
    if (!data.ok) {
      el.querySelector('.sl-error').textContent = `投递失败：${data.error || res.status}`;
      return;
    }
    el.querySelector('.sl-error').textContent = `已投递（幂等键 ${esc(data.idempotency_key)}），等待循环处理。`;
    el.querySelector('.sl-envelope-input').value = '';
  } catch (error) {
    el.querySelector('.sl-error').textContent = `投递失败：${error.message}`;
  }
}

function renderView(el, view) {
  const cs = view.pending_changesets || [];
  const rows = cs.map((changeset) => {
    const reasons = (changeset.reasons || [])
      .map((reason) => `<li>${esc(reason.title || '')}</li>`)
      .join('');
    return `
      <div class="sl-card" data-cs="${esc(changeset.changeset_id)}">
        <div class="sl-head">
          ${riskBadge(changeset.risk_level)}
          <b>${esc(changeset.changeset_id)}</b>
          <span class="dim">by ${esc(changeset.proposed_by)} · ${esc(changeset.status)}</span>
        </div>
        <ul class="sl-diff">${diffRows(changeset)}</ul>
        ${reasons ? `<ul class="dim">${reasons}</ul>` : ''}
        <div class="sl-actions">
          <button class="btn" data-act="approve">批准</button>
          <button class="btn" data-act="reject">驳回</button>
        </div>
      </div>`;
  }).join('');
  const checkpoints = (view.checkpoints || []).map((checkpoint) => `
    <div class="sl-card slim">
      <span class="dim">${esc(checkpoint.taken_at)}</span>
      <b>${esc(checkpoint.snapshot_id)}</b>
      <span class="dim">${esc(checkpoint.reason)}</span>
      <button class="btn" data-act="rollback" data-snap="${esc(checkpoint.snapshot_id)}">回滚</button>
    </div>`).join('');
  const taskById = new Map((view.tasks || []).map((task) => [task.task_id, task]));
  const blocks = (view.blocks || []).map((block) => {
    const task = taskById.get(block.task_id) || {};
    const title = task.title || block.task_id || '(无任务)';
    const state = task.execution_status ? ` · ${esc(task.execution_status)}` : '';
    const locked = block.is_human_locked ? ' 🔒' : '';
    const done = task.execution_status === 'Completed';
    return `<li class="sl-block" data-task="${esc(block.task_id || '')}">
      ${esc(block.start_time || '')} – ${esc(block.end_time || '')} <b>${esc(title)}</b><span class="dim">${state}${locked}</span>
      ${block.task_id && !done ? '<button class="btn small" data-act="complete">完成</button><button class="btn small" data-act="postpone">延期</button>' : ''}
    </li>`;
  }).join('');
  el.innerHTML = `
    <div class="card">
      <div class="sl-head">
        <h3>📅 Schedule Loop</h3>
        <span class="dim">状态 ${esc(view.state)} · 版本 ${esc(view.revision)} · 任务 ${(view.tasks || []).length} · 日程块 ${(view.blocks || []).length}</span>
      </div>
      <div class="sl-error dim"></div>
      <div class="sl-envelope">
        <input class="sl-envelope-input" type="text" placeholder="直接投递一条任务（如：明天 18:00 前完成英语听力）" />
        <button class="btn" data-act="envelope">投递</button>
      </div>
      <h4>当前日程（University OS 回写投影）</h4>
      ${blocks ? `<ul class="sl-diff">${blocks}</ul>` : '<div class="dim">还没有已应用的日程块。</div>'}
      <h4>待审批变更</h4>
      ${rows || '<div class="dim">当前没有待审批的变更。</div>'}
      <h4>检查点</h4>
      ${checkpoints || '<div class="dim">还没有检查点。</div>'}
    </div>`;
  el.querySelectorAll('[data-act]').forEach((button) => {
    button.addEventListener('click', () => {
      const card = button.closest('.sl-card');
      const act = button.getAttribute('data-act');
      if (act === 'rollback') {
        postDecision(el, { decision: 'rollback', snapshot_id: button.getAttribute('data-snap') });
      } else if (act === 'complete' || act === 'postpone') {
        const block = button.closest('.sl-block');
        postCompletion(el, { action: act, task_id: block.getAttribute('data-task') });
      } else if (act === 'envelope') {
        const input = el.querySelector('.sl-envelope-input');
        const text = (input.value || '').trim();
        if (!text) {
          el.querySelector('.sl-error').textContent = '投递内容不能为空';
          return;
        }
        postEnvelope(el, text);
      } else {
        postDecision(el, { decision: act, changeset_id: card.getAttribute('data-cs') });
      }
    });
  });
}

export async function mount(el, ctx) {
  el.innerHTML = '<div class="card"><div class="dim">正在读 Schedule Loop 投影…</div></div>';
  try {
    const res = await fetch('/api/schedule-loop');
    const data = await res.json().catch(() => ({}));
    if (!data.ok || !data.view) {
      el.innerHTML = `<div class="card"><div class="dim">Schedule Loop 投影不可用：${esc(data.error || res.status)}</div></div>`;
      return;
    }
    renderView(el, data.view);
  } catch (error) {
    el.innerHTML = `<div class="card"><div class="dim">读取失败：${esc(error.message)}</div></div>`;
  }
}
