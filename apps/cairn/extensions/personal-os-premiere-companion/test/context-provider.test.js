'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const provider = require('../src/context-provider');
const { BridgeClient, validateSession } = require('../src/bridge-client');

function clip(number) {
  return {
    id: `clip-${number}`,
    name: `Interview ${number}.mp4`,
    mediaType: 'video',
    getStartTime: () => ({ ticks: BigInt(number * 254016000000) }),
    getEndTime: () => ({ ticks: BigInt((number + 2) * 254016000000) }),
    getDuration: () => ({ seconds: 2 }),
    getInPoint: () => ({ ticks: 0 }),
    getOutPoint: () => ({ seconds: 2 }),
  };
}

function mockPremiere() {
  const sequence = {
    id: 'sequence-7',
    name: 'Protocol Assembly',
    getSettings: () => ({ videoFrameWidth: 1920, videoFrameHeight: 1080, videoFrameRate: { ticks: 10584000000 } }),
    getPlayerPosition: () => ({ ticks: BigInt(508032000000) }),
    getInPoint: () => ({ ticks: 0 }),
    // getOutPoint intentionally missing: provider must report it unsupported.
    getVideoTrackCount: () => 3,
    getAudioTrackCount: () => 2,
    getSelection: () => [clip(1), clip(2)],
  };
  const project = {
    name: 'Protocol.prproj',
    path: 'fixtures/Video/Protocol.prproj',
    isDirty: () => true,
    getActiveSequence: () => sequence,
  };
  return { Project: { getActiveProject: async () => project } };
}

test('Premiere context runtime-probes official objects and never guesses missing members', async () => {
  const context = await provider.buildContext(mockPremiere(), {
    instanceId: 'premiere-instance',
    contextId: 'ctx_premiere_12345678',
    now: () => new Date('2026-12-20T02:03:04Z'),
  });
  assert.equal(context.schema, 'personal-os.application-context.v2');
  assert.equal(context.typed_context_schema, 'personal-os.video-context.v1');
  assert.equal(context.application_id, 'adobe-premiere-pro');
  assert.equal(context.typed_context.active_project.name, 'Protocol.prproj');
  assert.equal(context.typed_context.active_sequence.name, 'Protocol Assembly');
  assert.equal(context.typed_context.active_sequence.settings.videoFrameWidth, 1920);
  assert.equal(context.typed_context.active_sequence.video_track_count, 3);
  assert.equal(context.typed_context.active_sequence.audio_track_count, 2);
  assert.equal(context.typed_context.active_sequence.selection_count, 2);
  assert.equal(context.typed_context.active_sequence.clips[0].clip_id, 'clip-1');
  assert.equal(context.typed_context.active_sequence.clips[0].start_time.ticks, '254016000000');
  assert.equal(context.capabilities.api_probe.sequence_in_point, true);
  assert.equal(context.capabilities.api_probe.sequence_out_point, false);
  assert.equal(context.typed_context.active_sequence.out_point, null);
  assert.equal(context.capabilities.write, 'unsupported');
  assert.equal(context.permissions.media_file_content, 'denied');
  assert.equal(context.permissions.timeline_write, 'denied');
  assert.equal(JSON.stringify(context).includes('video-bytes'), false);
});

test('timeline share is a separate explicit confirmation payload with no media bytes', async () => {
  const context = await provider.buildContext(mockPremiere(), { contextId: 'ctx_premiere_12345678' });
  assert.throws(() => provider.buildTimelineSharePayload(context, { confirmed: false }), /confirmation/);
  const payload = provider.buildTimelineSharePayload(context, {
    confirmed: true,
    selected_media_references: ['project-item://clip-1', 'x'.repeat(600), 27],
  });
  assert.equal(payload.schema, 'personal-os.companion-timeline-share.v1');
  assert.equal(payload.permission_scope, 'explicit_user_action');
  assert.equal(payload.selection_count, 2);
  const summary = JSON.parse(payload.summary);
  assert.deepEqual(summary.media_references, ['project-item://clip-1']);
  assert.equal(summary.boundary, 'metadata_and_user_selected_references_only_no_media_bytes');
});

test('Premiere bridge client pins approved identity and rejects non-loopback sessions', async () => {
  const calls = [];
  const client = new BridgeClient({ bridge_url: 'http://127.0.0.1:38974', token: 'z'.repeat(64) }, async (url, options) => {
    calls.push({ url, options });
    return new Response(JSON.stringify({ ok: true, share_id: 'timeline_test' }), { status: 200, headers: { 'Content-Type': 'application/json' } });
  });
  await client.shareTimeline({ confirmed: true });
  assert.equal(calls[0].url, 'http://127.0.0.1:38974/v1/timeline/share');
  assert.equal(calls[0].options.headers['X-POS-Client-Id'], 'personal-os-premiere-uxp');
  assert.match(calls[0].options.headers['X-POS-Request-Id'], /^timeline-/);
  assert.throws(() => validateSession({ bridge_url: 'http://127.0.0.2:38974', token: 'z'.repeat(64) }), /loopback/);
});

test('UXP manifest is valid JSON and network permission is least-privilege loopback only', () => {
  const manifest = JSON.parse(readFileSync(join(__dirname, '..', 'manifest.json'), 'utf8'));
  assert.equal(manifest.manifestVersion, 5);
  assert.equal(manifest.host[0].app, 'PPRO');
  assert.equal(manifest.entrypoints[0].type, 'panel');
  assert.deepEqual(manifest.requiredPermissions.network.domains, ['http://127.0.0.1:38974']);
  assert.equal('localFileSystem' in manifest.requiredPermissions, false);
});
