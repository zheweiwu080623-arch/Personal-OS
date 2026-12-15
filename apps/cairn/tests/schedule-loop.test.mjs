import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import { createScheduleLoopRoutes } from '../lib/routes/schedule-loop.mjs';
import { createCollabConfigRoutes } from '../lib/routes/collab-config.mjs';
import {
  bridgeEnabled, createScheduleLoopBridge, intakeIdFor, isBridgeableSource,
  makeIntakeLine, makeLearningIntakeLine, readCursor, writeCursor,
} from '../lib/schedule-loop-bridge.mjs';
import { buildTriggerLine, emitTriggerEvent, triggerLineId } from '../lib/collab-triggers.mjs';
import { appliedBlockEntries, readJsonCached } from '../lib/schedule-loop-view.mjs';
import {
  createExperimentJobs, listExperimentJobs, requestCancelExperimentJob, retryExperimentJob, validateExperimentConfig,
} from '../lib/research-experiments.mjs';
import {
  buildStageModel, diffRows, diffSummary, runStatus, sortedRuns, triggerLabel,
} from '../modules/collab-hub/shared.js';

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

test('bridge enable flag and source allowlist are deterministic', () => {
  assert.equal(bridgeEnabled({}), false);
  assert.equal(bridgeEnabled({ SCHEDULE_LOOP_BRIDGE: 'on' }), true);
  assert.equal(bridgeEnabled({ SCHEDULE_LOOP_BRIDGE: '1' }), true);
  assert.equal(isBridgeableSource('ddl'), true);
  assert.equal(isBridgeableSource('connector:mail:foo'), true);
  assert.equal(isBridgeableSource('backup'), false);
  assert.equal(isBridgeableSource(''), false);
});

test('intake line ids are stable and content is bounded', () => {
  const notification = {
    source: 'mail:outlook', external_id: 'x1', title: '作业通知', message: '正文',
    created_at: 1700000000000,
  };
  const a = makeIntakeLine(notification, { now: () => '2026-12-13T02:00:00Z' });
  const b = makeIntakeLine(notification, { now: () => '2026-12-13T03:00:00Z' });
  assert.equal(a.id, b.id);
  assert.equal(a.schema, 'personal-os.schedule-loop.intake.v1');
  assert.equal(a.source, 'cairn:mail:outlook');
  assert.ok(a.text.includes('作业通知'));
  assert.ok(makeIntakeLine({ title: 'x'.repeat(500) }).text.length <= 240);
  const canvasLine = makeIntakeLine({ source: 'connector:canvas', title: 'Canvas 作业' });
  assert.equal(canvasLine.trigger?.name, 'canvas_ddl');
  const ddlLine = makeIntakeLine({ source: 'ddl', title: 'DDL 提醒' });
  assert.equal(ddlLine.trigger?.name, 'canvas_ddl');
  const mailLine = makeIntakeLine({ source: 'connector:mail', title: '普通邮件' });
  assert.equal(mailLine.trigger, undefined);
  const learningLine = makeLearningIntakeLine({
    source: 'connector:canvas', external_id: 'asg-1', course_code: 'STAT1000J',
    title: 'Canvas 作业更新', due_at: '2026-12-20T18:00:00+08:00',
  }, { now: () => '2026-12-16T02:00:00Z' });
  assert.equal(learningLine.task_type, 'learning');
  assert.equal(learningLine.trigger.name, 'learning_canvas_change');
  assert.equal(learningLine.payload.course_code, 'STAT1000J');
  assert.equal(makeLearningIntakeLine({ source: 'ddl', title: 'DDL' }), null);
});

