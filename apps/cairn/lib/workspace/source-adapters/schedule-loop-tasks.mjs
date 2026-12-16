import { artifactRef, resolveProjectRef, taskRef } from '../refs.mjs';
import {
  acceptanceStatus,
  taskStatus,
  verificationStatus,
} from '../status.mjs';

const RESEARCH_KINDS = new Set([
  'research', 'literature', 'question', 'protocol', 'experiment', 'memo', 'writing',
]);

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

export function normalizeTask(raw, { domainHint = '' } = {}) {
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
  const rawProject = raw.project_ref ?? raw.projectRef;
  let domain = inferDomain(raw, rawProject && typeof rawProject === 'object' ? rawProject : null);
  if (domain === 'schedule' && domainHint) domain = domainHint;
  const resolved = resolveProjectRef(rawProject, { domain, label: raw.project_title });
  if (resolved.warning) warnings.push({ ...resolved.warning, task_id: ref.id });
  const artifacts = normalizeArtifacts(raw.artifact_refs, warnings, ref.id);
  return {
    task: {
      schema: 'personal-os.task.v1',
      task_id: ref.id,
      ref,
      project_ref: resolved.ref,
      domain,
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
      dependencies: Array.isArray(raw.dependencies) ? raw.dependencies : [],
      acceptance_criteria: Array.isArray(raw.acceptance_criteria) ? raw.acceptance_criteria : [],
      artifact_refs: artifacts,
      evidence_refs: Array.isArray(raw.evidence_refs) ? raw.evidence_refs : [],
      source_ref: raw.source_ref && typeof raw.source_ref === 'object' ? raw.source_ref : {},
      created_at: raw.created_at || null,
      updated_at: raw.updated_at || null,
      source: raw.source || 'schedule-loop.task-projection',
      boundary: 'read_only',
    },
    warnings,
  };
}

export function readScheduleTasks(source) {
  const tasks = [];
  const warnings = [];
  const payload = source?.data;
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
  for (const row of Array.isArray(rows) ? rows : []) {
    const normalized = normalizeTask(row);
    if (normalized.task) tasks.push(normalized.task);
    warnings.push(...normalized.warnings);
  }
  return {
    tasks,
    warnings,
    revision: Number.isInteger(payload?.revision) ? payload.revision : null,
  };
}
