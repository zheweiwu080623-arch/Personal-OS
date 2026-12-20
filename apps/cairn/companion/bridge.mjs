#!/usr/bin/env node
import { createHash, randomBytes, randomUUID } from 'node:crypto';
import { appendFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { dirname, extname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

import { projectCardsFromHierarchy, tasksFromHierarchy } from '../public/v13/live.js';

const HERE = dirname(fileURLToPath(import.meta.url));
const CAIRN_ROOT = resolve(HERE, '..');
const PUBLIC_COMPANION = join(CAIRN_ROOT, 'public', 'companion');
const PUBLIC_WORD_COMPANION = join(CAIRN_ROOT, 'extensions', 'personal-os-word-companion');
const CONTEXT_SCHEMA = 'personal-os.companion-context.v1';
const CONTEXT_SCHEMA_V2 = 'personal-os.application-context.v2';
const ALLOWED_CLIENTS = new Set([
  'personal-os-vscode-extension',
  'personal-os-word-extension',
  'personal-os-premiere-uxp',
  'personal-os-companion-ui',
]);
const CLIENT_APPLICATION = Object.freeze({
  'personal-os-vscode-extension': 'vscode',
  'personal-os-word-extension': 'microsoft-word',
  'personal-os-premiere-uxp': 'adobe-premiere-pro',
});
const APPLICATION_IDS = new Set(['vscode', 'microsoft-word', 'adobe-premiere-pro']);
const TYPED_SCHEMA = Object.freeze({
  vscode: 'personal-os.code-context.v1',
  'microsoft-word': 'personal-os.document-context.v1',
  'adobe-premiere-pro': 'personal-os.video-context.v1',
});
export const CLIENT_CAPABILITIES = Object.freeze({
  'personal-os-vscode-extension': Object.freeze({
    application_id: 'vscode',
    transports: ['context:read', 'selection:explicit_share'],
    forbidden: ['filesystem:arbitrary', 'shell', 'owner_db', 'edit:automatic'],
  }),
  'personal-os-word-extension': Object.freeze({
    application_id: 'microsoft-word',
    transports: ['context:read', 'selection:explicit_share'],
    forbidden: ['document:full_upload', 'document:write', 'filesystem:arbitrary', 'shell', 'owner_db'],
  }),
  'personal-os-premiere-uxp': Object.freeze({
    application_id: 'adobe-premiere-pro',
    transports: ['context:read', 'timeline:explicit_share'],
    forbidden: ['media:upload', 'timeline:write', 'project:save', 'filesystem:arbitrary', 'shell', 'owner_db'],
  }),
  'personal-os-companion-ui': Object.freeze({
    application_id: 'companion-ui',
    transports: ['state:read', 'catalog:read', 'task_intent:queue', 'refresh:request', 'target:select'],
    forbidden: ['context:publish', 'selection:share', 'timeline:share', 'shell', 'owner_db'],
  }),
});
const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.xml': 'application/xml; charset=utf-8',
  '.md': 'text/markdown; charset=utf-8',
  '.png': 'image/png',
};

function json(res, status, payload, headers = {}) {
  const body = Buffer.from(`${JSON.stringify(payload)}\n`, 'utf8');
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Content-Length': String(body.length),
    'Cache-Control': 'no-store',
    'X-Content-Type-Options': 'nosniff',
    ...headers,
  });
  res.end(body);
}

async function readLimited(req, limit) {
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > limit) {
      const error = new Error('payload_too_large');
      error.code = 'PAYLOAD_TOO_LARGE';
      throw error;
    }
    chunks.push(chunk);
  }
  if (!chunks.length) return {};
  try {
    return JSON.parse(Buffer.concat(chunks).toString('utf8'));
  } catch {
    const error = new Error('invalid_json');
    error.code = 'INVALID_JSON';
    throw error;
  }
}

function isStringArray(value, max = 32) {
  return Array.isArray(value) && value.length <= max && value.every((item) => typeof item === 'string' && item.length <= 4096);
}

