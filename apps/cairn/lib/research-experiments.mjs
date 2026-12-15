// Parallel TEST_ONLY experiment job queue (loop-owned files under the UOS data dir).
// Cairn only writes job requests / cancel flags; the Agent Relay worker runs the
// deterministic fixture runner and records final results into University OS.

import { randomBytes } from 'node:crypto';
import { existsSync, mkdirSync, readdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

export const EXPERIMENT_JOB_SCHEMA = 'personal-os.research.experiment-job.v1';
export const ALLOWED_BUDGETS = Object.freeze([2048, 4096, 8192, 16384]);
export const ALLOWED_FOLD_COUNTS = Object.freeze([3, 5, 10]);
const PROJECT_ID_RE = /^[A-Za-z0-9_-]{3,80}$/;
const JOB_ID_RE = /^exp_[a-z0-9_]+$/;

export function resolveResearchWritebackDir(dataDir) {
  return (
    process.env.UNIVERSITY_OS_DATA
    || process.env.UOS_DATA_DIR
    || process.env.SCHEDULE_LOOP_WRITEBACK_DIR
    || join(String(dataDir || ''), '..', '..', '..', 'systems', 'university-os', 'personal')
  );
}

export function experimentJobsDir(writebackDir) {
  return join(String(writebackDir || ''), 'research_experiments', 'jobs');
}

function readJson(path) {
  try { return JSON.parse(readFileSync(path, 'utf8')); } catch { return null; }
}

function writeJsonAtomic(path, payload) {
  mkdirSync(join(path, '..'), { recursive: true });
  const tmp = `${path}.tmp`;
  writeFileSync(tmp, `${JSON.stringify(payload, null, 2)}\n`, 'utf8');
  renameSync(tmp, path);
}

export function listExperimentJobs(writebackDir, projectId = '') {
  const dir = experimentJobsDir(writebackDir);
  if (!existsSync(dir)) return [];
  const jobs = [];
  for (const name of readdirSync(dir)) {
    if (!name.endsWith('.json')) continue;
    const job = readJson(join(dir, name));
    if (!job || typeof job !== 'object' || !job.job_id) continue;
    if (projectId && job.project_id !== projectId) continue;
    jobs.push(job);
  }
  jobs.sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')));
  return jobs;
}

export function validateExperimentConfig(projectId, config = {}) {
  if (!PROJECT_ID_RE.test(String(projectId || ''))) throw new Error('invalid project_id');
  const budget = Number(config.budget);
  if (!ALLOWED_BUDGETS.includes(budget)) throw new Error('budget must be one of 2048/4096/8192/16384');
  const foldCount = Number(config.fold_count ?? config.folds);
  if (!ALLOWED_FOLD_COUNTS.includes(foldCount)) throw new Error('fold_count must be one of 3/5/10');
  const label = String(config.label || 'experiment').trim().slice(0, 60) || 'experiment';
  if (config.mode && String(config.mode) !== 'TEST_ONLY_SYNTHETIC_FIXTURE') {
    throw new Error('only TEST_ONLY_SYNTHETIC_FIXTURE parallel runs are allowed');
  }
  return { label, budget, fold_count: foldCount, mode: 'TEST_ONLY_SYNTHETIC_FIXTURE' };
}

export function createExperimentJobs(writebackDir, { project_id: projectId, configs } = {}) {
  if (!Array.isArray(configs) || configs.length < 1 || configs.length > 4) {
    throw new Error('configs must contain between 1 and 4 experiment configs');
  }
  const validated = configs.map((config) => validateExperimentConfig(projectId, config));
  const labels = validated.map((item) => item.label);
  if (new Set(labels).size !== labels.length) throw new Error('experiment labels must be unique');
  const dir = experimentJobsDir(writebackDir);
  mkdirSync(dir, { recursive: true });
  const now = new Date().toISOString();
  return validated.map((config) => {
    const job = {
      schema: EXPERIMENT_JOB_SCHEMA,
      job_id: `exp_${Date.now().toString(36)}_${randomBytes(4).toString('hex')}`,
      project_id: projectId,
      label: config.label,
      config,
      status: 'QUEUED',
      created_at: now,
      started_at: null,
      finished_at: null,
      error: null,
      metrics: null,
      result_status: null,
      artifact_refs: [],
      log_ref: null,
      cancel_requested: false,
    };
    writeJsonAtomic(join(dir, `${job.job_id}.json`), job);
    return job;
  });
}

export function requestCancelExperimentJob(writebackDir, jobId) {
  if (!JOB_ID_RE.test(String(jobId || ''))) return null;
  const path = join(experimentJobsDir(writebackDir), `${jobId}.json`);
  const job = readJson(path);
  if (!job) return null;
  if (job.status === 'QUEUED' || job.status === 'RUNNING') {
    job.cancel_requested = true;
    job.cancel_requested_at = new Date().toISOString();
    writeJsonAtomic(path, job);
  }
  return job;
}

export function retryExperimentJob(writebackDir, jobId) {
  if (!JOB_ID_RE.test(String(jobId || ''))) return null;
  const dir = experimentJobsDir(writebackDir);
  const sourcePath = join(dir, `${jobId}.json`);
  const source = readJson(sourcePath);
  if (!source || !source.job_id) return null;
  if (String(source.status || '').toUpperCase() !== 'FAILED') {
    throw new Error('only FAILED experiment jobs can be retried');
  }
  const config = source.config && typeof source.config === 'object' ? source.config : {};
  const retryIndex = Number(source.retry_index || 0) + 1;
  const baseLabel = String(config.label || source.label || 'experiment').trim().slice(0, 48) || 'experiment';
  const [retry] = createExperimentJobs(writebackDir, {
    project_id: source.project_id,
    configs: [{ ...config, label: `${baseLabel} retry ${retryIndex}`.slice(0, 60) }],
  });
  retry.retry_of = source.job_id;
  retry.retry_index = retryIndex;
  writeJsonAtomic(join(dir, `${retry.job_id}.json`), retry);
  return retry;
}
