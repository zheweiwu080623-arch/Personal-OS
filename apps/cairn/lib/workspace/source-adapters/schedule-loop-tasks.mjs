import {
  artifactRef,
  entityRef,
  parseEntityRef,
  resolveProjectRef,
  sameRef,
  taskRef,
} from '../refs.mjs';
import { combineStatus, freshnessFromStatus } from '../cache.mjs';
import {
  acceptanceStatus,
  taskStatus,
  verificationStatus,
} from '../status.mjs';

const RESEARCH_KINDS = new Set([
  'research', 'literature', 'question', 'protocol', 'experiment', 'memo', 'writing',
]);
const CODE_KINDS = new Set([
  'code', 'coding', 'software', 'programming', 'engineering', 'repository', 'bug', 'feature',
]);
const VIDEO_KINDS = new Set(['video', 'editing', 'production']);
const DOCUMENT_KINDS = new Set(['doc', 'document', 'documentation', 'writing', 'report']);

function inferDomain(task, projectRefValue) {
  const explicit = String(task.domain || '').toLowerCase();
  if (explicit) return explicit === 'research' || explicit === 'learning' ? explicit : 'schedule';
  const kind = String(task.task_kind || '').toLowerCase();
  if (kind === 'learning') return 'learning';
  if (RESEARCH_KINDS.has(kind)) return 'research';
  if (projectRefValue?.kind === 'learning_project') return 'learning';
  if (projectRefValue?.kind === 'research_project') return 'research';
  return 'schedule';
}

function hierarchyDomainFor(raw, domain) {
  const explicit = String(raw?.domain || domain || '').toLowerCase();
  const kind = String(raw?.task_kind || '').toLowerCase();
  if (explicit === 'research') return 'research';
  if (explicit === 'learning') return 'learning';
  if (explicit === 'engineering' || explicit === 'code') return 'code';
  if (explicit === 'video') return 'video';
  if (['doc', 'docs', 'document', 'documents'].includes(explicit)) return 'documents';
  if (RESEARCH_KINDS.has(kind)) return 'research';
  if (kind === 'learning') return 'learning';
  if (CODE_KINDS.has(kind)) return 'code';
  if (VIDEO_KINDS.has(kind)) return 'video';
  if (DOCUMENT_KINDS.has(kind)) return 'documents';
  return null;
}

function asSet(values) {
  if (values instanceof Set) return values;
  return new Set(Array.isArray(values) ? values.map(String) : []);
}

function asMap(value) {
  if (value instanceof Map) return value;
  if (value && typeof value === 'object' && !Array.isArray(value)) return new Map(Object.entries(value));
  return new Map();
}

function addUniqueRef(refs, ref) {
  if (ref && !refs.some((item) => sameRef(item, ref))) refs.push(ref);
}

function rawDependencyText(value) {
  if (typeof value === 'string') return value.trim().slice(0, 200);
  if (value && typeof value === 'object' && !Array.isArray(value)) {
    return `${String(value.kind || '?')}:${String(value.id || '?')}`.slice(0, 200);
  }
  return String(value ?? '').slice(0, 200);
}

