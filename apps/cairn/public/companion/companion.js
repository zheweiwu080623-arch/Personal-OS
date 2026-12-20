import {
  APPLICATION_NAMES,
  CAPABILITY_DECLARATIONS,
  adapterFor,
  freshnessFor,
  normalizeContext,
} from './application-context-adapter.js';

const fragment = new URLSearchParams(location.hash.replace(/^#/, ''));
const token = fragment.get('token') || '';
const apiBase = (fragment.get('api') || '').replace(/\/$/, '');
history.replaceState(null, '', '/companion.html');

const $ = (selector) => document.querySelector(selector);
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
const UNKNOWN = '<span class="cp-bad">UNKNOWN_UNSUPPORTED</span>';
const headers = { Authorization: `Bearer ${token}`, 'X-POS-Client-Id': 'personal-os-companion-ui', Accept: 'application/json' };
const modes = new Set(['reserved', 'overlay', 'compact', 'expanded', 'standalone']);

let bridgeState = {
  bridge: {},
  active_application: '',
  adapters: {},
  context: null,
  shared_selection: null,
  shared_timeline: null,
  agent_core: { status: 'NOT_CONNECTED' },
};
let nativeState = { mode: 'overlay', attached: false, tracker: 'browser preview', z_order: 'not-native' };
let catalog = { projects: [], tasks: [], warnings: [] };
let selectedProject = null;
let selectedTask = null;
let taskDetail = null;
let projectDetail = null;
let toastTimer = null;
let currentMode = 'reserved';

function toast(message) {
  const node = $('#toast');
  node.textContent = message;
  node.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { node.hidden = true; }, 3600);
}

async function bridgeFetch(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: {
      ...headers,
      ...(options.body === undefined ? {} : { 'Content-Type': 'application/json' }),
      ...(options.headers || {}),
    },
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok || payload?.ok === false) throw new Error(payload?.error || `Bridge HTTP ${response.status}`);
  return payload;
}

function postNative(message) {
  try { window.chrome?.webview?.postMessage(message); } catch { /* browser preview fallback */ }
}

function activeApplication() {
  const value = bridgeState.active_application || '';
  return Object.hasOwn(APPLICATION_NAMES, value) ? value : '';
}

function activeContext() {
  const applicationId = activeApplication();
  const context = bridgeState.context;
  if (!applicationId || !context || context.application_id !== applicationId) return null;
  return applicationId === 'vscode' ? normalizeContext(context) : context;
}

function setMode(mode, notifyHost = true) {
  const next = modes.has(mode) ? mode : 'overlay';
  currentMode = next;
  document.body.dataset.windowMode = next;
  document.querySelectorAll('[data-mode]').forEach((button) => button.classList.toggle('is-active', button.dataset.mode === next));
  if (notifyHost) postNative({ type: 'companion-mode', mode: next });
  nativeState.mode = next;
  renderNativeState();
}

window.setCompanionModeFromHost = (mode) => setMode(mode, false);
window.setNativeOverlayStateFromHost = (state) => {
  nativeState = { ...nativeState, ...(state && typeof state === 'object' ? state : {}) };
  if (modes.has(nativeState.mode)) setMode(nativeState.mode, false);
  renderNativeState();
};

function pinKey() { return 'personal-os.companion.pins.v1'; }
function currentProjectRef() {
  return selectedProject ? (selectedProject.sourceRef || { kind: selectedProject.kind, id: selectedProject.id }) : null;
}
function savePins() {
  try {
    localStorage.setItem(pinKey(), JSON.stringify({ project_ref: currentProjectRef(), task_ref: selectedTask ? { kind: 'task', id: selectedTask.id } : null }));
  } catch { /* UI preference only */ }
}
function loadPins() {
  try { return JSON.parse(localStorage.getItem(pinKey()) || 'null'); } catch { return null; }
}

function applyTheme(theme) {
  const value = theme === 'p3' ? 'p3' : 'p5';
  document.documentElement.dataset.theme = value;
  document.querySelectorAll('[data-theme-set]').forEach((button) => button.classList.toggle('is-active', button.dataset.themeSet === value));
  try { localStorage.setItem('personal-os.companion.theme', value); } catch { /* optional preference */ }
}