test('in-process bridge appends only bridgeable notifications', () => {
  const root = mkdtempSync(join(tmpdir(), 'cairn-schedule-loop-bridge-'));
  const previous = process.env.SCHEDULE_LOOP_BRIDGE;
  process.env.SCHEDULE_LOOP_BRIDGE = 'on';
  try {
    const bridge = createScheduleLoopBridge({ dataDir: root });
    assert.ok(bridge && bridge.enabled);
    assert.equal(bridge.pushNotification({ source: 'backup', title: 'skip me' }), false);
    assert.equal(bridge.pushNotification({ source: 'ddl', title: '交作业', message: '明天截止' }), true);
    const rows = readFileSync(bridge.intakePath, 'utf8').trim().split('\n');
    assert.equal(rows.length, 1);
    const row = JSON.parse(rows[0]);
    assert.equal(row.source, 'cairn:ddl');
    assert.equal(row.id, intakeIdFor({ source: 'ddl', title: '交作业' }));
    assert.equal(bridge.pushNotification({
      source: 'connector:canvas', external_id: 'asg-1', title: 'Canvas 作业更新', message: '明天截止',
    }), true);
    const canvasRows = readFileSync(bridge.intakePath, 'utf8').trim().split('\n').map((line) => JSON.parse(line));
    assert.equal(canvasRows.length, 3);
    assert.equal(canvasRows[1].trigger.name, 'canvas_ddl');
    assert.equal(canvasRows[2].task_type, 'learning');
    assert.equal(canvasRows[2].trigger.name, 'learning_canvas_change');
    assert.notEqual(canvasRows[1].id, canvasRows[2].id);
  } finally {
    if (previous === undefined) delete process.env.SCHEDULE_LOOP_BRIDGE;
    else process.env.SCHEDULE_LOOP_BRIDGE = previous;
    rmSync(root, { recursive: true, force: true });
  }
});

