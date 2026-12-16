import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { dirname, join } from 'node:path';

import {
  DEFAULT_STALE_AFTER_MS,
  combineStatus,
  readJsonSource,
  sourceWarning,
} from './cache.mjs';
import {
  artifactRef,
  resolveProjectRef,
  taskRef,
  workflowRunRef,
} from './refs.mjs';
import { acceptanceStatus, runStatus, verificationStatus } from './status.mjs';
import { readLearningProjects } from './source-adapters/learning-projects.mjs';
import { readResearchProjects } from './source-adapters/research-projects.mjs';
import {
  normalizeTask,
  readScheduleTasks,
} from './source-adapters/schedule-loop-tasks.mjs';
import { readWorkflowTrace } from './source-adapters/workflow-traces.mjs';

function resolveUosRoot({ dataDir = '', env = process.env } = {}) {
  for (const key of ['UNIVERSITY_OS_DATA', 'UOS_DATA_DIR', 'SCHEDULE_LOOP_WRITEBACK_DIR']) {
    const value = String(env[key] || '').trim();
    if (value) return value;
  }
  const projection = String(env.SCHEDULE_LOOP_PROJECTION_PATH || '').trim();
  if (projection) return dirname(dirname(projection));
  return join(String(dataDir || ''), '..', '..', '..', 'systems', 'university-os', 'personal');
}

export function resolveWorkspacePaths({ dataDir = '', env = process.env } = {}) {
  const uosRoot = resolveUosRoot({ dataDir, env });
  const projectionPath = String(
    env.SCHEDULE_LOOP_PROJECTION_PATH || join(uosRoot, 'schedule_loop', 'proposal_view.json'),
  );
  return {
    uosRoot,
    researchState: String(env.WORKSPACE_RESEARCH_STATE_PATH || join(uosRoot, 'store', 'research_workspace.json')),
    learningState: String(env.WORKSPACE_LEARNING_STATE_PATH || join(uosRoot, 'store', 'learning_workspace.json')),
    taskProjection: projectionPath,
    workflowTrace: String(
      env.SCHEDULE_LOOP_RUNS_TRACE_PATH
      || env.SCHEDULE_LOOP_TRACE_PATH
      || join(dirname(projectionPath), 'runs_trace.json'),
    ),
    learningIndex: String(env.LEARNING_LOOP_INDEX_PATH || join(uosRoot, 'learning_loop', 'index.json')),
    researchReceipts: join(uosRoot, 'research_loop', 'receipts'),
    learningReceipts: join(uosRoot, 'learning_loop', 'receipts'),
    intake: String(env.SCHEDULE_LOOP_INTAKE_PATH || join(dataDir, 'schedule-loop', 'intake.jsonl')),
  };
}

function parseLines(text) {
  const rows = [];
  const warnings = [];
  for (const [index, raw] of String(text || '').split(/\r?\n/).entries()) {
    if (!raw.trim()) continue;
    try {
      rows.push(JSON.parse(raw));
    } catch {
      warnings.push({
        code: 'intake_line_invalid',
        source: 'cairn.schedule-loop.intake',
        status: 'partial',
        message: `An intake line at position ${index + 1} is invalid JSON and was omitted.`,
      });
    }
  }
  return { rows, warnings };
}

function readIntake(path, { now, maxAgeMs }) {
  try {
    const stat = statSync(path);
    const parsed = parseLines(readFileSync(path, 'utf8'));
    return {
      status: now() - stat.mtimeMs > maxAgeMs ? 'stale' : 'available',
      rows: parsed.rows,
      warnings: parsed.warnings,
      updated_at: new Date(stat.mtimeMs).toISOString(),
    };
  } catch {
    return {
      status: 'unavailable',
      rows: [],
      warnings: [{
        code: 'intake_unavailable',
        source: 'cairn.schedule-loop.intake',
        status: 'unavailable',
        message: 'The Cairn intake file is not available.',
      }],
      updated_at: null,
    };
  }
}

function readJsonDirectory(path, { source, now, maxAgeMs }) {
  if (!existsSync(path)) {
    return {
      status: 'unavailable',
      items: [],
      warnings: [{
        code: `source_unavailable`,
        source,
        status: 'unavailable',
        message: `${source} is not available.`,
      }],
    };
  }
  let names = [];
  try {
    names = readdirSync(path).filter((name) => name.endsWith('.json')).sort().slice(0, 500);
  } catch {
    return {
      status: 'unavailable',
      items: [],
      warnings: [{
        code: 'source_unavailable',
        source,
        status: 'unavailable',
        message: `${source} is not readable.`,
      }],
    };
  }
  const items = [];
  const warnings = [];
  let stale = false;
  for (const name of names) {
    const read = readJsonSource(join(path, name), { source, now, maxAgeMs });
    if (['available', 'stale'].includes(read.status) && read.data && typeof read.data === 'object') {
      items.push(read.data);
      if (read.status === 'stale') stale = true;
    } else if (read.status !== 'unavailable' || read.reason !== 'missing') {
      warnings.push(sourceWarning(read));
    }
  }
  return { status: stale ? 'stale' : 'available', items, warnings };
}

