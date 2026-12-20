const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ESC[char]);

async function read(path) {
  const response = await fetch(path, { cache: 'no-store', headers: { Accept: 'application/json' } });
  const payload = await response.json().catch(() => null);
  if (!response.ok || payload?.ok === false) throw new Error(payload?.error || `HTTP ${response.status}`);
  return payload.data ?? payload;
}

export async function loadProjectWorkspace(project) {
  const detailPath = `/api/workspace/projects/${encodeURIComponent(project.kind)}/${encodeURIComponent(project.id)}`;
  const rawPath = project.kind === 'research_project'
    ? `/api/research/projects/${encodeURIComponent(project.id)}`
    : `/api/learning/projects/${encodeURIComponent(project.id)}`;
  const [detail, raw] = await Promise.allSettled([read(detailPath), read(rawPath)]);
  return {
    detail: detail.status === 'fulfilled' ? detail.value : null,
    raw: raw.status === 'fulfilled' ? raw.value : null,
    errors: [detail, raw].map((result, index) => result.status === 'rejected'
      ? `${index === 0 ? 'workspace detail' : 'domain owner'}: ${String(result.reason?.message || result.reason)}`
      : '').filter(Boolean),
    loadedAt: new Date().toISOString(),
  };
}

export async function loadTaskWorkspace(taskId) {
  const [workspace, commands] = await Promise.allSettled([
    read(`/api/workspace/tasks/${encodeURIComponent(taskId)}/workspace`),
    read(`/api/workspace/tasks/${encodeURIComponent(taskId)}/commands`),
  ]);
  return {
    workspace: workspace.status === 'fulfilled' ? workspace.value : null,
    commandInbox: commands.status === 'fulfilled' ? commands.value : null,
    errors: [workspace, commands].map((result, index) => result.status === 'rejected'
      ? `${index === 0 ? 'task workspace' : 'command inbox'}: ${String(result.reason?.message || result.reason)}`
      : '').filter(Boolean),
    loadedAt: new Date().toISOString(),
  };
}

function valueRows(entries) {
  return entries.map(([label, value]) => `<div><small>${esc(label)}</small><b>${esc(value || 'Not reported by Owner')}</b></div>`).join('');
}

function arrayBlock(title, value, render = (item) => String(item)) {
  const rows = Array.isArray(value) ? value : [];
  return `<section class="v13-panel r2-context-section"><p class="v13-eyebrow">${esc(title)}</p>${rows.length ? `<ul>${rows.slice(0, 12).map((item) => `<li>${esc(render(item))}</li>`).join('')}</ul>` : '<div class="v13-empty-inline">Not exposed by the current Owner API.</div>'}</section>`;
}

export function renderProjectEnrichment(cache) {
  if (!cache) return '<section class="v13-panel r2-context-panel"><p class="v13-eyebrow">R2 PROJECT CONTEXT</p><h2>Loading owner detail…</h2></section>';
  const detail = cache.detail || {};
  const project = detail.project || {};
  const raw = cache.raw?.project || cache.raw?.data?.project || cache.raw?.data || cache.raw || {};
  const counts = detail.task_counts || {};
  const rawEntries = [
    ['OWNER OBJECTIVE', raw.objective || raw.motivation || project.objective],
    ['DESIRED OUTCOME', raw.desired_outcome || raw.expected_outcome || raw.next_action],
    ['CURRENT STAGE', raw.stage || raw.status || project.stage],
    ['MATURITY / STATUS', raw.maturity || raw.status || project.maturity || project.status],
    ['NEXT ACTION', raw.next_action],
    ['UPDATED', raw.updated_at || project.updated_at],
  ];
  const constraints = raw.constraints || raw.open_questions || [];
  const decisions = raw.decisions || raw.decision_records || [];
  const resources = raw.resources || raw.resource_refs || raw.learning_refs || raw.engineering_refs || [];
  const activity = detail.unlinked_runs || [];
  return `<section class="v13-panel r2-context-panel" data-r2-panel="project-context">
    <div class="v13-panel-head"><div><p class="v13-eyebrow">R2 PROJECT CONTEXT</p><h2>Goal, constraints and progress</h2></div><span class="v13-badge badge-blue">OWNER READBACK</span></div>
    <div class="v13-inspector-grid r2-value-grid">${valueRows(rawEntries)}</div>
    <div class="r2-progress-strip"><span><small>OPEN</small><b>${counts.open ?? 'UNKNOWN'}</b></span><span><small>ACTIVE</small><b>${counts.in_progress ?? 'UNKNOWN'}</b></span><span><small>BLOCKED</small><b>${counts.blocked ?? 'UNKNOWN'}</b></span><span><small>DONE</small><b>${counts.done ?? 'UNKNOWN'}</b></span><span><small>TOTAL</small><b>${counts.total ?? 'UNKNOWN'}</b></span></div>
    ${cache.errors?.length ? `<details class="unified-source-warning"><summary>${cache.errors.length} owner-detail warning${cache.errors.length === 1 ? '' : 's'}</summary><ul>${cache.errors.map((error) => `<li>${esc(error)}</li>`).join('')}</ul></details>` : ''}
    <div class="v13-grid-3 r2-context-grid">
      ${arrayBlock('Constraints / open questions', constraints)}
      ${arrayBlock('Decisions', decisions, (item) => item.title || item.decision || item.text || item.id || JSON.stringify(item))}
      ${arrayBlock('Resources / evidence links', resources, (item) => typeof item === 'string' ? item : item.title || item.ref || item.id || JSON.stringify(item))}
    </div>
    <section class="r2-activity-list"><p class="v13-eyebrow">PROJECT ACTIVITY / UNLINKED RUNS</p>${activity.length ? activity.slice(0, 8).map((run) => `<div><b>${esc(run.run_id || 'run')}</b><span>${esc(run.run_status || 'unknown')} · ${esc(run.started_at || '')}</span></div>`).join('') : '<div class="v13-empty-inline">No Project-level activity record is exposed; no timeline is fabricated.</div>'}</section>
  </section>`;
}