function normalizeDependency(value, { knownTaskIds, knownTaskStatuses }) {
  let candidate = null;
  let parsed = null;
  let wasLegacyString = false;
  let reason = '';

  if (typeof value === 'string') {
    const text = value.trim();
    parsed = parseEntityRef(text);
    candidate = parsed?.kind === 'task' ? parsed : taskRef(text);
    if (!candidate && parsed && parsed.kind !== 'task') reason = 'dependency_ref_not_task';
    else if (!candidate) reason = 'dependency_task_id_unresolved';
    wasLegacyString = true;
  } else if (value && typeof value === 'object' && !Array.isArray(value)) {
    parsed = parseEntityRef(value);
    if (parsed?.kind === 'task') candidate = parsed;
    else if (parsed) {
      candidate = parsed;
      reason = 'dependency_ref_not_task';
    } else {
      reason = 'dependency_ref_unresolved';
    }
  } else {
    reason = 'dependency_value_invalid';
  }

  const taskCandidate = candidate?.kind === 'task' ? candidate : null;
  const resolved = Boolean(taskCandidate && knownTaskIds.has(taskCandidate.id));
  if (!resolved && !reason) reason = 'dependency_task_not_in_snapshot';
  const originConfidence = taskCandidate
    ? (wasLegacyString ? 'explicit_mapping' : 'authoritative')
    : 'unresolved';
  const targetStatus = resolved ? (knownTaskStatuses.get(taskCandidate.id) || null) : null;
  const evaluated = resolved && Boolean(targetStatus);
  const satisfied = evaluated ? targetStatus === 'done' : null;

  return {
    raw: rawDependencyText(value),
    ref: candidate,
    task_ref: taskCandidate,
    resolved,
    confidence: resolved ? originConfidence : 'unresolved',
    origin_confidence: originConfidence,
    reason: resolved ? null : (reason || 'dependency_unresolved'),
    target_task_status: targetStatus,
    satisfied,
    state: !resolved ? 'unresolved' : (evaluated ? (satisfied ? 'satisfied' : 'blocked') : 'unknown'),
    blocks: resolved ? !Boolean(satisfied) : true,
  };
}

function normalizeDependencies(values, {
  warnings, taskId, knownTaskIds, knownTaskStatuses,
}) {
  const details = [];
  const seen = new Set();
  for (const value of Array.isArray(values) ? values : []) {
    const detail = normalizeDependency(value, { knownTaskIds, knownTaskStatuses });
    const key = detail.ref ? `${detail.ref.kind}:${detail.ref.id}` : `raw:${detail.raw}`;
    if (seen.has(key)) continue;
    seen.add(key);
    details.push(detail);
    if (!detail.resolved) {
      warnings.push({
        code: detail.reason === 'dependency_ref_not_task'
          ? 'task_dependency_not_task_ref'
          : 'task_dependency_unresolved',
        source: 'schedule-loop.tasks',
        status: 'partial',
        task_id: taskId,
        dependency_id: detail.task_ref?.id || detail.ref?.id || null,
        message: detail.reason === 'dependency_ref_not_task'
          ? 'A Task dependency referenced a non-Task entity and remains unresolved.'
          : 'A Task dependency could not be matched to an exact Task ID in the loaded snapshot.',
      });
    }
  }
  return details;
}

function normalizeLearningPrerequisites(values, { knownLearningUnitIds }) {
  const details = [];
  const seen = new Set();
  for (const value of Array.isArray(values) ? values : []) {
    const parsed = parseEntityRef(value);
    let ref = parsed?.kind === 'learning_unit' ? parsed : null;
    let reason = '';
    if (!ref && typeof value === 'string' && knownLearningUnitIds.has(value.trim())) {
      ref = entityRef('learning_unit', value.trim());
    }
    if (!ref) {
      reason = parsed ? 'prerequisite_not_learning_unit' : 'prerequisite_not_exact_learning_unit_ref';
    } else if (!knownLearningUnitIds.has(ref.id)) {
      reason = 'prerequisite_unit_not_in_snapshot';
    }
    const resolved = Boolean(ref && !reason);
    const detail = {
      raw: rawDependencyText(value),
      ref: ref || parsed || null,
      resolved,
      reason: resolved ? null : reason,
    };
    const key = detail.ref ? `${detail.ref.kind}:${detail.ref.id}` : `raw:${detail.raw}`;
    if (seen.has(key)) continue;
    seen.add(key);
    details.push(detail);
  }
  return details;
}

function normalizeContextRefs(rawContextRefs, {
  warnings, taskId, projectRefValue,
}) {
  const refs = [];
  for (const value of Array.isArray(rawContextRefs) ? rawContextRefs : []) {
    const parsed = parseEntityRef(value);
    if (parsed) {
      addUniqueRef(refs, parsed);
    } else if (value !== null && value !== undefined && String(value).trim()) {
      warnings.push({
        code: 'context_ref_unresolved',
        source: 'schedule-loop.tasks',
        status: 'partial',
        task_id: taskId,
        message: 'A Task context reference lacked a provable entity kind and was omitted.',
      });
    }
  }
  addUniqueRef(refs, projectRefValue);
  return refs;
}

