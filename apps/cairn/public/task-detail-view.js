const SVG_NS = 'http://www.w3.org/2000/svg';

const DOMAIN_TITLES = Object.freeze({
  research: ['Research', '研究工作区'],
  learning: ['Learning', '学习工作区'],
  video: ['Video', '视频工作区'],
  code: ['Code', '代码工作区'],
  doc: ['Doc', '文档工作区'],
  workflows: ['Workflows', '任务执行工作区'],
});

const STATUS_TONE = Object.freeze({
  succeeded: 'green',
  applied: 'green',
  done: 'green',
  verified: 'green',
  accepted: 'green',
  running: 'blue',
  doing: 'blue',
  in_progress: 'blue',
  queued: 'faint',
  planned: 'faint',
  todo: 'faint',
  waiting: 'amber',
  waiting_approval: 'amber',
  waiting_review: 'amber',
  blocked: 'red',
  failed: 'red',
  rejected: 'red',
  cancelled: 'faint',
  skipped: 'faint',
});

const STEP_COLOR = Object.freeze({
  human: '#f7bd5e',
  agent: '#9075ff',
  ability: '#4bd495',
  external_tool: '#f180d1',
  system: '#6aa9ff',
});

function el(doc, tag, className = '', text = '') {
  const node = doc.createElement(tag);
  if (className) node.className = className;
  if (text !== '') node.textContent = String(text);
  return node;
}

function svgEl(doc, tag, attrs = {}, text = '') {
  const node = doc.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value !== undefined && value !== null) node.setAttribute(key, String(value));
  }
  if (text !== '') node.textContent = text;
  return node;
}

function labelize(value) {
  return String(value || '').replaceAll('_', ' ');
}

function taskId(task) {
  return String(task?.kind === 'workspace'
    ? task.raw?.task_id || task.id || ''
    : task.raw?.id || task.id || '');
}

function taskNotes(task) {
  return String(task?.raw?.notes || '');
}

function taskChecklist(notes) {
  return String(notes || '').split(/\r?\n/).map((line) => {
    const match = line.match(/^\s*[-*]\s+\[([ xX])\]\s+(.+)$/);
    return match ? { done: match[1].toLowerCase() === 'x', text: match[2].trim() } : null;
  }).filter(Boolean);
}

