import { idPart, unwrapData } from './repository-utils.js';

export class ProjectRepository {
  constructor(api) {
    this.api = api;
  }

  async list(query = {}, { signal } = {}) {
    return unwrapData(await this.api.get('/api/workspace/projects', { query, signal }));
  }

  async get(ref, { signal } = {}) {
    return unwrapData(await this.api.get(
      `/api/workspace/projects/${idPart(ref.kind)}/${idPart(ref.id)}`,
      { signal },
    ));
  }

  async listTasks(ref, query = {}, { signal } = {}) {
    return unwrapData(await this.api.get(
      `/api/workspace/projects/${idPart(ref.kind)}/${idPart(ref.id)}/tasks`,
      { query, signal },
    ));
  }
}