function normalizeParentRef(rawParentRef, { warnings, taskId }) {
  if (rawParentRef === null || rawParentRef === undefined || rawParentRef === '') return null;
  const ref = parseEntityRef(rawParentRef);
  if (ref) return ref;
  warnings.push({
    code: 'parent_ref_unresolved',
    source: 'schedule-loop.tasks',
    status: 'partial',
    task_id: taskId,
    message: 'A Task parent reference lacked a provable entity kind or stable ID and was retained as unassigned.',
  });
  return null;
}

function normalizeArtifacts(values, warnings, taskId) {
  const out = [];
  for (const value of Array.isArray(values) ? values : []) {
    const rawId = value && typeof value === 'object'
      ? value.id || value.artifact_id || value.artifactId
      : value;
    const ref = artifactRef(rawId, value && typeof value === 'object' ? value.label : undefined);
    if (ref) out.push({ ...ref, task_id: taskId });
    else if (rawId) warnings.push({
      code: 'artifact_ref_unaddressable',
      source: 'schedule-loop.tasks',
      status: 'partial',
      message: 'An artifact reference without a stable non-path ID was omitted.',
    });
  }
  return out;
}

function dependencyRelations(ref, details) {
  return details.map((detail) => ({
    from_ref: ref,
    to_ref: detail.ref,
    relation_type: 'depends_on',
    source: 'schedule-loop.tasks',
    confidence: detail.confidence,
  }));
}

/**
 * Re-evaluate dependency status against the complete Task set. Only a TaskRef
 * that matches an exact loaded task_id resolves; missing, malformed and
 * non-Task dependencies keep the task blocked.
 */
export function resolveTaskDependencies(tasks, { warnings = [] } = {}) {
  const byId = new Map(
    (Array.isArray(tasks) ? tasks : [])
      .filter((task) => task?.task_id)
      .map((task) => [task.task_id, task]),
  );
  return (Array.isArray(tasks) ? tasks : []).map((task) => {
    const details = (Array.isArray(task.dependency_details) ? task.dependency_details : []).map((detail) => {
      const candidate = detail.ref || detail.task_ref || null;
      const taskCandidate = candidate?.kind === 'task' ? candidate : detail.task_ref || null;
      const target = taskCandidate ? byId.get(taskCandidate.id) || null : null;
      const resolved = Boolean(target);
      const targetStatus = target?.task_status || null;
      const satisfied = resolved ? targetStatus === 'done' : null;
      if (!resolved && taskCandidate) {
        warnings.push({
          code: 'task_dependency_unresolved',
          source: 'schedule-loop.tasks',
          status: 'partial',
          task_id: task.task_id,
          dependency_id: taskCandidate.id,
          message: 'A Task dependency did not match an exact Task ID in the complete snapshot and keeps the task blocked.',
        });
      }
      return {
        ...detail,
        task_ref: taskCandidate,
        resolved,
        confidence: resolved ? (detail.origin_confidence || (
          detail.confidence === 'unresolved' ? 'explicit_mapping' : detail.confidence
        )) : 'unresolved',
        reason: resolved ? null : (detail.reason || 'dependency_task_not_in_snapshot'),
        target_task_status: targetStatus,
        satisfied,
        state: !resolved ? 'unresolved' : (satisfied ? 'satisfied' : 'blocked'),
        blocks: resolved ? !satisfied : true,
      };
    });
    const nonDependencyRelations = (Array.isArray(task.relations) ? task.relations : [])
      .filter((edge) => !(edge.relation_type === 'depends_on' && edge.source === 'schedule-loop.tasks'));
    return {
      ...task,
      dependencies: details
        .filter((detail) => detail.resolved && detail.task_ref)
        .map((detail) => detail.task_ref),
      dependency_details: details,
      unresolved_dependencies: details.filter((detail) => !detail.resolved),
      relations: [...nonDependencyRelations, ...dependencyRelations(task.ref, details)],
      is_blocked_by_dependencies: details.some((detail) => detail.blocks),
    };
  });
}

