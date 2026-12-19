import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { dirname, join } from 'node:path';

import {
  DEFAULT_STALE_AFTER_MS,
  combineStatus,
  freshnessFromStatus,
  readJsonSource,
  sourceWarning,
} from './cache.mjs';
import { buildActionInbox, buildDomainHierarchies } from './hierarchy.mjs';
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
  resolveTaskDependencies,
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
    const baseStatus = now() - stat.mtimeMs > maxAgeMs ? 'stale' : 'available';
    const status = baseStatus === 'available' && parsed.warnings.length ? 'partial' : baseStatus;
    const updatedAt = new Date(stat.mtimeMs).toISOString();
    return {
      source: 'cairn.schedule-loop.intake',
      status,
      freshness: freshnessFromStatus(status),
      rows: parsed.rows,
      warnings: parsed.warnings,
      updated_at: updatedAt,
      revision: updatedAt,
    };
  } catch {
    return {
      source: 'cairn.schedule-loop.intake',
      status: 'unavailable',
      freshness: 'unavailable',
      rows: [],
      warnings: [{
        code: 'intake_unavailable',
        source: 'cairn.schedule-loop.intake',
        status: 'unavailable',
        message: 'The Cairn intake file is not available.',
      }],
      updated_at: null,
      revision: null,
    };
  }
}

function readJsonDirectory(path, { source, now, maxAgeMs }) {
  if (!existsSync(path)) {
    return {
      source,
      status: 'unavailable',
      freshness: 'unavailable',
      items: [],
      warnings: [{
        code: `source_unavailable`,
        source,
        status: 'unavailable',
        message: `${source} is not available.`,
      }],
      updated_at: null,
      revision: null,
    };
  }
  let names = [];
  try {
    names = readdirSync(path).filter((name) => name.endsWith('.json')).sort().slice(0, 500);
  } catch {
    return {
      source,
      status: 'unavailable',
      freshness: 'unavailable',
      items: [],
      warnings: [{
        code: 'source_unavailable',
        source,
        status: 'unavailable',
        message: `${source} is not readable.`,
      }],
      updated_at: null,
      revision: null,
    };
  }
  const items = [];
  const warnings = [];
  let stale = false;
  let latestMtime = 0;
  for (const name of names) {
    const read = readJsonSource(join(path, name), { source, now, maxAgeMs });
    if (['available', 'stale'].includes(read.status) && read.data && typeof read.data === 'object') {
      items.push(read.data);
      if (read.status === 'stale') stale = true;
      const stamp = Date.parse(read.updated_at || '');
      if (Number.isFinite(stamp)) latestMtime = Math.max(latestMtime, stamp);
    } else if (read.status !== 'unavailable' || read.reason !== 'missing') {
      warnings.push(sourceWarning(read));
    }
  }
  const status = stale ? 'stale' : (warnings.length ? 'partial' : 'available');
  const updatedAt = latestMtime ? new Date(latestMtime).toISOString() : null;
  return {
    source,
    status,
    freshness: freshnessFromStatus(status),
    items,
    warnings,
    updated_at: updatedAt,
    revision: updatedAt,
  };
}

function normalizeArtifact(item, {
  source, taskIds, domain = 'learning', freshness = 'unknown', revision = null,
}) {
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
      domain,
    }).ref,
    domain,
    changeset_id: item?.changeset_id || null,
    checksum: item?.checksum || null,
    stale: item?.stale === true,
    stale_reason: item?.stale_reason || null,
    boundary: item?.stale === true ? 'stale' : 'read_only',
    source,
    source_revision: revision,
    freshness: item?.stale === true ? 'stale' : freshness,
    updated_at: item?.updated_at || item?.generated_at || null,
  };
}

function normalizeReceipt(item, {
  source, domain, freshness = 'unknown', revision = null,
}) {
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
    source_revision: revision,
    freshness: item?.stale === true ? 'stale' : freshness,
    boundary: item?.stale === true ? 'stale' : 'read_only',
  };
}