function notesParagraphs(notes) {
  const blocks = String(notes || '').trim().split(/\r?\n\s*\r?\n/).map((part) => part.trim()).filter(Boolean);
  if (!blocks.length) return [];
  return blocks.flatMap((block) => block.split(/\r?\n/).map((line) => line.replace(/^\s*[-*]\s+\[[ xX]\]\s+/, '').replace(/^#{1,6}\s+/, '').trim()).filter(Boolean));
}

function normalizeStep(step, index) {
  const executor = step?.executor && typeof step.executor === 'object' ? step.executor : {};
  return {
    id: String(step?.step_id || step?.id || `step_${index + 1}`),
    name: String(step?.name || step?.role || step?.id || `Step ${index + 1}`),
    executorKind: String(executor.kind || 'system'),
    executorLabel: String(executor.label || executor.id || 'System'),
    status: String(step?.status || 'queued'),
    attempts: Number(step?.attempts || 0),
    maxAttempts: Number(step?.max_attempts || 0),
    durationMs: Number(step?.duration_ms || 0),
    error: step?.error ? String(step.error) : '',
    receiptRef: step?.receipt_ref || null,
  };
}

export function normalizeWorkflowSteps(run) {
  const rows = Array.isArray(run?.steps) ? run.steps : Array.isArray(run?.nodes) ? run.nodes : [];
  return rows.map(normalizeStep);
}

export function deriveWorkflowStage(run) {
  const steps = normalizeWorkflowSteps(run);
  if (!steps.length) {
    return {
      overall: 'Run 尚无步骤记录',
      detail: 'Workflow 已存在，但还没有可展示的执行节点。',
      step: null,
    };
  }
  const active = steps.find((step) => ['running', 'waiting', 'waiting_approval'].includes(step.status))
    || steps.find((step) => step.status === 'failed')
    || [...steps].reverse().find((step) => step.status !== 'skipped')
    || steps[steps.length - 1];
  const attempt = active.attempts ? ` · 第 ${active.attempts}${active.maxAttempts ? `/${active.maxAttempts}` : ''} 次尝试` : '';
  return {
    overall: active.name,
    detail: `${active.executorLabel} · ${labelize(active.status)}${attempt}${active.error ? ` · ${active.error}` : ''}`,
    step: active,
  };
}

function pill(doc, label, tone = 'faint') {
  return el(doc, 'span', `tfd-pill tone-${tone}`, label);
}

function toneForStatus(status) {
  const key = String(status || '').toLowerCase();
  return STATUS_TONE[key] || 'faint';
}

function formatDuration(ms) {
  const value = Number(ms || 0);
  if (!value) return '';
  if (value < 1000) return `${value}ms`;
  return `${(value / 1000).toFixed(value < 10000 ? 1 : 0)}s`;
}

function createWorkflowGraph(doc, steps, selectedId, onSelect) {
  const width = 392;
  const nodeWidth = 300;
  const nodeHeight = 62;
  const gap = 26;
  const top = 14;
  const height = Math.max(168, top * 2 + steps.length * nodeHeight + Math.max(0, steps.length - 1) * gap);
  const svg = svgEl(doc, 'svg', {
    viewBox: `0 0 ${width} ${height}`,
    width: '100%',
    height,
    role: 'img',
    'aria-label': 'Agent Workflow execution graph',
    class: 'tfd-graph-svg',
  });
  const defs = svgEl(doc, 'defs');
  const marker = svgEl(doc, 'marker', {
    id: 'tfd-arrow', viewBox: '0 0 8 8', refX: 7, refY: 4,
    markerWidth: 7, markerHeight: 7, orient: 'auto-start-reverse',
  });
  marker.append(svgEl(doc, 'path', { d: 'M0 0L8 4L0 8Z', fill: '#8f72ff' }));
  defs.append(marker);
  svg.append(defs);
  const x = (width - nodeWidth) / 2;
  steps.forEach((step, index) => {
    const y = top + index * (nodeHeight + gap);
    if (index < steps.length - 1) {
      const nextY = y + nodeHeight + gap;
      const tone = toneForStatus(step.status);
      const color = tone === 'green' ? '#4bd495' : tone === 'red' ? '#ff6878' : tone === 'amber' ? '#f7bd5e' : '#6d6a92';
      svg.append(svgEl(doc, 'path', {
        d: `M${width / 2} ${y + nodeHeight} C${width / 2} ${y + nodeHeight + 12} ${width / 2} ${nextY - 12} ${width / 2} ${nextY - 1}`,
        fill: 'none', stroke: color, 'stroke-width': 2, 'marker-end': 'url(#tfd-arrow)',
      }));
    }
    const selected = selectedId === step.id;
    const tone = toneForStatus(step.status);
    const accent = STEP_COLOR[step.executorKind] || STEP_COLOR.system;
    const group = svgEl(doc, 'g', {
      class: `tfd-graph-node${selected ? ' is-selected' : ''}`,
      'data-step-id': step.id,
      tabindex: 0,
      role: 'button',
      'aria-label': `${step.name}, ${step.executorLabel}, ${step.status}`,
    });
    group.append(svgEl(doc, 'title', {}, `${step.name} · ${step.executorLabel} · ${step.status}`));
    group.append(svgEl(doc, 'rect', {
      x, y, width: nodeWidth, height: nodeHeight, rx: 13,
      fill: selected ? '#26203e' : '#141923',
      stroke: selected ? accent : '#30374a',
      'stroke-width': selected ? 1.7 : 1,
    }));
    group.append(svgEl(doc, 'rect', {
      x: x + 1, y: y + 11, width: 3, height: nodeHeight - 22, rx: 1.5, fill: accent,
    }));
    group.append(svgEl(doc, 'circle', {
      cx: x + 24, cy: y + 22, r: 5, fill: tone === 'green' ? '#4bd495' : tone === 'blue' ? '#6aa9ff' : tone === 'amber' ? '#f7bd5e' : tone === 'red' ? '#ff6878' : '#596178',
    }));
    group.append(svgEl(doc, 'text', {
      x: x + 39, y: y + 24, fill: accent, 'font-size': 9.5, 'font-weight': 780, 'letter-spacing': .5,
    }, step.executorKind === 'human' ? 'HUMAN DECISION' : labelize(step.executorKind).toUpperCase()));
    group.append(svgEl(doc, 'text', {
      x: x + 39, y: y + 42, fill: '#f1f3f8', 'font-size': 12.5, 'font-weight': 720,
    }, step.name.slice(0, 31)));
    group.append(svgEl(doc, 'text', {
      x: x + 39, y: y + 56, fill: '#929aae', 'font-size': 9.5,
    }, `${step.executorLabel.slice(0, 25)} · ${labelize(step.status)}`.slice(0, 48)));
    group.addEventListener('click', () => onSelect(step.id));
    group.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        onSelect(step.id);
      }
    });
    svg.append(group);
  });
  return svg;
}