export function normalizeTask(raw, {
  domainHint = '',
  knownTaskIds = [],
  knownTaskStatuses = new Map(),
  knownLearningUnitIds = [],
} = {}) {
  const warnings = [];
  const ref = taskRef(raw?.task_id, raw?.title);
  if (!ref) {
    return {
      task: null,
      warnings: [{
        code: 'task_id_invalid',
        source: 'schedule-loop.tasks',
        status: 'partial',
        message: 'A Task without a valid task_* ID was omitted.',
      }],
    };
  }
  const ids = asSet(knownTaskIds);
  const statuses = asMap(knownTaskStatuses);
  if (!statuses.has(ref.id)) statuses.set(ref.id, taskStatus(raw));
  const knownUnits = asSet(knownLearningUnitIds);
  const rawProject = raw.project_ref ?? raw.projectRef;
  let domain = inferDomain(raw, rawProject && typeof rawProject === 'object' ? rawProject : null);
  if (domain === 'schedule' && domainHint) domain = domainHint;
  const resolved = resolveProjectRef(rawProject, { domain, label: raw.project_title });
  if (resolved.warning) warnings.push({ ...resolved.warning, task_id: ref.id });
  const projectConfidence = resolved.ref
    ? ((typeof rawProject === 'string' && !parseEntityRef(rawProject)) ? 'explicit_mapping' : 'authoritative')
    : 'unresolved';
  const parentRef = normalizeParentRef(raw.parent_ref, { warnings, taskId: ref.id });
  const contextRefs = normalizeContextRefs(raw.context_refs, {
    warnings, taskId: ref.id, projectRefValue: resolved.ref,
  });
  const dependencyDetails = normalizeDependencies(raw.dependencies, {
    warnings, taskId: ref.id, knownTaskIds: ids, knownTaskStatuses: statuses,
  });
  const prerequisiteDetails = domain === 'learning'
    ? normalizeLearningPrerequisites(raw.prerequisites, { knownLearningUnitIds: knownUnits })
    : [];
  const artifacts = normalizeArtifacts(raw.artifact_refs, warnings, ref.id);
  const relations = dependencyRelations(ref, dependencyDetails);
  if (resolved.ref) {
    relations.push({
      from_ref: ref,
      to_ref: resolved.ref,
      relation_type: 'belongs_to',
      source: 'schedule-loop.tasks',
      confidence: projectConfidence,
    });
  }
  if (parentRef) {
    relations.push({
      from_ref: ref,
      to_ref: parentRef,
      relation_type: 'belongs_to',
      source: 'schedule-loop.tasks',
      confidence: 'authoritative',
    });
  }
  const requiresUserAction = typeof raw.requires_user_action === 'boolean'
    ? raw.requires_user_action
    : null;
  return {
    task: {
      schema: 'personal-os.task.v1',
      task_id: ref.id,
      ref,
      project_ref: resolved.ref,
      parent_ref: parentRef,
      context_refs: contextRefs,
      relations,
      domain,
      hierarchy_domain: hierarchyDomainFor(raw, domain),
      task_kind: String(raw.task_kind || (domain === 'general' ? 'general' : domain)).slice(0, 80),
      title: String(raw.title || ref.id).replace(/\s+/g, ' ').trim().slice(0, 300),
      objective: String(raw.objective || raw.source_ref?.raw_excerpt || '').slice(0, 4000),
      task_status: taskStatus(raw),
      execution_status: raw.execution_status || null,
      verification_status: verificationStatus(raw.verification_status),
      acceptance_status: acceptanceStatus(raw),
      priority: ['LOW', 'MEDIUM', 'HIGH'].includes(raw.priority) ? raw.priority : 'MEDIUM',
      due_at: raw.due_at || raw.deadline || null,
      estimated_minutes: Number.isFinite(Number(raw.estimated_minutes))
        ? Math.max(0, Number(raw.estimated_minutes))
        : null,
      dependencies: dependencyDetails
        .filter((detail) => detail.resolved && detail.task_ref)
        .map((detail) => detail.task_ref),
      dependency_details: dependencyDetails,
      unresolved_dependencies: dependencyDetails.filter((detail) => !detail.resolved),
      is_blocked_by_dependencies: dependencyDetails.some((detail) => detail.blocks),
      prerequisites: Array.isArray(raw.prerequisites) ? [...raw.prerequisites] : [],
      prerequisite_details: prerequisiteDetails,
      requires_user_action: requiresUserAction,
      required_action: typeof raw.required_action === 'string'
        ? raw.required_action.slice(0, 500)
        : null,
      user_action_reason: typeof raw.user_action_reason === 'string'
        ? raw.user_action_reason.slice(0, 1000)
        : null,
      acceptance_criteria: Array.isArray(raw.acceptance_criteria) ? raw.acceptance_criteria : [],
      artifact_refs: artifacts,
      evidence_refs: Array.isArray(raw.evidence_refs) ? raw.evidence_refs : [],
      source_ref: raw.source_ref && typeof raw.source_ref === 'object' ? raw.source_ref : {},
      created_at: raw.created_at || null,
      updated_at: raw.updated_at || null,
      source: raw.source || 'schedule-loop.task-projection',
      source_revision: null,
      freshness: 'unknown',
      boundary: 'read_only',
      requires_user_action_known: requiresUserAction !== null,
    },
    warnings,
  };
}

