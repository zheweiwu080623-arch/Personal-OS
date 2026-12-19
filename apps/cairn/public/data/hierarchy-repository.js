import { unwrapData } from './repository-utils.js';

export class HierarchyRepository {
  constructor(api) {
    this.api = api;
  }

  async get({ signal } = {}) {
    return unwrapData(await this.api.get('/api/workspace/hierarchies', { signal }));
  }
}