export function validateContext(context) {
  if (!context || typeof context !== 'object' || Array.isArray(context)) return 'context must be an object';
  if (context.schema !== CONTEXT_SCHEMA) return `schema must be ${CONTEXT_SCHEMA}`;
  if (!/^ctx_[A-Za-z0-9_:-]{8,100}$/.test(String(context.context_id || ''))) return 'context_id is invalid';
  if (context.application_id !== 'vscode') return 'application_id must be vscode';
  if (typeof context.application_instance_id !== 'string' || context.application_instance_id.length > 160) return 'application_instance_id is invalid';
  if (!isStringArray(context.workspace_roots)) return 'workspace_roots is invalid';
  if (context.repository !== null && typeof context.repository !== 'string') return 'repository is invalid';
  if (context.git_branch !== null && typeof context.git_branch !== 'string') return 'git_branch is invalid';
  if (context.git_commit !== null && typeof context.git_commit !== 'string') return 'git_commit is invalid';
  if (context.active_file_uri !== null && typeof context.active_file_uri !== 'string') return 'active_file_uri is invalid';
  if (context.selection !== null && typeof context.selection !== 'object') return 'selection is invalid';
  if (context.selection) {
    if (!Array.isArray(context.selection.start) || context.selection.start.length !== 2) return 'selection.start is invalid';
    if (!Array.isArray(context.selection.end) || context.selection.end.length !== 2) return 'selection.end is invalid';
    if (context.selection.content !== undefined && context.selection.content !== null) return 'normal context must not contain selection content';
  }
  if (!Number.isFinite(Date.parse(context.observed_at))) return 'observed_at is invalid';
  if (!context.permissions || typeof context.permissions !== 'object') return 'permissions is required';
  if (!Array.isArray(context.provenance)) return 'provenance is required';
  if (JSON.stringify(context).length > 60_000) return 'context exceeds size limit';
  return '';
}

export function validateApplicationContextV2(context) {
  if (!context || typeof context !== 'object' || Array.isArray(context)) return 'context must be an object';
  if (context.schema !== CONTEXT_SCHEMA_V2) return `schema must be ${CONTEXT_SCHEMA_V2}`;
  if (!APPLICATION_IDS.has(context.application_id)) return 'unsupported application_id';
  if (context.typed_context_schema !== TYPED_SCHEMA[context.application_id]) return 'typed_context_schema does not match application_id';
  if (!/^ctx_[A-Za-z0-9_:-]{8,100}$/.test(String(context.context_id || ''))) return 'context_id is invalid';
  if (typeof context.application_instance_id !== 'string' || context.application_instance_id.length > 160) return 'application_instance_id is invalid';
  if (!context.process_identity || typeof context.process_identity !== 'object') return 'process_identity is required';
  if (!context.document_or_project_identity || typeof context.document_or_project_identity !== 'object') return 'document_or_project_identity is required';
  if (context.active_resource !== null && typeof context.active_resource !== 'object') return 'active_resource is invalid';
  if (context.selection_metadata !== null && typeof context.selection_metadata !== 'object') return 'selection_metadata is invalid';
  if (context.selection_metadata?.content !== undefined && context.selection_metadata?.content !== null) return 'normal v2 context must not contain selection content';
  if (!Number.isFinite(Date.parse(context.observed_at))) return 'observed_at is invalid';
  if (!context.permissions || typeof context.permissions !== 'object') return 'permissions is required';
  if (!Array.isArray(context.provenance)) return 'provenance is required';
  if (JSON.stringify(context).length > 60_000) return 'context exceeds size limit';
  return '';
}

function safeContextForUi(context) {
  if (!context) return null;
  const copy = structuredClone(context);
  if (copy.selection) delete copy.selection.content;
  if (copy.selection_metadata) delete copy.selection_metadata.content;
  return copy;
}

