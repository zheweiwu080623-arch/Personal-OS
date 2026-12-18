import { sameRef } from './refs.mjs';
import { buildResearchTaskContent } from '../../modules/research-hub/research-task-content.js';
import { buildLearningTaskContent } from '../../modules/learning-hub/learning-task-content.js';

export const DOMAIN_HIERARCHY_VIEW_SCHEMA = 'personal-os.domain-hierarchy-view.v1';
export const ACTION_INBOX_VIEW_SCHEMA = 'personal-os.action-inbox.v1';

export class WorkspaceQueryError extends Error {
  constructor(message, status = 400) {
    super(message);
    this.name = 'WorkspaceQueryError';
    this.status = status;
  }
}

function paramValues(params, name) {
  if (!params) return [];
  if (typeof params.getAll === 'function') return params.getAll(name).flatMap((value) => String(value).split(',')).map((value) => value.trim()).filter(Boolean);
  const value = params[name];
  if (Array.isArray(value)) return value.flatMap((item) => String(item).split(',')).map((item) => item.trim()).filter(Boolean);
  return value === undefined || value === null || value === ''
    ? []
    : String(value).split(',').map((item) => item.trim()).filter(Boolean);
}

function param(params, name, fallback = '') {
  const values = paramValues(params, name);
  return values.length ? values[0] : fallback;
}

function publicTask(task) {
  if (!task) return null;
  return {
    ...task,
    project_ref: task.project_ref || null,
  };
}

function sortTasks(items, sort) {
  const priority = { HIGH: 3, MEDIUM: 2, LOW: 1 };
  const copy = [...items];
  if (sort === 'title_asc') return copy.sort((a, b) => a.title.localeCompare(b.title));
  if (sort === 'priority_desc') return copy.sort((a, b) => (priority[b.priority] || 0) - (priority[a.priority] || 0));
  if (sort === 'due_asc') {
    return copy.sort((a, b) => {
      if (!a.due_at && !b.due_at) return 0;
      if (!a.due_at) return 1;
      if (!b.due_at) return -1;
      return String(a.due_at).localeCompare(String(b.due_at));
    });
  }
  if (sort !== 'updated_desc') throw new WorkspaceQueryError('unsupported sort');
  return copy.sort((a, b) => String(b.updated_at || '').localeCompare(String(a.updated_at || '')));
}

function taskPriorityRank(value) {
  if (typeof value === 'number' || /^[0-3]$/.test(String(value))) {
    return ({ 0: 4, 1: 3, 2: 2, 3: 1 })[Number(value)] || 0;
  }
  const normalized = String(value || '').toUpperCase();
  if (normalized === 'URGENT') return 4;
  if (normalized === 'HIGH') return 3;
  if (normalized === 'MEDIUM') return 2;
  if (normalized === 'LOW') return 1;
  return 0;
}

function taskGroupBucket(task = {}) {
  const status = String(task.task_status || '').toLowerCase();
  const hasDependencyEvidence = (
    (Array.isArray(task.dependencies) && task.dependencies.length > 0)
    || (Array.isArray(task.dependency_details) && task.dependency_details.length > 0)
  );
  const dependencyBlocked = task.is_blocked_by_dependencies === true
    || (hasDependencyEvidence && typeof task.is_blocked_by_dependencies !== 'boolean');
  if (status === 'done' || status === 'cancelled') return 6;
  if (task.requires_user_action === true) return 0;
  if (status === 'in_progress') return 1;
  if (status === 'ready' && !dependencyBlocked) return 2;
  if (status === 'waiting_review') return 3;
  if (status === 'blocked' || dependencyBlocked) return 4;
  return 5;
}

/**
 * Pure in-group ordering. Group ownership is decided before calling this
 * function; this never sorts across Projects, Courses or other primary objects.
 */
