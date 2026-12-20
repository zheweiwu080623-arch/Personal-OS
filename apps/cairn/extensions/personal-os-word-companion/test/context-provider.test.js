'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const provider = require('../src/context-provider');
const { BridgeClient, validateSession } = require('../src/bridge-client');

function mockWord() {
  const text = 'sensitive selected paragraph';
  return {
    run: async (callback) => callback({
      sync: async () => {},
      document: {
        url: 'file:///fixtures/Docs/Protocol.docx',
        saved: false,
        mode: 'Edit',
        getSelection: () => ({
          text,
          load() {},
          paragraphs: { items: [{}, {}], load() {} },
        }),
        load() {},
        getFileProperties: () => ({
          title: 'Protocol draft',
          author: 'Researcher',
          lastSaveTime: new Date('2026-12-20T00:00:00Z'),
          revisionNumber: '7',
          load() {},
        }),
      },
    }),
  };
}

test('Word context reads bounded metadata and never serializes automatic selection text', async () => {
  const context = await provider.buildContext(mockWord(), {
    instanceId: 'word-instance',
    contextId: 'ctx_word_12345678',
    now: () => new Date('2026-12-20T01:02:03Z'),
    digest: () => 'a'.repeat(64),
  });
  assert.equal(context.schema, 'personal-os.application-context.v2');
  assert.equal(context.typed_context_schema, 'personal-os.document-context.v1');
  assert.equal(context.application_id, 'microsoft-word');
  assert.equal(context.typed_context.document_name, 'Protocol.docx');
  assert.equal(context.selection_metadata.length, 28);
  assert.equal(context.selection_metadata.content_sha256, 'a'.repeat(64));
  assert.equal(JSON.stringify(context).includes('sensitive selected paragraph'), false);
  assert.equal(context.permissions.full_document_content, 'denied');
  assert.equal(context.permissions.document_write, 'denied');
  assert.equal(context.typed_context.modified_state, true);
  assert.equal(context.capabilities.write, 'unsupported');
  assert.equal(context.capabilities.applyApprovedEdit, 'unsupported');
});

test('selection sharing requires explicit confirmation and produces a separate bounded payload', async () => {
  const context = await provider.buildContext(mockWord(), { contextId: 'ctx_word_12345678' });
  assert.throws(() => provider.selectionSharePayload(context, 'share me', { confirmed: false }), /confirmation/);
  const payload = provider.selectionSharePayload(context, 'share me', { confirmed: true });
  assert.equal(payload.schema, 'personal-os.companion-selection-share.v1');
  assert.equal(payload.permission_scope, 'explicit_user_action');
  assert.equal(payload.confirmed, true);
  assert.equal(payload.text, 'share me');
  assert.equal(payload.context_id, context.context_id);
});

test('Word bridge client pins approved client identity, loopback URL and request IDs', async () => {
  const calls = [];
  const session = { bridge_url: 'http://127.0.0.1:38974', token: 'x'.repeat(64) };
  const client = new BridgeClient(session, async (url, options) => {
    calls.push({ url, options });
    return new Response(JSON.stringify({ ok: true }), { status: 200, headers: { 'Content-Type': 'application/json' } });
  });
  await client.publishContext({ ok: true });
  assert.equal(calls[0].url, 'http://127.0.0.1:38974/v1/context');
  assert.equal(calls[0].options.headers['X-POS-Client-Id'], 'personal-os-word-extension');
  assert.match(calls[0].options.headers['X-POS-Request-Id'], /^context-/);
  assert.throws(() => validateSession({ bridge_url: 'http://example.com', token: 'x'.repeat(64) }), /loopback/);
});
