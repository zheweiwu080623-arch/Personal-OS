import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { CLIENT_CAPABILITIES, createCompanionBridge, validateApplicationContextV2 } from '../companion/bridge.mjs';

function v2(applicationId, overrides = {}) {
  const typed = {
    vscode: 'personal-os.code-context.v1',
    'microsoft-word': 'personal-os.document-context.v1',
    'adobe-premiere-pro': 'personal-os.video-context.v1',
  }[applicationId];
  return {
    schema: 'personal-os.application-context.v2',
    schema_version: '2.0',
    context_id: `ctx_${applicationId.replaceAll('-', '_')}_12345678`,
    application_id: applicationId,
    application_instance_id: `instance-${applicationId}`,
    typed_context_schema: typed,
    process_identity: { product: applicationId, pid: null },
    document_or_project_identity: { kind: applicationId, identity: 'host-reported-reference' },
    active_resource: { kind: 'resource', identity: 'host-reported-resource' },
    selection_metadata: { length: 12, content_sha256: 'a'.repeat(64) },
    observed_at: new Date().toISOString(),
    freshness: 'live',
    permissions: { content_upload: 'denied', write: 'denied' },
    provenance: ['v2.contract.test'],
    linked_project_ref: null,
    linked_task_ref: null,
    typed_context: {},
    ...overrides,
  };
}

test('bridge v2 isolates three application clients, explicit shares and active target state', async () => {
  const temp = mkdtempSync(join(tmpdir(), 'personal-os-bridge-v2-'));
  let clock = Date.now();
  const bridge = createCompanionBridge({
    apiBase: 'http://127.0.0.1:39999',
    sessionFile: join(temp, 'session.json'),
    traceFile: join(temp, 'trace.jsonl'),
    now: () => clock,
    staleAfterMs: 30_000,
    fetchImpl: async () => new Response(JSON.stringify({ ok: false }), { status: 500 }),
  });
  const { baseUrl } = await bridge.listen();
  const session = JSON.parse(readFileSync(join(temp, 'session.json'), 'utf8'));
  const headers = (client, requestId) => ({
    Authorization: `Bearer ${session.token}`,
    'X-POS-Client-Id': client,
    'Content-Type': 'application/json',
    ...(requestId ? { 'X-POS-Request-Id': requestId } : {}),
  });
  const word = headers('personal-os-word-extension', 'word-context-0001');
  const premiere = headers('personal-os-premiere-uxp', 'premiere-context-0001');
  const ui = headers('personal-os-companion-ui');
  try {
    const health = await (await fetch(`${baseUrl}/v1/health`)).json();
    assert.equal(health.schema, 'personal-os.companion-bridge.v2');
    assert.deepEqual(health.applications.sort(), ['adobe-premiere-pro', 'microsoft-word', 'vscode']);
    assert.equal(health.client_capabilities['personal-os-word-extension'].forbidden.includes('document:write'), true);
    assert.equal(CLIENT_CAPABILITIES['personal-os-premiere-uxp'].forbidden.includes('timeline:write'), true);
    const wordPage = await fetch(`${baseUrl}/word-companion/taskpane.html`);
    assert.equal(wordPage.status, 200);
    assert.match(wordPage.headers.get('content-security-policy'), /appsforoffice\.microsoft\.com/);
    assert.match(await wordPage.text(), /Share Selection with Personal OS/);
    assert.equal((await fetch(`${baseUrl}/word-companion/manifest.xml`)).status, 200);

    assert.equal((await fetch(`${baseUrl}/v1/context`, { method: 'POST', headers: word, body: JSON.stringify(v2('microsoft-word')) })).status, 202);
    assert.equal((await fetch(`${baseUrl}/v1/context`, { method: 'POST', headers: premiere, body: JSON.stringify(v2('adobe-premiere-pro')) })).status, 202);
    assert.equal((await fetch(`${baseUrl}/v1/context`, { method: 'POST', headers: { ...word, 'X-POS-Request-Id': 'word-context-invalid-0002' }, body: JSON.stringify(v2('microsoft-word', { context_id: 'ctx_bad_content_12345', selection_metadata: { content: 'must-not-enter' } })) })).status, 400);

    let state = await (await fetch(`${baseUrl}/v1/state`, { headers: ui })).json();
    assert.equal(state.active_application, 'microsoft-word');
    assert.equal(state.adapters['microsoft-word'].connected, true);
    assert.equal(state.adapters['adobe-premiere-pro'].connected, true);
    assert.equal(state.adapters.vscode.connected, false);
    assert.equal(state.context.application_id, 'microsoft-word');

    const target = await fetch(`${baseUrl}/v1/overlay/target`, { method: 'POST', headers: ui, body: JSON.stringify({ application_id: 'adobe-premiere-pro' }) });
    assert.equal(target.status, 200);
    state = await (await fetch(`${baseUrl}/v1/state`, { headers: ui })).json();
    assert.equal(state.active_application, 'adobe-premiere-pro');
    assert.equal(state.context.application_id, 'adobe-premiere-pro');
    assert.equal(state.context.selection_metadata.content, undefined);

    const wrongShare = await fetch(`${baseUrl}/v1/selection/share`, {
      method: 'POST', headers: { ...premiere, 'X-POS-Request-Id': 'wrong-share-0001' },
      body: JSON.stringify({ schema: 'personal-os.companion-selection-share.v1', context_id: state.context.context_id, permission_scope: 'explicit_user_action', confirmed: true, text: 'x' }),
    });
    assert.equal(wrongShare.status, 403);

    await fetch(`${baseUrl}/v1/overlay/target`, { method: 'POST', headers: ui, body: JSON.stringify({ application_id: 'microsoft-word' }) });
    const selected = await fetch(`${baseUrl}/v1/selection/share`, {
      method: 'POST', headers: { ...word, 'X-POS-Request-Id': 'word-share-0001' },
      body: JSON.stringify({ schema: 'personal-os.companion-selection-share.v1', context_id: 'ctx_microsoft_word_12345678', permission_scope: 'explicit_user_action', confirmed: true, text: 'private Word selection' }),
    });
    assert.equal(selected.status, 202);

    await fetch(`${baseUrl}/v1/overlay/target`, { method: 'POST', headers: ui, body: JSON.stringify({ application_id: 'adobe-premiere-pro' }) });
    const timeline = await fetch(`${baseUrl}/v1/timeline/share`, {
      method: 'POST', headers: { ...premiere, 'X-POS-Request-Id': 'premiere-share-0001' },
      body: JSON.stringify({ schema: 'personal-os.companion-timeline-share.v1', context_id: 'ctx_adobe_premiere_pro_12345678', permission_scope: 'explicit_user_action', confirmed: true, selection_count: 2, summary: '{"selected":"clip metadata only"}' }),
    });
    assert.equal(timeline.status, 202);
    state = await (await fetch(`${baseUrl}/v1/state`, { headers: ui })).json();
    assert.equal(state.shared_timeline.selection_count, 2);
    assert.equal(state.shared_selection, null, 'timeline target must not inherit the Word shared selection');
    assert.equal(state.agent_core.status, 'NOT_CONNECTED');

    assert.equal((await fetch(`${baseUrl}/v1/disconnect`, { method: 'POST', headers: { ...word, 'X-POS-Request-Id': 'word-disconnect-0001' }, body: '{}' })).status, 200);
    state = await (await fetch(`${baseUrl}/v1/state`, { headers: ui })).json();
    assert.equal(state.adapters['microsoft-word'].connected, false);
    assert.equal(state.adapters['adobe-premiere-pro'].connected, true);
    clock += 31_000;
    state = await (await fetch(`${baseUrl}/v1/state`, { headers: ui })).json();
    assert.equal(state.bridge.connected, false);
    assert.equal(state.bridge.stale, true);
    assert.equal(state.context, null);

    const trace = readFileSync(join(temp, 'trace.jsonl'), 'utf8');
    assert.equal(trace.includes('private Word selection'), false);
    assert.equal(trace.includes('clip metadata only'), false);
    assert.equal(trace.includes(session.token), false);
  } finally {
    await bridge.close();
    rmSync(temp, { recursive: true, force: true });
  }
});