function workflowEmpty(doc) {
  const box = el(doc, 'div', 'tfd-workflow-empty');
  const art = svgEl(doc, 'svg', { viewBox: '0 0 360 150', width: '100%', 'aria-hidden': 'true' });
  art.append(svgEl(doc, 'path', { d: 'M180 18V130', stroke: '#32394c', 'stroke-width': 2, 'stroke-dasharray': '6 7' }));
  art.append(svgEl(doc, 'rect', { x: 78, y: 18, width: 204, height: 48, rx: 13, fill: '#151a24', stroke: '#3b4256', 'stroke-width': 1.2 }));
  art.append(svgEl(doc, 'circle', { cx: 102, cy: 42, r: 5, fill: '#7b8194' }));
  art.append(svgEl(doc, 'text', { x: 118, y: 39, fill: '#e8eaf1', 'font-size': 12, 'font-weight': 700 }, '当前任务'));
  art.append(svgEl(doc, 'text', { x: 118, y: 54, fill: '#8790a4', 'font-size': 9.5 }, '尚未绑定 Agent Workflow Run'));
  art.append(svgEl(doc, 'circle', { cx: 180, cy: 124, r: 10, fill: '#10141d', stroke: '#4a5267', 'stroke-width': 1.3 }));
  art.append(svgEl(doc, 'text', { x: 180, y: 128, fill: '#747d93', 'font-size': 12, 'text-anchor': 'middle' }, '+'));
  box.append(art, el(doc, 'h3', '', '尚未建立 Agent Workflow'), el(doc, 'p', '',
    '这个 Cairn 本地任务没有 exact task_ref 关联的 Workflow Run。这里不会把 TaskStatus 或固定循环模板伪装成 Agent 流程。'));
  return box;
}

function renderFormalDomain(doc, workspace, task) {
  const payload = workspace.domain_payload || {};
  const data = payload.data && typeof payload.data === 'object' ? payload.data : {};
  const box = el(doc, 'div', 'tfd-domain-content');
  if (payload.domain === 'research' && data.domain === 'research') {
    box.dataset.domain = 'research';
    box.append(el(doc, 'div', 'tfd-surface-label', `RESEARCH · ${String(data.type || task.task_kind || 'task').toUpperCase()}`));
    if (data.available && data.record) {
      const record = data.record;
      box.append(el(doc, 'h3', '', record.title || record.text || record.objective || data.record_id || 'Research record'));
      const fields = el(doc, 'dl', 'tfd-field-list');
      for (const [key, value] of Object.entries(record)) {
        if (['id', 'title', 'text', 'objective'].includes(key) || value === null || value === '') continue;
        fields.append(el(doc, 'dt', '', labelize(key)), el(doc, 'dd', '', typeof value === 'string' ? value : JSON.stringify(value, null, 2)));
      }
      if (fields.childElementCount) box.append(fields);
      if (Array.isArray(data.evidence_refs) && data.evidence_refs.length) {
        box.append(el(doc, 'h4', '', `Evidence refs · ${data.evidence_refs.length}`));
        const list = el(doc, 'ul', 'tfd-evidence-list');
        data.evidence_refs.forEach((ref) => list.append(el(doc, 'li', '', `${ref.kind || 'evidence'}:${ref.id || ref}`)));
        box.append(list);
      }
    } else {
      box.append(el(doc, 'p', 'tfd-boundary-note', data.reason === 'explicit_research_record_not_found'
        ? '显式 Research record 引用在 owner 状态中没有找到。'
        : '该 Task 没有显式绑定 Research record；不会用同 Project 的其他记录填充。'));
    }
    return box;
  }
  if (payload.domain === 'learning' && data.domain === 'learning') {
    box.dataset.domain = 'learning';
    box.append(el(doc, 'div', 'tfd-surface-label', 'LEARNING · PREPARATION WORKSPACE'));
    const blocks = Array.isArray(data.blocks) ? data.blocks : [];
    box.append(el(doc, 'h3', '', `分段学习块 · ${blocks.length}`));
    if (!blocks.length) box.append(el(doc, 'p', 'tfd-boundary-note', '尚无可展示的学习块。'));
    blocks.forEach((block) => box.append(el(doc, 'div', 'tfd-learning-block',
      `Segment ${block.segment || ''} · ${String(block.start_time || '').replace('T', ' ').slice(0, 16)} → ${String(block.end_time || '').slice(11, 16)} · ${block.status || 'Planned'}`)));
    const artifacts = Array.isArray(data.artifacts) ? data.artifacts : [];
    box.append(el(doc, 'h4', '', `Preparation Artifacts · ${artifacts.length}`));
    artifacts.forEach((artifact) => box.append(el(doc, 'div', 'tfd-learning-artifact',
      `${artifact.artifact_id}${artifact.stale ? ' · STALE' : ''} · ${artifact.evidence_scope || 'preparation only'}`)));
    box.append(el(doc, 'p', 'tfd-boundary-note', '准备产物只代表学习准备，不是 Assessment Evidence，也不会自动升级 mastery。'));
    return box;
  }
  box.dataset.domain = payload.domain || 'general';
  box.append(
    el(doc, 'div', 'tfd-surface-label', `${String(task.domain || payload.domain || 'task').toUpperCase()} · WORK SURFACE`),
    el(doc, 'h3', '', task.title),
    el(doc, 'p', '', workspace.task?.objective || '该任务尚无额外领域内容。'),
  );
  return box;
}