function renderSelectors() {
  const projectSelect = $('#project-select');
  const taskSelect = $('#task-select');
  projectSelect.innerHTML = `<option value="">Select Project…</option>${catalog.projects.map((project) => `<option value="${esc(project.kind)}:${esc(project.id)}">${esc(project.title)} · ${esc(project.domain)}</option>`).join('')}`;
  projectSelect.value = selectedProject ? `${selectedProject.kind}:${selectedProject.id}` : '';
  const tasks = selectedProject
    ? catalog.tasks.filter((task) => task.projectId === selectedProject.id && task.domain === selectedProject.domain)
    : [];
  taskSelect.innerHTML = `<option value="">Select Task…</option>${tasks.map((task) => `<option value="${esc(task.id)}">${esc(task.title)} · ${esc(task.status || 'status unknown')}</option>`).join('')}`;
  taskSelect.value = selectedTask?.id || '';
  taskSelect.disabled = !selectedProject;
}

function contextSummary(applicationId, context) {
  if (!context) return { resource:'—', detail:'—', freshness:'disconnected' };
  const typed = context.typed_context || {};
  if (applicationId === 'vscode') {
    return {
      resource: String(typed.active_file_uri || context.active_resource?.uri || 'No active file').split(/[\\/]/).pop(),
      detail: `${typed.git_branch || 'branch unknown'} · ${typed.repository || 'repository unknown'}`,
      freshness: context.freshness || 'unknown',
    };
  }
  if (applicationId === 'microsoft-word') {
    return {
      resource: typed.document_name || context.document_or_project_identity?.name || 'Unknown document',
      detail: `${typed.file_cloud_source || 'source unknown'} · ${typed.modified_state ?? 'modified unknown'}`,
      freshness: typed.document_freshness?.state || context.freshness || 'unknown',
    };
  }
  if (applicationId === 'adobe-premiere-pro') {
    return {
      resource: typed.active_sequence?.name || typed.active_project?.name || 'No active project',
      detail: `${typed.active_project?.name || 'project unknown'} · ${context.selection_metadata?.count ?? 'unknown'} selected`,
      freshness: context.freshness || 'unknown',
    };
  }
  return { resource:'—', detail:'—', freshness:'unknown' };
}

function renderBridgeState() {
  const applicationId = activeApplication();
  const adapter = applicationId ? bridgeState.adapters?.[applicationId] : null;
  const context = activeContext();
  const connected = Boolean(adapter?.connected && context);
  const stale = Boolean(adapter?.stale || bridgeState.bridge?.stale);
  const label = applicationId ? APPLICATION_NAMES[applicationId] : 'STANDALONE';
  const pill = $('#bridge-state');
  pill.textContent = `${label} · ${connected ? 'CONNECTED' : stale ? 'STALE' : 'DISCONNECTED'}`;
  pill.classList.toggle('is-good', connected);
  pill.classList.toggle('is-bad', !connected);
  document.querySelectorAll('[data-target]').forEach((button) => button.classList.toggle('is-active', button.dataset.target === (applicationId || '')));
  const fresh = freshnessFor(context, { connected, stale, age_ms: adapter?.age_ms }, Date.now());
  const summary = contextSummary(applicationId, context);
  $('#context-strip').innerHTML = [
    ['EXTERNAL APPLICATION', `${label} · ${connected ? 'connected' : stale ? 'stale' : 'not connected'}`],
    ['PROJECT / DOCUMENT / SEQUENCE', summary.resource],
    ['APPLICATION DETAIL', summary.detail],
    ['FRESHNESS', `${fresh.label} · ${fresh.age_ms ?? 'unknown'} ms`],
    ['NATIVE WINDOW', `${nativeState.mode || currentMode} · ${nativeState.attached ? 'following target' : 'not attached'}`],
    ['AGENT CORE', bridgeState.agent_core?.status || 'NOT_CONNECTED'],
  ].map(([name, value]) => `<div><small>${esc(name)}</small><b title="${esc(value)}">${esc(value)}</b></div>`).join('');
  const banner = $('#stale-banner');
  if (!applicationId) {
    banner.hidden = false;
    banner.textContent = 'STANDALONE — no live external application context is shown. Project/Task pins remain available.';
  } else if (!connected) {
    banner.hidden = false;
    banner.textContent = `${label} is ${stale ? 'STALE' : 'DISCONNECTED'}. Old application context is removed from the live profile; the prior context is not displayed as current.`;
  } else {
    banner.hidden = true;
  }
  $('#lifecycle-text').textContent = connected
    ? `${label} published ${context.context_id}; bridge age ${adapter?.age_ms ?? 'unknown'} ms.`
    : `${label} has no live authenticated context at this moment.`;
  $('#warning-body').textContent = catalog.warnings?.length
    ? `Catalog warnings: ${catalog.warnings.map((warning) => typeof warning === 'string' ? warning : warning.message || warning.code || JSON.stringify(warning)).join(' · ')}`
    : 'No bridge or catalog warnings.';
  renderProfile(applicationId, context, connected, fresh);
  renderShared(applicationId, context);
  renderCompact(applicationId, connected);
  renderCapabilities(applicationId, context);
  renderNativeState();
}

