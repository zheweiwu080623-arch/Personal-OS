// Real Learning loop Task workspace mounted inside learning-hub.
// Reads only the mtime-cached /api/workspace/learning-loop projection and
// submits goals/decisions to the shared inbox.  It never writes UOS directly.

const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[char]));

function sdk() {
  return globalThis.WorkspaceSDK || null;
}

function badge(raw, extra = {}) {
  const api = sdk();
  return api ? api.statusBadgeHtml(raw, extra) : `<span class="ws-badge">${esc(raw || 'unknown')}</span>`;
}

function shortId(value) {
  const text = String(value || '');
  return text.length > 20 ? `${text.slice(0, 10)}…${text.slice(-5)}` : text;
}

async function jsonFetch(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: options.body ? { 'Content-Type': 'application/json' } : undefined,
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok || payload.ok === false) {
    throw new Error(payload.error || `请求失败（${response.status}）`);
  }
  return payload.data ?? payload;
}

function taskStatus(task) {
  if (String(task.execution_status || '').toLowerCase() === 'completed') return 'completed';
  if (String(task.acceptance_status || '').toLowerCase() === 'accepted') return 'accepted';
  return task.execution_status || 'Pending';
}

function artifactForTask(view, taskId) {
  return (view.artifacts || []).find((artifact) => (artifact.tasks || []).some((task) => task.task_id === taskId)) || null;
}

function receiptForTask(view, taskId) {
  return (view.receipts || []).find((receipt) => receipt.task_id === taskId) || null;
}

function renderTaskListState(view, selectedTaskId) {
  const tasks = Array.isArray(view.tasks) ? view.tasks : [];
  const pending = Array.isArray(view.pending_proposals) ? view.pending_proposals : [];
  if (!tasks.length && !pending.length) return '<div class="ll-empty">还没有学习任务。在中央输入一个真实学习目标。</div>';
  return `${tasks.slice().sort((a, b) => String(b.updated_at || '').localeCompare(String(a.updated_at || ''))).map((task) => `
      <button class="ll-task-row ${task.task_id === selectedTaskId ? 'active' : ''}" data-ll-task="${esc(task.task_id)}">
        <span>${esc(task.title || '学习任务')}</span>
        <small>${esc(task.course_ref || '未关联课程')} · ${badge(taskStatus(task))}</small>
      </button>`).join('')}
    ${pending.map((item) => `<button class="ll-task-row pending" data-ll-proposal="${esc(item.changeset_id)}">
      <span>待审批 · ${esc(item.reasons?.[0]?.title || '学习变更提案')}</span>
      <small>${esc(item.risk_level || 'MEDIUM')} · 需要人工确认</small>
    </button>`).join('')}`;
}