export function createCompanionBridge({
  apiBase = process.env.PERSONAL_OS_API_BASE || 'http://127.0.0.1:36971',
  host = '127.0.0.1',
  port = 0,
  sessionFile = '',
  traceFile = '',
  staleAfterMs = 30_000,
  rateLimitPerMinute = 300,
  now = () => Date.now(),
  fetchImpl = globalThis.fetch,
} = {}) {
  const token = randomBytes(32).toString('base64url');
  const bridgeInstance = randomUUID();
  const replay = new Map();
  const rateWindows = new Map();
  const state = {
    context: null,
    connected: false,
    lastSeenAt: null,
    sharedSelection: null,
    sharedTimeline: null,
    contexts: {},
    sharedSelections: {},
    activeApplication: 'vscode',
    refreshSequences: { vscode: 0, 'microsoft-word': 0, 'adobe-premiere-pro': 0 },
    refreshSequence: 0,
    lastTrace: [],
  };

  function trace(kind, detail = {}) {
    const row = { at: new Date(now()).toISOString(), kind, ...detail };
    state.lastTrace.push(row);
    state.lastTrace = state.lastTrace.slice(-80);
    if (traceFile) {
      try {
        mkdirSync(dirname(traceFile), { recursive: true });
        appendFileSync(traceFile, `${JSON.stringify(row)}\n`, 'utf8');
      } catch { /* trace failure must not break the bridge */ }
    }
  }

  function authorized(req, allowed = ALLOWED_CLIENTS) {
    const header = String(req.headers.authorization || '');
    const client = String(req.headers['x-pos-client-id'] || '');
    return header === `Bearer ${token}` && allowed.has(client);
  }

  function replayOk(req, scope) {
    const id = String(req.headers['x-pos-request-id'] || '').trim();
    if (!/^[A-Za-z0-9_.:-]{8,160}$/.test(id)) return false;
    const key = `${scope}:${id}`;
    if (replay.has(key)) return false;
    replay.set(key, now());
    for (const [entry, at] of replay) if (now() - at > 300_000) replay.delete(entry);
    return true;
  }

  function rateLimitOk(client) {
    const minute = Math.floor(now() / 60_000);
    const current = rateWindows.get(client);
    if (!current || current.minute !== minute) {
      rateWindows.set(client, { minute, count: 1 });
      return true;
    }
    if (current.count >= rateLimitPerMinute) return false;
    current.count += 1;
    return true;
  }

  function applicationForClient(client) {
    return CLIENT_APPLICATION[client] || null;
  }

  function recordFor(applicationId) {
    return state.contexts[applicationId] || { context: null, connected: false, lastSeenAt: null };
  }

  function statusFor(applicationId) {
    const record = recordFor(applicationId);
    const age = record.lastSeenAt === null ? null : now() - record.lastSeenAt;
    const stale = age === null || age > staleAfterMs;
    return {
      application_id: applicationId,
      connected: Boolean(record.connected && !stale),
      stale,
      age_ms: age,
      context_id: record.context?.context_id || null,
    };
  }

  function activeView() {
    const applicationId = state.activeApplication;
    const record = recordFor(applicationId);
    const status = statusFor(applicationId);
    return { applicationId, record, status };
  }

  async function proxyJson(pathname, { method = 'GET', body } = {}) {
    const response = await fetchImpl(`${apiBase}${pathname}`, {
      method,
      headers: body === undefined ? { Accept: 'application/json' } : { Accept: 'application/json', 'Content-Type': 'application/json' },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
    const payload = await response.json().catch(() => null);
    if (!response.ok || payload?.ok === false) {
      const error = new Error(payload?.error || `Personal OS API HTTP ${response.status}`);
      error.status = response.status;
      throw error;
    }
    return payload;
  }

  async function serveStatic(pathname, res) {
    const name = pathname === '/' || pathname === '/companion' || pathname === '/companion.html'
      ? 'companion.html'
      : pathname.replace(/^\/+/, '');
    const full = resolve(PUBLIC_COMPANION, name);
    if (!full.startsWith(resolve(PUBLIC_COMPANION) + '\\') && full !== resolve(PUBLIC_COMPANION)) return false;
    if (!existsSync(full)) return false;
    const body = readFileSync(full);
    res.writeHead(200, {
      'Content-Type': MIME[extname(full).toLowerCase()] || 'application/octet-stream',
      'Content-Length': String(body.length),
      'Cache-Control': 'no-store',
      'X-Content-Type-Options': 'nosniff',
      'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'",
    });
    res.end(body);
    return true;
  }

  async function serveWordCompanion(pathname, res) {
    const prefix = '/word-companion/';
    if (!pathname.startsWith(prefix)) return false;
    const name = pathname.slice(prefix.length) || 'taskpane.html';
    const full = resolve(PUBLIC_WORD_COMPANION, name);
    const root = resolve(PUBLIC_WORD_COMPANION);
    if (!full.startsWith(root + '\\') && full !== root) return false;
    if (!existsSync(full)) return false;
    const body = readFileSync(full);
    res.writeHead(200, {
      'Content-Type': MIME[extname(full).toLowerCase()] || 'application/octet-stream',
      'Content-Length': String(body.length),
      'Cache-Control': 'no-store',
      'X-Content-Type-Options': 'nosniff',
      'Content-Security-Policy': "default-src 'self' https://appsforoffice.microsoft.com; script-src 'self' https://appsforoffice.microsoft.com; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'self'",
    });
    res.end(body);
    return true;
  }

  const server = createServer(async (req, res) => {
    try {
      const url = new URL(req.url || '/', 'http://127.0.0.1');
      const pathname = url.pathname;
      const method = req.method || 'GET';
      if (method === 'GET' && await serveWordCompanion(pathname, res)) return;
      if (!pathname.startsWith('/v1/') && method === 'GET' && await serveStatic(pathname, res)) return;
      if (pathname === '/v1/health' && method === 'GET') {
        json(res, 200, {
          ok: true, schema: 'personal-os.companion-bridge.v2', legacy_schema: 'personal-os.companion-bridge.v1',
          instance: bridgeInstance, local_only: true,
          clients: [...ALLOWED_CLIENTS], applications: [...APPLICATION_IDS],
          client_capabilities: CLIENT_CAPABILITIES,
        });
        return;
      }
      if (pathname === '/v1/session' && method === 'GET') {
        // Session material is read from the user-only runtime file, never from HTTP.
        json(res, 401, { ok: false, error: 'session token must be read from the local session file' });
        return;
      }
      if (!authorized(req)) {
        trace('unauthorized_request', { path: pathname, method });
        json(res, 401, { ok: false, error: 'unauthorized local client' });
        return;
      }
      const client = String(req.headers['x-pos-client-id']);
      if (!rateLimitOk(client)) {
        trace('rate_limited', { client });
        json(res, 429, { ok: false, error: 'local client rate limit exceeded' }, { 'Retry-After': '60' });
        return;
      }
      if (pathname === '/v1/context' && method === 'POST') {
        const clientApplication = applicationForClient(client);
        if (!clientApplication) return json(res, 403, { ok: false, error: 'only an approved application adapter may publish context' });
        if (!replayOk(req, 'context')) return json(res, 409, { ok: false, error: 'replayed request id' });
        const body = await readLimited(req, 65_536);
        const legacy = body.schema === CONTEXT_SCHEMA;
        const invalid = legacy ? validateContext(body) : validateApplicationContextV2(body);
        if (invalid) return json(res, 400, { ok: false, error: invalid });
        if (body.application_id !== clientApplication) return json(res, 403, { ok: false, error: 'client identity does not match application_id' });
        state.contexts[clientApplication] = { context: body, connected: true, lastSeenAt: now() };
        if (!state.activeApplication || !recordFor(state.activeApplication).connected) state.activeApplication = clientApplication;
        state.context = body;
        state.connected = true;
        state.lastSeenAt = now();
        trace('context_published', { context_id: body.context_id, application: body.application_id, schema: body.schema, has_selection: Boolean(body.selection || body.selection_metadata), selection_shared: false });
        json(res, 202, { ok: true, context_id: body.context_id, application_id: body.application_id, schema: body.schema, accepted_at: new Date(now()).toISOString(), status: 'connected' });
        return;
      }
      if (pathname === '/v1/disconnect' && method === 'POST') {
        const applicationId = applicationForClient(client);
        if (!applicationId) return json(res, 403, { ok: false, error: 'only an approved application adapter may disconnect' });
        const current = recordFor(applicationId);
        state.contexts[applicationId] = { ...current, connected: false };
        if (state.activeApplication === applicationId) state.connected = false;
        trace('context_disconnected', { application: applicationId });
        json(res, 200, { ok: true, application_id: applicationId, connected: false });
        return;
      }
      if (pathname === '/v1/selection/share' && method === 'POST') {
        const applicationId = applicationForClient(client);
        if (!['vscode', 'microsoft-word'].includes(applicationId)) return json(res, 403, { ok: false, error: 'only VS Code or Word adapters may share a selection' });
        if (!replayOk(req, 'selection')) return json(res, 409, { ok: false, error: 'replayed request id' });
        const body = await readLimited(req, 220_000);
        if (body.schema !== 'personal-os.companion-selection-share.v1' || body.permission_scope !== 'explicit_user_action' || body.confirmed !== true) {
          return json(res, 400, { ok: false, error: 'explicit user confirmation is required for selection text' });
        }
        const record = recordFor(applicationId);
        if (!record.context || body.context_id !== record.context.context_id) return json(res, 409, { ok: false, error: 'context is stale; refresh before sharing' });
        if (typeof body.text !== 'string' || body.text.length > 200_000) return json(res, 400, { ok: false, error: 'selection text is invalid or too large' });
        const shared = {
          schema: body.schema,
          share_id: `share_${randomUUID()}`,
          context_id: body.context_id,
          application_id: applicationId,
          active_resource: body.active_resource || record.context.active_resource || body.active_file_uri || record.context.active_file_uri || null,
          workspace_root: record.context.workspace_roots?.[0] || null,
          repository: record.context.repository || null,
          git_branch: record.context.git_branch || null,
          active_file_uri: body.active_file_uri || record.context.active_file_uri || null,
          range: body.range || record.context.selection_metadata || record.context.selection,
          text: body.text,
          length: body.text.length,
          content_sha256: createHash('sha256').update(body.text, 'utf8').digest('hex'),
          permission_scope: 'explicit_user_action',
          provenance: [applicationId === 'vscode' ? 'vscode.activeTextEditor.selection' : 'Word Office.js selection', 'explicit user Share Selection command'],
          shared_at: new Date(now()).toISOString(),
        };
        state.sharedSelections[applicationId] = shared;
        state.sharedSelection = shared;
        trace('selection_shared', { share_id: shared.share_id, application: applicationId, length: body.text.length });
        json(res, 202, { ok: true, share_id: shared.share_id, application_id: applicationId, status: 'shared' });
        return;
      }
      if (pathname === '/v1/timeline/share' && method === 'POST') {
        if (client !== 'personal-os-premiere-uxp') return json(res, 403, { ok: false, error: 'only Premiere UXP adapter may share timeline context' });
        if (!replayOk(req, 'timeline')) return json(res, 409, { ok: false, error: 'replayed request id' });
        const body = await readLimited(req, 220_000);
        if (body.schema !== 'personal-os.companion-timeline-share.v1' || body.permission_scope !== 'explicit_user_action' || body.confirmed !== true) {
          return json(res, 400, { ok: false, error: 'explicit user confirmation is required for timeline context' });
        }
        const record = recordFor('adobe-premiere-pro');
        if (!record.context || body.context_id !== record.context.context_id) return json(res, 409, { ok: false, error: 'Premiere context is stale; refresh before sharing' });
        if (typeof body.summary !== 'string' || body.summary.length > 200_000) return json(res, 400, { ok: false, error: 'timeline summary is invalid or too large' });
        const shared = {
          schema: body.schema, share_id: `timeline_${randomUUID()}`, context_id: body.context_id,
          application_id: 'adobe-premiere-pro', summary: body.summary, selection_count: Number(body.selection_count || 0),
          active_resource: record.context.active_resource || null, permission_scope: 'explicit_user_action',
          content_sha256: createHash('sha256').update(body.summary, 'utf8').digest('hex'), shared_at: new Date(now()).toISOString(),
        };
        state.sharedTimeline = shared;
        trace('timeline_context_shared', { share_id: shared.share_id, selection_count: shared.selection_count });
        json(res, 202, { ok: true, share_id: shared.share_id, status: 'shared' });
        return;
      }
      if (pathname === '/v1/context/refresh-request' && method === 'POST') {
        if (client !== 'personal-os-companion-ui') return json(res, 403, { ok: false, error: 'companion UI only' });
        const body = await readLimited(req, 4096);
        const applicationId = APPLICATION_IDS.has(body.application_id) ? body.application_id : state.activeApplication;
        state.refreshSequences[applicationId] = (state.refreshSequences[applicationId] || 0) + 1;
        state.refreshSequence += 1;
        json(res, 202, { ok: true, application_id: applicationId, sequence: state.refreshSequences[applicationId] });
        return;
      }
      if (pathname === '/v1/extension/control' && method === 'GET') {
        const applicationId = applicationForClient(client);
        if (!applicationId) return json(res, 403, { ok: false, error: 'application adapter only' });
        json(res, 200, { ok: true, application_id: applicationId, refresh_sequence: state.refreshSequences[applicationId] || 0, replay_window_ms: 300000 });
        return;
      }
      if (pathname === '/v1/overlay/target' && method === 'POST') {
        if (client !== 'personal-os-companion-ui') return json(res, 403, { ok: false, error: 'companion UI only' });
        const body = await readLimited(req, 4096);
        if (APPLICATION_IDS.has(body.application_id)) state.activeApplication = body.application_id;
        else state.activeApplication = '';
        const view = activeView();
        json(res, 200, { ok: true, active_application: state.activeApplication, adapter: view.status });
        return;
      }
      if (pathname === '/v1/state' && method === 'GET') {
        const view = activeView();
        const context = view.status.connected ? view.record.context : null;
        const shared = context ? state.sharedSelections[view.applicationId] || null : null;
        const adapters = Object.fromEntries([...APPLICATION_IDS].map((applicationId) => [applicationId, statusFor(applicationId)]));
        json(res, 200, {
          ok: true,
          schema: 'personal-os.companion-bridge-state.v2',
          bridge: { instance: bridgeInstance, local_only: true, connected: view.status.connected, stale: view.status.stale, age_ms: view.status.age_ms },
          active_application: state.activeApplication,
          adapters,
          context: safeContextForUi(context),
          last_context_summary: !context && view.record.context ? { context_id: view.record.context.context_id, observed_at: view.record.context.observed_at } : null,
          shared_selection: shared,
          shared_timeline: view.applicationId === 'adobe-premiere-pro' ? state.sharedTimeline : null,
          refresh_sequence: state.refreshSequence,
          refresh_sequences: { ...state.refreshSequences },
          agent_core: { status: 'NOT_CONNECTED', provider: null },
        });
        return;
      }
      if (pathname === '/v1/pos/catalog' && method === 'GET') {
        const hierarchy = (await proxyJson('/api/workspace/hierarchies')).data;
        json(res, 200, {
          ok: true,
          source: 'R2 workspace hierarchy API',
          projects: projectCardsFromHierarchy(hierarchy),
          tasks: tasksFromHierarchy(hierarchy),
          warnings: hierarchy.warnings || [],
        });
        return;
      }
      if (pathname === '/v1/pos/project' && method === 'GET') {
        const kind = url.searchParams.get('kind') || '';
        const id = url.searchParams.get('id') || '';
        if (!/^[a-z_]{2,60}$/.test(kind) || !/^[A-Za-z0-9_.:-]{1,160}$/.test(id)) return json(res, 400, { ok: false, error: 'invalid project ref' });
        json(res, 200, await proxyJson(`/api/workspace/projects/${encodeURIComponent(kind)}/${encodeURIComponent(id)}`));
        return;
      }
      if (pathname === '/v1/pos/task' && method === 'GET') {
        const taskId = url.searchParams.get('id') || '';
        if (!/^[A-Za-z0-9_.:-]{1,160}$/.test(taskId)) return json(res, 400, { ok: false, error: 'invalid task ref' });
        const [workspace, commands] = await Promise.all([
          proxyJson(`/api/workspace/tasks/${encodeURIComponent(taskId)}/workspace`),
          proxyJson(`/api/workspace/tasks/${encodeURIComponent(taskId)}/commands`),
        ]);
        json(res, 200, { ok: true, workspace: workspace.data, commands: commands.data });
        return;
      }
      if (pathname === '/v1/pos/task-intent' && method === 'POST') {
        if (client !== 'personal-os-companion-ui') return json(res, 403, { ok: false, error: 'companion UI only' });
        const body = await readLimited(req, 20_000);
        const objective = String(body.objective || '').trim();
        if (!objective || objective.length > 4000) return json(res, 400, { ok: false, error: 'objective is required' });
        const projectRef = body.project_ref && typeof body.project_ref === 'object' ? [body.project_ref] : [];
        const payload = await proxyJson('/api/workspace/task-intents', {
          method: 'POST',
          body: {
            schema: 'personal-os.task-intent.v1',
            task_type: body.task_type || (projectRef[0]?.kind === 'learning_project' ? 'learning' : 'research'),
            source: 'user',
            objective,
            context_refs: projectRef,
            constraints: Array.isArray(body.constraints) ? body.constraints.slice(0, 8) : [],
            idempotency_key: body.idempotency_key || `companion-${randomUUID()}`,
            payload: { requested_from: 'personal-os.desktop-companion' },
          },
        });
        trace('task_intent_queued', { intent_id: payload.data?.intent_id || null });
        json(res, 202, { ok: true, data: payload.data, boundary: 'queued_is_not_formal_task' });
        return;
      }
      if (pathname === '/v1/pos/activity' && method === 'GET') {
        json(res, 200, await proxyJson('/api/workspace/action-inbox'));
        return;
      }
      json(res, 404, { ok: false, error: 'route not found' });
    } catch (error) {
      const status = Number(error?.status) || (error?.code === 'PAYLOAD_TOO_LARGE' ? 413 : error?.code === 'INVALID_JSON' ? 400 : 502);
      trace('request_failed', { error: String(error?.message || error) });
      json(res, status, { ok: false, error: String(error?.message || error) });
    }
  });

  return {
    server,
    state,
    token,
    apiBase,
    async listen() {
      await new Promise((resolveListen, reject) => {
        server.once('error', reject);
        server.listen(Number(port) || 0, host, resolveListen);
      });
      const address = server.address();
      const actualPort = typeof address === 'object' && address ? address.port : Number(port);
      const baseUrl = `http://${host}:${actualPort}`;
      if (sessionFile) {
        mkdirSync(dirname(sessionFile), { recursive: true });
        writeFileSync(sessionFile, JSON.stringify({
          schema: 'personal-os.companion-session.v1',
          bridge_url: baseUrl,
          api_base: apiBase,
          port: actualPort,
          token,
          instance: bridgeInstance,
          created_at: new Date(now()).toISOString(),
        }, null, 2) + '\n', 'utf8');
      }
      trace('bridge_started', { port: actualPort, local_only: true, schema: 'personal-os.companion-bridge.v1' });
      return { port: actualPort, baseUrl };
    },
    async close() {
      await new Promise((resolveClose) => server.close(resolveClose));
    },
  };
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  const bridge = createCompanionBridge({
    apiBase: process.env.PERSONAL_OS_API_BASE || 'http://127.0.0.1:36971',
    port: Number(process.env.COMPANION_BRIDGE_PORT || 36972),
    sessionFile: process.env.COMPANION_SESSION_FILE || '',
    traceFile: process.env.COMPANION_TRACE_FILE || '',
    staleAfterMs: Number(process.env.COMPANION_STALE_MS || 30000),
  });
  const started = await bridge.listen();
  console.log(JSON.stringify({ ok: true, bridge_url: started.baseUrl, local_only: true }));
  const shutdown = async () => { try { await bridge.close(); } catch {} process.exit(0); };
  process.on('SIGINT', shutdown);
  process.on('SIGTERM', shutdown);
}