export function sortTasksInGroup(tasks) {
  return (Array.isArray(tasks) ? tasks : [])
    .map((task, index) => ({ task, index }))
    .sort((left, right) => {
      const bucket = taskGroupBucket(left.task) - taskGroupBucket(right.task);
      if (bucket) return bucket;
      const priority = taskPriorityRank(right.task?.priority) - taskPriorityRank(left.task?.priority);
      if (priority) return priority;
      const leftDue = Date.parse(String(left.task?.due_at || ''));
      const rightDue = Date.parse(String(right.task?.due_at || ''));
      const leftTime = Number.isFinite(leftDue) ? leftDue : Number.POSITIVE_INFINITY;
      const rightTime = Number.isFinite(rightDue) ? rightDue : Number.POSITIVE_INFINITY;
      if (leftTime !== rightTime) return leftTime - rightTime;
      return left.index - right.index;
    })
    .map(({ task }) => task);
}

function decodeCursor(cursor) {
  if (!cursor) return 0;
  try {
    const value = JSON.parse(Buffer.from(cursor, 'base64url').toString('utf8'));
    if (!Number.isInteger(value.offset) || value.offset < 0) throw new Error('invalid');
    return value.offset;
  } catch {
    throw new WorkspaceQueryError('cursor is invalid');
  }
}

function encodeCursor(offset) {
  return Buffer.from(JSON.stringify({ offset }), 'utf8').toString('base64url');
}

function pagination(params, items) {
  const limitValue = Number(param(params, 'limit', '50'));
  if (!Number.isInteger(limitValue) || limitValue < 1 || limitValue > 200) {
    throw new WorkspaceQueryError('limit must be an integer between 1 and 200');
  }
  const offset = decodeCursor(param(params, 'cursor'));
  const page = items.slice(offset, offset + limitValue);
  const next = offset + page.length < items.length ? encodeCursor(offset + page.length) : null;
  return {
    items: page,
    total_count: items.length,
    returned_count: page.length,
    page_size: limitValue,
    truncated: next !== null,
    next_cursor: next,
  };
}

function dueBoundary(value, name) {
  if (!value) return null;
  const time = Date.parse(value);
  if (!Number.isFinite(time)) throw new WorkspaceQueryError(`${name} must be an ISO timestamp`);
  return time;
}

export function listProjects(snapshot, params = {}) {
  const domains = new Set(paramValues(params, 'domain').map((value) => value.toLowerCase()));
  const kinds = new Set(paramValues(params, 'kind').map((value) => value.toLowerCase()));
  const query = param(params, 'q').toLowerCase();
  const taskCounts = new Map();
  for (const task of snapshot.tasks) {
    if (!task.project_ref) continue;
    const key = `${task.project_ref.kind}:${task.project_ref.id}`;
    const counts = taskCounts.get(key) || { open: 0, blocked: 0, done: 0, total: 0 };
    counts.total += 1;
    if (['done', 'cancelled'].includes(task.task_status)) counts.done += task.task_status === 'done' ? 1 : 0;
    else counts.open += 1;
    if (task.task_status === 'blocked' || task.is_blocked_by_dependencies === true) counts.blocked += 1;
    taskCounts.set(key, counts);
  }
  const items = snapshot.projects
    .filter((project) => !domains.size || domains.has(project.domain))
    .filter((project) => !kinds.size || kinds.has(project.ref.kind))
    .filter((project) => !query || `${project.title} ${project.objective}`.toLowerCase().includes(query))
    .map((project) => ({
      ...project,
      task_counts: taskCounts.get(`${project.ref.kind}:${project.ref.id}`)
        || { open: 0, blocked: 0, done: 0, total: 0 },
    }));
  const page = pagination(params, items);
  return {
    schema: 'personal-os.project-list.v1',
    generated_at: snapshot.generated_at,
    status: snapshot.status,
    items: page.items,
    ...page,
    warnings: snapshot.warnings,
  };
}

export function findProject(snapshot, kind, id) {
  return snapshot.projects.find((project) => project.ref.kind === kind && project.ref.id === id) || null;
}