function renderMainState(view, selectedTaskId) {
  const tasks = Array.isArray(view.tasks) ? view.tasks : [];
  const selected = tasks.find((task) => task.task_id === selectedTaskId) || null;
  const pending = Array.isArray(view.pending_proposals) ? view.pending_proposals : [];
  const proposalHtml = pending.length ? `
    <section class="ll-section">
      <div class="ll-section-head"><b>待审批学习提案</b><span>统一 Validator · 批准前不写回</span></div>
      ${pending.map((item) => sdk()
        ? sdk().renderImpactProposal(item, { noStyle: true, domain: 'learning', title: `学习影响分析 · ${shortId(item.changeset_id)}` })
        : `<div class="ll-error">Experience Shell SDK 不可用，无法渲染提案 ${esc(item.changeset_id)}。</div>`).join('')}
    </section>` : '';
  if (!selected) {
    return `${proposalHtml}
      <section class="ll-section ll-empty-state"><b>选择一个学习任务或新建学习目标</b><p>系统会关联课程、前置知识点与资料，并通过确定性校验和人工审批生成学习任务与分段复习时间块。</p></section>`;
  }
  const artifact = artifactForTask(view, selected.task_id);
  const receipt = receiptForTask(view, selected.task_id);
  const blocks = (view.blocks || []).filter((block) => block.task_id === selected.task_id);
  const impact = artifact?.critic_review || {};
  const source = selected.source_ref?.raw_excerpt || '';
  return `${proposalHtml}
    <section class="ll-section ll-current-task" data-ll-selected="${esc(selected.task_id)}">
      <div class="ll-section-head">
        <div><small>当前学习任务</small><h2>${esc(selected.title)}</h2></div>
        ${badge(taskStatus(selected), { verificationStatus: receipt?.verification_status, acceptedStatus: receipt?.accepted_status })}
      </div>
      <div class="ll-metadata">
        <span>课程 <b>${esc(selected.course_ref || '未关联')}</b></span>
        <span>预计 <b>${esc(selected.estimated_minutes || 0)} 分钟</b></span>
        <span>优先级 <b>${esc(selected.priority || 'MEDIUM')}</b></span>
        <span>来源 <b>${esc(selected.source_ref?.origin || selected.proposed_by || 'manual')}</b></span>
      </div>
      ${source ? `<blockquote class="ll-source">${esc(source)}</blockquote>` : ''}
      <div class="ll-two">
        <div><h4>前置知识点</h4>${(selected.prerequisites || []).length
          ? `<ul>${selected.prerequisites.map((item) => `<li>${esc(item)}</li>`).join('')}</ul>`
          : '<p class="ll-dim">未关联前置单元，或当前为独立学习目标。</p>'}</div>
        <div><h4>验收标准</h4>${(selected.acceptance_criteria || []).length
          ? `<ul>${selected.acceptance_criteria.map((item) => `<li>${esc(item)}</li>`).join('')}</ul>`
          : '<p class="ll-dim">尚未设置验收标准。</p>'}</div>
      </div>
      <div class="ll-flow">
        <span class="${selected ? 'done' : ''}">Intake</span><i>→</i>
        <span class="${artifact ? 'done' : 'wait'}">Decomposer / Impact</span><i>→</i>
        <span class="${receipt ? 'done' : 'wait'}">Validator + HITL</span><i>→</i>
        <span class="${receipt?.execution_status === 'Succeeded' ? 'done' : 'wait'}">Artifact + Receipt</span>
      </div>
      <h4>分段学习块</h4>
      ${blocks.length ? `<div class="ll-blocks">${blocks.map((block) => `<div><b>${esc(block.start_time?.slice(11, 16) || '')}–${esc(block.end_time?.slice(11, 16) || '')}</b><span>${esc(block.status || 'Planned')}</span></div>`).join('')}</div>`
        : '<p class="ll-dim">当前任务没有已生效的未来时间块；可能在审批前或已完成释放。</p>'}
      ${impact.verdict ? `<div class="ll-critic"><b>Critic：${esc(impact.verdict)}</b><span>${(impact.findings || []).map((item) => esc(item.issue || item)).join(' · ') || '未发现问题'}</span></div>` : ''}
    </section>`;
}

function renderProgressState(view, selectedTaskId) {
  const task = (view.tasks || []).find((item) => item.task_id === selectedTaskId);
  const pending = (view.pending_proposals || []).find((item) => item.changeset_id === selectedTaskId);
  if (!task && !pending) return '<b>当前 Task 进度</b><p class="ll-dim">选择任务后显示检查项与回执。</p>';
  if (!task) {
    const scope = pending?.diff?.learning_tasks?.added?.[0]?.metadata?.risk_flags || [];
    return `<b>等待人工确认</b>
      <div class="ll-progress"><i style="width:50%"></i></div>
      <div class="ll-progress-row"><span>提案已生成</span><b>50%</b></div>
      <ul class="ll-checks">
        <li data-state="pass">✔ 已进入统一账本</li>
        <li data-state="wait">○ 人工批准 / 编辑 Diff</li>
        <li data-state="wait">○ 写回 UOS 投影</li>
      </ul>
      ${scope.length ? `<p class="ll-dim">风险标记：${esc(scope.join(' · '))}</p>` : ''}`;
  }
  const artifact = artifactForTask(view, task.task_id);
  const receipt = receiptForTask(view, task.task_id);
  const blocks = (view.blocks || []).filter((block) => block.task_id === task.task_id);
  const checks = [
    ['任务已批准并入账', Boolean(task), 'pass'],
    ['分段学习块', blocks.length > 0, blocks.length ? 'pass' : 'skipped'],
    ['学习准备单', Boolean(artifact), artifact ? 'pass' : 'wait'],
    ['Execution Receipt', Boolean(receipt?.execution_status === 'Succeeded'), receipt?.execution_status === 'Succeeded' ? 'pass' : 'wait'],
    ['用户显式接受', receipt?.accepted_status === 'Accepted' && !receipt?.stale, receipt?.accepted_status === 'Accepted' && !receipt?.stale ? 'pass' : 'wait'],
  ];
  const passed = checks.filter((item) => item[2] === 'pass').length;
  const pct = Math.round((passed / checks.length) * 100);
  return `<b>当前 Task 进度</b>
    <div class="ll-progress"><i style="width:${pct}%"></i></div>
    <div class="ll-progress-row"><span>${passed}/${checks.length} 检查通过</span><b>${pct}%</b></div>
    <ul class="ll-checks">${checks.map(([label, , state]) => `<li data-state="${state}">${state === 'pass' ? '✔' : state === 'skipped' ? '–' : '○'} ${esc(label)}</li>`).join('')}</ul>
    <section><h4>关联产物</h4>${artifact
      ? `<div class="ll-artifact"><b>${esc(artifact.artifact_id)}</b><small>${esc(artifact.checksum?.slice(0, 16) || '')}… ${artifact.stale ? '· Stale' : ''}</small></div>`
      : '<p class="ll-dim">等待执行后生成。</p>'}</section>
    <section><h4>ExecutionReceipt</h4>${receipt
      ? `<div class="ll-receipt">${badge(receipt.stale ? 'stale' : receipt.accepted_status === 'Accepted' ? 'accepted' : 'verified', { verificationStatus: receipt.verification_status, acceptedStatus: receipt.accepted_status, stale: receipt.stale })}<small>${esc(receipt.receipt_id || '')}</small>${receipt.accepted_status === 'Pending' && !receipt.stale ? `<button class="ll-btn" data-ll-accept="${esc(receipt.receipt_id)}">接受产物</button>` : ''}</div>`
      : '<p class="ll-dim">等待应用后生成。</p>'}</section>
    ${receipt?.stale ? '<div class="ll-warning">账本已回滚：旧回执/产物保留为 Stale 审计记录，当前投影已隐藏该任务。</div>' : ''}`;
}

