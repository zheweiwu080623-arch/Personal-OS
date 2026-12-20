import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { createCompanionBridge } from '../companion/bridge.mjs';

const schema = 'personal-os.companion-context.v1';
function context(overrides = {}) {
  return {
    schema,
    context_id: 'ctx_test_12345678',
    schema_version: '1.0',
    application_id: 'vscode',
    application_instance_id: 'instance-test',
    workspace_roots: ['C:\\fixtures\\work\\sample'],
    repository: 'C:\\fixtures\\work\\sample',
    git_branch: 'main',
    git_commit: 'abcdef123456',
    active_file_uri: 'file:///C:/fixtures/work/sample/a.js',
    active_file_language: 'javascript',
    active_file_dirty: false,
    selection: { start: [0, 0], end: [0, 4], length: 4, content: null, content_hash: 'a'.repeat(64) },
    diagnostics_summary: { errors: 0, warnings: 1, infos: 0, hints: 0 },
    linked_project_ref: null,
    linked_task_ref: null,
    observed_at: new Date().toISOString(),
    freshness: 'live',
    permissions: { full_file_upload: 'denied', selection_content: 'explicit_user_action_only' },
    provenance: ['vscode.test'],
    ...overrides,
  };
}

test('authenticated loopback bridge enforces context privacy, replay, size, disconnect, stale and selection sharing', async () => {
  const temp = mkdtempSync(join(tmpdir(), 'personal-os-companion-bridge-'));
  const sessionFile = join(temp, 'session.json');
  let clock = Date.now();
  const proxyCalls = [];
  const fetchImpl = async (url, options = {}) => {
    proxyCalls.push({ url, options });
    if (String(url).endsWith('/api/workspace/hierarchies')) {
      return new Response(JSON.stringify({ ok: true, data: { domains: {}, relations: [], warnings: [] } }), { status: 200, headers: { 'Content-Type': 'application/json' } });
    }
    if (String(url).endsWith('/api/workspace/task-intents')) {
      return new Response(JSON.stringify({ ok: true, data: { intent_id: 'intent_test', status: 'queued' } }), { status: 202, headers: { 'Content-Type': 'application/json' } });
    }
    return new Response(JSON.stringify({ ok: false, error: 'unexpected proxy call' }), { status: 500 });
  };
  const bridge = createCompanionBridge({ apiBase: 'http://127.0.0.1:39999', sessionFile, traceFile: join(temp, 'trace.jsonl'), now: () => clock, staleAfterMs: 30000, fetchImpl });
  const { baseUrl } = await bridge.listen();
  const session = JSON.parse(readFileSync(sessionFile, 'utf8'));
  const ext = { Authorization: `Bearer ${session.token}`, 'X-POS-Client-Id': 'personal-os-vscode-extension', 'Content-Type': 'application/json' };
  const ui = { Authorization: `Bearer ${session.token}`, 'X-POS-Client-Id': 'personal-os-companion-ui', Accept: 'application/json' };
  try {
    assert.equal((await fetch(`${baseUrl}/v1/health`)).status, 200);
    assert.equal((await fetch(`${baseUrl}/v1/state`)).status, 401);
    assert.equal((await fetch(`${baseUrl}/v1/context`, { method: 'POST', headers: { Authorization: ext.Authorization, 'X-POS-Client-Id': 'personal-os-companion-ui', 'Content-Type': 'application/json', 'X-POS-Request-Id': 'request-0001' }, body: JSON.stringify(context()) })).status, 403);
    const valid = await fetch(`${baseUrl}/v1/context`, { method: 'POST', headers: { ...ext, 'X-POS-Request-Id': 'request-0002' }, body: JSON.stringify(context()) });
    assert.equal(valid.status, 202);
    assert.equal((await fetch(`${baseUrl}/v1/context`, { method: 'POST', headers: { ...ext, 'X-POS-Request-Id': 'request-0002' }, body: JSON.stringify(context()) })).status, 409);
    const withContent = await fetch(`${baseUrl}/v1/context`, { method: 'POST', headers: { ...ext, 'X-POS-Request-Id': 'request-0003' }, body: JSON.stringify(context({ selection: { start: [0, 0], end: [0, 3], length: 3, content: 'secret' } })) });
    assert.equal(withContent.status, 400);
    const oversized = await fetch(`${baseUrl}/v1/context`, { method: 'POST', headers: { ...ext, 'X-POS-Request-Id': 'request-0004' }, body: JSON.stringify(context({ workspace_roots: ['x'.repeat(70000)] })) });
    assert.equal(oversized.status, 413);
    let state = await (await fetch(`${baseUrl}/v1/state`, { headers: ui })).json();
    assert.equal(state.bridge.connected, true);
    assert.ok(state.context.selection.content == null);
    const refusedShare = await fetch(`${baseUrl}/v1/selection/share`, { method: 'POST', headers: { ...ext, 'X-POS-Request-Id': 'selection-0001' }, body: JSON.stringify({ schema: 'personal-os.companion-selection-share.v1', context_id: 'ctx_test_12345678', permission_scope: 'implicit', confirmed: false, text: 'secret' }) });
    assert.equal(refusedShare.status, 400);
    const shared = await fetch(`${baseUrl}/v1/selection/share`, { method: 'POST', headers: { ...ext, 'X-POS-Request-Id': 'selection-0002' }, body: JSON.stringify({ schema: 'personal-os.companion-selection-share.v1', context_id: 'ctx_test_12345678', permission_scope: 'explicit_user_action', confirmed: true, text: 'share me', range: { start: [0, 0], end: [0, 8] } }) });
    assert.equal(shared.status, 202);
    state = await (await fetch(`${baseUrl}/v1/state`, { headers: ui })).json();
    assert.equal(state.shared_selection.text, 'share me');
    const intent = await fetch(`${baseUrl}/v1/pos/task-intent`, { method: 'POST', headers: { ...ui, 'Content-Type': 'application/json' }, body: JSON.stringify({ objective: 'Companion explicit intent', project_ref: { kind: 'research_project', id: 'r1' } }) });
    assert.equal(intent.status, 202);
    assert.equal((await intent.json()).boundary, 'queued_is_not_formal_task');
    assert.equal(proxyCalls.some((row) => String(row.url).endsWith('/api/workspace/task-intents')), true);
    clock += 31000;
    state = await (await fetch(`${baseUrl}/v1/state`, { headers: ui })).json();
    assert.equal(state.bridge.connected, false);
    assert.equal(state.bridge.stale, true);
    assert.equal(state.context, null);
    assert.equal(state.agent_core.status, 'NOT_CONNECTED');
    const trace = readFileSync(join(temp, 'trace.jsonl'), 'utf8');
    assert.equal(trace.includes('share me'), false);
    assert.equal(trace.includes(session.token), false);
  } finally {
    await bridge.close();
    rmSync(temp, { recursive: true, force: true });
  }
});