function dl(rows) {
  return `<dl class="cp-kv">${rows.map(([label, value]) => `<dt>${esc(label)}</dt><dd>${value === null || value === undefined || value === '' ? UNKNOWN : value}</dd>`).join('')}</dl>`;
}

function listValue(value) {
  if (!Array.isArray(value)) return value === null || value === undefined ? UNKNOWN : esc(value);
  return value.length ? value.map((item) => `<code>${esc(typeof item === 'string' ? item : JSON.stringify(item))}</code>`).join('<br>') : 'none reported';
}

function renderProfile(applicationId, context, connected, fresh) {
  const schema = context?.typed_context_schema || (applicationId ? adapterFor(applicationId, () => bridgeState)?.identity?.typed_contract : null);
  $('#profile-schema').textContent = schema || 'NO ADAPTER';
  $('#profile-title').textContent = applicationId ? `${APPLICATION_NAMES[applicationId]} context` : 'No adapter selected';
  if (!applicationId || !context || !connected) {
    $('#external-context-body').innerHTML = `<div class="cp-empty">${applicationId ? `No live ${esc(APPLICATION_NAMES[applicationId])} context. Reconnect or Refresh in the source adapter.` : 'Standalone / No Adapter. Choose an installed professional application to follow.'}</div>`;
    return;
  }
  const typed = context.typed_context || {};
  let rows;
  if (applicationId === 'vscode') {
    const selection = typed.selection || context.selection_metadata;
    const diagnostics = typed.diagnostics_summary || {};
    rows = [
      ['Context ID', `<code>${esc(context.context_id)}</code>`],
      ['Workspace roots', listValue(typed.workspace_roots)],
      ['Repository', esc(typed.repository)],
      ['Branch / commit', contextValue(`${typed.git_branch || 'detached/unknown'} · ${typed.git_commit || 'unknown'}`)],
      ['Active file', esc(typed.active_file_uri)],
      ['Language / dirty', contextValue(`${typed.active_file_language || 'unsupported / none'} · ${typed.active_file_dirty === true ? 'dirty' : typed.active_file_dirty === false ? 'clean' : 'unknown'}`)],
      ['Selection range', selection ? esc(`${formatRange(selection)} · ${selection.length ?? 'unknown'} chars · ${selection.content_sha256 ? `sha256 ${selection.content_sha256.slice(0, 12)}…` : 'hash unavailable'}`) : 'no selection metadata'],
      ['Diagnostics', `errors ${diagnostics.errors ?? 'unknown'} · warnings ${diagnostics.warnings ?? 'unknown'} · info ${diagnostics.infos ?? 'unknown'}`],
      ['Freshness', esc(`${fresh.label} · observed ${context.observed_at}`)],
      ['Permissions', esc(Object.entries(context.permissions || {}).map(([key, value]) => `${key}=${value}`).join(' · '))],
      ['Provenance', esc((context.provenance || []).join(' · '))],
    ];
  } else if (applicationId === 'microsoft-word') {
    rows = [
      ['Context ID', `<code>${esc(context.context_id)}</code>`],
      ['Document', esc(typed.document_name)],
      ['URI / identity', `${esc(typed.document_uri)}<br><code>${esc(typed.document_identity)}</code>`],
      ['File / cloud source', esc(typed.file_cloud_source)],
      ['Mode / modified', `${esc(typed.document_mode)} · modified ${esc(typed.modified_state)}`],
      ['Selection', esc(`${typed.selection?.length ?? 'unknown'} chars · ${typed.selection?.content_sha256 ? `sha256 ${typed.selection.content_sha256.slice(0, 12)}…` : 'hash unavailable'} · ${typed.selection?.paragraph_count ?? 'unknown'} paragraph(s)`)],
      ['Section / heading', esc(typed.paragraph_context?.heading)],
      ['Heading outline', typed.heading_outline?.supported ? listValue(typed.heading_outline.items) : 'UNKNOWN_UNSUPPORTED / explicit probe only'],
      ['Freshness', esc(`${fresh.label} · observed ${context.observed_at}`)],
      ['Read support', supportBadges(typed.read_support)],
      ['Permissions', esc(Object.entries(context.permissions || {}).map(([key, value]) => `${key}=${value}`).join(' · '))],
      ['Provenance', esc((context.provenance || []).join(' · '))],
    ];
  } else {
    const project = typed.active_project || {};
    const sequence = typed.active_sequence;
    const clips = sequence?.clips || [];
    rows = [
      ['Context ID', `<code>${esc(context.context_id)}</code>`],
      ['Active project', esc(project.name)],
      ['Project path / identity', `${esc(project.path)}<br><code>${esc(project.identity)}</code>`],
      ['Project dirty', project.dirty === null || project.dirty === undefined ? UNKNOWN : esc(project.dirty)],
      ['Active sequence', sequence ? esc(sequence.name) : UNKNOWN],
      ['Sequence identity', esc(sequence?.identity)],
      ['Settings / resolution', sequence?.settings ? `<code>${esc(JSON.stringify(sequence.settings))}</code>` : UNKNOWN],
      ['Playhead / in / out', esc(`playhead ${displayTime(sequence?.playhead)} · in ${displayTime(sequence?.in_point)} · out ${displayTime(sequence?.out_point)}`)],
      ['Tracks', esc(`video ${sequence?.video_track_count ?? 'unknown'} · audio ${sequence?.audio_track_count ?? 'unknown'}`)],
      ['Selected clips', clips.length ? clips.map((clip) => `<div><b>${esc(clip.name || clip.clip_id || 'unnamed host clip')}</b> · ${esc(clip.clip_id || 'identity unavailable')} · start ${esc(displayTime(clip.start_time))} · end ${esc(displayTime(clip.end_time))} · duration ${esc(displayTime(clip.duration))}</div>`).join('') : 'none reported'],
      ['Selection truncation', esc(sequence?.selection_truncated === true ? 'yes — bounded context' : 'no / unknown')],
      ['Host API probe', supportBadges(typed.host_api?.probe)],
      ['Freshness', esc(`${fresh.label} · observed ${context.observed_at}`)],
      ['Permissions', esc(Object.entries(context.permissions || {}).map(([key, value]) => `${key}=${value}`).join(' · '))],
    ];
  }
  $('#external-context-body').innerHTML = dl(rows);
}