export function renderLearningLoopState(view = {}, selectedTaskId = '') {
  return {
    taskListHtml: renderTaskListState(view, selectedTaskId),
    mainHtml: renderMainState(view, selectedTaskId),
    progressHtml: renderProgressState(view, selectedTaskId),
  };
}

export function mountLearningLoop(hosts = {}, ctx = {}) {
  const panel = hosts.panel;
  const progress = hosts.progress;
  const taskList = hosts.taskList;
  if (!panel || !progress || !taskList) return { refresh: async () => {}, unmount: () => {} };
  const state = {
    view: {}, selectedTaskId: '', notice: '', error: '', busy: false,
    goal: '', courseRef: '', deadline: '', estimated: '', timer: null, mounted: true,
  };
  const selectedFromContext = ctx.workspace?.getContext?.()?.task_ref?.id || '';
  state.selectedTaskId = selectedFromContext;

  async function load(keepNotice = false) {
    if (!state.mounted) return;
    try {
      const data = await jsonFetch('/api/workspace/learning-loop');
      state.view = data && typeof data === 'object' ? data : {};
      if (!keepNotice) state.error = '';
      const ids = new Set([
        ...(state.view.tasks || []).map((task) => task.task_id),
        ...(state.view.pending_proposals || []).map((item) => item.changeset_id),
      ]);
      if (!ids.has(state.selectedTaskId)) {
        state.selectedTaskId = state.view.tasks?.[0]?.task_id || state.view.pending_proposals?.[0]?.changeset_id || '';
      }
      render();
    } catch (error) {
      state.error = String(error?.message || error);
      render();
    }
  }

  function render() {
    const html = renderLearningLoopState(state.view, state.selectedTaskId);
    taskList.innerHTML = html.taskListHtml;
    panel.innerHTML = `
      <section class="ll-root">
        <div class="ll-head">
          <div><span class="ll-eyebrow">MULTI-AGENT LEARNING LOOP</span><h3>学习任务与执行</h3></div>
          <span class="ll-boundary">Real &amp; Verified · 写回仅经 University OS</span>
        </div>
        <form class="ll-goal-form" data-ll-form="goal">
          <input name="goal" value="${esc(state.goal)}" placeholder="输入真实学习目标（例：复习 STAT1000J 假设检验并完成两道题）" aria-label="学习目标" required />
          <input name="course_ref" value="${esc(state.courseRef)}" placeholder="课程代码（可选）" aria-label="课程代码" />
          <input name="deadline" type="datetime-local" value="${esc(state.deadline)}" aria-label="截止时间（可选）" />
          <input name="estimated_minutes" type="number" min="5" max="480" value="${esc(state.estimated)}" placeholder="预计分钟" aria-label="预计分钟" />
          <button class="ll-btn primary" ${state.busy ? 'disabled' : ''}>提交学习目标</button>
        </form>
        ${state.notice ? `<div class="ll-notice">${esc(state.notice)}</div>` : ''}
        ${state.error ? `<div class="ll-error">${esc(state.error)}</div>` : ''}
        ${html.mainHtml}
      </section>`;
    progress.innerHTML = html.progressHtml;
    bind();
  }

  async function action(task, success) {
    if (state.busy) return;
    state.busy = true;
    state.error = '';
    state.notice = '';
    render();
    try {
      await task();
      state.notice = success;
      state.busy = false;
      await load(true);
      setTimeout(() => load(true), 1800);
      setTimeout(() => load(true), 4200);
    } catch (error) {
      state.busy = false;
      state.error = String(error?.message || error);
      render();
    }
  }

  function bind() {
    panel.querySelector('[data-ll-form="goal"]')?.addEventListener('submit', (event) => {
      event.preventDefault();
      const form = event.currentTarget;
      const values = Object.fromEntries(new FormData(form).entries());
      state.goal = String(values.goal || '').trim();
      state.courseRef = String(values.course_ref || '').trim();
      state.deadline = String(values.deadline || '').trim();
      state.estimated = String(values.estimated_minutes || '').trim();
      const deadline = state.deadline ? new Date(state.deadline).toISOString() : undefined;
      action(async () => {
        const data = await jsonFetch('/api/workspace/learning-loop/goals', {
          method: 'POST',
          body: JSON.stringify({
            goal: state.goal,
            course_ref: state.courseRef || undefined,
            deadline,
            estimated_minutes: state.estimated ? Number(state.estimated) : undefined,
          }),
        });
        if (data.run_id) state.selectedTaskId = data.run_id;
      }, '学习目标已进入 Agent Relay 队列；审批前不会改写课程或日程。');
    });
    taskList.querySelectorAll('[data-ll-task], [data-ll-proposal]').forEach((button) => {
      button.addEventListener('click', () => {
        state.selectedTaskId = button.dataset.llTask || button.dataset.llProposal || '';
        state.notice = '';
        state.error = '';
        const task = (state.view.tasks || []).find((item) => item.task_id === state.selectedTaskId);
        if (task && ctx.workspace?.setContext) {
          ctx.workspace.setContext({
            domain: 'learning',
            project_ref: task.project_ref ? { kind: 'learning_project', id: task.project_ref } : null,
            task_ref: { kind: 'learning_task', id: task.task_id, label: task.title },
            workflow_run_ref: null,
            artifact_ref: null,
            view: 'overview',
          }, { replace: true, syncHash: true });
        }
        render();
      });
    });
    panel.querySelectorAll('[data-impact-action]').forEach((button) => {
      button.addEventListener('click', () => {
        const actionName = button.dataset.impactAction;
        const changesetId = button.dataset.changeset || '';
        let editedDiff = null;
        if (actionName === 'edit-approve') {
          const area = button.closest('[data-ws-proposal]')?.querySelector('[data-impact-diff]');
          try {
            editedDiff = JSON.parse(area?.value || '');
          } catch {
            state.error = 'Diff JSON 解析失败，请修正后再提交。';
            render();
            return;
          }
        }
        const decision = actionName === 'edit-approve' ? 'approve' : actionName;
        action(async () => {
          const api = sdk();
          if (api?.submitProposalDecision) {
            await api.submitProposalDecision(changesetId, decision, { editedDiff });
          } else {
            await jsonFetch(`/api/workspace/proposals/${encodeURIComponent(changesetId)}/decision`, {
              method: 'POST',
              body: JSON.stringify({ changeset_id: changesetId, decision, ...(editedDiff ? { edited_diff: editedDiff } : {}) }),
            });
          }
        }, '人工决策已写入同一审批收件箱，等待 Validator 与 run_loop 处理。');
      });
    });
    progress.querySelectorAll('[data-ll-accept]').forEach((button) => {
      button.addEventListener('click', () => action(
        () => jsonFetch(`/api/workspace/learning-loop/receipts/${encodeURIComponent(button.dataset.llAccept)}/accept`, { method: 'POST' }),
        '你已显式接受该学习产物；接受不等于独立掌握证据。',
      ));
    });
  }

  render();
  load();
  state.timer = setInterval(() => {
    if (!document.hidden && panel.offsetParent !== null) load(true);
  }, 2500);
  return {
    refresh: () => load(),
    unmount: () => {
      state.mounted = false;
      if (state.timer) clearInterval(state.timer);
    },
  };
}

