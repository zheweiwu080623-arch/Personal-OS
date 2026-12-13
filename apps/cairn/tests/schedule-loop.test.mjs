import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';

import { createScheduleLoopRoutes } from '../lib/routes/schedule-loop.mjs';

function harness() {
  const root = mkdtempSync(join(tmpdir(), 'cairn-schedule-loop-'));
  const dataDir = join(root, 'data');
  const inbox = join(root, 'inbox');
  const projection = join(root, 'proposal_view.json');
  mkdirSync(dataDir, { recursive: true });
  mkdirSync(inbox, { recursive: true });
  process.env.SCHEDULE_LOOP_PROJECTION_PATH = projection;
  process.env.SCHEDULE_LOOP_INBOX_DIR = inbox;
  const responses = [];
  const routes = createScheduleLoopRoutes({
    dataDir,
    sendJson: (res, status, payload) => { responses.push({ status, payload }); return null; },
    sendError: (res, status, message) => { responses.push({ status, payload: { ok: false, error: message } }); return null; },
    readBody: async () => ({}),
  });
  return {
    root, dataDir, inbox, projection, responses, routes,
    cleanup() {
      delete process.env.SCHEDULE_LOOP_PROJECTION_PATH;
      delete process.env.SCHEDULE_LOOP_INBOX_DIR;
      rmSync(root, { recursive: true, force: true });
    },
  };
}

test('projection missing is reported as unavailable', async () => {
  const h = harness();
  try {
    await h.routes.handle({ method: 'GET' }, {}, new URL('http://x/api/schedule-loop'));
    assert.equal(h.responses[0].status, 200);
    assert.equal(h.responses[0].payload.ok, false);
    assert.equal(h.responses[0].payload.os_available, false);
  } finally {
    h.cleanup();
  }
});

test('valid projection is returned with the view', async () => {
  const h = harness();
  try {
    writeFileSync(h.projection, JSON.stringify({
      schema: 'personal-os.schedule-loop.view.v1',
      state: 'AWAITING_APPROVAL',
      revision: 3,
      tasks: [],
      blocks: [],
      pending_changesets: [],
      checkpoints: [],
      recent_events: [],
    }));
    await h.routes.handle({ method: 'GET' }, {}, new URL('http://x/api/schedule-loop'));
    assert.equal(h.responses[0].status, 200);
    assert.equal(h.responses[0].payload.ok, true);
    assert.equal(h.responses[0].payload.view.state, 'AWAITING_APPROVAL');
  } finally {
    h.cleanup();
  }
});

test('decision writes a whitelisted inbox file', async () => {
  const h = harness();
  try {
    const routes = createScheduleLoopRoutes({
      dataDir: h.dataDir,
      sendJson: (res, status, payload) => { h.responses.push({ status, payload }); return null; },
      sendError: (res, status, message) => { h.responses.push({ status, payload: { ok: false, error: message } }); return null; },
      readBody: async () => ({ decision: 'approve', changeset_id: 'cs_1', note: 'looks fine' }),
    });
    await routes.handle({ method: 'POST' }, {}, new URL('http://x/api/schedule-loop/decision'));
    assert.equal(h.responses[0].status, 200);
    assert.equal(h.responses[0].payload.ok, true);
    const files = readdirSync(h.inbox);
    assert.equal(files.length, 1);
    const record = JSON.parse(readFileSync(join(h.inbox, files[0]), 'utf8'));
    assert.equal(record.decision, 'approve');
    assert.equal(record.changeset_id, 'cs_1');
  } finally {
    h.cleanup();
  }
});

test('unknown decision is rejected', async () => {
  const h = harness();
  try {
    const routes = createScheduleLoopRoutes({
      dataDir: h.dataDir,
      sendJson: (res, status, payload) => { h.responses.push({ status, payload }); return null; },
      sendError: (res, status, message) => { h.responses.push({ status, payload: { ok: false, error: message } }); return null; },
      readBody: async () => ({ decision: 'explode', changeset_id: 'cs_1' }),
    });
    await routes.handle({ method: 'POST' }, {}, new URL('http://x/api/schedule-loop/decision'));
    assert.equal(h.responses[0].status, 400);
    assert.equal(h.responses[0].payload.ok, false);
  } finally {
    h.cleanup();
  }
});

test('completion writes a whitelisted inbox file', async () => {
  const h = harness();
  try {
    const routes = createScheduleLoopRoutes({
      dataDir: h.dataDir,
      sendJson: (res, status, payload) => { h.responses.push({ status, payload }); return null; },
      sendError: (res, status, message) => { h.responses.push({ status, payload: { ok: false, error: message } }); return null; },
      readBody: async () => ({ action: 'complete', task_id: 'task_abcdef012345', note: 'done' }),
    });
    await routes.handle({ method: 'POST' }, {}, new URL('http://x/api/schedule-loop/completion'));
    assert.equal(h.responses[0].status, 200);
    assert.equal(h.responses[0].payload.ok, true);
    const files = readdirSync(h.inbox);
    assert.equal(files.length, 1);
    const record = JSON.parse(readFileSync(join(h.inbox, files[0]), 'utf8'));
    assert.equal(record.schema, 'personal-os.schedule-loop.completion.v1');
    assert.equal(record.action, 'complete');
    assert.equal(record.task_id, 'task_abcdef012345');
    assert.equal(record.source, 'cairn');
  } finally {
    h.cleanup();
  }
});

test('completion with unknown action is rejected', async () => {
  const h = harness();
  try {
    const routes = createScheduleLoopRoutes({
      dataDir: h.dataDir,
      sendJson: (res, status, payload) => { h.responses.push({ status, payload }); return null; },
      sendError: (res, status, message) => { h.responses.push({ status, payload: { ok: false, error: message } }); return null; },
      readBody: async () => ({ action: 'explode', task_id: 'task_abcdef012345' }),
    });
    await routes.handle({ method: 'POST' }, {}, new URL('http://x/api/schedule-loop/completion'));
    assert.equal(h.responses[0].status, 400);
    assert.equal(h.responses[0].payload.ok, false);
  } finally {
    h.cleanup();
  }
});

test('completion with a malformed task id is rejected', async () => {
  const h = harness();
  try {
    const routes = createScheduleLoopRoutes({
      dataDir: h.dataDir,
      sendJson: (res, status, payload) => { h.responses.push({ status, payload }); return null; },
      sendError: (res, status, message) => { h.responses.push({ status, payload: { ok: false, error: message } }); return null; },
      readBody: async () => ({ action: 'postpone', task_id: '../../etc/passwd' }),
    });
    await routes.handle({ method: 'POST' }, {}, new URL('http://x/api/schedule-loop/completion'));
    assert.equal(h.responses[0].status, 400);
    assert.equal(h.responses[0].payload.ok, false);
  } finally {
    h.cleanup();
  }
});