function contextValue(value) {
  return value ? esc(value) : UNKNOWN;
}

function formatRange(selection) {
  if (!selection) return 'No range';
  if (Array.isArray(selection.start) && Array.isArray(selection.end) && selection.start.length >= 2 && selection.end.length >= 2) {
    return `${selection.start[0] + 1}:${selection.start[1] + 1} → ${selection.end[0] + 1}:${selection.end[1] + 1}`;
  }
  return 'host-defined range';
}

function supportBadges(support) {
  if (!support || typeof support !== 'object' || !Object.keys(support).length) return UNKNOWN;
  return `<div class="cp-support-grid">${Object.entries(support).map(([key, value]) => {
    const ok = value === true || value?.supported === true;
    const detail = value && typeof value === 'object' ? value.reason || '' : '';
    return `<span class="cp-support ${ok ? 'is-true' : 'is-false'}" title="${esc(detail)}">${esc(key)} · ${ok ? 'supported/reported' : 'unsupported/unknown'}</span>`;
  }).join('')}</div>`;
}

function renderShared(applicationId, context) {
  if (applicationId === 'adobe-premiere-pro') {
    const shared = context ? bridgeState.shared_timeline : null;
    $('#shared-title').textContent = shared ? 'Explicit timeline context' : 'Nothing shared';
    $('#shared-body').innerHTML = shared
      ? `<div><b>${esc(shared.selection_count)} selected clip(s)</b> · shared at ${esc(shared.shared_at)} · sha256 ${esc(shared.content_sha256?.slice(0, 16) || 'unknown')}…</div><pre class="cp-selection">${esc(prettyJson(shared.summary))}</pre><div class="cp-note">Metadata only. No media bytes or complete asset library were uploaded.</div>`
      : '<div class="cp-empty">No timeline context has been shared. Click Share Timeline Context in the Premiere UXP bridge and confirm.</div>';
    return;
  }
  const shared = (applicationId === 'vscode' || applicationId === 'microsoft-word') && context ? bridgeState.shared_selection : null;
  $('#shared-title').textContent = shared ? 'Explicit selection share' : 'Nothing shared';
  if (!shared) {
    $('#shared-body').innerHTML = '<div class="cp-empty">No selection text has been shared. Length, range and hash above are metadata; automatic context never contains selected text.</div>';
    return;
  }
  const source = shared.active_file_uri || shared.active_resource?.name || shared.active_resource?.uri || 'Selection';
  $('#shared-body').innerHTML = `<div><b>${esc(String(source).split(/[\\/]/).pop())}</b> · ${esc(shared.length)} chars · shared at ${esc(shared.shared_at)}</div><div class="cp-note">Explicit user action only · sha256 ${esc(shared.content_sha256)}</div><pre class="cp-selection">${esc(shared.text)}</pre>`;
}

