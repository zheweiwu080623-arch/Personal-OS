import { idPart, unwrapData } from './repository-utils.js';

export class WorkflowRepository {
  constructor(api) {
    this.api = api;
  }

  async listForTask(taskId, { signal } = {}) {
    return unwrapData(await this.api.get(`/api/workspace/tasks/${idPart(taskId)}/runs`, { signal }));
  }

  async get(runId, { signal } = {}) {
    return unwrapData(await this.api.get(`/api/workspace/runs/${idPart(runId)}`, { signal }));
  }
}
