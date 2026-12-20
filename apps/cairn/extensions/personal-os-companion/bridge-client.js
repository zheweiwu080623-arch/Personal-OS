'use strict';

const fs = require('node:fs');
const { randomUUID } = require('node:crypto');

class BridgeClient {
  constructor(session) {
    this.session = session;
  }

  async request(path, { method = 'GET', body, scope = 'request', signal } = {}) {
    const headers = {
      Authorization: `Bearer ${this.session.token}`,
      'X-POS-Client-Id': 'personal-os-vscode-extension',
      Accept: 'application/json',
      'X-POS-Request-Id': `${scope}-${randomUUID()}`,
    };
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    const response = await fetch(`${this.session.bridge_url}${path}`, {
      method,
      headers,
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
      ...(signal ? { signal } : {}),
    });
    const payload = await response.json().catch(() => null);
    if (!response.ok || payload?.ok === false) throw new Error(payload?.error || `Companion bridge HTTP ${response.status}`);
    return payload;
  }

  publishContext(context) {
    return this.request('/v1/context', { method: 'POST', body: context, scope: 'context' });
  }

  shareSelection(payload) {
    return this.request('/v1/selection/share', { method: 'POST', body: payload, scope: 'selection' });
  }

  disconnect() {
    return this.request('/v1/disconnect', { method: 'POST', body: {}, scope: 'disconnect' });
  }

  control() {
    return this.request('/v1/extension/control');
  }
}

function readSession(sessionFile) {
  if (!sessionFile) throw new Error('Personal OS session file is not configured');
  const session = JSON.parse(fs.readFileSync(sessionFile, 'utf8'));
  if (session.schema !== 'personal-os.companion-session.v1') throw new Error('unsupported companion session schema');
  if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(session.bridge_url)) throw new Error('bridge URL must be authenticated loopback');
  if (typeof session.token !== 'string' || session.token.length < 32) throw new Error('invalid local session token');
  return session;
}

module.exports = { BridgeClient, readSession };