function renderFormalMain(doc, workspace, task, commandState) {
  const current = workspace.task || task.raw || {};
  const box = el(doc, 'section', 'tfd-work-panel tfd-formal-workspace');
  const bar = el(doc, 'div', 'tfd-surface-bar');
  bar.append(el(doc, 'span', 'tfd-app-dot violet'), el(doc, 'strong', '', `${String(task.domain || current.domain || 'task').toUpperCase()} work surface`));
  box.append(bar);
  box.append(renderFormalDomain(doc, workspace, task));

  const objective = el(doc, 'section', 'tfd-detail-section');
  objective.append(el(doc, 'h4', '', '目标'), el(doc, 'p', '', current.objective || '未记录目标。'));
  box.append(objective);

  if (Array.isArray(current.acceptance_criteria) && current.acceptance_criteria.length) {
    const acceptance = el(doc, 'section', 'tfd-detail-section');
    acceptance.append(el(doc, 'h4', '', '验收标准'));
    const list = el(doc, 'ul', 'tfd-criteria-list');
    current.acceptance_criteria.forEach((item) => list.append(el(doc, 'li', '', item)));
    acceptance.append(list);
    box.append(acceptance);
  }

  const artifacts = Array.isArray(workspace.artifacts) ? workspace.artifacts : [];
  const activity = Array.isArray(workspace.activity) ? workspace.activity : [];
  const facts = el(doc, 'div', 'tfd-fact-grid');
  const art = el(doc, 'div', 'tfd-fact-card');
  art.append(el(doc, 'span', '', 'ARTIFACTS'), el(doc, 'strong', '', String(artifacts.length)),
    el(doc, 'p', '', artifacts.length ? artifacts.map((item) => item.label || item.id).slice(0, 3).join(' · ') : '尚无可验收产物'));
  const acts = el(doc, 'div', 'tfd-fact-card');
  acts.append(el(doc, 'span', '', 'ACTIVITY'), el(doc, 'strong', '', String(activity.length)),
    el(doc, 'p', '', activity.length ? activity.slice(0, 3).map((item) => labelize(item.kind)).join(' · ') : '尚无活动记录'));
  facts.append(art, acts);
  box.append(facts);

  const commandMessage = el(doc, 'div', 'tfd-action-message');
  commandMessage.setAttribute('aria-live', 'polite');
  const actions = el(doc, 'div', 'tfd-action-row');
  const commands = ({
    planned: [['mark_ready', '准备开始']],
    ready: [['start', '开始工作'], ['cancel', '取消任务']],
    in_progress: [['block', '标记阻塞'], ['request_review', '提交验收'], ['cancel', '取消任务']],
    blocked: [['unblock', '解除阻塞'], ['cancel', '取消任务']],
    waiting_review: [['complete', '完成'], ['cancel', '取消任务']],
  })[current.task_status] || [];
  commands.forEach(([command, label]) => {
    const button = el(doc, 'button', 'tfd-primary-action', label);
    button.type = 'button';
    button.addEventListener('click', async () => {
      button.disabled = true;
      commandMessage.textContent = `正在把 ${label} 交给任务 owner…`;
      try {
        const revision = workspace.source_revisions?.task_ledger_revision;
        const response = await commandState.api('POST', `/api/workspace/tasks/${encodeURIComponent(current.task_id)}/commands`, {
          schema: 'personal-os.workspace-command.v1',
          command,
          expected_revision: revision,
          idempotency_key: `classic-${current.task_id}-${command}-${Date.now()}`,
        });
        commandMessage.textContent = response?.ok
          ? `命令 ${response.data?.command_id || ''} 已进入 owner inbox；正式状态只会在 owner 应用后变化。`
          : `命令未排队：${response?.error || 'unknown error'}`;
      } catch (error) {
        commandMessage.textContent = `命令未排队：${error.message || error}`;
        button.disabled = false;
      }
    });
    actions.append(button);
  });
  if (actions.childElementCount) box.append(actions);
  box.append(commandMessage);
  return box;
}