function normalizeArtifact(item, { source, taskIds }) {
  const rawId = item?.artifact_id || item?.artifactRef?.id || item?.id;
  const ref = artifactRef(rawId, item?.title || item?.label);
  if (!ref) return null;
  const explicitTask = item?.task_id || item?.taskId;
  const related = Array.isArray(item?.tasks)
    ? item.tasks.map((task) => task?.task_id || task?.taskId).filter(Boolean)
    : [];
  const boundTaskIds = [...new Set([explicitTask, ...related].filter((value) => taskIds.has(value)))];
  const taskId = boundTaskIds[0] || null;
  return {
    ...ref,
    task_id: taskId,
    task_ref: taskRef(taskId),
    task_ids: boundTaskIds,
    task_refs: boundTaskIds.map(taskRef).filter(Boolean),
    project_ref: resolveProjectRef(item?.project_ref || item?.project_id, {
      domain: 'learning',
    }).ref,
    changeset_id: item?.changeset_id || null,
    checksum: item?.checksum || null,
    stale: item?.stale === true,
    stale_reason: item?.stale_reason || null,
    boundary: item?.stale === true ? 'stale' : 'read_only',
    source,
    updated_at: item?.updated_at || item?.generated_at || null,
  };
}

function normalizeReceipt(item, { source, domain }) {
  const receiptId = String(item?.receipt_id || item?.id || '').trim();
  if (!/^[A-Za-z0-9_.:-]{3,160}$/.test(receiptId)) return null;
  const linkedTask = taskRef(item?.task_id);
  const boundTaskRefs = (Array.isArray(item?.task_refs) ? item.task_refs : [])
    .map((value) => taskRef(value?.id || value?.task_id || value))
    .filter(Boolean);
  return {
    schema: 'personal-os.execution-receipt.v1',
    receipt_id: receiptId,
    task_id: linkedTask?.id || null,
    task_ref: linkedTask,
    task_refs: boundTaskRefs,
    run_id: item?.run_id || null,
    changeset_id: item?.changeset_id || null,
    project_ref: resolveProjectRef(item?.project_ref, { domain }).ref,
    execution_status: String(item?.execution_status || ''),
    verification_status: verificationStatus(item?.verification_status),
    acceptance_status: acceptanceStatus(item),
    accepted_status: item?.accepted_status || null,
    stale: item?.stale === true,
    issued_at: item?.issued_at || item?.created_at || null,
    artifact_refs: Array.isArray(item?.artifact_refs)
      ? item.artifact_refs.map((row) => artifactRef(row?.id || row?.artifact_id || row?.artifactId || row, row?.label)).filter(Boolean)
      : [],
    source,
    boundary: item?.stale === true ? 'stale' : 'read_only',
  };
}

function normalizeProposal(item) {
  const id = String(item?.changeset_id || '').trim();
  if (!/^[A-Za-z0-9_.:-]{3,160}$/.test(id)) return null;
  const diff = item?.diff && typeof item.diff === 'object' ? item.diff : {};
  const added = Array.isArray(diff.task_changes?.added) ? diff.task_changes.added : [];
  const learningAdded = Array.isArray(diff.learning_tasks?.added) ? diff.learning_tasks.added : [];
  const first = added[0] || learningAdded[0] || null;
  const domain = first ? normalizeTask(first, { domainHint: '' }).task?.domain || null : null;
  const projectRefValue = first?.project_ref || null;
  return {
    proposal_id: id,
    changeset_id: id,
    proposed_by: String(item?.proposed_by || 'unknown').slice(0, 120),
    status: String(item?.status || 'AwaitingApproval'),
    risk_level: item?.risk_level || null,
    domain,
    project_ref: resolveProjectRef(projectRefValue, { domain }).ref,
    task_ref: taskRef(first?.task_id),
    summary: first?.title
      ? `Proposed Task: ${String(first.title).slice(0, 240)}`
      : 'Proposed workspace change',
    changeset: {
      added_blocks: Array.isArray(diff.added) ? diff.added.length : 0,
      moved_blocks: Array.isArray(diff.moved) ? diff.moved.length : 0,
      removed_blocks: Array.isArray(diff.removed) ? diff.removed.length : 0,
      task_changes: added.length + learningAdded.length,
    },
    created_at: item?.created_at || null,
    source: 'schedule-loop.projection',
    boundary: 'read_only',
  };
}

