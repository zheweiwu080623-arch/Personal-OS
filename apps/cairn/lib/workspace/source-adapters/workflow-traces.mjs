import { resolveProjectRef, taskRef, workflowRunRef } from '../refs.mjs';
import { combineStatus, freshnessFromStatus } from '../cache.mjs';
import { acceptanceStatus, runStatus, verificationStatus } from '../status.mjs';

function safeExcerpt(value, limit = 240) {
  return String(value ?? '').replace(/\s+/g, ' ').trim().slice(0, limit);
}

function safeBounded(value, depth = 0) {
  if (depth > 4) return '[bounded]';
  if (typeof value === 'string') return value.slice(0, 1000);
  if (Array.isArray(value)) return value.slice(0, 20).map((item) => safeBounded(item, depth + 1));
  if (value && typeof value === 'object') {
    const out = {};
    for (const [key, item] of Object.entries(value).slice(0, 40)) {
      if (/token|secret|password|credential|authorization/i.test(key)) continue;
      out[key] = safeBounded(item, depth + 1);
    }
    return out;
  }
  return value;
}

function safeSteps(run) {
  const rows = Array.isArray(run.steps) ? run.steps : Array.isArray(run.nodes) ? run.nodes : [];
  return rows.slice(0, 50).map((step, index) => ({
    step_id: String(step.step_id || step.id || `step_${index + 1}`),
    name: safeExcerpt(step.name || step.role || step.id || `Step ${index + 1}`, 120),
    executor: step.executor && typeof step.executor === 'object' ? {
      kind: safeExcerpt(step.executor.kind, 30),
      id: safeExcerpt(step.executor.id, 120),
      label: safeExcerpt(step.executor.label, 120),
    } : null,
    status: safeExcerpt(step.status, 40),
    at: step.at || null,
    input_summary: step.input_summary === undefined ? null : safeBounded(step.input_summary),
    output: step.output && typeof step.output === 'object' ? safeBounded(step.output) : {},
    diff: step.diff === undefined || step.diff === null ? null : safeBounded(step.diff),
    duration_ms: Math.max(0, Number(step.duration_ms || 0)),
    attempts: Math.max(0, Number(step.attempts || 0)),
    max_attempts: Math.max(1, Number(step.max_attempts || 1)),
    error: step.error ? safeExcerpt(step.error, 240) : null,
    receipt_ref: step.receipt_ref || null,
  }));
}

export function normalizeRun(raw, {
  freshness = 'unknown',
  revision = null,
  updatedAt = null,
  source = 'agent-relay.trace',
} = {}) {
  const ref = workflowRunRef(raw?.run_id, raw?.task_type);
  if (!ref) {
    return {
      run: null,
      warning: {
        code: 'workflow_run_invalid_id',
        source: 'agent-relay.trace',
        status: 'partial',
        message: 'A Run without a valid stable ID was omitted.',
      },
    };
  }
  const domain = String(raw.domain || (
    raw.task_type === 'research' || raw.task_type === 'research_decision'
      ? 'research'
      : raw.task_type === 'learning' ? 'learning' : 'schedule'
  ));
  const linkedTask = raw.task_ref?.kind === 'task'
    ? taskRef(raw.task_ref.id, raw.task_ref.label)
    : null;
  const resolvedProject = resolveProjectRef(raw.project_ref, { domain });
  return {
    run: {
      schema: 'personal-os.workflow-run.v2',
      run_id: ref.id,
      ref,
      task_type: String(raw.task_type || 'unknown'),
      domain,
      project_ref: resolvedProject.ref,
      task_ref: linkedTask,
      link_state: linkedTask ? 'linked' : 'unlinked',
      run_status: runStatus(raw),
      verification_status: verificationStatus(raw.verification_status),
      acceptance_status: acceptanceStatus(raw),
      changeset_id: raw.changeset_id || null,
      started_at: raw.started_at || null,
      finished_at: raw.finished_at || null,
      total_ms: Math.max(0, Number(raw.total_ms || 0)),
      steps: safeSteps(raw),
      source,
      source_revision: revision,
      updated_at: updatedAt || raw.last_updated_at || raw.finished_at || raw.started_at || null,
      freshness,
      boundary: 'real_untested',
    },
    warning: resolvedProject.warning,
  };
}

export function readWorkflowTrace(source) {
  const warnings = [];
  const payload = source?.data;
  const freshness = freshnessFromStatus(source?.status);
  const revision = String(payload?.generated_at || source?.updated_at || '') || null;
  if (source?.status !== 'available' && source?.status !== 'stale') {
    warnings.push({
      code: 'workflow_trace_unavailable',
      source: source?.source || 'agent-relay.trace',
      status: source?.status || 'unavailable',
      message: 'Workflow Run history is unavailable; an empty list would be misleading.',
    });
  }
  if (payload && !Array.isArray(payload.runs)) {
    warnings.push({
      code: 'workflow_trace_invalid_shape',
      source: source?.source || 'agent-relay.trace',
      status: 'unavailable',
      message: 'The Run trace does not contain a runs list.',
    });
  }
  const runs = [];
  for (const row of Array.isArray(payload?.runs) ? payload.runs : []) {
    const normalized = normalizeRun(row, {
      freshness,
      revision,
      updatedAt: payload?.generated_at || source?.updated_at || null,
      source: source?.source || 'agent-relay.trace',
    });
    if (normalized.run) runs.push(normalized.run);
    if (normalized.warning) warnings.push(normalized.warning);
  }
  const status = combineStatus(warnings, [source]);
  return {
    runs,
    warnings,
    generated_at: payload?.generated_at || null,
    revision,
    updated_at: source?.updated_at || payload?.generated_at || null,
    status,
    freshness: freshnessFromStatus(status),
  };
}