function prettyJson(value) {
  if (typeof value !== 'string') return JSON.stringify(value, null, 2);
  try { return JSON.stringify(JSON.parse(value), null, 2); } catch { return value; }
}

function displayTime(value) {
  if (value === null || value === undefined) return 'UNKNOWN_UNSUPPORTED';
  if (typeof value !== 'object') return String(value);
  return value.timecode || value.seconds || value.ticks || JSON.stringify(value);
}

function renderCapabilities(applicationId, context) {
  if (!applicationId) {
    $('#capability-body').innerHTML = '<div class="cp-empty">No application adapter selected. Code, document and video capabilities must not be conflated.</div>';
    return;
  }
  const capabilities = context?.capabilities || CAPABILITY_DECLARATIONS[applicationId];
  if (!capabilities) return;
  $('#capability-body').innerHTML = `<dl class="cp-kv">
    <dt>Read</dt><dd>${listValue(capabilities.read)}</dd>
    <dt>Events</dt><dd>${listValue(capabilities.event_subscriptions)}</dd>
    <dt>Explicit action</dt><dd>${listValue(capabilities.explicit_user_action || capabilities.explicit)}</dd>
    <dt>Write</dt><dd>${esc(capabilities.write || 'unsupported')}</dd>
    <dt>Propose edit</dt><dd>${esc(capabilities.proposeEdit || 'unsupported')}</dd>
    <dt>Apply approved</dt><dd>${esc(capabilities.applyApprovedEdit || 'unsupported')}</dd>
    <dt>Revision</dt><dd>${esc(capabilities.revision_model)}</dd>
    <dt>Conflict</dt><dd>${esc(capabilities.conflict_handling)}</dd>
    <dt>Freshness</dt><dd>${esc(capabilities.freshness)}</dd>
    <dt>Unavailable</dt><dd>${esc(capabilities.unavailable_reason || 'none reported')}</dd>
  </dl>`;
}