export function readScheduleTasks(source, {
  knownTaskIds = [],
  knownTaskStatuses = new Map(),
  knownLearningUnitIds = [],
} = {}) {
  const tasks = [];
  const warnings = [];
  const payload = source?.data;
  const freshness = freshnessFromStatus(source?.status);
  const revision = Number.isInteger(payload?.revision)
    ? payload.revision
    : (payload?.revision ?? null);
  if (source?.status !== 'available' && source?.status !== 'stale') {
    warnings.push({
      code: 'task_source_unavailable',
      source: source?.source || 'schedule-loop.tasks',
      status: source?.status || 'unavailable',
      message: 'The ScheduleLoop Task projection is unavailable.',
    });
  }
  const rows = Array.isArray(payload) ? payload : payload?.tasks;
  if (payload && !Array.isArray(rows)) {
    warnings.push({
      code: 'task_projection_invalid_shape',
      source: source?.source || 'schedule-loop.tasks',
      status: 'unavailable',
      message: 'The Task projection does not contain a tasks list.',
    });
  }
  const allIds = asSet(knownTaskIds);
  const statuses = asMap(knownTaskStatuses);
  for (const row of Array.isArray(rows) ? rows : []) {
    const ref = taskRef(row?.task_id);
    if (ref) {
      allIds.add(ref.id);
      statuses.set(ref.id, taskStatus(row));
    }
  }
  for (const row of Array.isArray(rows) ? rows : []) {
    const normalized = normalizeTask(row, {
      knownTaskIds: allIds,
      knownTaskStatuses: statuses,
      knownLearningUnitIds,
    });
    if (normalized.task) {
      tasks.push({
        ...normalized.task,
        source_revision: revision,
        freshness,
      });
    }
    warnings.push(...normalized.warnings);
  }
  const resolvedTasks = resolveTaskDependencies(tasks, { warnings });
  const status = combineStatus(warnings, [source]);
  return {
    tasks: resolvedTasks,
    warnings,
    revision,
    updated_at: source?.updated_at || null,
    status,
    freshness: freshnessFromStatus(status),
  };
}

export function normalizeTaskDependencies(tasks, options = {}) {
  return resolveTaskDependencies(tasks, options);
}
