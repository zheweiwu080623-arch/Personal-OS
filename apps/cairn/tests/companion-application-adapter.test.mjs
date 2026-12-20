import test from 'node:test';
import assert from 'node:assert/strict';

import {
  DocumentContextAdapter,
  VideoContextAdapter,
  VSCodeContextAdapter,
  adapterFor,
  freshnessFor,
  normalizeContext,
} from '../public/companion/application-context-adapter.js';

test('R3 VS Code v1 is normalized into the v2 observation view without selection content', () => {
  const legacy = {
    schema: 'personal-os.companion-context.v1',
    context_id: 'ctx_legacy_12345678',
    application_instance_id: 'legacy-instance',
    workspace_roots: ['C:\\fixtures\\work'],
    repository: 'C:\\fixtures\\work',
    git_branch: 'main',
    git_commit: 'abcdef123456',
    active_file_uri: 'file:///C:/fixtures/work/a.cs',
    active_file_language: 'csharp',
    active_file_dirty: true,
    selection: { start: [0, 0], end: [0, 4], length: 4, content: 'must-not-survive', content_hash: 'a'.repeat(64) },
    diagnostics_summary: { errors: 0, warnings: 1, infos: 0, hints: 0 },
    observed_at: '2026-12-20T00:00:00Z',
    permissions: { selection_content: 'explicit_user_action_only' },
    provenance: ['vscode.test'],
  };
  const normalized = normalizeContext(legacy);
  assert.equal(normalized.schema, 'personal-os.application-context.v2');
  assert.equal(normalized.typed_context_schema, 'personal-os.code-context.v1');
  assert.equal(normalized.typed_context.git_branch, 'main');
  assert.equal(normalized.selection_metadata.content, undefined);
  assert.equal(normalized.compatibility.source_schema, 'personal-os.companion-context.v1');
  assert.equal(JSON.stringify(normalized).includes('must-not-survive'), false);
});

test('three adapters keep distinct typed contracts, capability declarations and non-writing boundaries', async () => {
  let state = {
    active_application: 'vscode',
    bridge: { connected: true, stale: false, age_ms: 10 },
    adapters: { vscode: { connected: true }, 'microsoft-word': { connected: true }, 'adobe-premiere-pro': { connected: true } },
    context: {
      schema: 'personal-os.companion-context.v1', context_id: 'ctx_abc_12345678', application_instance_id: 'i',
      workspace_roots: ['C:\\fixtures\\work'], repository: 'C:\\fixtures\\work', git_branch: 'main', git_commit: 'abcdef1',
      active_file_uri: 'file:///C:/fixtures/work/a.js', active_file_language: 'javascript', active_file_dirty: false,
      selection: null, diagnostics_summary: { errors: 0, warnings: 0, infos: 0, hints: 0 }, observed_at: '2026-12-20T00:00:00Z', freshness: 'live', permissions: {}, provenance: ['test'],
    },
  };
  const code = adapterFor('vscode', () => state);
  const word = adapterFor('microsoft-word', () => state);
  const video = adapterFor('adobe-premiere-pro', () => state);
  assert.ok(code instanceof VSCodeContextAdapter);
  assert.ok(word instanceof DocumentContextAdapter);
  assert.ok(video instanceof VideoContextAdapter);
  assert.equal(code.identity.typed_contract, 'personal-os.code-context.v1');
  assert.equal(word.identity.typed_contract, 'personal-os.document-context.v1');
  assert.equal(video.identity.typed_contract, 'personal-os.video-context.v1');
  assert.equal((await code.getContext()).typed_context_schema, 'personal-os.code-context.v1');
  assert.equal(await word.getContext(), null, 'Word adapter must not read a live VS Code context');
  assert.equal(await video.getContext(), null, 'Video adapter must not read a live VS Code context');
  for (const adapter of [code, word, video]) {
    const capabilities = await adapter.capabilities();
    assert.equal(capabilities.write, 'unsupported');
    assert.equal(capabilities.proposeEdit, 'unsupported');
    assert.equal(capabilities.applyApprovedEdit, 'unsupported');
    assert.ok(Array.isArray(capabilities.read));
    assert.ok(Array.isArray(capabilities.explicit_user_action));
    assert.equal((await adapter.proposeEdit()).supported, false);
    assert.equal((await adapter.applyApprovedEdit()).supported, false);
  }
  assert.equal((await video.shareTimelineContext()).supported, false);
  assert.equal(freshnessFor(await code.getContext(), state.bridge, Date.parse('2026-12-20T00:00:01Z')).label, 'LIVE');
});

test('adapter capability profiles are not conflated', async () => {
  const readState = () => ({ active_application: '', bridge: {}, adapters: {} });
  const code = await new VSCodeContextAdapter(readState).capabilities();
  const word = await new DocumentContextAdapter(readState).capabilities();
  const video = await new VideoContextAdapter(readState).capabilities();
  assert.ok(code.read.includes('workspace_roots'));
  assert.equal(code.read.includes('heading_outline'), false);
  assert.ok(word.read.includes('heading_outline'));
  assert.equal(word.read.includes('selected_clip_metadata'), false);
  assert.ok(video.read.includes('player_position'));
  assert.equal(video.read.includes('selection_text'), false);
  assert.notDeepEqual(code.permission_scopes, word.permission_scopes);
  assert.notDeepEqual(word.permission_scopes, video.permission_scopes);
});