function renderTask() {
  if (!selectedTask) {
    $('#task-title').textContent = selectedProject ? 'Select a Task' : 'Select a Project and Task';
    $('#task-subtitle').textContent = selectedProject ? 'No Task is inferred from an application context, filename, document, branch or sequence.' : 'Companion reads the same typed Ref as the Personal OS Task Workspace.';
    $('#task-source').textContent = 'UNLINKED';
    $('#task-axes').innerHTML = '';
    $('#task-story').innerHTML = '<div><small>PROJECT</small><b>Unlinked</b></div><div><small>TASK</small><b>Unlinked</b></div><div><small>NEXT</small><b>Choose a Project and Task manually.</b></div>';
    $('#collaboration-grid').innerHTML = '<div><small>RUNS</small><b>NOT_CONNECTED</b></div><div><small>APPROVALS</small><b>NONE REPORTED</b></div><div><small>RECEIPTS</small><b>NONE</b></div><div><small>EVIDENCE</small><b>NONE</b></div>';
    renderCompact(activeApplication(), Boolean(activeContext()));
    return;
  }
  const workspace = taskDetail?.workspace || {};
  const task = workspace.task || {};
  const domain = workspace.domain_payload?.data || {};
  const commands = taskDetail?.commands?.items || [];
  $('#task-title').textContent = task.title || selectedTask.title;
  $('#task-subtitle').textContent = `${task.task_kind || selectedTask.kind} · ${selectedProject?.kind}:${selectedProject?.id} › task:${selectedTask.id}`;
  $('#task-source').textContent = workspace.status === 'ready' || workspace.status === 'partial' ? 'OWNER READBACK' : 'PARTIAL / UNKNOWN';
  $('#task-axes').innerHTML = [
    ['TASK', task.task_status || selectedTask.status],
    ['EXECUTION', task.execution_status || selectedTask.execution],
    ['VERIFICATION', task.verification_status || selectedTask.verification],
    ['ACCEPTANCE', task.acceptance_status || selectedTask.acceptance],
  ].map(([label, value]) => `<div class="cp-axis"><small>${label}</small><b>${esc(value || 'unknown')}</b></div>`).join('');
  const activity = Array.isArray(workspace.activity) ? workspace.activity : [];
  const runs = Array.isArray(workspace.workflow_runs) ? workspace.workflow_runs : [];
  const receipts = Array.isArray(workspace.receipts) ? workspace.receipts : [];
  const evidence = Array.isArray(workspace.evidence_refs) ? workspace.evidence_refs : [];
  const artifacts = Array.isArray(workspace.artifacts) ? workspace.artifacts : [];
  const situation = activity[0] ? `${activity[0].kind || activity[0].source || 'event'} · ${activity[0].status || activity[0].at || 'observed'}` : (runs[0] ? `Run ${runs[0].run_id} · ${runs[0].run_status || 'unknown'}` : 'No execution event reported');
  $('#task-story').innerHTML = `<div><small>PROJECT GOAL / OBJECTIVE</small><b>${esc(projectDetail?.project?.objective || selectedProject?.summary || 'Not reported')}</b></div><div><small>CURRENT SITUATION · OBSERVED</small><b>${esc(situation)}</b></div><div><small>NEXT · OWNER-REPORTED OR UNKNOWN</small><b>${esc(domain.next_action || task.required_action || 'Not reported by current Owner API')}</b></div>`;
  const linkedRuns = runs.map((run) => `<li><b>Workflow / Relay run</b> · ${esc(run.run_id)} · ${esc(run.run_status || 'unknown')}</li>`).join('');
  const approvalEvents = activity.filter((event) => /(^|[_.-])(approval|proposal|decision)([_.-]|$)/i.test(String(event.kind || event.type || '')));
  const approvalRows = approvalEvents.map((event) => `<li>${esc(event.kind || event.type)} · ${esc(event.status || event.actor || 'reported')} · ${esc(event.at || '')}</li>`).join('');
  const receiptRows = receipts.map((receipt) => `<li>${esc(receipt.receipt_id)} · execution ${esc(receipt.execution_status || 'unknown')} · acceptance ${esc(receipt.acceptance_status || 'pending')}</li>`).join('');
  const commandRows = commands.map((item) => `<li>${esc(item.command || item.receipt_kind || 'command')} · ${esc(item.status || 'unknown')} · ${esc(item.receipt_id || 'no receipt yet')}</li>`).join('');
  const evidenceRows = evidence.map((item) => `<li>Evidence · ${esc(typeof item === 'string' ? item : item.id || JSON.stringify(item))}</li>`).join('');
  const artifactRows = artifacts.map((item) => `<li>Artifact · ${esc(item.artifact_id || item.id || JSON.stringify(item))}</li>`).join('');
  $('#collaboration-grid').innerHTML = `
    <div><small>EXACT TaskRef-LINKED RUNS</small><ul>${linkedRuns || '<li>No exact TaskRef-linked run reported</li>'}</ul></div>
    <div><small>APPROVAL / PROPOSAL EVENTS</small><ul>${approvalRows || '<li>No explicit approval or proposal event returned for this TaskRef</li>'}</ul></div>
    <div><small>RECEIPTS / QUEUED COMMANDS</small><ul>${receiptRows}${commandRows}${!receiptRows && !commandRows ? '<li>No receipt or command returned</li>' : ''}</ul></div>
    <div><small>EVIDENCE / ARTIFACTS</small><ul>${evidenceRows}${artifactRows}${!evidenceRows && !artifactRows ? '<li>No Evidence or Artifact bound</li>' : ''}</ul></div>`;
  $('#open-project').href = `${apiBase}/#/projects/${encodeURIComponent(selectedProject.kind)}:${encodeURIComponent(selectedProject.id)}`;
  $('#open-task').href = `${apiBase}/#/projects/${encodeURIComponent(selectedProject.kind)}:${encodeURIComponent(selectedProject.id)}/tasks/${encodeURIComponent(selectedTask.id)}`;
  $('#open-activity').href = `${apiBase}/#/activity`;
  renderCompact(activeApplication(), Boolean(activeContext()));
}