export function projectDetail(snapshot, kind, id) {
  const project = findProject(snapshot, kind, id);
  if (!project) return null;
  const tasks = snapshot.tasks.filter((task) => sameRef(task.project_ref, project.ref));
  const linkedRuns = snapshot.runs.filter((run) => sameRef(run.project_ref, project.ref));
  const unlinkedRuns = linkedRuns.filter((run) => run.link_state === 'unlinked' && !run.task_ref);
  return {
    schema: 'personal-os.project-detail.v1',
    generated_at: snapshot.generated_at,
    status: snapshot.status,
    project,
    task_counts: {
      open: tasks.filter((task) => !['done', 'cancelled'].includes(task.task_status)).length,
      blocked: tasks.filter((task) => task.task_status === 'blocked').length,
      done: tasks.filter((task) => task.task_status === 'done').length,
      total: tasks.length,
    },
    tasks: tasks.map(publicTask),
    unlinked_runs: unlinkedRuns,
    warnings: snapshot.warnings,
  };
}

export function listProjectTasks(snapshot, kind, id, params = {}) {
  const project = findProject(snapshot, kind, id);
  if (!project) return null;
  return listTasks(snapshot, params, { projectRef: project.ref });
}

export function listTasks(snapshot, params = {}, { projectRef = null } = {}) {
  const statuses = new Set(paramValues(params, 'task_status').map((value) => value.toLowerCase()));
  const domains = new Set(paramValues(params, 'domain').map((value) => value.toLowerCase()));
  const priorities = new Set(paramValues(params, 'priority').map((value) => value.toUpperCase()));
  const projectKind = param(params, 'project_kind');
  const projectId = param(params, 'project_id');
  const query = param(params, 'q').toLowerCase();
  const dueBefore = dueBoundary(param(params, 'due_before'), 'due_before');
  const dueAfter = dueBoundary(param(params, 'due_after'), 'due_after');
  const filtered = snapshot.tasks.filter((task) => {
    if (projectRef && !sameRef(task.project_ref, projectRef)) return false;
    if (statuses.size && !statuses.has(task.task_status)) return false;
    if (domains.size && !domains.has(String(task.domain).toLowerCase())) return false;
    if (priorities.size && !priorities.has(task.priority)) return false;
    if (projectKind && task.project_ref?.kind !== projectKind) return false;
    if (projectId && task.project_ref?.id !== projectId) return false;
    if (query && !`${task.task_id} ${task.title} ${task.objective} ${task.task_kind}`.toLowerCase().includes(query)) return false;
    const due = task.due_at ? Date.parse(task.due_at) : NaN;
    if (dueBefore !== null && (!Number.isFinite(due) || due > dueBefore)) return false;
    if (dueAfter !== null && (!Number.isFinite(due) || due < dueAfter)) return false;
    return true;
  });
  const sorted = sortTasks(filtered, param(params, 'sort', 'updated_desc'));
  const page = pagination(params, sorted);
  return {
    schema: 'personal-os.task-list.v1',
    generated_at: snapshot.generated_at,
    status: snapshot.status,
    source_revision: { task_ledger_revision: snapshot.revisions.task_ledger_revision },
    source_revisions: snapshot.source_revisions || snapshot.revisions,
    items: page.items.map(publicTask),
    ...page,
    warnings: snapshot.warnings,
  };
}

export function getTask(snapshot, taskId) {
  return snapshot.tasks.find((task) => task.task_id === taskId) || null;
}

export function taskRuns(snapshot, taskId) {
  if (!getTask(snapshot, taskId)) return null;
  return snapshot.runs.filter((run) => run.task_ref?.id === taskId);
}

export function taskArtifacts(snapshot, taskId) {
  if (!getTask(snapshot, taskId)) return null;
  return snapshot.artifacts.filter((artifact) => (
    artifact.task_id === taskId
    || (Array.isArray(artifact.task_ids) && artifact.task_ids.includes(taskId))
  ));
}

export function taskReceipts(snapshot, taskId) {
  if (!getTask(snapshot, taskId)) return null;
  return snapshot.receipts.filter((receipt) => receipt.task_id === taskId);
}