function normalizeIntent(line) {
  const stored = line?.payload?.task_intent;
  const key = String(stored?.idempotency_key || line?.id || '').trim();
  if (!key) return null;
  const rawId = String(stored?.intent_id || line?.id || '').trim();
  const intentId = rawId.startsWith('intent_')
    ? rawId
    : `intent_${Buffer.from(key).toString('hex').slice(0, 24)}`;
  return {
    schema: 'personal-os.task-intent.v1',
    intent_id: intentId,
    task_type: String(stored?.task_type || line?.task_type || 'general'),
    source: stored?.source || (String(line?.source || '').includes('user') ? 'user' : 'system'),
    objective: String(stored?.objective || line?.text || '').slice(0, 4000),
    context_refs: Array.isArray(stored?.context_refs) ? stored.context_refs : [],
    constraints: Array.isArray(stored?.constraints) ? stored.constraints : [],
    idempotency_key: key,
    status: stored?.status || 'queued',
    created_at: stored?.created_at || line?.ts || null,
    source_channel: 'cairn.intake',
    boundary: 'read_only',
  };
}

function decisionFromEvent(event) {
  const kind = String(event?.kind || '');
  if (!['approved', 'rejected', 'applied', 'rolled_back'].includes(kind)) return null;
  return {
    decision: kind === 'approved' ? 'approve' : kind === 'rejected' ? 'reject' : kind === 'rolled_back' ? 'rollback' : 'apply',
    changeset_id: event?.refs?.changeset_id || null,
    snapshot_id: event?.refs?.snapshot_id || null,
    actor: String(event?.actor || 'unknown').slice(0, 120),
    at: event?.ts || null,
    event_id: event?.event_id || null,
    source: 'schedule-loop.projection',
  };
}

/**
 * Build one consistent read snapshot. This function and its adapters only
 * stat/read existing projections; it never opens a ledger for writing, starts
 * Python, or synthesizes an empty success from a missing source.
 */