function renderWorkflowPanel(doc, workspace, state, rerender) {
  const panel = el(doc, 'aside', 'tfd-workflow-panel');
  panel.append(el(doc, 'div', 'tfd-surface-label', 'AGENT WORKFLOW'));
  const runs = Array.isArray(workspace?.workflow_runs)
    ? workspace.workflow_runs.filter((run) => run.task_ref?.kind === 'task' && run.task_ref?.id === workspace.task?.task_id)
    : [];
  if (!runs.length) {
    panel.append(
      el(doc, 'h2', '', '尚未建立 Agent Workflow'),
      el(doc, 'p', 'tfd-stage-detail', '没有 exact TaskRef 关联的 Run；不推断流程阶段。'),
      workflowEmpty(doc),
    );
    const receipts = (workspace?.receipts || []).filter((receipt) => receipt.task_id === workspace?.task?.task_id);
    if (receipts.length) {
      const box = el(doc, 'div', 'tfd-side-section');
      box.append(el(doc, 'h4', '', `Receipts · ${receipts.length}`));
      receipts.forEach((receipt) => box.append(el(doc, 'p', '', `${receipt.receipt_id} · ${receipt.execution_status} · verification ${receipt.verification_status} · acceptance ${receipt.acceptance_status}`)));
      panel.append(box);
    }
    return panel;
  }
  if (!runs.some((run) => run.run_id === state.selectedRunId)) state.selectedRunId = runs[0].run_id;
  const run = runs.find((item) => item.run_id === state.selectedRunId) || runs[0];
  const stage = deriveWorkflowStage(run);
  const steps = normalizeWorkflowSteps(run);
  if (!steps.some((step) => step.id === state.selectedStepId)) state.selectedStepId = stage.step?.id || '';
  const tabs = el(doc, 'div', 'tfd-run-tabs');
  runs.forEach((item) => {
    const button = el(doc, 'button', `tfd-run-tab${item.run_id === run.run_id ? ' is-active' : ''}`, `${labelize(item.run_status)} · ${item.run_id.slice(0, 16)}`);
    button.type = 'button';
    button.addEventListener('click', () => {
      state.selectedRunId = item.run_id;
      state.selectedStepId = '';
      rerender();
    });
    tabs.append(button);
  });
  panel.append(tabs, el(doc, 'h2', '', stage.overall), el(doc, 'p', 'tfd-stage-detail', stage.detail));
  panel.append(el(doc, 'div', 'tfd-stage-boundary', '来自本次 Run 已记录节点；不同任务可以跳过、并行、重试或回退，不套用固定阶段。'));
  const graphBox = el(doc, 'div', 'tfd-workflow-graph');
  graphBox.append(el(doc, 'div', 'tfd-graph-caption', '谁在处理 · 执行顺序 · 决策与验证'));
  graphBox.append(createWorkflowGraph(doc, steps, state.selectedStepId, (stepId) => {
    state.selectedStepId = stepId;
    rerender();
  }));
  panel.append(graphBox);
  const selected = steps.find((step) => step.id === state.selectedStepId) || stage.step;
  if (selected) {
    const detail = el(doc, 'div', 'tfd-step-detail');
    detail.append(
      el(doc, 'span', '', '当前节点'),
      el(doc, 'strong', '', selected.name),
      el(doc, 'p', '', `${selected.executorLabel} · ${labelize(selected.status)}${formatDuration(selected.durationMs) ? ` · ${formatDuration(selected.durationMs)}` : ''}`),
    );
    if (selected.error) detail.append(el(doc, 'p', 'tfd-error', selected.error));
    panel.append(detail);
  }
  const receipts = (workspace?.receipts || []).filter((receipt) => receipt.task_id === workspace.task?.task_id);
  if (receipts.length) {
    const box = el(doc, 'div', 'tfd-side-section');
    box.append(el(doc, 'h4', '', `Receipts · ${receipts.length}`));
    receipts.forEach((receipt) => box.append(el(doc, 'p', '', `${receipt.receipt_id} · verification ${receipt.verification_status} · acceptance ${receipt.acceptance_status}`)));
    panel.append(box);
  }
  return panel;
}