test('validators reject cross-application schemas, automatic content and non-object common fields', () => {
  assert.match(validateApplicationContextV2(v2('microsoft-word', { typed_context_schema: 'personal-os.code-context.v1' })), /does not match/);
  assert.match(validateApplicationContextV2(v2('adobe-premiere-pro', { selection_metadata: { content: 'forbidden' } })), /must not contain/);
  assert.match(validateApplicationContextV2(v2('vscode', { process_identity: null })), /process_identity/);
});

test('authenticated client rate limit is bounded and emits no session material', async () => {
  const temp = mkdtempSync(join(tmpdir(), 'personal-os-bridge-rate-'));
  let clock = Date.now();
  const bridge = createCompanionBridge({ sessionFile: join(temp, 'session.json'), now: () => clock, rateLimitPerMinute: 2, fetchImpl: async () => new Response('{}') });
  const { baseUrl } = await bridge.listen();
  const session = JSON.parse(readFileSync(join(temp, 'session.json'), 'utf8'));
  const headers = { Authorization: `Bearer ${session.token}`, 'X-POS-Client-Id': 'personal-os-companion-ui' };
  try {
    assert.equal((await fetch(`${baseUrl}/v1/state`, { headers })).status, 200);
    assert.equal((await fetch(`${baseUrl}/v1/overlay/target`, { method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' }, body: '{}' })).status, 200);
    const limited = await fetch(`${baseUrl}/v1/state`, { headers: { ...headers, 'X-POS-Request-Id': 'limited-request-0001' } });
    assert.equal(limited.status, 429);
    clock += 61_000;
    assert.equal((await fetch(`${baseUrl}/v1/state`, { headers })).status, 200);
  } finally {
    await bridge.close();
    rmSync(temp, { recursive: true, force: true });
  }
});