function normalizeProposal(item, {
  freshness = 'unknown', revision = null,
} = {}) {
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
    source_revision: revision,
    freshness,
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
  const runs = readWorkflowTrace(sources.runs);
  const learningIndexData = sources.learningIndex.data || {};
  const knownTaskIds = new Set();
  const taskRows = Array.isArray(sources.tasks.data)
    ? sources.tasks.data
    : (Array.isArray(sources.tasks.data?.tasks) ? sources.tasks.data.tasks : []);
  for (const row of taskRows) {
    const ref = taskRef(row?.task_id);
    if (ref) knownTaskIds.add(ref.id);
  }
  for (const row of Array.isArray(learningIndexData.tasks) ? learningIndexData.tasks : []) {
    const ref = taskRef(row?.task_id);
    if (ref) knownTaskIds.add(ref.id);
  }
  const knownLearningUnitIds = new Set(
    (learning.units || []).map((unit) => unit.ref?.id).filter(Boolean),
  );
  const taskRead = readScheduleTasks(sources.tasks, {
    knownTaskIds,
    knownLearningUnitIds,
  });
  const warnings = [
    ...research.warnings,
    ...learning.warnings,
    ...taskRead.warnings,
    ...runs.warnings,
  ];
  const projects = [...research.projects, ...learning.projects];

  const tasksById = new Map();
  for (const task of taskRead.tasks) tasksById.set(task.task_id, task);
  const learningIndexRevision = String(
    learningIndexData.updated_at || learningIndexData.generated_at || sources.learningIndex.updated_at || '',
  ) || null;
  const learningIndexFreshness = sources.learningIndex.freshness
    || freshnessFromStatus(sources.learningIndex.status);
  for (const row of Array.isArray(learningIndexData.tasks) ? learningIndexData.tasks : []) {
    const normalized = normalizeTask(row, {
      domainHint: 'learning',
      knownTaskIds,
      knownLearningUnitIds,
    });
    if (normalized.warnings.length) warnings.push(...normalized.warnings);
    if (normalized.task && !tasksById.has(normalized.task.task_id)) {
      tasksById.set(normalized.task.task_id, {
        ...normalized.task,
        source: 'agent-relay.learning-loop',
        source_revision: learningIndexRevision,
        freshness: learningIndexFreshness,
      });
    }
  }
  const tasks = resolveTaskDependencies([...tasksById.values()], { warnings });
  const taskIds = new Set(tasks.map((task) => task.task_id));

  const researchReceipts = readJsonDirectory(paths.researchReceipts, {
    source: 'university-os.research.receipts', now, maxAgeMs,
  });
  const learningReceipts = readJsonDirectory(paths.learningReceipts, {
    source: 'agent-relay.learning-loop.receipts', now, maxAgeMs,
  });
  const intake = readIntake(paths.intake, { now, maxAgeMs });
  sources.researchReceipts = researchReceipts;
  sources.learningReceipts = learningReceipts;
  sources.intake = intake;

  const receiptById = new Map();
  for (const row of Array.isArray(learningIndexData.receipts) ? learningIndexData.receipts : []) {
    const normalized = normalizeReceipt(row, {
      source: 'agent-relay.learning-loop',
      domain: 'learning',
      freshness: learningIndexFreshness,
      revision: learningIndexRevision,
    });
    if (normalized) receiptById.set(normalized.receipt_id, normalized);
  }
  for (const row of researchReceipts.items) {
    const normalized = normalizeReceipt(row, {
      source: 'university-os.research.receipts',
      domain: 'research',
      freshness: researchReceipts.freshness || freshnessFromStatus(researchReceipts.status),
      revision: researchReceipts.revision,
    });
    if (normalized) receiptById.set(normalized.receipt_id, normalized);
  }
  for (const row of learningReceipts.items) {
    const normalized = normalizeReceipt(row, {
      source: 'agent-relay.learning-loop.receipts',
      domain: 'learning',
      freshness: learningReceipts.freshness || freshnessFromStatus(learningReceipts.status),
      revision: learningReceipts.revision,
    });
    if (normalized) receiptById.set(normalized.receipt_id, normalized);
  }

  const artifactById = new Map();
  for (const row of Array.isArray(learningIndexData.artifacts) ? learningIndexData.artifacts : []) {
    const normalized = normalizeArtifact(row, {
      source: 'agent-relay.learning-loop',
      taskIds,
      domain: 'learning',
      freshness: learningIndexFreshness,
      revision: learningIndexRevision,
    });
    if (normalized) artifactById.set(normalized.id, normalized);
  }
  for (const task of tasks) {
    for (const ref of task.artifact_refs) {
      if (ref?.id && !artifactById.has(ref.id)) {
        artifactById.set(ref.id, {
          ...ref,
          task_id: task.task_id,
          task_ref: task.ref,
          task_ids: [task.task_id],
          task_refs: [task.ref],
          project_ref: task.project_ref || null,
          domain: task.hierarchy_domain || task.domain || null,
          changeset_id: null,
          checksum: null,
          stale: false,
          stale_reason: null,
          boundary: 'read_only',
          source: task.source,
          source_revision: task.source_revision,
          freshness: task.freshness,
          updated_at: task.updated_at || null,
        });
      }
    }
  }

  const projection = sources.tasks.data || {};
  const taskProjectionFreshness = taskRead.freshness || freshnessFromStatus(sources.tasks.status);
  const proposals = (Array.isArray(projection.pending_changesets) ? projection.pending_changesets : [])
    .map((item) => normalizeProposal(item, {
      freshness: taskProjectionFreshness,
      revision: taskRead.revision,
    }))
    .filter(Boolean);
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
  const rawIntents = intake.rows.map(normalizeIntent).filter(Boolean);
  const intentsById = new Map();
  const duplicateCounts = new Map();
  for (const intent of rawIntents) {
    if (intentsById.has(intent.intent_id)) {
      duplicateCounts.set(intent.intent_id, (duplicateCounts.get(intent.intent_id) || 1) + 1);
    } else {
      intentsById.set(intent.intent_id, intent);
    }
  }
  const intents = [...intentsById.values()];
  if (duplicateCounts.size) {
    warnings.push({
      code: 'intake_duplicate_intents_grouped',
      source: 'cairn.intake',
      status: 'partial',
      message: `Grouped ${duplicateCounts.size} duplicate Intent identity group(s) for projection; raw intake history was not modified.`,
      groups: [...duplicateCounts.entries()].map(([intent_id, count]) => ({ intent_id, count })),
    });
  }
  warnings.push(...researchReceipts.warnings, ...learningReceipts.warnings, ...intake.warnings);
  const indexWarning = sourceWarning(sources.learningIndex, 'Learning Loop index is unavailable or stale.');
  if (indexWarning) warnings.push(indexWarning);
  for (const source of Object.values(sources)) {
    const warning = sourceWarning(source);
    if (warning && !warnings.some((row) => row.source === warning.source && row.status === warning.status)) {
      warnings.push(warning);
    }
  }

  const actionInbox = buildActionInbox({ tasks, proposals });
  const perSource = {
    researchState: {
      source: sources.researchState.source,
      status: sources.researchState.status,
      freshness: sources.researchState.freshness || freshnessFromStatus(sources.researchState.status),
      revision: research.revision || sources.researchState.updated_at || null,
      updated_at: sources.researchState.updated_at || research.updated_at || null,
    },
    learningState: {
      source: sources.learningState.source,
      status: sources.learningState.status,
      freshness: sources.learningState.freshness || freshnessFromStatus(sources.learningState.status),
      revision: learning.revision || sources.learningState.updated_at || null,
      updated_at: sources.learningState.updated_at || learning.updated_at || null,
    },
    tasks: {
      source: sources.tasks.source,
      status: sources.tasks.status,
      freshness: sources.tasks.freshness || freshnessFromStatus(sources.tasks.status),
      revision: taskRead.revision ?? sources.tasks.updated_at ?? null,
      updated_at: sources.tasks.updated_at || null,
    },
    runs: {
      source: sources.runs.source,
      status: sources.runs.status,
      freshness: sources.runs.freshness || freshnessFromStatus(sources.runs.status),
      revision: runs.revision || sources.runs.updated_at || null,
      updated_at: sources.runs.updated_at || runs.generated_at || null,
    },
    learningIndex: {
      source: sources.learningIndex.source,
      status: sources.learningIndex.status,
      freshness: learningIndexFreshness,
      revision: learningIndexRevision,
      updated_at: sources.learningIndex.updated_at || learningIndexData.updated_at || null,
    },
    researchReceipts: {
      source: researchReceipts.source,
      status: researchReceipts.status,
      freshness: researchReceipts.freshness || freshnessFromStatus(researchReceipts.status),
      revision: researchReceipts.revision || null,
      updated_at: researchReceipts.updated_at || null,
    },
    learningReceipts: {
      source: learningReceipts.source,
      status: learningReceipts.status,
      freshness: learningReceipts.freshness || freshnessFromStatus(learningReceipts.status),
      revision: learningReceipts.revision || null,
      updated_at: learningReceipts.updated_at || null,
    },
    intake: {
      source: 'cairn.schedule-loop.intake',
      status: intake.status,
      freshness: intake.freshness || freshnessFromStatus(intake.status),
      revision: intake.revision || null,
      updated_at: intake.updated_at || null,
    },
  };
  const revisions = {
    task_ledger_revision: taskRead.revision,
    project_revision: research.revision || learning.revision,
    research_revision: research.revision,
    learning_revision: learning.revision,
    workflow_generated_at: runs.generated_at,
    artifact_generated_at: learningIndexData.generated_at || null,
  };
  const sourceRevisions = { ...revisions, sources: perSource };
  const domainHierarchies = buildDomainHierarchies({
    generatedAt,
    research,
    learning,
    tasks,
    runs: runs.runs,
    artifacts: [...artifactById.values()],
    warnings,
    sources,
    revisions: perSource,
  });
  warnings.push(...domainHierarchies.warnings);

  const uniqueWarnings = [];
  const seen = new Set();
  for (const warning of warnings.filter(Boolean)) {
    const key = [
      warning.code,
      warning.source,
      warning.status,
      warning.task_id || '',
      warning.dependency_id || '',
      warning.message || '',
    ].join('|');
    if (seen.has(key)) continue;
    seen.add(key);
    uniqueWarnings.push(warning);
  }
  for (const [key, value] of Object.entries(sources)) {
    const meta = perSource[key];
    if (!meta) continue;
    const sourceWarnings = uniqueWarnings.filter((warning) => warning.source === value.source);
    const effective = value.status === 'unavailable'
      ? 'unavailable'
      : value.status === 'stale'
        ? 'stale'
        : (sourceWarnings.length ? 'partial' : value.status);
    meta.freshness = freshnessFromStatus(effective);
  }
  const status = combineStatus(uniqueWarnings, Object.values(sources));
  const sourceStates = Object.fromEntries(Object.entries(sources).map(([key, value]) => {
    const meta = perSource[key] || {};
    return [key, {
      source: value.source,
      status: value.status,
      freshness: meta.freshness || value.freshness || freshnessFromStatus(value.status),
      updated_at: value.updated_at,
      revision: meta.revision ?? null,
      reason: value.reason || null,
      warnings: uniqueWarnings.filter((warning) => warning.source === value.source),
    }];
  }));
  return {
    schema: 'personal-os.workspace-source-snapshot.v1',
    generated_at: generatedAt,
    status,
    sources: sourceStates,
    revisions,
    source_revisions: sourceRevisions,
    domainSources: {
      researchState: sources.researchState.data,
      learningState: sources.learningState.data,
      learningIndex: learningIndexData,
    },
    domain_hierarchies: domainHierarchies,
    action_inbox: actionInbox,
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