function renderOperationalSurface(doc, task, domain) {
  const raw = task.raw || {};
  const notes = taskNotes(task);
  const paragraphs = notesParagraphs(notes);
  const checklist = taskChecklist(notes);
  if (domain === 'research') {
    const wrap = el(doc, 'div', 'tfd-editor-layout tfd-research-surface');
    const outline = el(doc, 'aside', 'tfd-outline');
    outline.append(el(doc, 'span', '', 'RESEARCH TASK'), el(doc, 'strong', '', '当前工作'),
      el(doc, 'p', '', '任务笔记'), el(doc, 'p', '', '来源与依据'), el(doc, 'p', '', '验收标准'));
    const paper = el(doc, 'article', 'tfd-paper');
    paper.append(el(doc, 'span', 'tfd-paper-kicker', 'CAIRN OPERATIONAL RESEARCH WORKSPACE'), el(doc, 'h3', '', task.title));
    if (paragraphs.length) paragraphs.forEach((line) => paper.append(el(doc, 'p', '', line)));
    else paper.append(el(doc, 'p', 'tfd-empty-copy', '这个任务还没有工作笔记。可以在下方记录证据、问题与下一步；保存后仍是同一个工作任务，不需要打开编辑弹窗。'));
    if (checklist.length) {
      const list = el(doc, 'ul', 'tfd-checklist');
      checklist.forEach((item) => list.append(el(doc, 'li', item.done ? 'is-done' : '', `${item.done ? '✓' : '○'} ${item.text}`)));
      paper.append(list);
    }
    const source = raw.source || raw.tags || '未记录来源';
    paper.append(el(doc, 'p', 'tfd-source-line', `Source / tags · ${source}`));
    wrap.append(outline, paper);
    return wrap;
  }
  if (domain === 'learning') {
    const wrap = el(doc, 'div', 'tfd-learning-surface');
    wrap.append(el(doc, 'span', 'tfd-paper-kicker', 'LEARNING WORK SURFACE'), el(doc, 'h3', '', task.title),
      el(doc, 'p', 'tfd-empty-copy', notes ? paragraphs.join('\n\n') : '还没有学习笔记。把解释、易错点与练习结果写到下方工作笔记中。'));
    if (checklist.length) {
      const list = el(doc, 'ul', 'tfd-checklist');
      checklist.forEach((item) => list.append(el(doc, 'li', item.done ? 'is-done' : '', `${item.done ? '✓' : '○'} ${item.text}`)));
      wrap.append(list);
    }
    wrap.append(el(doc, 'p', 'tfd-boundary-note', '这是 Cairn operational task；没有 exact Learning Task 绑定，因此不会伪造成 Learning Evidence 或 mastery。'));
    return wrap;
  }
  if (domain === 'video') return renderVideoSurface(doc, task, notes);
  if (domain === 'code') return renderCodeSurface(doc, task, notes);
  if (domain === 'doc') return renderDocSurface(doc, task, notes);
  return renderWorkflowSurface(doc, task, notes);
}

function renderVideoSurface(doc, task, notes) {
  const wrap = el(doc, 'div', 'tfd-video-surface');
  const top = el(doc, 'div', 'tfd-app-bar');
  top.append(el(doc, 'span', 'tfd-app-mark purple', 'Pr'), el(doc, 'strong', '', task.title), pill(doc, '外部编辑器未连接', 'amber'));
  const preview = el(doc, 'div', 'tfd-video-preview');
  preview.append(el(doc, 'span', '', 'PROJECT MONITOR'), el(doc, 'strong', '', '等待真实 Premiere Pro 工作区'), el(doc, 'p', '', '前端工作面已预留；当前没有可用的 PR 状态桥，不伪造时间线或剪辑产物。'));
  const inspector = el(doc, 'aside', 'tfd-inspector');
  inspector.append(el(doc, 'span', '', 'TASK CONTEXT'), el(doc, 'strong', '', task.due_label), el(doc, 'p', '', task.context), el(doc, 'p', '', notes || '尚无视频制作笔记'));
  const timeline = el(doc, 'div', 'tfd-timeline');
  timeline.append(el(doc, 'span', '', 'TIMELINE · 未连接'));
  ['V2', 'V1', 'A1'].forEach((track) => {
    const row = el(doc, 'div', 'tfd-track-row');
    row.append(el(doc, 'b', '', track), el(doc, 'i', '', '等待打开真实项目后显示轨道'));
    timeline.append(row);
  });
  wrap.append(top, preview, inspector, timeline);
  return wrap;
}

function renderCodeSurface(doc, task, notes) {
  const wrap = el(doc, 'div', 'tfd-code-surface');
  const top = el(doc, 'div', 'tfd-app-bar');
  top.append(el(doc, 'span', 'tfd-app-mark blue', 'VS'), el(doc, 'strong', '', task.title), pill(doc, 'VS Code 桥未连接', 'amber'));
  const explorer = el(doc, 'aside', 'tfd-code-explorer');
  explorer.append(el(doc, 'span', '', 'EXPLORER'), el(doc, 'p', '', '没有 exact repository_ref'), el(doc, 'p', '', '不猜测仓库或分支'));
  const editor = el(doc, 'pre', 'tfd-code-editor');
  editor.textContent = notes || '// Working notes\n// 还没有代码或仓库上下文。\n// 真实 VS Code 桥接入后，这里承载当前文件与 diff。';
  const terminal = el(doc, 'div', 'tfd-code-terminal');
  terminal.append(el(doc, 'span', '', 'TERMINAL / ACTIVITY'), el(doc, 'p', '', task.context), el(doc, 'p', '', task.status_label));
  wrap.append(top, explorer, editor, terminal);
  return wrap;
}