test('sidecar cursor roundtrip preserves watermark and seen ids', () => {
  const root = mkdtempSync(join(tmpdir(), 'cairn-schedule-loop-cursor-'));
  try {
    const path = join(root, 'bridge-cursor.json');
    assert.deepEqual(readCursor(path), { watermark: 0, seen: [] });
    writeCursor(path, { watermark: 42, seen: ['it_a'] });
    const cursor = readCursor(path);
    assert.equal(cursor.watermark, 42);
    assert.deepEqual(cursor.seen, ['it_a']);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

test('applied block entries filter removed and human-locked blocks', () => {
  const root = mkdtempSync(join(tmpdir(), 'cairn-sl-blocks-'));
  try {
    const blocksPath = join(root, 'schedule_loop_blocks.json');
    writeFileSync(blocksPath, JSON.stringify({
      schema: 'personal-os.schedule-loop.blocks.v1',
      revision: 2,
      blocks: [
        { block_id: 'a', status: 'Planned', is_human_locked: false, task_kind: 'learning', course_ref: 'STAT1000J', task_title: 'A', start_time: '2026-12-14T18:00:00+08:00', end_time: '2026-12-14T18:30:00+08:00' },
        { block_id: 'b', status: 'Removed', is_human_locked: false, task_title: 'B' },
        { block_id: 'c', status: 'Planned', is_human_locked: true, task_title: 'C' },
      ],
    }));
    const entries = appliedBlockEntries(blocksPath);
    assert.equal(entries.length, 1);
    assert.equal(entries[0].id, 'sl-a');
    assert.equal(entries[0].source, 'schedule_loop');
    assert.equal(entries[0].task_kind, 'learning');
    assert.equal(entries[0].course_ref, 'STAT1000J');
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

test('cached reader returns identical payload on unchanged mtime', () => {
  const root = mkdtempSync(join(tmpdir(), 'cairn-sl-cache-'));
  try {
    const path = join(root, 'view.json');
    writeFileSync(path, JSON.stringify({ schema: 'x', n: 1 }));
    assert.equal(readJsonCached(path).n, 1);
    assert.equal(readJsonCached(path).n, 1);
    writeFileSync(path, JSON.stringify({ schema: 'x', n: 2 }));
    assert.equal(readJsonCached(path).n, 2);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

test('blocks endpoint and envelope intake are served from files', async () => {
  const h = harness();
  try {
    const blocksPath = join(h.root, 'schedule_loop_blocks.json');
    const intakePath = join(h.root, 'intake.jsonl');
    process.env.SCHEDULE_LOOP_BLOCKS_PATH = blocksPath;
    process.env.SCHEDULE_LOOP_INTAKE_PATH = intakePath;
    writeFileSync(blocksPath, JSON.stringify({
      schema: 'personal-os.schedule-loop.blocks.v1',
      revision: 1,
      blocks: [
        { block_id: 'a', status: 'Planned', is_human_locked: false, task_title: '开工', start_time: '2026-12-14T18:00:00+08:00', end_time: '2026-12-14T18:30:00+08:00' },
      ],
    }));
    await h.routes.handle({ method: 'GET' }, {}, new URL('http://x/api/schedule-loop/blocks'));
    assert.equal(h.responses[0].status, 200);
    assert.equal(h.responses[0].payload.ok, true);
    assert.equal(h.responses[0].payload.blocks[0].title, '开工');

    const routes = createScheduleLoopRoutes({
      dataDir: h.dataDir,
      sendJson: (res, status, payload) => { h.responses.push({ status, payload }); return null; },
      sendError: (res, status, message) => { h.responses.push({ status, payload: { ok: false, error: message } }); return null; },
      readBody: async () => ({ objective: '周五交机器学习作业' }),
    });
    await routes.handle({ method: 'POST' }, {}, new URL('http://x/api/schedule-loop/envelope'));
    const sent = h.responses[h.responses.length - 1];
    assert.equal(sent.status, 200);
    assert.ok(sent.payload.idempotency_key);
    const rows = readFileSync(intakePath, 'utf8').trim().split('\n');
    assert.equal(rows.length, 1);
    assert.ok(rows[0].includes('机器学习作业'));
  } finally {
    delete process.env.SCHEDULE_LOOP_BLOCKS_PATH;
    delete process.env.SCHEDULE_LOOP_INTAKE_PATH;
    h.cleanup();
  }
});

test('collab-config GET/POST roundtrip whitelists unknown fields', async () => {
  const root = mkdtempSync(join(tmpdir(), 'cairn-collab-config-'));
  try {
    const dataDir = join(root, 'data');
    mkdirSync(dataDir, { recursive: true });
    const responses = [];
    const routes = createCollabConfigRoutes({
      dataDir,
      sendJson: (res, status, payload) => { responses.push({ status, payload }); return null; },
      sendError: (res, status, message) => { responses.push({ status, payload: { ok: false, error: message } }); return null; },
      readBody: async () => ({ backend: 'agno', roles: { ingest: 'openai' }, secret_key: 'should-not-stick', policy: { auto_apply_risk: 'HIGH' } }),
    });
    await routes.handle({ method: 'GET' }, {}, new URL('http://x/api/collab-config'));
    assert.equal(responses[0].payload.config.backend, 'local');
    await routes.handle({ method: 'POST' }, {}, new URL('http://x/api/collab-config'));
    const saved = responses[responses.length - 1].payload.config;
    assert.equal(saved.backend, 'agno');
    assert.equal(saved.roles.ingest, 'openai');
    assert.equal(saved.policy.auto_apply_risk, 'HIGH');
    assert.equal('secret_key' in saved, false);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

const repoRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');

async function waitForResponse(responses, timeoutMs = 20000) {
  const started = Date.now();
  while (responses.length === 0) {
    if (Date.now() - started > timeoutMs) throw new Error('timed out waiting for route response');
    await new Promise((resolveWait) => setTimeout(resolveWait, 25));
  }
  return responses[0];
}

test('trace endpoint derives latest runs and filters by run id', async () => {
  const h = harness();
  try {
    const tracePath = join(h.root, 'runs_trace.json');
    process.env.SCHEDULE_LOOP_RUNS_TRACE_PATH = tracePath;
    writeFileSync(tracePath, JSON.stringify({
      schema: 'personal-os.collab.run-trace.v1',
      generated_at: '2026-12-14T10:00:00+00:00',
      runs: [
        { run_id: 'it_trace_1', idempotency_key: 'it_trace_1', task_type: 'research', total_ms: 42, stages: [] },
        { run_id: 'it_trace_2', idempotency_key: 'it_trace_2', task_type: 'schedule', total_ms: 7, stages: [] },
      ],
    }));
    await h.routes.handle({ method: 'GET' }, {}, new URL('http://x/api/schedule-loop/trace'));
    assert.equal(h.responses[0].status, 200);
    assert.equal(h.responses[0].payload.ok, true);
    assert.equal(h.responses[0].payload.runs.length, 2);
    await h.routes.handle({ method: 'GET' }, {}, new URL('http://x/api/schedule-loop/trace?run=it_trace_1'));
    const filtered = h.responses[h.responses.length - 1].payload;
    assert.equal(filtered.runs.length, 1);
    assert.equal(filtered.runs[0].task_type, 'research');
  } finally {
    delete process.env.SCHEDULE_LOOP_RUNS_TRACE_PATH;
    h.cleanup();
  }
});

test('envelope intake accepts research task_type and returns run_id', async () => {
  const h = harness();
  try {
    const intakePath = join(h.root, 'intake.jsonl');
    process.env.SCHEDULE_LOOP_INTAKE_PATH = intakePath;
    const routes = createScheduleLoopRoutes({
      dataDir: h.dataDir,
      sendJson: (res, status, payload) => { h.responses.push({ status, payload }); return null; },
      sendError: (res, status, message) => { h.responses.push({ status, payload: { ok: false, error: message } }); return null; },
      readBody: async () => ({
        task_type: 'research',
        idempotency_key: 'it_research_route_1',
        objective: '调研检索增强生成',
      }),
    });
    await routes.handle({ method: 'POST' }, {}, new URL('http://x/api/schedule-loop/envelope'));
    const sent = h.responses[h.responses.length - 1];
    assert.equal(sent.status, 200);
    assert.equal(sent.payload.ok, true);
    assert.equal(sent.payload.run_id, 'it_research_route_1');
    assert.equal(sent.payload.task_type, 'research');
    const row = JSON.parse(readFileSync(intakePath, 'utf8').trim());
    assert.equal(row.task_type, 'research');
    assert.equal(row.id, 'it_research_route_1');
  } finally {
    delete process.env.SCHEDULE_LOOP_INTAKE_PATH;
    h.cleanup();
  }
});

test('smoke endpoint runs the isolated offline self-check', async () => {
  const h = harness();
  try {
    process.env.SCHEDULE_LOOP_SMOKE_SCRIPT = join(repoRoot, 'scripts', 'smoke-collab-loop.py');
    process.env.SCHEDULE_LOOP_PYTHON = process.env.SCHEDULE_LOOP_PYTHON || 'python';
    h.routes.handle({ method: 'POST' }, {}, new URL('http://x/api/schedule-loop/smoke'));
    const sent = await waitForResponse(h.responses, 60000);
    assert.equal(sent.status, 200);
    assert.equal(sent.payload.ok, true, JSON.stringify(sent.payload));
    assert.equal(sent.payload.stages.length, 5);
    assert.ok(sent.payload.stages.every((stage) => stage.ok));
  } finally {
    delete process.env.SCHEDULE_LOOP_SMOKE_SCRIPT;
    h.cleanup();
  }
});

test('collab-config test endpoint probes roles without leaking secrets', async () => {
  const root = mkdtempSync(join(tmpdir(), 'cairn-collab-test-'));
  try {
    const dataDir = join(root, 'data');
    mkdirSync(dataDir, { recursive: true });
    const fakeProbe = join(root, 'fake-probe.py');
    writeFileSync(fakeProbe, [
      'import json',
      'print(json.dumps({"ok": True, "roles": [{"role": "researcher", "provider": "deepseek", "ok": True, "format_ok": True, "latency_ms": 1}]}))',
      '',
    ].join('\n'));
    process.env.COLLAB_CONFIG_TEST_SCRIPT = fakeProbe;
    process.env.SCHEDULE_LOOP_PYTHON = process.env.SCHEDULE_LOOP_PYTHON || 'python';
    const responses = [];
    const routes = createCollabConfigRoutes({
      dataDir,
      sendJson: (res, status, payload) => { responses.push({ status, payload }); return null; },
      sendError: (res, status, message) => { responses.push({ status, payload: { ok: false, error: message } }); return null; },
      readBody: async () => ({}),
    });
    routes.handle({ method: 'POST' }, {}, new URL('http://x/api/collab-config/test'));
    const sent = await waitForResponse(responses, 30000);
    assert.equal(sent.status, 200);
    assert.equal(sent.payload.ok, true, JSON.stringify(sent.payload));
    assert.equal(sent.payload.roles[0].role, 'researcher');
    const body = JSON.stringify(sent.payload).toLowerCase();
    assert.equal(body.includes('api_key'), false);
    assert.equal(body.includes('secret'), false);
  } finally {
    delete process.env.COLLAB_CONFIG_TEST_SCRIPT;
    rmSync(root, { recursive: true, force: true });
  }
});

test('collab shared helpers model six workflow nodes and legacy stages', () => {
  const run = {
    run_id: 'it_nodes_1',
    status: 'applied',
    trigger: { kind: 'schedule', name: 'schedule_patrol' },
    nodes: [
      { id: 'intake', role: 'Intake/Trigger', status: 'done', duration_ms: 0, input_summary: { source: 'test', text: 'x' } },
      { id: 'decomposer', role: 'Decomposer', status: 'done', duration_ms: 3, output: { tasks: [{ title: 'A' }] } },
      { id: 'domain_solver', role: 'Domain Solver', status: 'done', duration_ms: 4, output: { diff_preview: { added: [{ block_id: 'b1', start_time: 's', end_time: 'e', task_title: 'A' }], moved: [], removed: [] } } },
      { id: 'critic', role: 'Critic', status: 'done', duration_ms: 1, output: { verdict: 'OnTrack', findings: [] } },
      { id: 'validator', role: 'Validator', status: 'done', duration_ms: 1, output: { ok: true, risk_level: 'LOW', errors: [], warnings: [] } },
      { id: 'hitl_gate', role: 'HITL Gate', status: 'done', duration_ms: 0, output: { status: 'Applied', decision: 'auto_applied' } },
    ],
  };
  const model = buildStageModel(run);
  assert.deepEqual(model.map((entry) => entry.role), [
    'Intake/Trigger', 'Decomposer', 'Domain Solver', 'Critic', 'Validator', 'HITL Gate',
  ]);
  assert.equal(model[1].node.duration_ms, 3);
  assert.equal(runStatus(run), 'applied');
  assert.equal(triggerLabel(run), '定时 · schedule_patrol');
  assert.deepEqual(diffSummary(model[2].node.output.diff_preview), { added: 1, moved: 0, removed: 0 });
  assert.ok(diffRows(model[2].node.output.diff_preview).includes('diff-add'));

  const legacy = {
    run_id: 'it_legacy',
    stages: [
      { stage: 'intake_received', status: 'done', at: 't1', duration_ms: 0 },
      { stage: 'decomposed', status: 'done', at: 't2', duration_ms: 0 },
      { stage: 'handler_proposal', status: 'done', at: 't3', duration_ms: 0, changeset_id: 'cs_1' },
      { stage: 'validator', status: 'done', at: 't4', duration_ms: 0, risk_level: 'MEDIUM' },
      { stage: 'awaiting_approval', status: 'waiting', at: 't5', duration_ms: 0 },
    ],
  };
  const legacyModel = buildStageModel(legacy);
  assert.equal(legacyModel.length, 6);
  assert.equal(legacyModel[5].node.status, 'waiting');
  assert.equal(runStatus({ stages: legacy.stages }), 'awaiting_approval');
});

test('trace endpoint honours the limit parameter', async () => {
  const h = harness();
  try {
    const tracePath = join(h.root, 'runs_trace.json');
    process.env.SCHEDULE_LOOP_RUNS_TRACE_PATH = tracePath;
    writeFileSync(tracePath, JSON.stringify({
      schema: 'personal-os.collab.run-trace.v2',
      runs: [
        { run_id: 'a', status: 'applied' },
        { run_id: 'b', status: 'awaiting_approval' },
        { run_id: 'c', status: 'rejected' },
      ],
    }));
    await h.routes.handle({ method: 'GET' }, {}, new URL('http://x/api/schedule-loop/trace?limit=2'));
    assert.equal(h.responses[0].payload.runs.length, 2);
    assert.equal(h.responses[0].payload.total, 3);
    assert.equal(h.responses[0].payload.schema, 'personal-os.collab.run-trace.v2');
  } finally {
    delete process.env.SCHEDULE_LOOP_RUNS_TRACE_PATH;
    h.cleanup();
  }
});

test('parallel experiment job files enforce TEST_ONLY whitelist and cancel flag', () => {
  const root = mkdtempSync(join(tmpdir(), 'cairn-research-experiments-'));
  try {
    const jobs = createExperimentJobs(root, {
      project_id: 'rproj_test',
      configs: [
        { label: 'A', budget: 4096, fold_count: 5 },
        { label: 'B', budget: 8192, fold_count: 3 },
      ],
    });
    assert.equal(jobs.length, 2);
    assert.equal(jobs[0].status, 'QUEUED');
    assert.equal(jobs[0].config.mode, 'TEST_ONLY_SYNTHETIC_FIXTURE');
    assert.equal(listExperimentJobs(root, 'rproj_test').length, 2);
    assert.equal(listExperimentJobs(root, 'rproj_other').length, 0);
    assert.throws(() => validateExperimentConfig('rproj_test', { budget: 9999, fold_count: 5 }));
    assert.throws(() => validateExperimentConfig('rproj_test', { budget: 4096, fold_count: 7 }));
    assert.throws(() => createExperimentJobs(root, {
      project_id: 'rproj_test',
      configs: [{ label: 'A', budget: 4096, fold_count: 5, mode: 'REAL_BENCHMARK' }],
    }));
    const cancelled = requestCancelExperimentJob(root, jobs[0].job_id);
    assert.equal(cancelled.cancel_requested, true);
    assert.equal(requestCancelExperimentJob(root, '../escape'), null);
    const failedPath = join(root, 'research_experiments', 'jobs', `${jobs[1].job_id}.json`);
    const failed = JSON.parse(readFileSync(failedPath, 'utf8'));
    failed.status = 'FAILED';
    failed.result_status = 'FAILED';
    writeFileSync(failedPath, JSON.stringify(failed));
    const retried = retryExperimentJob(root, jobs[1].job_id);
    assert.equal(retried.retry_of, jobs[1].job_id);
    assert.equal(retried.retry_index, 1);
    assert.equal(retried.config.budget, jobs[1].config.budget);
    assert.equal(retried.config.fold_count, jobs[1].config.fold_count);
    assert.equal(retried.config.mode, 'TEST_ONLY_SYNTHETIC_FIXTURE');
    assert.equal(retried.status, 'QUEUED');
    assert.throws(() => retryExperimentJob(root, retried.job_id));
    assert.equal(retryExperimentJob(root, '../escape'), null);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

test('collab-config deep-sanitizes autonomous trigger settings', async () => {
  const root = mkdtempSync(join(tmpdir(), 'cairn-collab-triggers-config-'));
  try {
    const dataDir = join(root, 'data');
    mkdirSync(dataDir, { recursive: true });
    const responses = [];
    const routes = createCollabConfigRoutes({
      dataDir,
      sendJson: (res, status, payload) => { responses.push({ status, payload }); return null; },
      sendError: (res, status, message) => { responses.push({ status, payload: { ok: false, error: message } }); return null; },
      readBody: async () => ({
        triggers: {
          enabled: true,
          event: {
            canvas_ddl: false, research_topic_created: true,
            learning_canvas_change: true, learning_material_changed: true, rogue: true,
          },
          schedule: {
            schedule_patrol: { enabled: true, times: ['08:00', 'bad', '20:00'], horizon_hours: 999 },
            literature_triage: { enabled: true, interval_hours: 0, batch_limit: 99 },
          },
          limits: { max_proposals_per_day: -1, max_runs_per_tick: 99 },
          extra: 'drop-me',
        },
      }),
    });
    await routes.handle({ method: 'GET' }, {}, new URL('http://x/api/collab-config'));
    const defaults = responses[0].payload.config.triggers;
    assert.equal(defaults.event.canvas_ddl, null);
    assert.equal(defaults.event.research_topic_created, false);
    assert.equal(defaults.event.learning_canvas_change, false);
    assert.equal(defaults.event.learning_material_changed, false);
    assert.equal(defaults.schedule.schedule_patrol.enabled, false);
    assert.equal(defaults.schedule.literature_triage.enabled, false);
    await routes.handle({ method: 'POST' }, {}, new URL('http://x/api/collab-config'));
    const saved = responses[responses.length - 1].payload.config.triggers;
    assert.equal(saved.event.canvas_ddl, false);
    assert.equal(saved.event.research_topic_created, true);
    assert.equal(saved.event.learning_canvas_change, true);
    assert.equal(saved.event.learning_material_changed, true);
    assert.equal('rogue' in saved.event, false);
    assert.deepEqual(saved.schedule.schedule_patrol.times, ['08:00', '20:00']);
    assert.equal(saved.schedule.schedule_patrol.horizon_hours, 168);
    assert.equal(saved.schedule.literature_triage.interval_hours, 1);
    assert.equal(saved.schedule.literature_triage.batch_limit, 20);
    assert.equal(saved.limits.max_proposals_per_day, 0);
    assert.equal(saved.limits.max_runs_per_tick, 5);
    assert.equal('extra' in saved, false);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

test('event trigger lines carry stable ids and append to the intake path', () => {
  const root = mkdtempSync(join(tmpdir(), 'cairn-collab-triggers-lines-'));
  try {
    const intakePath = join(root, 'intake.jsonl');
    process.env.SCHEDULE_LOOP_INTAKE_PATH = intakePath;
    const first = buildTriggerLine({
      name: 'research_topic_created', task_type: 'research', objective: '新建课题',
      payload: { project_id: 'rproj_1' }, source: 'trigger:research-topic', anchor: 'rproj_1',
      ts: '2026-12-15T00:00:00.000Z',
    });
    const second = buildTriggerLine({
      name: 'research_topic_created', task_type: 'research', objective: '新建课题',
      payload: { project_id: 'rproj_1' }, source: 'trigger:research-topic', anchor: 'rproj_1',
      ts: '2026-12-15T00:01:00.000Z',
    });
    assert.equal(first.id, second.id);
    assert.equal(first.id, triggerLineId('research_topic_created', 'rproj_1'));
    assert.equal(first.trigger.name, 'research_topic_created');
    assert.equal(first.task_type, 'research');
    const emitted = emitTriggerEvent({
      dataDir: root,
      event: { name: 'literature_imported', task_type: 'research', objective: '导入文献', payload: { literature_id: 'rlit_1' }, anchor: 'rlit_1' },
    });
    assert.equal(emitted.emitted, true);
    const rows = readFileSync(intakePath, 'utf8').trim().split('\n').map((line) => JSON.parse(line));
    assert.equal(rows.length, 1);
    assert.equal(rows[0].trigger.kind, 'event');
    assert.equal(rows[0].trigger.name, 'literature_imported');
    assert.equal(rows[0].schema, 'personal-os.schedule-loop.intake.v1');
  } finally {
    delete process.env.SCHEDULE_LOOP_INTAKE_PATH;
    rmSync(root, { recursive: true, force: true });
  }
});

test('triggers endpoint exposes trigger config and persisted state', async () => {
  const h = harness();
  try {
    const statePath = join(h.root, 'trigger_state.json');
    const configPath = join(h.dataDir, 'collab-config.json');
    writeFileSync(statePath, JSON.stringify({
      schema: 'personal-os.collab.trigger-state.v1',
      rules: { schedule_patrol: { last_window: '2026-12-15T08:00', last_result: 'noop:no-unscheduled-tasks' } },
      daily: { date: '2026-12-15', count: 0 },
    }));
    writeFileSync(configPath, JSON.stringify({ triggers: { enabled: true, event: { canvas_ddl: null } } }));
    process.env.SCHEDULE_LOOP_TRIGGER_STATE_PATH = statePath;
    process.env.COLLAB_CONFIG_PATH = configPath;
    await h.routes.handle({ method: 'GET' }, {}, new URL('http://x/api/schedule-loop/triggers'));
    const payload = h.responses[0].payload;
    assert.equal(payload.ok, true);
    assert.equal(payload.state.rules.schedule_patrol.last_window, '2026-12-15T08:00');
    assert.equal(payload.triggers.enabled, true);
    assert.equal(payload.triggers.event.canvas_ddl, null);
  } finally {
    delete process.env.SCHEDULE_LOOP_TRIGGER_STATE_PATH;
    delete process.env.COLLAB_CONFIG_PATH;
    h.cleanup();
  }
});