export function loadWorkspaceSnapshot({
  dataDir = '',
  env = process.env,
  now = () => Date.now(),
  maxAgeMs = Number(env.WORKSPACE_SOURCE_STALE_MS || DEFAULT_STALE_AFTER_MS),
} = {}) {
  const paths = resolveWorkspacePaths({ dataDir, env });
  const generatedAt = new Date(now()).toISOString();
  const sources = {
    researchState: readJsonSource(paths.researchState, { source: 'university-os.research', now, maxAgeMs }),
    learningState: readJsonSource(paths.learningState, { source: 'university-os.learning', now, maxAgeMs }),
    tasks: readJsonSource(paths.taskProjection, { source: 'schedule-loop.tasks', now, maxAgeMs }),
    runs: readJsonSource(paths.workflowTrace, { source: 'agent-relay.trace', now, maxAgeMs }),
    learningIndex: readJsonSource(paths.learningIndex, { source: 'agent-relay.learning-loop', now, maxAgeMs }),
  };
  const research = readResearchProjects(sources.researchState);
  const learning = readLearningProjects(sources.learningState);
  const taskRead = readScheduleTasks(sources.tasks);
  const runs = readWorkflowTrace(sources.runs);
  const warnings = [...research.warnings, ...learning.warnings, ...taskRead.warnings, ...runs.warnings];
  const projects = [...research.projects, ...learning.projects];

  const tasksById = new Map();
  for (const task of taskRead.tasks) tasksById.set(task.task_id, task);
  const learningIndexData = sources.learningIndex.data || {};
  for (const row of Array.isArray(learningIndexData.tasks) ? learningIndexData.tasks : []) {
    const normalized = normalizeTask(row, { domainHint: 'learning' });
    if (normalized.warnings.length) warnings.push(...normalized.warnings);
    if (normalized.task && !tasksById.has(normalized.task.task_id)) {
      tasksById.set(normalized.task.task_id, {
        ...normalized.task,
        source: 'agent-relay.learning-loop',
      });
    }
  }
  const tasks = [...tasksById.values()];
  const taskIds = new Set(tasks.map((task) => task.task_id));

  const researchReceipts = readJsonDirectory(paths.researchReceipts, {
    source: 'university-os.research.receipts', now, maxAgeMs,
  });
  const learningReceipts = readJsonDirectory(paths.learningReceipts, {
    source: 'agent-relay.learning-loop.receipts', now, maxAgeMs,
  });
  const receiptById = new Map();
  for (const row of Array.isArray(learningIndexData.receipts) ? learningIndexData.receipts : []) {
    const normalized = normalizeReceipt(row, { source: 'agent-relay.learning-loop', domain: 'learning' });
    if (normalized) receiptById.set(normalized.receipt_id, normalized);
  }
  for (const row of researchReceipts.items) {
    const normalized = normalizeReceipt(row, { source: 'university-os.research.receipts', domain: 'research' });
    if (normalized) receiptById.set(normalized.receipt_id, normalized);
  }
  for (const row of learningReceipts.items) {
    const normalized = normalizeReceipt(row, { source: 'agent-relay.learning-loop.receipts', domain: 'learning' });
    if (normalized) receiptById.set(normalized.receipt_id, normalized);
  }

  const artifactById = new Map();
  for (const row of Array.isArray(learningIndexData.artifacts) ? learningIndexData.artifacts : []) {
    const normalized = normalizeArtifact(row, {
      source: 'agent-relay.learning-loop', taskIds,
    });
    if (normalized) artifactById.set(normalized.id, normalized);
  }
  for (const task of tasks) {
    for (const ref of task.artifact_refs) {
      if (ref?.id && !artifactById.has(ref.id)) artifactById.set(ref.id, { ...ref, task_id: task.task_id });
    }
  }

  const projection = sources.tasks.data || {};
  const proposals = (Array.isArray(projection.pending_changesets) ? projection.pending_changesets : [])
    .map(normalizeProposal).filter(Boolean);
  const decisions = (Array.isArray(projection.recent_events) ? projection.recent_events : [])
    .map(decisionFromEvent).filter(Boolean);
  const blocks = (Array.isArray(projection.blocks) ? projection.blocks : [])
    .filter((block) => block && typeof block === 'object')
    .slice(0, 500)
    .map((block) => ({
      block_id: String(block.block_id || '').slice(0, 160),
      task_id: taskRef(block.task_id)?.id || null,
      task_ref: taskRef(block.task_id),
      start_time: block.start_time || null,
      end_time: block.end_time || null,
      status: String(block.status || 'Planned').slice(0, 40),
      source: String(block.source || 'unknown').slice(0, 40),
      is_human_locked: block.is_human_locked === true,
    }))
    .filter((block) => block.block_id);
  const activity = (Array.isArray(projection.recent_events) ? projection.recent_events : [])
    .filter((event) => event && typeof event === 'object')
    .slice(0, 100)
    .map((event) => ({
      event_id: String(event.event_id || '').slice(0, 160),
      kind: String(event.kind || '').slice(0, 80),
      actor: String(event.actor || 'unknown').slice(0, 120),
      at: event.ts || null,
      task_id: taskRef(event.refs?.task_id)?.id || null,
      changeset_id: event.refs?.changeset_id || null,
      snapshot_id: event.refs?.snapshot_id || null,
      source: 'schedule-loop.projection',
    }))
    .filter((event) => event.event_id);
  const intake = readIntake(paths.intake, { now, maxAgeMs });
  const intents = intake.rows.map(normalizeIntent).filter(Boolean);
  warnings.push(...researchReceipts.warnings, ...learningReceipts.warnings, ...intake.warnings);
  const indexWarning = sourceWarning(sources.learningIndex, 'Learning Loop index is unavailable or stale.');
  if (indexWarning) warnings.push(indexWarning);
  for (const [key, source] of Object.entries(sources)) {
    if (['researchState', 'learningState', 'tasks', 'runs', 'learningIndex'].includes(key)) {
      const warning = sourceWarning(source);
      if (warning && !warnings.some((row) => row.source === warning.source && row.status === warning.status)) {
        warnings.push(warning);
      }
    }
  }

  const uniqueWarnings = [];
  const seen = new Set();
  for (const warning of warnings.filter(Boolean)) {
    const key = `${warning.code}|${warning.source}|${warning.status}|${warning.task_id || ''}`;
    if (seen.has(key)) continue;
    seen.add(key);
    uniqueWarnings.push(warning);
  }
  const status = combineStatus(uniqueWarnings, Object.values(sources));
  return {
    schema: 'personal-os.workspace-source-snapshot.v1',
    generated_at: generatedAt,
    status,
    sources: Object.fromEntries(Object.entries(sources).map(([key, value]) => [key, {
      source: value.source,
      status: value.status,
      updated_at: value.updated_at,
      reason: value.reason || null,
    }])),
    revisions: {
      task_ledger_revision: taskRead.revision,
      project_revision: research.revision || learning.revision,
      workflow_generated_at: runs.generated_at,
      artifact_generated_at: learningIndexData.generated_at || null,
    },
    domainSources: {
      researchState: sources.researchState.data,
      learningState: sources.learningState.data,
      learningIndex: learningIndexData,
    },
    projects,
    tasks,
    runs: runs.runs,
    artifacts: [...artifactById.values()],
    receipts: [...receiptById.values()],
    blocks,
    activity,
    intents,
    proposals,
    decisions,
    warnings: uniqueWarnings,
  };
}