function renderDocSurface(doc, task, notes) {
  const wrap = el(doc, 'div', 'tfd-doc-surface');
  const top = el(doc, 'div', 'tfd-app-bar');
  top.append(el(doc, 'span', 'tfd-app-mark blue', 'W'), el(doc, 'strong', '', task.title), pill(doc, '工作笔记', 'violet'));
  const outline = el(doc, 'aside', 'tfd-doc-outline');
  outline.append(el(doc, 'span', '', 'DOCUMENT'), el(doc, 'p', '', '当前任务'), el(doc, 'p', '', '工作笔记'), el(doc, 'p', '', '验收与下一步'));
  const paper = el(doc, 'article', 'tfd-doc-paper');
  paper.append(el(doc, 'span', 'tfd-paper-kicker', 'CAIRN TASK DOCUMENT'), el(doc, 'h3', '', task.title));
  const lines = notesParagraphs(notes);
  if (lines.length) lines.forEach((line) => paper.append(el(doc, 'p', '', line)));
  else paper.append(el(doc, 'p', 'tfd-empty-copy', '这份任务文档还是空的。在下方直接开始写，保存后退出再进入仍会回到这份文档。'));
  wrap.append(top, outline, paper);
  return wrap;
}

function renderWorkflowSurface(doc, task, notes) {
  const wrap = el(doc, 'div', 'tfd-ops-surface');
  wrap.append(el(doc, 'span', 'tfd-paper-kicker', 'TASK EXECUTION CONTEXT'), el(doc, 'h3', '', task.title),
    el(doc, 'p', '', notes || '这个任务还没有运行记录或工作笔记。'));
  const facts = el(doc, 'div', 'tfd-fact-grid');
  const status = el(doc, 'div', 'tfd-fact-card');
  status.append(el(doc, 'span', '', 'TASK STATUS'), el(doc, 'strong', '', task.status_label), el(doc, 'p', '', task.source));
  const owner = el(doc, 'div', 'tfd-fact-card');
  owner.append(el(doc, 'span', '', 'OWNER'), el(doc, 'strong', '', 'Cairn'), el(doc, 'p', '', '本地 operational task，不是 Agent Relay Run'));
  facts.append(status, owner);
  wrap.append(facts);
  return wrap;
}

function renderOperationalMain(doc, task, domain, state, saveNotes, changeStatus) {
  const main = el(doc, 'section', 'tfd-work-panel');
  const bar = el(doc, 'div', 'tfd-surface-bar');
  bar.append(el(doc, 'span', 'tfd-app-dot violet'), el(doc, 'strong', '', DOMAIN_TITLES[domain]?.[1] || '任务工作区'));
  bar.append(el(doc, 'span', 'tfd-surface-source', task.source));
  main.append(bar, renderOperationalSurface(doc, task, domain));

  const work = el(doc, 'section', 'tfd-note-workbench');
  work.append(el(doc, 'div', 'tfd-note-heading'), el(doc, 'h4', '', '当前工作笔记'),
    el(doc, 'p', '', '在这里直接工作并保存；不是修改标题/截止时间的任务编辑弹窗。'));
  const textarea = el(doc, 'textarea', 'tfd-work-notes');
  textarea.value = taskNotes(task);
  textarea.placeholder = domain === 'code' ? '// 记录当前改动、失败测试、下一步…' : '记录当前思路、证据、决定、草稿或下一步…';
  textarea.rows = 8;
  const actions = el(doc, 'div', 'tfd-action-row');
  const save = el(doc, 'button', 'tfd-primary-action', '保存工作笔记');
  save.type = 'button';
  save.addEventListener('click', () => saveNotes(textarea.value, save));
  const statusAction = task.status_code === 'done'
    ? ['todo', '重新打开']
    : task.status_code === 'doing' ? ['done', '标记完成'] : ['doing', '开始工作'];
  const flow = el(doc, 'button', 'tfd-secondary-action', statusAction[1]);
  flow.type = 'button';
  flow.addEventListener('click', () => changeStatus(statusAction[0], flow));
  const edit = el(doc, 'a', 'tfd-quiet-link', '编辑任务元数据');
  edit.href = '#';
  edit.addEventListener('click', (event) => {
    event.preventDefault();
    state.options.onLegacyEdit?.(task.raw);
  });
  actions.append(save, flow, edit);
  work.append(textarea, actions, state.message);
  main.append(work);
  return main;
}

function updateOperationalLocally(task, patch) {
  Object.assign(task.raw, patch);
  if (patch.status) {
    task.status_code = patch.status;
    task.status_label = ({ todo: '待办', doing: '进行中', done: '已完成' })[patch.status] || patch.status;
    task.done = patch.status === 'done';
  }
}