export function renderTaskEnrichment(cache) {
  if (!cache) return '<section class="v13-panel r2-task-context"><p class="v13-eyebrow">R2 TASK WORKSPACE</p><h2>Loading task read model…</h2></section>';
  const workspace = cache.workspace || {};
  const task = workspace.task || {};
  const domain = workspace.domain_payload?.data || {};
  const receipts = Array.isArray(workspace.receipts) ? workspace.receipts : [];
  const artifacts = Array.isArray(workspace.artifacts) ? workspace.artifacts : [];
  const runs = Array.isArray(workspace.workflow_runs) ? workspace.workflow_runs : [];
  const evidence = Array.isArray(workspace.evidence_refs) ? workspace.evidence_refs : [];
  const activity = Array.isArray(workspace.activity) ? workspace.activity : [];
  const queued = cache.commandInbox?.items || [];
  const nextAction = domain.next_action || task.required_action || task.user_action_reason || '';
  const situation = activity[0]
    ? `${activity[0].kind || activity[0].source || 'event'} · ${activity[0].status || activity[0].at || 'observed'}`
    : runs[0] ? `Run ${runs[0].run_id} · ${runs[0].run_status || 'unknown'}` : 'No current execution event reported.';
  return `<section class="v13-panel r2-task-context" data-r2-panel="task-workspace">
    <div class="v13-panel-head"><div><p class="v13-eyebrow">R2 TASK CONTEXT · OBSERVED SEPARATELY FROM PROPOSALS</p><h2>Current situation, evidence and command lifecycle</h2></div><span class="v13-badge badge-blue">OWNER READBACK</span></div>
    <div class="v13-grid-3 r2-task-story">
      <div><small>OBJECTIVE</small><b>${esc(task.objective || domain.objective || task.title || 'Not reported')}</b></div>
      <div><small>CURRENT SITUATION · OBSERVED</small><b>${esc(situation)}</b></div>
      <div><small>WHAT NOW / NEXT · OWNER-REPORTED OR UNKNOWN</small><b>${esc(nextAction || 'Not reported by current Owner API')}</b></div>
    </div>
    <div class="v13-inspector-grid r2-artifact-grid">
      <span><small>EVIDENCE REFS</small><b>${evidence.length}</b></span><span><small>ARTIFACTS</small><b>${artifacts.length}</b></span><span><small>RUNS</small><b>${runs.length}</b></span><span><small>EXECUTION RECEIPTS</small><b>${receipts.length}</b></span><span><small>QUEUED COMMANDS</small><b>${queued.length}</b></span>
    </div>
    ${cache.errors?.length ? `<details class="unified-source-warning"><summary>${cache.errors.length} task-source warning${cache.errors.length === 1 ? '' : 's'}</summary><ul>${cache.errors.map((error) => `<li>${esc(error)}</li>`).join('')}</ul></details>` : ''}
    <div class="v13-grid-3 r2-closure-grid">
      <div><p class="v13-eyebrow">EVIDENCE / ARTIFACTS</p>${evidence.length || artifacts.length ? `<ul>${evidence.map((item) => `<li>Evidence · ${esc(typeof item === 'string' ? item : item.id || JSON.stringify(item))}</li>`).join('')}${artifacts.map((item) => `<li>Artifact · ${esc(item.artifact_id || item.id || JSON.stringify(item))}</li>`).join('')}</ul>` : '<div class="v13-empty-inline">No Evidence or Artifact bound to this Task.</div>'}</div>
      <div><p class="v13-eyebrow">EXECUTION RECEIPTS</p>${receipts.length ? `<ul>${receipts.map((receipt) => `<li><b>${esc(receipt.receipt_id)}</b><small>${esc(receipt.execution_status || 'unknown')} · verification ${esc(receipt.verification_status || 'unknown')} · acceptance ${esc(receipt.acceptance_status || 'pending')}</small>${receipt.acceptance_status !== 'accepted' && receipt.execution_status === 'Succeeded' && receipt.verification_status === 'verified' ? `<button class="v13-btn v13-btn--soft" data-action="r2-accept-receipt" data-task="${esc(task.task_id)}" data-receipt="${esc(receipt.receipt_id)}">Queue receipt acceptance</button>` : ''}</li>`).join('')}</ul>` : '<div class="v13-empty-inline">No formal execution receipt returned.</div>'}</div>
      <div><p class="v13-eyebrow">COMMAND INBOX · QUEUED RECEIPTS</p>${queued.length ? `<ul>${queued.map((item) => `<li><b>${esc(item.command || item.receipt_kind)}</b><small>${esc(item.status)} · ${esc(item.commanded_at || item.requested_at || 'time unknown')} · ${esc(item.receipt_id)}</small></li>`).join('')}</ul>` : '<div class="v13-empty-inline">No queued command receipt is present. Absence is not proof of application.</div>'}</div>
    </div>
    <p class="v13-help">Queued commands are read from the existing owner inbox. HTTP 202 and file presence do not mean the Task changed; applied state requires a newer Owner readback.</p>
  </section>`;
}

export const R2_OWNER_GAPS = Object.freeze([
  'formal Task create from TaskIntent',
  'Task edit / assign / priority / due date / reorder',
  'add or remove Task dependency',
  'Task archive / reopen',
  'Project archive/delete',
  'AgentRun / Provider live connection',
]);
