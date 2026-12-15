// Read-only Research context drawer projection.
//
// Every item comes from a loop/UOS-owned file that is already on disk.  The
// endpoint never starts Python and never mutates University OS or Cairn's
// planner database.  Read payloads are intentionally summarised: the drawer
// needs orientation, while full records remain in University OS.

import { existsSync, readdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { readJsonCached } from './schedule-loop-view.mjs';

export const RESEARCH_CONTEXT_SCHEMA = 'personal-os.research-context.v1';
const PROJECT_ID_RE = /^[A-Za-z0-9_-]{2,100}$/;

function excerpt(value, limit = 240) {
  return String(value ?? '').replace(/\s+/g, ' ').trim().slice(0, limit);
}

export function resolveResearchDataDir({ dataDir = '', env = process.env } = {}) {
  for (const key of ['UNIVERSITY_OS_DATA', 'UOS_DATA_DIR', 'SCHEDULE_LOOP_WRITEBACK_DIR']) {
    const value = String(env[key] || '').trim();
    if (value) return value;
  }
  const projection = String(env.SCHEDULE_LOOP_PROJECTION_PATH || '').trim();
  if (projection) return dirname(dirname(projection));
  return join(String(dataDir || ''), '..', '..', '..', 'systems', 'university-os', 'personal');
}

function jsonFiles(dir) {
  if (!dir || !existsSync(dir)) return [];
  let names = [];
  try { names = readdirSync(dir).filter((name) => name.endsWith('.json')).sort(); }
  catch { return []; }
  return names.map((name) => {
    const payload = readJsonCached(join(dir, name));
    return payload && typeof payload === 'object' ? { name, payload } : null;
  }).filter(Boolean);
}

function runProjectId(run) {
  return String(
    run?.project_ref?.id
    || run?.project_id
    || run?.trigger?.payload?.project_id
    || run?.trigger?.project_id
    || '',
  );
}

function runSummary(run) {
  return {
    run_id: String(run.run_id || ''),
    task_type: String(run.task_type || ''),
    status: String(run.status || ''),
    risk_level: run.risk_level || null,
    changeset_id: run.changeset_id || null,
    total_ms: Number(run.total_ms || 0),
    started_at: run.started_at || '',
    finished_at: run.finished_at || '',
    project_ref: run.project_ref || null,
    artifact_refs: Array.isArray(run.artifact_refs) ? run.artifact_refs : [],
    evidence_refs: Array.isArray(run.evidence_refs) ? run.evidence_refs : [],
  };
}

function draftSummary(file) {
  const draft = file.payload;
  const critic = draft.critic_review && typeof draft.critic_review === 'object'
    ? draft.critic_review
    : (draft.critique && typeof draft.critique === 'object' ? draft.critique : null);
  return {
    draft_id: String(draft.id || draft.draft_id || file.name.replace(/\.json$/i, '')),
    project_id: String(draft.project_id || ''),
    title: excerpt(draft.title, 140),
    objective: excerpt(draft.objective, 300),
    generated_at: draft.generated_at || draft.created_at || '',
    task_id: draft.task_id || null,
    changeset_id: draft.changeset_id || null,
    changeset_status: draft.changeset_status || null,
    fallback_used: Boolean(draft.fallback_used),
    subtask_count: Array.isArray(draft.subtasks) ? draft.subtasks.length : 0,
    critic_review: critic,
  };
}

function proposalBelongs(item, projectId, runChangeSets) {
  if (!item || typeof item !== 'object') return false;
  if (String(item.project_id || '') === projectId) return true;
  if (item.changeset_id && runChangeSets.has(String(item.changeset_id))) return true;
  const diff = item.diff && typeof item.diff === 'object' ? item.diff : {};
  for (const list of [diff.research_decisions?.added, diff.research_memos?.added]) {
    if (!Array.isArray(list)) continue;
    if (list.some((entry) => String(entry?.project_id || '') === projectId)) return true;
  }
  return false;
}

export function buildResearchContext({
  dataDir = '',
  projectId = '',
  env = process.env,
  now = () => new Date().toISOString(),
} = {}) {
  const id = String(projectId || '').trim();
  if (!PROJECT_ID_RE.test(id)) return null;
  const root = resolveResearchDataDir({ dataDir, env });
  const tracePath = String(env.SCHEDULE_LOOP_TRACE_PATH || join(root, 'schedule_loop', 'runs_trace.json'));
  const trace = readJsonCached(tracePath);
  const workflowRuns = (Array.isArray(trace?.runs) ? trace.runs : [])
    .filter((run) => ['research', 'research_decision'].includes(String(run?.task_type || 'research'))
      && runProjectId(run) === id)
    .slice(0, 20)
    .map(runSummary);
  const runChangeSets = new Set(workflowRuns.map((run) => run.changeset_id).filter(Boolean));

  const drafts = jsonFiles(join(root, 'research_drafts'))
    .filter((file) => String(file.payload.project_id || '') === id)
    .map(draftSummary)
    .sort((a, b) => String(b.generated_at).localeCompare(String(a.generated_at)));
  const criticReviews = drafts
    .filter((draft) => draft.critic_review)
    .map((draft) => ({
      draft_id: draft.draft_id,
      title: draft.title,
      verdict: draft.critic_review.verdict || draft.critic_review.status || 'Unknown',
      findings: Array.isArray(draft.critic_review.findings) ? draft.critic_review.findings.slice(0, 12) : [],
      fallback_used: Boolean(draft.critic_review.fallback_used),
      reviewed_at: draft.generated_at,
    }));

  const projectionPath = String(env.SCHEDULE_LOOP_PROJECTION_PATH || join(root, 'schedule_loop', 'proposal_view.json'));
  const projection = readJsonCached(projectionPath);
  const pendingProposals = (Array.isArray(projection?.pending_changesets) ? projection.pending_changesets : [])
    .filter((item) => proposalBelongs(item, id, runChangeSets));

  const experiments = jsonFiles(join(root, 'research_experiments', 'jobs'))
    .map((file) => file.payload)
    .filter((job) => String(job.project_id || '') === id)
    .map((job) => ({
      job_id: String(job.job_id || ''),
      label: excerpt(job.label || job.config?.label, 80),
      status: String(job.status || ''),
      result_status: job.result_status || null,
      retry_of: job.retry_of || null,
      created_at: job.created_at || '',
      finished_at: job.finished_at || '',
      config: job.config && typeof job.config === 'object' ? {
        budget: job.config.budget,
        fold_count: job.config.fold_count,
        mode: job.config.mode,
      } : null,
    }))
    .sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)));

  const receipts = jsonFiles(join(root, 'research_loop', 'receipts'))
    .map((file) => file.payload)
    .filter((receipt) => String(receipt.project_ref?.id || receipt.project_id || '') === id)
    .map((receipt) => ({
      receipt_id: String(receipt.receipt_id || ''),
      changeset_id: receipt.changeset_id || null,
      action: receipt.action || '',
      execution_status: receipt.execution_status || '',
      verification_status: receipt.verification_status || '',
      accepted_status: receipt.accepted_status || 'Pending',
      issued_at: receipt.issued_at || '',
      artifact_refs: Array.isArray(receipt.artifact_refs) ? receipt.artifact_refs : [],
    }))
    .sort((a, b) => String(b.issued_at).localeCompare(String(a.issued_at)));

  return {
    schema: RESEARCH_CONTEXT_SCHEMA,
    generated_at: now(),
    project_id: id,
    workflow_runs: workflowRuns,
    drafts,
    critic_reviews: criticReviews,
    pending_proposals: pendingProposals,
    experiments,
    receipts,
  };
}