function renderCompact(applicationId, connected) {
  $('#compact-app').textContent = applicationId ? `${APPLICATION_NAMES[applicationId]} · ${connected ? 'LIVE' : 'STALE / DISCONNECTED'}` : 'NO ADAPTER';
  $('#compact-task').textContent = selectedTask ? `${selectedProject?.title || selectedProject?.id || 'Project'} / ${selectedTask.title}` : 'UNLINKED';
  const workspace = taskDetail?.workspace || {};
  const task = workspace.task || {};
  const required = task.required_action;
  $('#compact-needs').textContent = required || 'NONE REPORTED (does not mean false)';
}

function renderNativeState() {
  const node = $('#native-state');
  if (!node) return;
  const attached = Boolean(nativeState.attached);
  node.innerHTML = `<dt>Native mode</dt><dd>${esc(nativeState.mode || currentMode)}</dd><dt>Target</dt><dd>${esc(nativeState.target_label || (attached ? 'attached' : 'not attached / standalone'))}</dd><dt>Tracker</dt><dd>${esc(nativeState.tracker || 'browser preview')}</dd><dt>Z-order</dt><dd>${esc(nativeState.z_order || 'not-native')}</dd><dt>Bounds</dt><dd>${esc(nativeState.bounds || 'host-reported only')}</dd>`;
}

async function loadCatalog() {
  try {
    catalog = await bridgeFetch('/v1/pos/catalog');
    const pins = loadPins();
    selectedProject = catalog.projects.find((project) => pins?.project_ref?.kind === project.kind && pins?.project_ref?.id === project.id) || null;
    selectedTask = selectedProject ? catalog.tasks.find((task) => task.id === pins?.task_ref?.id && task.projectId === selectedProject.id) || null : null;
    renderSelectors();
  } catch (error) {
    $('#project-select').innerHTML = `<option value="">Personal OS API unavailable: ${esc(error.message)}</option>`;
  }
}

async function loadSelectedProject() {
  projectDetail = null;
  if (!selectedProject) return;
  try {
    const payload = await bridgeFetch(`/v1/pos/project?kind=${encodeURIComponent(selectedProject.kind)}&id=${encodeURIComponent(selectedProject.id)}`);
    projectDetail = payload.data || payload;
  } catch { projectDetail = null; }
}

async function loadSelectedTask() {
  taskDetail = null;
  if (selectedTask) {
    try { taskDetail = await bridgeFetch(`/v1/pos/task?id=${encodeURIComponent(selectedTask.id)}`); } catch { taskDetail = null; }
  }
  renderTask();
}

async function poll() {
  try {
    bridgeState = await bridgeFetch('/v1/state');
  } catch {
    bridgeState = { bridge: { connected: false, stale: true, age_ms: null }, active_application: '', adapters: {}, context: null, shared_selection: null, shared_timeline: null, agent_core: { status: 'NOT_CONNECTED' } };
  }
  renderBridgeState();
}

async function selectTarget(applicationId) {
  try {
    await bridgeFetch('/v1/overlay/target', { method: 'POST', body: JSON.stringify({ application_id: applicationId || '' }) });
    bridgeState.active_application = applicationId || '';
    postNative({ type: 'companion-target', application_id: applicationId || '' });
    await poll();
  } catch (error) {
    toast(`Target change failed: ${error.message}`);
  }
}