export async function mount(host, options = {}) {
  if (!host) return null;
  const doc = host.ownerDocument;
  const domain = options.domain || 'workflows';
  const originalTask = options.task;
  const state = {
    options,
    workspace: null,
    loading: originalTask.kind === 'workspace',
    loadError: '',
    selectedRunId: '',
    selectedStepId: '',
    message: el(doc, 'div', 'tfd-action-message'),
  };
  const task = { ...originalTask, raw: { ...(originalTask.raw || {}) } };

  const render = () => {
    const shell = el(doc, 'section', `tfd-shell tfd-domain-${domain}`);
    shell.dataset.domain = domain;
    shell.dataset.taskKind = task.kind;
    const header = el(doc, 'header', 'tfd-header');
    const back = el(doc, 'button', 'tfd-back', '‹  返回任务列表');
    back.type = 'button';
    back.textContent = `‹  返回 ${DOMAIN_TITLES[domain]?.[0] || ''} 任务`;
    back.addEventListener('click', () => options.onBack?.());
    header.append(back);
    const titleWrap = el(doc, 'div', 'tfd-title-wrap');
    titleWrap.append(
      el(doc, 'span', 'tfd-breadcrumb', `${DOMAIN_TITLES[domain]?.[0] || domain} / ${task.source}`),
      el(doc, 'h2', '', task.title),
    );
    const statuses = el(doc, 'div', 'tfd-status-row');
    if (task.kind === 'workspace' && state.workspace?.task) {
      const canonical = state.workspace.task;
      statuses.append(
        pill(doc, canonical.task_status, toneForStatus(canonical.task_status)),
        pill(doc, `verification: ${canonical.verification_status || 'unverified'}`, toneForStatus(canonical.verification_status)),
        pill(doc, `acceptance: ${canonical.acceptance_status || 'pending'}`, toneForStatus(canonical.acceptance_status)),
      );
    } else {
      statuses.append(
        pill(doc, task.status_label || task.status_code || '待办', toneForStatus(task.status_code)),
        pill(doc, `优先级 ${task.priority_label || '中'}`, task.priority_rank === 1 ? 'amber' : 'faint'),
        pill(doc, task.due_label || '无日期', task.overdue ? 'red' : task.soon ? 'amber' : 'faint'),
      );
    }
    header.append(titleWrap, statuses);
    shell.append(header);
    const body = el(doc, 'div', 'tfd-layout');
    if (task.kind === 'operational') {
      const changeStatus = async (nextStatus, button) => {
        button.disabled = true;
        state.message.textContent = '正在保存任务状态…';
        try {
          await options.api('PATCH', `/api/tasks/${encodeURIComponent(task.raw.id)}`, { status: nextStatus });
          updateOperationalLocally(task, { status: nextStatus });
          options.onTaskChanged?.({ ...task.raw });
          state.message.textContent = `状态已保存为「${task.status_label}」。`;
          render();
        } catch (error) {
          state.message.textContent = `状态保存失败：${error.message || error}`;
          button.disabled = false;
        }
      };
      const saveNotes = async (notes, button) => {
        button.disabled = true;
        state.message.textContent = '正在保存工作笔记…';
        try {
          await options.api('PATCH', `/api/tasks/${encodeURIComponent(task.raw.id)}`, { notes });
          task.raw.notes = notes;
          options.onTaskChanged?.({ ...task.raw });
          state.message.textContent = '工作笔记已保存。';
          render();
        } catch (error) {
          state.message.textContent = `保存失败：${error.message || error}`;
          button.disabled = false;
        }
      };
      body.append(
        renderOperationalMain(doc, task, domain, state, saveNotes, changeStatus),
        renderWorkflowPanel(doc, null, state, render),
      );
    } else {
      body.append(
        state.loading
          ? el(doc, 'section', 'tfd-work-panel tfd-loading', '正在读取任务工作区与精确关联的 Workflow Run…')
          : state.loadError
            ? el(doc, 'section', 'tfd-work-panel tfd-loading tfd-error', state.loadError)
            : renderFormalMain(doc, state.workspace, task, { api: options.api }),
        renderWorkflowPanel(doc, state.workspace, state, render),
      );
    }
    shell.append(body);
    host.replaceChildren(shell);
  };

  render();
  if (task.kind === 'workspace') {
    try {
      const response = await options.api('GET', `/api/workspace/tasks/${encodeURIComponent(task.id)}/workspace`);
      if (!response?.ok || !response.data) throw new Error(response?.error || 'workspace unavailable');
      state.workspace = response.data;
      state.loading = false;
      const canonical = state.workspace.task;
      task.title = canonical.title || task.title;
      task.status_label = canonical.task_status || task.status_label;
      task.raw = { ...task.raw, ...canonical };
    } catch (error) {
      state.loading = false;
      state.loadError = `任务工作区不可用：${error.message || error}`;
    }
    render();
  }
  return {
    taskKind: task.kind,
    taskId: taskId(task),
    domain,
    unmount() {
      host.replaceChildren();
    },
  };
}

globalThis.CairnTaskDetailView = Object.freeze({
  mount,
  deriveWorkflowStage,
  normalizeWorkflowSteps,
});
