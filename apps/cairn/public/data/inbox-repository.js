import { idPart, unwrapData } from './repository-utils.js';

export class InboxRepository {
  constructor(api) {
    this.api = api;
  }

  async get({ signal } = {}) {
    return unwrapData(await this.api.get('/api/workspace/inbox', { signal }));
  }

  async intents({ signal } = {}) {
    return unwrapData(await this.api.get('/api/workspace/inbox/intents', { signal }));
  }

  async proposals({ signal } = {}) {
    return unwrapData(await this.api.get('/api/workspace/inbox/proposals', { signal }));
  }

  async decisions({ signal } = {}) {
    return unwrapData(await this.api.get('/api/workspace/inbox/decisions', { signal }));
  }

  async decide(changesetId, decision, { signal } = {}) {
    const response = await this.api.post(
      `/api/workspace/proposals/${idPart(changesetId)}/decision`,
      { changeset_id: changesetId, ...decision },
      { signal },
    );
    if (!response?.ok) throw new Error('Decision was not queued');
    return response;
  }

  async acceptReceipt(taskId, receiptId, { signal } = {}) {
    return unwrapData(await this.api.post(
      `/api/workspace/tasks/${idPart(taskId)}/receipts/${idPart(receiptId)}/accept`,
      {},
      { signal },
    ));
  }
}