export function taskWorkspace(snapshot, taskId) {
  const task = getTask(snapshot, taskId);
  if (!task) return null;
  const project = task.project_ref
    ? findProject(snapshot, task.project_ref.kind, task.project_ref.id)
    : null;
  const runs = taskRuns(snapshot, taskId);
  const artifacts = taskArtifacts(snapshot, taskId);
  const receipts = taskReceipts(snapshot, taskId);
  const blocks = snapshot.blocks.filter((block) => block.task_id === taskId);
  const researchContent = task.domain === 'research'
    ? buildResearchTaskContent(task, snapshot.domainSources?.researchState)
    : null;
  const learningContent = task.domain === 'learning'
    ? buildLearningTaskContent(task, {
      learningIndex: snapshot.domainSources?.learningIndex,
      blocks: snapshot.blocks,
    })
    : null;
  const activity = [
    ...snapshot.activity.filter((event) => event.task_id === taskId),
    ...runs.map((run) => ({
      event_id: `run:${run.run_id}`,
      kind: 'workflow_run',
      actor: 'agent-relay',
      at: run.finished_at || run.started_at,
      task_id: taskId,
      run_id: run.run_id,
      status: run.run_status,
    })),
    ...receipts.map((receipt) => ({
      event_id: `receipt:${receipt.receipt_id}`,
      kind: 'execution_receipt',
      actor: receipt.source,
      at: receipt.issued_at,
      task_id: taskId,
      receipt_id: receipt.receipt_id,
    })),
  ];
  return {
    schema: 'personal-os.task-workspace.v1',
    generated_at: snapshot.generated_at,
    status: snapshot.status,
    source_revisions: snapshot.source_revisions || snapshot.revisions,
    task,
    domain_payload: {
      domain: task.domain,
      type: researchContent
        ? 'research_task_content'
        : learningContent ? 'learning_task_content' : 'task_summary',
      data: researchContent || learningContent || {
        task_kind: task.task_kind,
        objective: task.objective,
        project: project ? { ref: project.ref, title: project.title } : null,
      },
      boundary: researchContent || learningContent
        ? (researchContent || learningContent).boundary
        : (task.project_ref ? 'read_only' : 'unavailable'),
    },
    workflow_runs: runs,
    artifacts,
    evidence_refs: Array.isArray(task.evidence_refs) ? task.evidence_refs : [],
    receipts,
    schedule_blocks: blocks,
    activity,
    warnings: snapshot.warnings,
  };
}

export function inboxView(snapshot) {
  return {
    schema: 'personal-os.workspace-inbox.v1',
    generated_at: snapshot.generated_at,
    status: snapshot.status,
    intents: snapshot.intents,
    proposals: snapshot.proposals,
    decisions: snapshot.decisions,
    action_inbox: snapshot.action_inbox || [],
    warnings: snapshot.warnings,
  };
}

export function domainHierarchyView(snapshot, domain = '') {
  const requested = String(domain || '').trim();
  const domains = snapshot.domain_hierarchies?.domains || {};
  if (requested && !Object.prototype.hasOwnProperty.call(domains, requested)) {
    throw new WorkspaceQueryError('unsupported hierarchy domain');
  }
  return {
    schema: DOMAIN_HIERARCHY_VIEW_SCHEMA,
    generated_at: snapshot.generated_at,
    status: snapshot.status,
    source_revisions: snapshot.source_revisions || snapshot.revisions,
    ...(requested ? { domain: requested, hierarchy: domains[requested] } : { domains }),
    relations: snapshot.domain_hierarchies?.relations || [],
    warnings: snapshot.warnings,
  };
}

export function actionInboxView(snapshot) {
  return {
    schema: ACTION_INBOX_VIEW_SCHEMA,
    generated_at: snapshot.generated_at,
    status: snapshot.status,
    items: snapshot.action_inbox || [],
    warnings: snapshot.warnings,
  };
}
