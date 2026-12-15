// Personal OS Experience Shell SDK (P0)
// DOM-free core helpers + HTML renderers + browser shell bootstrap.
// All persisted state is read from real backend APIs; this module only keeps
// UI context and never writes business state on its own.

export const SDK_VERSION = '1.0.0';
export const CONTEXT_SCHEMA = 'personal-os.workspace-context.v1';
export const HEALTH_SCHEMA = 'personal-os.runtime-health.v1';
export const PROPOSAL_SCHEMA = 'personal-os.impact-proposal.v1';
export const WORKFLOW_RUN_SCHEMA = 'personal-os.workflow-run.v1';

export const CANONICAL_STATUSES = Object.freeze([
  'queued', 'running', 'waiting', 'blocked', 'failed', 'succeeded', 'verified', 'accepted', 'stale',
]);

export const STATUS_LABELS = Object.freeze({
  queued: 'Queued', running: 'Running', waiting: 'Waiting', blocked: 'Blocked',
  failed: 'Failed', succeeded: 'Succeeded', verified: 'Verified', accepted: 'Accepted', stale: 'Stale',
});

const STATUS_ALIASES = Object.freeze({
  queued: 'queued', pending: 'queued', planned: 'queued', draft: 'queued',
  running: 'running', inprogress: 'running', in_progress: 'running', starting: 'running',
  waiting: 'waiting', waiting_for_approval: 'waiting', awaitingapproval: 'waiting',
  awaiting_approval: 'waiting', waitingforapproval: 'waiting',
  blocked: 'blocked', paused: 'blocked', rejected: 'blocked', cancelled: 'blocked', canceled: 'blocked',
  failed: 'failed', error: 'failed', timeout: 'failed', blocked_failed: 'failed',
  succeeded: 'succeeded', success: 'succeeded', applied: 'succeeded', completed: 'succeeded',
  complete: 'succeeded', done: 'succeeded', verified: 'verified', accepted: 'accepted',
  stale: 'stale', rolledback: 'stale', rolled_back: 'stale', superseded: 'stale',
});

export const BOUNDARY_LABELS = Object.freeze({
  'real-verified': 'Real & Verified',
  'real-untested': 'Real but Untested',
  'read-only': 'Read-only 投影',
  unavailable: 'Unavailable',
});

