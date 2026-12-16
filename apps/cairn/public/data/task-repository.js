import { idPart, unwrapData } from './repository-utils.js';

export class TaskRepository {
  constructor(api) {
    this.api = api;
  }

  async list(query = {}, { signal } = {}) {
    return unwrapData(await this.api.get('/api/workspace/tasks', { query, signal }));
  }

  async get(taskId, { signal } = {}) {
    return unwrapData(await this.api.get(`/api/workspace/tasks/${idPart(taskId)}`, { signal }));
  }

  async workspace(taskId, { signal } = {}) {
    return unwrapData(await this.api.get(`/api/workspace/tasks/${idPart(taskId)}/workspace`, { signal }));
  }

  async submitIntent(intent, { signal } = {}) {
    return unwrapData(await this.api.post('/api/workspace/task-intents', intent, { signal }));
  }

  async command(taskId, command, { signal } = {}) {
    return unwrapData(await this.api.post(
      `/api/workspace/tasks/${idPart(taskId)}/commands`,
      command,
      { signal },
    ));
  }
}
