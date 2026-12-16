import { buildResearchTaskContent, researchTaskKind } from './research-task-content.js';
import { renderResearchTaskContent } from './research-task-content-view.js';

const JOB_REF_RE = /^[A-Za-z0-9_.:-]{3,160}$/;

export const researchTaskAdapter = {
  domain: 'research',

  supports(task) {
    return task?.domain === 'research' && Boolean(researchTaskKind(task));
  },

  async loadContent(task, { signal, workspace, repositories } = {}) {
    let current = workspace;
    if (!current && repositories?.tasks?.workspace) {
      current = await repositories.tasks.workspace(task.task_id, { signal });
    }
    const payload = current?.domain_payload;
    if (payload?.domain === 'research'
      && payload?.type === 'research_task_content'
      && payload?.data?.domain === 'research') {
      return payload.data;
    }
    return buildResearchTaskContent(task, null);
  },

  renderContent(root, content) {
    return renderResearchTaskContent(root, content);
  },

  canRetryRun(task, run) {
    const jobId = String(task?.metadata?.experiment_job_id || '').trim();
    return Boolean(
      task?.task_kind === 'experiment'
      && JOB_REF_RE.test(jobId)
      && run?.task_ref?.id === task.task_id
      && (run?.domain === 'research' || run?.task_type === 'research'),
    );
  },

  async retryRun(run, { task, api, signal } = {}) {
    const jobId = String(task?.metadata?.experiment_job_id || '').trim();
    if (!this.canRetryRun(task, run) || !jobId) {
      throw new Error('This Run has no explicit experiment_job_id binding; retry was not queued.');
    }
    const response = await api.post(
      `/api/research/experiments/${encodeURIComponent(jobId)}/retry`,
      {},
      { signal },
    );
    if (response?.ok === false) throw new Error(response.error || 'Research owner rejected retry.');
    return {
      job_id: response?.data?.job_id || response?.job_id || null,
      message: 'The Research owner created a new retry job; the old Run remains audit history.',
    };
  },
};

export function createResearchTaskAdapter() {
  return researchTaskAdapter;
}