export function esc(value) {
  return String(value === null || value === undefined ? '' : value).replace(/[&<>"']/g, (m) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[m]));
}

export function excerpt(value, limit = 160) {
  return String(value === null || value === undefined ? '' : value).replace(/\s+/g, ' ').trim().slice(0, limit);
}

export function safeJson(value) {
  try { return JSON.stringify(value, null, 2); } catch { return '{}'; }
}

export function mapStatus(raw, extra = {}) {
  if (extra && (extra.acceptedStatus === 'Accepted' || extra.accepted === true)) return 'accepted';
  if (extra && (extra.verificationStatus === 'Verified' || extra.verified === true)) return 'verified';
  if (extra && (extra.stale === true || extra.stale === 'true')) return 'stale';
  const key = String(raw || '').trim().toLowerCase().replace(/[\s-]+/g, '_');
  if (extra && extra.fromRevision != null && extra.currentRevision != null && Number(extra.fromRevision) !== Number(extra.currentRevision)) {
    return 'stale';
  }
  return STATUS_ALIASES[key] || 'blocked';
}

export function statusBadgeHtml(raw, opts = {}) {
  const status = mapStatus(raw, opts);
  const detail = opts.detail ? ` · ${esc(opts.detail)}` : '';
  return `<span class="ws-badge ws-status ws-status-${status}" data-ws-status="${status}">${esc(STATUS_LABELS[status])}${detail}</span>`;
}

export function boundaryBadgeHtml(kind, text = '') {
  const label = text || BOUNDARY_LABELS[kind] || kind || 'Unavailable';
  return `<span class="ws-badge ws-boundary ws-boundary-${esc(kind || 'unavailable')}" data-ws-boundary="${esc(kind || 'unavailable')}">${esc(label)}</span>`;
}

// ---------------------------------------------------------------- context

const REF_KEYS = Object.freeze({
  project: 'project_ref', research_project: 'project_ref', learning_project: 'project_ref',
  task: 'task_ref', learning_task: 'task_ref',
  workflow_run: 'workflow_run_ref', run: 'workflow_run_ref',
  artifact: 'artifact_ref', receipt: 'artifact_ref',
});

export function normalizeContext(input = {}) {
  const source = input && typeof input === 'object' ? input : {};
  const ref = (value) => {
    if (!value) return null;
    if (typeof value === 'string') return { kind: 'ref', id: value };
    if (typeof value === 'object' && value.id) {
      return { kind: String(value.kind || 'ref'), id: String(value.id), ...(value.label ? { label: String(value.label) } : {}) };
    }
    return null;
  };
  return {
    schema: CONTEXT_SCHEMA,
    domain: String(source.domain || 'home').toLowerCase(),
    project_ref: ref(source.project_ref),
    task_ref: ref(source.task_ref),
    workflow_run_ref: ref(source.workflow_run_ref),
    artifact_ref: ref(source.artifact_ref),
    view: String(source.view || ''),
    filters: source.filters && typeof source.filters === 'object' ? { ...source.filters } : {},
    return_to: String(source.return_to || ''),
    updated_at: new Date().toISOString(),
  };
}

export function encodeContext(input = {}) {
  const ctx = normalizeContext(input);
  const params = new URLSearchParams();
  params.set('domain', ctx.domain);
  for (const key of ['project_ref', 'task_ref', 'workflow_run_ref', 'artifact_ref']) {
    if (ctx[key]) {
      params.set(key, ctx[key].id);
      params.set(`${key}_kind`, ctx[key].kind);
      if (ctx[key].label) params.set(`${key}_label`, ctx[key].label);
    }
  }
  if (ctx.view) params.set('view', ctx.view);
  if (ctx.return_to) params.set('return_to', ctx.return_to);
  if (Object.keys(ctx.filters).length) params.set('filters', JSON.stringify(ctx.filters));
  return `#/workspace?${params.toString()}`;
}

export function decodeContext(hash = '') {
  const text = String(hash || '').replace(/^#/, '');
  if (!text.startsWith('/workspace')) return normalizeContext({});
  const query = text.includes('?') ? text.slice(text.indexOf('?') + 1) : '';
  const params = new URLSearchParams(query);
  const readRef = (key) => {
    const id = params.get(key);
    if (!id) return null;
    return { kind: params.get(`${key}_kind`) || 'ref', id, ...(params.get(`${key}_label`) ? { label: params.get(`${key}_label`) } : {}) };
  };
  let filters = {};
  try { filters = JSON.parse(params.get('filters') || '{}') || {}; } catch { filters = {}; }
  return normalizeContext({
    domain: params.get('domain') || 'home',
    project_ref: readRef('project_ref'),
    task_ref: readRef('task_ref'),
    workflow_run_ref: readRef('workflow_run_ref'),
    artifact_ref: readRef('artifact_ref'),
    view: params.get('view') || '',
    filters,
    return_to: params.get('return_to') || '',
  });
}

export function buildBreadcrumb(context = {}) {
  const ctx = normalizeContext(context);
  const labelOf = (ref, fallback) => ref ? (ref.label || `${fallback} ${String(ref.id).slice(0, 12)}`) : '';
  const items = [{ kind: 'domain', id: ctx.domain, label: ctx.domain.toUpperCase() }];
  if (ctx.project_ref) items.push({ kind: 'project', id: ctx.project_ref.id, label: labelOf(ctx.project_ref, 'Project') });
  if (ctx.task_ref) items.push({ kind: 'task', id: ctx.task_ref.id, label: labelOf(ctx.task_ref, 'Task') });
  if (ctx.workflow_run_ref) items.push({ kind: 'run', id: ctx.workflow_run_ref.id, label: labelOf(ctx.workflow_run_ref, 'Run') });
  if (ctx.artifact_ref) items.push({ kind: 'artifact', id: ctx.artifact_ref.id, label: labelOf(ctx.artifact_ref, 'Artifact') });
  return items;
}

const runtime = {
  context: normalizeContext({ domain: 'home' }),
  subscribers: new Set(),
  health: null,
  healthError: '',
  mounted: false,
  doc: null,
  win: null,
  fetchImpl: null,
  healthTimer: null,
  hashChanging: false,
};

export function getContext() { return runtime.context; }

export function subscribe(fn) {
  if (typeof fn !== 'function') return () => {};
  runtime.subscribers.add(fn);
  return () => runtime.subscribers.delete(fn);
}

function emitContext() {
  for (const fn of runtime.subscribers) {
    try { fn(runtime.context); } catch { /* subscriber errors must not break navigation */ }
  }
  if (runtime.mounted) renderShellBar();
}

export function setContext(patch = {}, { replace = true, syncHash = true } = {}) {
  const prev = runtime.context;
  const merged = { ...prev, ...patch };
  if (patch.filters) merged.filters = { ...(prev.filters || {}), ...patch.filters };
  runtime.context = normalizeContext(merged);
  if (syncHash && runtime.win && !runtime.hashChanging) {
    try {
      const next = encodeContext(runtime.context);
      if (replace) runtime.win.history.replaceState(null, '', next);
      else runtime.win.history.pushState(null, '', next);
    } catch { /* history may be unavailable in tests */ }
  }
  emitContext();
  return runtime.context;
}

export function navigate(patch = {}, opts = {}) {
  return setContext({ ...patch, return_to: runtime.context.return_to || (runtime.win ? runtime.win.location.hash : '') }, opts);
}

export function openEntity(kind, id, label = '', opts = {}) {
  const key = REF_KEYS[String(kind || '').toLowerCase()];
  if (!key || !id) return runtime.context;
  return navigate({ [key]: { kind: String(kind), id: String(id), ...(label ? { label } : {}) } }, opts);
}

export function clearEntity(kind) {
  const key = REF_KEYS[String(kind || '').toLowerCase()];
  if (!key) return runtime.context;
  return setContext({ [key]: null });
}

// ------------------------------------------------------------- workflow / UI

export const SDK_STYLE = `
<style>
  .ws-shellbar{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:6px 10px;margin:6px 0;border:1px solid #263042;border-radius:8px;background:#0f1520;color:#dfe7f5;font:12px/1.4 system-ui,sans-serif}
  .ws-crumbs{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
  .ws-crumb{padding:2px 7px;border-radius:6px;background:#172133;color:#b9ccff}
  .ws-badge{display:inline-flex;align-items:center;padding:1px 7px;border-radius:999px;font-size:11px;border:1px solid #33405a;background:#172133;color:#c8d5ee;white-space:nowrap}
  .ws-status-running{background:#132f46;color:#7fd1ff;border-color:#225b88}
  .ws-status-succeeded{background:#123326;color:#6ee7a8;border-color:#236b4a}
  .ws-status-verified{background:#143a36;color:#78f0da;border-color:#1f7a6e}
  .ws-status-accepted{background:#2b2f59;color:#b9c4ff;border-color:#515cc0}
  .ws-status-waiting{background:#3a2f17;color:#f3c46b;border-color:#6f5721}
  .ws-status-queued{background:#1d2433;color:#9fb2d6;border-color:#39465f}
  .ws-status-blocked{background:#31271a;color:#e6b37a;border-color:#5d472a}
  .ws-status-failed{background:#3a1f27;color:#ff8a8a;border-color:#7d3b4a}
  .ws-status-stale{background:#2c2c2c;color:#bdbdbd;border-color:#555}
  .ws-boundary-read-only{background:#232323;color:#cfcfcf;border-color:#4a4a4a}
  .ws-boundary-real-verified{background:#123326;color:#6ee7a8;border-color:#236b4a}
  .ws-boundary-real-untested{background:#2f2b17;color:#e8cd78;border-color:#6a5d25}
  .ws-boundary-unavailable{background:#3a1f27;color:#ff8a8a;border-color:#7d3b4a}
  .ws-health-bar{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
  .ws-health-dep{font-size:11px;padding:1px 6px;border-radius:6px;background:#111824;border:1px solid #263042}
  .ws-health-dep.ok{border-color:#236b4a;color:#8fefc0}.ws-health-dep.degraded,.ws-health-dep.stale{border-color:#6f5721;color:#f3c46b}.ws-health-dep.unavailable{border-color:#7d3b4a;color:#ff8a8a}
  .ws-panel{background:#0e131d;border:1px solid #263042;border-radius:10px;padding:12px;color:#e4ebf8;font:13px/1.45 system-ui,sans-serif}
  .ws-proposal{border-left:3px solid #7aa2ff}
  .ws-proposal.risk-MEDIUM{border-left-color:#e3ad4c}.ws-proposal.risk-HIGH{border-left-color:#e56b6b}
  .ws-row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
  .ws-dim{color:#8b95a8;font-size:11px}
  .ws-btn{background:#1a2434;color:#e8ecf4;border:1px solid #34425a;border-radius:6px;padding:5px 10px;cursor:pointer;font-size:12px}
  .ws-btn.primary{background:#7aa2ff;color:#0b1220;border-color:#7aa2ff;font-weight:600}
  .ws-btn.danger{background:#3a1f27;border-color:#7d3b4a;color:#ffd5dc}
  .ws-step{border:1px solid #263042;border-radius:9px;margin-top:8px;padding:9px 11px;background:#0f1622}
  .ws-step.done{border-left:3px solid #3fbf86}.ws-step.waiting{border-left:3px solid #e3ad4c}.ws-step.failed{border-left:3px solid #e56b6b}.ws-step.skipped{border-left:3px solid #3b4659;opacity:.85}
  .ws-kv{display:grid;grid-template-columns:100px 1fr;gap:3px 8px;font-size:12px}
  .ws-kv dt{color:#8b95a8}.ws-kv dd{margin:0;word-break:break-word}
  .ws-json{white-space:pre-wrap;word-break:break-word;background:#090d14;border:1px solid #263042;border-radius:6px;padding:6px;font:11px/1.4 ui-monospace,Consolas,monospace}
  .ws-textarea{width:100%;min-height:68px;background:#090d14;color:#e8ecf4;border:1px solid #2a3446;border-radius:6px;padding:6px;font:11px/1.4 ui-monospace,Consolas,monospace;box-sizing:border-box}
  .ws-diff-add{color:#6ee7a8}.ws-diff-del{color:#ff8a8a}.ws-diff-move{color:#f3c46b}
  .ws-progress{height:8px;background:#141c29;border-radius:999px;overflow:hidden;margin:6px 0}
  .ws-progress>span{display:block;height:100%;background:linear-gradient(90deg,#3fbf86,#7aa2ff)}
  .ws-impacts{list-style:none;padding:0;margin:6px 0}.ws-impacts li{border-bottom:1px solid #1b2331;padding:4px 0}
</style>`;

function plainText(value) {
  if (value === null || value === undefined || value === '') return '';
  if (typeof value === 'string') return value;
  return safeJson(value);
}

function diffHtml(diff) {
  if (!diff || typeof diff !== 'object') return '';
  const rows = [];
  for (const block of diff.added || []) {
    rows.push(`<div class="ws-diff-add">＋ ${esc(block.start_time || '?')} → ${esc(block.end_time || '?')} · ${esc(excerpt(block.task_title || block.title || block.task_id || block.block_id || '', 60))}</div>`);
  }
  for (const move of diff.moved || []) {
    rows.push(`<div class="ws-diff-move">↕ ${esc(excerpt(move.block_id || '', 24))} → ${esc(move.to?.start_time || '?')} → ${esc(move.to?.end_time || '?')}</div>`);
  }
  for (const id of diff.removed || []) rows.push(`<div class="ws-diff-del">－ ${esc(excerpt(String(id), 40))}</div>`);
  for (const task of (diff.learning_tasks?.added || [])) {
    rows.push(`<div class="ws-diff-add">＋ learning_task ${esc(excerpt(task.title || task.task_id || '', 60))} · ${esc(task.estimated_minutes || '?')}min</div>`);
  }
  for (const decision of (diff.research_decisions?.added || [])) {
    rows.push(`<div class="ws-diff-add">＋ research_decision ${esc(excerpt(decision.statement || decision.target_id || '', 60))} · runs=${esc((decision.evidence_run_ids || []).join(','))}</div>`);
  }
  for (const memo of (diff.research_memos?.added || [])) {
    rows.push(`<div class="ws-diff-add">＋ research_memo ${esc(excerpt(memo.title || '', 60))} · runs=${esc((memo.evidence_run_ids || []).join(','))}</div>`);
  }
  return rows.join('');
}

export function normalizeWorkflowRun(source = {}) {
  const run = source && typeof source === 'object' ? source : {};
  let steps = [];
  if (Array.isArray(run.steps)) {
    steps = run.steps.map((step, index) => ({
      step_id: String(step.step_id || step.id || `step_${index}`),
      name: String(step.name || step.role || step.step_id || `Step ${index + 1}`),
      executor: step.executor && typeof step.executor === 'object'
        ? { kind: step.executor.kind || 'system', id: String(step.executor.id || ''), label: String(step.executor.label || step.executor.name || step.executor.id || 'system') }
        : { kind: 'system', id: '', label: 'system' },
      status: mapStatus(step.status),
      input_summary: step.input_summary ?? step.input ?? null,
      output: step.output ?? null,
      diff: step.diff ?? step.output?.diff_preview ?? null,
      duration_ms: Number(step.duration_ms || 0),
      attempts: Number(step.attempts ?? 1),
      max_attempts: Number(step.max_attempts ?? Math.max(1, Number(step.attempts ?? 1))),
      error: step.error || null,
      receipt_ref: step.receipt_ref || null,
    }));
  } else if (Array.isArray(run.nodes)) {
    steps = run.nodes.map((node, index) => ({
      step_id: String(node.id || `node_${index}`),
      name: String(node.role || node.name || node.id || `Node ${index + 1}`),
      executor: node.executor && typeof node.executor === 'object'
        ? { kind: node.executor.kind || 'agent', id: String(node.executor.id || ''), label: String(node.executor.label || node.executor.id || '') }
        : { kind: node.agent ? 'agent' : 'system', id: String(node.agent || node.role || 'system'), label: String(node.agent || node.role || 'system') },
      status: mapStatus(node.status),
      input_summary: node.input_summary ?? null,
      output: node.output ?? null,
      diff: node.output?.diff_preview || node.diff || null,
      duration_ms: Number(node.duration_ms || 0),
      attempts: Number(node.attempts ?? 1),
      max_attempts: Number(node.max_attempts ?? 1),
      error: node.error || null,
      receipt_ref: node.receipt_ref || null,
    }));
  }
  const taskType = String(run.task_type || 'schedule');
  const domain = String(run.domain || (taskType === 'learning' ? 'learning'
    : (taskType === 'research' || taskType === 'research_decision') ? 'research'
      : taskType === 'schedule' ? 'schedule' : 'collab'));
  return {
    schema: WORKFLOW_RUN_SCHEMA,
    run_id: String(run.run_id || run.id || ''),
    domain,
    task_type: taskType,
    project_ref: run.project_ref || (run.project_id ? { kind: 'project', id: run.project_id } : null),
    task_ref: run.task_ref || (run.task_id ? { kind: 'task', id: run.task_id } : null),
    status: mapStatus(run.status, {
      acceptedStatus: run.accepted_status,
      verificationStatus: run.verification_status,
      stale: run.stale,
    }),
    trigger: run.trigger || null,
    started_at: run.started_at || run.finished_at || '',
    finished_at: run.finished_at || '',
    total_ms: Number(run.total_ms || 0),
    changeset_id: run.changeset_id || null,
    risk_level: run.risk_level || null,
    steps,
    evidence_refs: Array.isArray(run.evidence_refs) ? run.evidence_refs : [],
    artifact_refs: Array.isArray(run.artifact_refs) ? run.artifact_refs : [],
  };
}

export function renderWorkflowInspector(source = {}, opts = {}) {
  const run = normalizeWorkflowRun(source);
  const stepsHtml = run.steps.map((step) => {
    const cls = ['succeeded', 'verified', 'accepted'].includes(step.status) ? 'done'
      : step.status === 'waiting' ? 'waiting' : step.status === 'failed' ? 'failed'
        : step.status === 'blocked' ? 'failed' : step.status === 'running' ? 'waiting' : 'skipped';
    const details = [];
    if (step.diff) details.push(`<div><b>Diff</b>${diffHtml(step.diff) || `<div class="ws-json">${esc(safeJson(step.diff))}</div>`}</div>`);
    if (step.receipt_ref) details.push(`<div class="ws-dim">Receipt: ${esc(step.receipt_ref)}</div>`);
    return `<div class="ws-step ${cls}" data-ws-step="${esc(step.step_id)}" data-step-status="${esc(step.status)}">
      <div class="ws-row" style="justify-content:space-between">
        <span><b>${esc(step.name)}</b> <span class="ws-badge">${esc(step.executor.kind)} · ${esc(step.executor.label)}</span></span>
        <span class="ws-row">${statusBadgeHtml(step.status)}<span class="ws-dim">${step.duration_ms} ms</span><span class="ws-dim">attempt ${step.attempts}/${step.max_attempts}</span></span>
      </div>
      ${step.error ? `<div class="ws-diff-del">Error: ${esc(step.error)}</div>` : ''}
      ${step.input_summary ? `<details><summary>输入摘要</summary><div class="ws-json">${esc(plainText(step.input_summary))}</div></details>` : ''}
      ${step.output ? `<details><summary>输出</summary><div class="ws-json">${esc(plainText(step.output))}</div></details>` : ''}
      ${details.length ? `<details><summary>Diff / 回执</summary>${details.join('')}</details>` : ''}
    </div>`;
  }).join('');
  const title = opts.title || `${run.domain} · ${run.run_id || 'run'}`;
  return `${opts.noStyle ? '' : SDK_STYLE}
    <section class="ws-panel" data-ws-workflow="${esc(run.run_id)}">
      <div class="ws-row" style="justify-content:space-between">
        <div><b>Workflow Inspector</b><div class="ws-dim">${esc(title)} · ${esc(run.task_type)} · ${esc(run.total_ms)} ms</div></div>
        <div class="ws-row">${statusBadgeHtml(run.status)}${run.risk_level ? `<span class="ws-badge">risk ${esc(run.risk_level)}</span>` : ''}</div>
      </div>
      ${run.steps.length ? stepsHtml : '<div class="ws-dim">暂无步骤记录。</div>'}
    </section>`;
}

export function proposalFromChangeset(changeset = {}, opts = {}) {
  const cs = changeset && typeof changeset === 'object' ? changeset : {};
  const diff = cs.diff && typeof cs.diff === 'object' ? cs.diff : {};
  const impacts = [];
  let seq = 0;
  const addImpact = (entityKind, entityRef, action, summary, after = null) => {
    seq += 1;
    impacts.push({ impact_id: `imp_${seq}`, entity_kind: entityKind, entity_ref: entityRef, action, summary, ...(after ? { after } : {}) });
  };
  for (const block of diff.added || []) addImpact('schedule_block', { kind: 'schedule_block', id: block.block_id || 'new' }, 'add', `${block.start_time || '?'} → ${block.end_time || '?'} ${excerpt(block.task_title || block.title || block.task_id || '', 50)}`, block);
  for (const move of diff.moved || []) addImpact('schedule_block', { kind: 'schedule_block', id: move.block_id || 'unknown' }, 'move', `→ ${move.to?.start_time || '?'} – ${move.to?.end_time || '?'}`, move.to || null);
  for (const id of diff.removed || []) addImpact('schedule_block', { kind: 'schedule_block', id: String(id) }, 'remove', `移除 ${String(id)}`);
  for (const task of diff.learning_tasks?.added || []) addImpact('learning_task', { kind: 'learning_task', id: task.task_id || 'new' }, 'add', `${excerpt(task.title || task.objective || '', 70)} · ${task.estimated_minutes || '?'}min`, task);
  for (const task of diff.learning_tasks?.updated || []) addImpact('learning_task', { kind: 'learning_task', id: task.task_id || 'unknown' }, 'update', excerpt(task.title || task.task_id || '', 70), task);
  for (const decision of diff.research_decisions?.added || []) addImpact('research_decision', { kind: 'research_decision', id: decision.decision_id || 'new' }, 'add', excerpt(decision.statement || decision.reason || '', 80), decision);
  for (const memo of diff.research_memos?.added || []) addImpact('research_memo', { kind: 'research_memo', id: memo.memo_id || 'new' }, 'add', excerpt(memo.title || '', 80), memo);
  const reasons = Array.isArray(cs.reasons) ? cs.reasons.map((r) => (typeof r === 'string' ? r : (r.title || r.reason || ''))).filter(Boolean) : [];
  const status = cs.stale ? 'Stale' : (cs.status || 'AwaitingApproval');
  return {
    schema: PROPOSAL_SCHEMA,
    proposal_id: cs.changeset_id || opts.proposal_id || '',
    changeset_id: cs.changeset_id || '',
    run_id: cs.run_id || opts.run_id || null,
    domain: opts.domain || cs.domain || 'collab',
    title: opts.title || cs.title || `提案 ${cs.changeset_id || ''}`,
    summary: reasons.join('；'),
    rationale: reasons.join('；'),
    source_refs: opts.source_refs || [],
    risk_level: cs.risk_level || 'HIGH',
    status,
    base_revision: Number(cs.base_revision ?? opts.base_revision ?? 0),
    snapshot_id: cs.snapshot_id || null,
    expires_at: cs.expires_at || null,
    impacts,
    diff,
    evidence_refs: cs.evidence_refs || opts.evidence_refs || [],
    validator: cs.validator || { errors: [], warnings: [] },
    approval: cs.decided_by ? { decided_by: cs.decided_by, decided_at: cs.decided_at || null, note: cs.decision_note || '' } : null,
    actions_allowed: cs.stale ? [] : ['approve', 'edit-approve', 'reject'],
  };
}

export function renderImpactProposal(proposal = {}, opts = {}) {
  const p = proposal.schema === PROPOSAL_SCHEMA ? proposal : proposalFromChangeset(proposal, opts);
  const impactsHtml = (p.impacts || []).map((impact) => `
    <li data-impact-kind="${esc(impact.entity_kind)}">
      <b>${esc(impact.action)}</b> · ${esc(impact.entity_kind)} <code>${esc(impact.entity_ref?.id || '')}</code> — ${esc(impact.summary || '')}
    </li>`).join('');
  const stale = p.status === 'Stale';
  return `${opts.noStyle ? '' : SDK_STYLE}
    <article class="ws-panel ws-proposal risk-${esc(p.risk_level || 'HIGH')}" data-ws-proposal="${esc(p.changeset_id || p.proposal_id || '')}">
      <div class="ws-row" style="justify-content:space-between">
        <div><b>${esc(p.title || 'Impact Proposal')}</b><div class="ws-dim">${esc(p.domain || '')} · changeset ${esc(p.changeset_id || '')} · base_revision ${esc(p.base_revision)}</div></div>
        <div class="ws-row"><span class="ws-badge">${esc(p.risk_level || 'HIGH')}</span>${statusBadgeHtml(p.status === 'AwaitingApproval' ? 'waiting' : p.status, { stale })}</div>
      </div>
      ${p.summary || p.rationale ? `<div class="ws-dim">${esc(p.summary || p.rationale)}</div>` : ''}
      ${stale ? '<div class="ws-diff-del">Stale：台账版本已变化，该提案不能直接应用，请重新生成。</div>' : ''}
      <div><b>影响范围</b><ul class="ws-impacts">${impactsHtml || '<li class="ws-dim">无可解析的跨实体影响</li>'}</ul></div>
      <details><summary>Diff 预览</summary>${diffHtml(p.diff) || `<div class="ws-json">${esc(safeJson(p.diff || {}))}</div>`}</details>
      <details><summary>编辑 Diff 后批准（JSON）</summary><textarea class="ws-textarea" data-impact-diff>${esc(safeJson(p.diff || {}))}</textarea></details>
      <div class="ws-row" style="margin-top:8px">
        <button class="ws-btn primary" data-impact-action="approve" data-changeset="${esc(p.changeset_id)}" ${stale || !(p.actions_allowed || []).includes('approve') ? 'disabled' : ''}>批准</button>
        <button class="ws-btn" data-impact-action="edit-approve" data-changeset="${esc(p.changeset_id)}" ${stale || !(p.actions_allowed || []).includes('edit-approve') ? 'disabled' : ''}>编辑后批准</button>
        <button class="ws-btn danger" data-impact-action="reject" data-changeset="${esc(p.changeset_id)}" ${stale || !(p.actions_allowed || []).includes('reject') ? 'disabled' : ''}>驳回</button>
      </div>
      <div class="ws-dim" data-impact-feedback></div>
    </article>`;
}

export function renderProgressRail(source = {}, opts = {}) {
  const run = normalizeWorkflowRun(source);
  const doneStates = new Set(['succeeded', 'verified', 'accepted']);
  const total = run.steps.length;
  const done = run.steps.filter((step) => doneStates.has(step.status)).length;
  const pct = total ? Math.round((done / total) * 100) : 0;
  const receipt = opts.receipt || null;
  const artifacts = Array.isArray(opts.artifacts) ? opts.artifacts : [];
  const checks = Array.isArray(receipt?.checks) ? receipt.checks : [];
  const artifactItems = artifacts.map((item) => {
    const id = typeof item === 'string' ? item : (item.artifact_id || item.id || item.name || '');
    const label = typeof item === 'string' ? item : (item.title || item.label || id);
    return `<li>${esc(label)} <span class="ws-dim">${esc(id)}</span></li>`;
  }).join('');
  return `${opts.noStyle ? '' : SDK_STYLE}
    <aside class="ws-panel" data-ws-progress="${esc(run.run_id)}">
      <b>完成进度</b>
      <div class="ws-progress"><span style="width:${pct}%"></span></div>
      <div class="ws-row" style="justify-content:space-between"><span>${done}/${total} steps</span><span>${pct}%</span></div>
      <div class="ws-row" style="margin-top:5px">${statusBadgeHtml(run.status)}${receipt ? statusBadgeHtml(receipt.execution_status || 'succeeded', { verificationStatus: receipt.verification_status, acceptedStatus: receipt.accepted_status }) : ''}</div>
      <h4>关键检查项</h4>
      ${checks.length ? `<ul class="ws-impacts">${checks.map((c) => `<li>${esc(c.status === 'pass' ? '✔' : c.status === 'fail' ? '✘' : '•')} ${esc(c.name || '')} <span class="ws-dim">${esc(c.detail || '')}</span></li>`).join('')}</ul>` : '<div class="ws-dim">尚无回执检查项。</div>'}
      <h4>关联产物</h4>
      ${artifactItems ? `<ul class="ws-impacts">${artifactItems}</ul>` : '<div class="ws-dim">暂无产物引用。</div>'}
      ${receipt ? `<div class="ws-dim">Receipt ${esc(receipt.receipt_id || '')} · ${esc(receipt.accepted_status || 'Pending')}</div>` : ''}
    </aside>`;
}

export function renderRuntimeHealth(health, opts = {}) {
  if (!health || !Array.isArray(health.dependencies)) {
    return `<div class="ws-health-bar" data-health-overall="unavailable">${boundaryBadgeHtml('unavailable', 'Runtime Health unavailable')}${opts.error ? `<span class="ws-dim">${esc(opts.error)}</span>` : ''}</div>`;
  }
  const deps = health.dependencies.map((dep) => `<span class="ws-health-dep ${esc(dep.status || 'unavailable')}" title="${esc(dep.detail || '')}" data-health-dep="${esc(dep.id)}">${esc(dep.label || dep.id)}: ${esc(dep.status || 'unavailable')}</span>`).join('');
  const overall = health.overall || 'degraded';
  return `<div class="ws-health-bar" data-health-overall="${esc(overall)}">${statusBadgeHtml(overall === 'ok' ? 'succeeded' : overall === 'degraded' ? 'waiting' : 'failed', { detail: `Runtime ${overall}` })}${deps}</div>`;
}

export async function apiJson(path, options = {}) {
  const fetchImpl = options.fetchImpl || runtime.fetchImpl || globalThis.fetch;
  if (typeof fetchImpl !== 'function') throw new Error('fetch unavailable');
  const controller = new AbortController();
  const timeoutMs = Number(options.timeoutMs || 8000);
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetchImpl(path, {
      method: options.method || 'GET',
      headers: options.body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      signal: controller.signal,
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok || data.ok === false) throw new Error(data.error || `HTTP ${response.status}`);
    return data;
  } finally {
    clearTimeout(timer);
  }
}

export async function submitProposalDecision(changesetId, decision, { editedDiff = null, note = '', fetchImpl } = {}) {
  const body = { decision, changeset_id: changesetId, ...(note ? { note } : {}), ...(editedDiff ? { edited_diff: editedDiff } : {}) };
  const path = `/api/workspace/proposals/${encodeURIComponent(changesetId)}/decision`;
  try {
    return await apiJson(path, { method: 'POST', body, fetchImpl });
  } catch (error) {
    // Compatibility fallback to the existing inbox route (same inbox file format).
    return apiJson('/api/schedule-loop/decision', { method: 'POST', body, fetchImpl });
  }
}

// ------------------------------------------------------------- browser shell

function renderShellBar() {
  const doc = runtime.doc;
  if (!doc) return;
  const host = doc.getElementById('workspace-shell-bar');
  if (!host) return;
  const crumbs = buildBreadcrumb(runtime.context).map((item) => `<span class="ws-crumb" data-crumb="${esc(item.kind)}">${esc(item.label)}</span>`).join('<span class="ws-dim">›</span>');
  host.innerHTML = `${SDK_STYLE}
    <div class="ws-shellbar">
      <div class="ws-crumbs">${crumbs}</div>
      <div class="ws-health-bar" id="ws-health-root">${runtime.healthError ? renderRuntimeHealth(null, { error: runtime.healthError }) : renderRuntimeHealth(runtime.health)}</div>
    </div>`;
}

export async function refreshRuntimeHealth() {
  if (!runtime.fetchImpl && typeof globalThis.fetch !== 'function') return null;
  try {
    const response = await apiJson('/api/workspace/health', { timeoutMs: 4000, fetchImpl: runtime.fetchImpl || globalThis.fetch });
    runtime.health = response.health || response;
    runtime.healthError = '';
  } catch (error) {
    runtime.health = null;
    runtime.healthError = String(error?.name === 'AbortError' ? 'health timeout' : (error?.message || error));
  }
  if (runtime.mounted) renderShellBar();
  return runtime.health;
}

export function bootWorkspaceShell({ doc = document, win = window, fetchImpl = null } = {}) {
  if (!doc || !win) return null;
  runtime.doc = doc;
  runtime.win = win;
  runtime.fetchImpl = fetchImpl || win.fetch || globalThis.fetch;
  let restoredFromHash = false;
  if (win.location && String(win.location.hash || '').startsWith('#/workspace')) {
    runtime.context = decodeContext(win.location.hash);
    restoredFromHash = true;
  }
  runtime.mounted = true;
  renderShellBar();
  if (!runtime._hashBound) {
    runtime._hashBound = true;
    win.addEventListener('hashchange', () => {
      if (!String(win.location.hash || '').startsWith('#/workspace')) return;
      runtime.hashChanging = true;
      runtime.context = decodeContext(win.location.hash);
      runtime.hashChanging = false;
      emitContext();
    });
  }
  refreshRuntimeHealth();
  if (restoredFromHash && typeof globalThis.__cairnRestoreWorkspace === 'function') {
    try { globalThis.__cairnRestoreWorkspace(runtime.context); } catch { /* classic shell may be unavailable */ }
  }
  if (runtime.healthTimer) clearInterval(runtime.healthTimer);
  runtime.healthTimer = setInterval(() => {
    if (!doc.hidden) refreshRuntimeHealth();
  }, 8000);
  return WorkspaceSDK;
}

export const WorkspaceSDK = {
  version: SDK_VERSION,
  schemas: { context: CONTEXT_SCHEMA, health: HEALTH_SCHEMA, proposal: PROPOSAL_SCHEMA, workflowRun: WORKFLOW_RUN_SCHEMA },
  statuses: CANONICAL_STATUSES,
  getContext, setContext, navigate, openEntity, clearEntity, subscribe,
  encodeContext, decodeContext, buildBreadcrumb, normalizeContext,
  mapStatus, statusBadgeHtml, boundaryBadgeHtml,
  normalizeWorkflowRun, renderWorkflowInspector,
  proposalFromChangeset, renderImpactProposal,
  renderProgressRail, renderRuntimeHealth,
  apiJson, submitProposalDecision, refreshRuntimeHealth, bootWorkspaceShell,
  esc, excerpt, safeJson,
};

if (typeof window !== 'undefined' && typeof document !== 'undefined') {
  globalThis.WorkspaceSDK = WorkspaceSDK;
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => bootWorkspaceShell(), { once: true });
  } else {
    bootWorkspaceShell();
  }
}

export default WorkspaceSDK;
