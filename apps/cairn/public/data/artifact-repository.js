import { idPart, unwrapData } from './repository-utils.js';

export class ArtifactRepository {
  constructor(api) {
    this.api = api;
  }

  async listForTask(taskId, { signal } = {}) {
    return unwrapData(await this.api.get(`/api/workspace/tasks/${idPart(taskId)}/artifacts`, { signal }));
  }
}