$('#project-select').addEventListener('change', async (event) => {
  const separator = event.target.value.indexOf(':');
  const kind = event.target.value.slice(0, separator);
  const id = event.target.value.slice(separator + 1);
  selectedProject = catalog.projects.find((project) => project.kind === kind && project.id === id) || null;
  selectedTask = null;
  savePins();
  renderSelectors();
  await loadSelectedProject();
  renderTask();
});
$('#task-select').addEventListener('change', async (event) => {
  selectedTask = catalog.tasks.find((task) => task.id === event.target.value && task.projectId === selectedProject?.id) || null;
  savePins();
  await loadSelectedTask();
});
$('#pin-context').addEventListener('click', () => { savePins(); toast('Pinned ProjectRef / TaskRef saved as UI selection only.'); });
$('#copy-context').addEventListener('click', async () => {
  const applicationId = activeApplication();
  const context = activeContext();
  const summaryContext = context ? contextSummary(applicationId, context) : null;
  const summary = JSON.stringify({
    project_ref: currentProjectRef(),
    task_ref: selectedTask ? { kind: 'task', id: selectedTask.id } : null,
    application: applicationId || null,
    live: Boolean(context),
    resource: summaryContext?.resource || null,
    detail: summaryContext?.detail || null,
    boundary: 'metadata_summary_no_selection_text_no_media_bytes_no_credentials',
  }, null, 2);
  try { await navigator.clipboard.writeText(summary); toast('Context summary copied. It excludes selection text, media bytes and credentials.'); }
  catch { toast(summary); }
});
$('#refresh-context').addEventListener('click', async () => {
  if (!activeApplication()) { toast('No application adapter is selected.'); return; }
  try {
    await bridgeFetch('/v1/context/refresh-request', { method: 'POST', body: JSON.stringify({ application_id: activeApplication() }) });
    toast(`Refresh requested from ${APPLICATION_NAMES[activeApplication()]} adapter.`);
  } catch (error) { toast(`Refresh request failed: ${error.message}`); }
});
$('#open-project').addEventListener('click', (event) => { if (!selectedProject) event.preventDefault(); });
$('#open-task').addEventListener('click', (event) => { if (!selectedTask) event.preventDefault(); });
$('#intent-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const objective = $('#intent-objective').value.trim();
  if (!objective) return;
  try {
    const payload = await bridgeFetch('/v1/pos/task-intent', {
      method: 'POST',
      headers: { 'X-POS-Request-Id': `ui-${crypto.randomUUID()}` },
      body: JSON.stringify({ objective, project_ref: currentProjectRef() }),
    });
    $('#intent-result').textContent = `TaskIntent ${payload.data?.intent_id || ''} queued. It is not a formal Task.`;
    $('#intent-objective').value = '';
    toast('TaskIntent queued through the Personal OS Owner API.');
  } catch (error) { $('#intent-result').textContent = `TaskIntent was not queued: ${error.message}`; }
});
document.addEventListener('click', (event) => {
  const modeButton = event.target.closest('[data-mode]');
  if (modeButton) {
    setMode(modeButton.dataset.mode);
    if (modeButton.dataset.mode === 'standalone') void selectTarget('');
    return;
  }
  const targetButton = event.target.closest('[data-target]');
  if (targetButton) {
    if (!targetButton.dataset.target) setMode('standalone');
    else if (currentMode === 'standalone') setMode('overlay');
    void selectTarget(targetButton.dataset.target);
    return;
  }
  const themeButton = event.target.closest('[data-theme-set]');
  if (themeButton) { applyTheme(themeButton.dataset.themeSet); return; }
  if (event.target.closest('[data-action="hide"]')) {
    postNative({ type: 'companion-hide' });
    toast('Hide request sent to the native Companion host.');
  }
});
$('#opacity').addEventListener('input', (event) => {
  postNative({ type: 'companion-opacity', opacity: Number(event.target.value) / 100 });
});
document.addEventListener('keydown', (event) => {
  if (event.key !== 'Escape') return;
  if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName)) return;
  if (currentMode === 'expanded' || currentMode === 'overlay') setMode('compact');
});

let savedTheme = 'p5';
try { savedTheme = localStorage.getItem('personal-os.companion.theme') || 'p5'; } catch { /* default */ }
applyTheme(savedTheme);
setMode('reserved', false);
await loadCatalog();
await loadSelectedProject();
await loadSelectedTask();
await poll();
setInterval(poll, 1000);
