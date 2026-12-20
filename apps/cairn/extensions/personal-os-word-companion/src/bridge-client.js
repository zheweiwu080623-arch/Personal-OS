(function initBridgeClient(root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.PersonalOSWordBridge = factory();
}(typeof globalThis !== 'undefined' ? globalThis : this, function bridgeClientFactory() {
  'use strict';

  function validateSession(session) {
    if (!session || typeof session !== 'object') throw new Error('bridge session is required');
    if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(String(session.bridge_url || ''))) throw new Error('bridge URL must be authenticated loopback HTTP');
    if (typeof session.token !== 'string' || session.token.length < 32) throw new Error('invalid local session token');
    return { bridge_url: session.bridge_url.replace(/\/$/, ''), token: session.token };
  }

  function requestId(prefix) {
    if (globalThis.crypto && typeof globalThis.crypto.randomUUID === 'function') return `${prefix}-${globalThis.crypto.randomUUID()}`;
    return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2)}-0000`;
  }

  class BridgeClient {
    constructor(session, fetchImpl) {
      this.session = validateSession(session);
      this.fetchImpl = fetchImpl || globalThis.fetch.bind(globalThis);
      this.lastRefreshSequence = 0;
    }

    async request(path, { method = 'GET', body, scope = 'word' } = {}) {
      const headers = {
        Authorization: `Bearer ${this.session.token}`,
        'X-POS-Client-Id': 'personal-os-word-extension',
        Accept: 'application/json',
        'X-POS-Request-Id': requestId(scope),
      };
      if (body !== undefined) headers['Content-Type'] = 'application/json';
      const response = await this.fetchImpl(`${this.session.bridge_url}${path}`, {
        method,
        headers,
        ...(body === undefined ? {} : { body: JSON.stringify(body) }),
      });
      const payload = await response.json().catch(() => null);
      if (!response.ok || !payload || payload.ok === false) throw new Error(payload && payload.error || `Companion bridge HTTP ${response.status}`);
      return payload;
    }

    publishContext(context) { return this.request('/v1/context', { method: 'POST', body: context, scope: 'context' }); }
    shareSelection(payload) { return this.request('/v1/selection/share', { method: 'POST', body: payload, scope: 'selection' }); }
    disconnect() { return this.request('/v1/disconnect', { method: 'POST', body: {}, scope: 'disconnect' }); }
    control() { return this.request('/v1/extension/control', { scope: 'control' }); }
  }

  return { BridgeClient, validateSession };
}));
