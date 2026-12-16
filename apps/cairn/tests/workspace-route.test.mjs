import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';

import {
  HEARTBEAT_FRESH_MS,
  buildRuntimeHealth,
  createWorkspaceRoutes,
  resolveUosDataDir,
} from '../lib/routes/workspace.mjs';
import { buildResearchContext } from '../lib/research-context-view.mjs';

const NOW = Date.parse('2026-12-16T02:00:00+08:00');

function fixture() {
  const root = mkdtempSync(join(tmpdir(), 'cairn-workspace-route-'));
  const dataDir = join(root, 'cairn-data');
  const uosDir = join(root, 'uos-data');
  const modulesDir = join(root, 'modules');
  const scheduleDir = join(uosDir, 'schedule_loop');
  mkdirSync(join(dataDir, 'capabilities'), { recursive: true });
  mkdirSync(join(dataDir, 'schedule-loop'), { recursive: true });
  mkdirSync(scheduleDir, { recursive: true });
  mkdirSync(join(modulesDir, 'demo'), { recursive: true });
  writeFileSync(join(modulesDir, 'demo', 'module.json'), JSON.stringify({
    schema: 'module.v1', id: 'demo', name: 'Demo', version: '0.1.0',
    kind: 'view', entry: { view: 'view.js' },
  }));
  writeFileSync(join(modulesDir, 'demo', 'view.js'), 'export function mount() {}\n');
  writeFileSync(join(scheduleDir, 'proposal_view.json'), JSON.stringify({ revision: 4, tasks: [] }));
  writeFileSync(join(scheduleDir, 'relay_runtime.json'), JSON.stringify({
    schema: 'personal-os.relay-runtime.v1',
    pid: 1234,
    mode: 'offline',
    last_heartbeat_at: new Date(NOW - 3000).toISOString(),
    ledger_revision: 4,
  }));
  writeFileSync(join(scheduleDir, 'trigger_state.json'), JSON.stringify({ version: 1 }));
  writeFileSync(join(dataDir, 'schedule-loop', 'bridge-state.json'), JSON.stringify({
    enabled: true, pushed_count: 3,
  }));
  writeFileSync(join(dataDir, 'collab-config.json'), JSON.stringify({
    backend: 'local', triggers: { enabled: true, event: { canvas_ddl: null } },
  }));
  const runPy = join(root, 'run.py');
  writeFileSync(runPy, '# test bridge target\n');
  const env = {
    UOS_DATA_DIR: uosDir,
    UOS_PYTHON: 'python',
    UOS_RUN_PY: runPy,
    SCHEDULE_LOOP_PROJECTION_PATH: join(scheduleDir, 'proposal_view.json'),
    SCHEDULE_LOOP_INTAKE_PATH: join(dataDir, 'schedule-loop', 'intake.jsonl'),
  };
  return { root, dataDir, uosDir, modulesDir, scheduleDir, env };
}

test('resolveUosDataDir follows the explicit runtime precedence', () => {
  assert.equal(resolveUosDataDir({ dataDir: '/virtual/cairn/data', env: {
    UNIVERSITY_OS_DATA: '/virtual/uos-a', UOS_DATA_DIR: '/virtual/uos-b',
  } }).source, 'env:UNIVERSITY_OS_DATA');
  assert.equal(resolveUosDataDir({ dataDir: '/virtual/cairn/data', env: {
    UOS_DATA_DIR: '/virtual/uos-b', SCHEDULE_LOOP_WRITEBACK_DIR: '/virtual/uos-c',
  } }).source, 'env:UOS_DATA_DIR');
  assert.equal(resolveUosDataDir({ dataDir: '/virtual/cairn/data', env: {
    SCHEDULE_LOOP_WRITEBACK_DIR: '/virtual/uos-c',
  } }).path.replaceAll('\\', '/'), '/virtual/uos-c');
});

test('runtime health aggregates fresh file-only dependencies without leaking paths', () => {
  const f = fixture();
  try {
    const health = buildRuntimeHealth({
      dataDir: f.dataDir,
      modulesDir: f.modulesDir,
      env: f.env,
      now: () => NOW,
      pid: 999,
      startedAt: '2026-12-16T01:55:00+08:00',
    });
    assert.equal(health.schema, 'personal-os.runtime-health.v1');
    assert.equal(health.overall, 'ok');
    const ids = health.dependencies.map((item) => item.id);
    assert.deepEqual(ids, [
      'cairn', 'uos_data', 'agent_relay', 'uos_bridge', 'cairn_bridge',
      'schedule_loop_ledger', 'collab_config', 'triggers', 'module_registry',
    ]);
    assert.equal(health.dependencies.find((item) => item.id === 'agent_relay').status, 'ok');
    assert.equal(health.dependencies.find((item) => item.id === 'module_registry').status, 'ok');
    assert.equal(health.dependencies.find((item) => item.id === 'cairn_bridge').status, 'ok');
    assert.equal(JSON.stringify(health).includes(f.root.replaceAll('\\', '/')), false);
    assert.equal(JSON.stringify(health).includes(f.root), false);
  } finally {
    rmSync(f.root, { recursive: true, force: true });
  }
});

test('runtime health makes missing and stale dependencies explicit', () => {
  const f = fixture();
  try {
    const old = NOW + HEARTBEAT_FRESH_MS + 1000;
    const health = buildRuntimeHealth({
      dataDir: f.dataDir,
      modulesDir: join(f.root, 'missing-modules'),
      env: {
        ...f.env,
        UNIVERSITY_OS_DATA: join(f.root, 'missing-uos'),
      },
      now: () => old,
    });
    assert.equal(health.overall, 'unavailable');
    const byId = Object.fromEntries(health.dependencies.map((item) => [item.id, item]));
    assert.equal(byId.uos_data.status, 'unavailable');
    assert.equal(byId.uos_bridge.status, 'unavailable');
    assert.equal(byId.module_registry.status, 'unavailable');
    assert.equal(byId.agent_relay.status, 'stale');
  } finally {
    rmSync(f.root, { recursive: true, force: true });
  }
});

test('workspace health route returns the frozen runtime-health envelope', async () => {
  const f = fixture();
  try {
    const responses = [];
    const routes = createWorkspaceRoutes({
      sendJson: (_res, status, body) => { responses.push({ status, body }); return body; },
      sendError: (_res, status, message) => { responses.push({ status, message }); },
      dataDir: f.dataDir,
      modulesDir: f.modulesDir,
      healthOptions: { env: f.env, now: () => NOW, pid: 999 },
    });
    const body = await routes.handle(
      { method: 'GET' },
      {},
      { pathname: '/api/workspace/health', searchParams: new URLSearchParams() },
    );
    assert.equal(responses.length, 1);
    assert.equal(responses[0].status, 200);
    assert.equal(body.ok, true);
    assert.equal(body.health.schema, 'personal-os.runtime-health.v1');
    assert.equal(body.health.overall, 'ok');
  } finally {
    rmSync(f.root, { recursive: true, force: true });
  }
});

test('research context drawer aggregates only the selected project without paths', async () => {
  const f = fixture();
  try {
    mkdirSync(join(f.uosDir, 'research_drafts'), { recursive: true });
    mkdirSync(join(f.uosDir, 'research_experiments', 'jobs'), { recursive: true });
    mkdirSync(join(f.uosDir, 'research_loop', 'receipts'), { recursive: true });
    writeFileSync(join(f.scheduleDir, 'runs_trace.json'), JSON.stringify({ runs: [
      { run_id: 'run_a', task_type: 'research', status: 'applied', project_ref: { kind: 'research_project', id: 'proj_a' }, changeset_id: 'cs_a' },
      { run_id: 'run_b', task_type: 'research', status: 'applied', project_ref: { kind: 'research_project', id: 'proj_other' }, changeset_id: 'cs_b' },
    ] }));
    writeFileSync(join(f.uosDir, 'research_drafts', 'draft_a.json'), JSON.stringify({
      id: 'draft_a', project_id: 'proj_a', title: 'Draft A', objective: 'Investigate A',
      generated_at: '2026-12-16T01:00:00Z', changeset_id: 'cs_a',
      critic_review: { verdict: 'NeedsEvidence', findings: [{ issue: 'missing baseline' }] },
    }));
    writeFileSync(join(f.uosDir, 'research_drafts', 'draft_b.json'), JSON.stringify({
      id: 'draft_b', project_id: 'proj_other', title: 'Draft B',
    }));
    writeFileSync(join(f.uosDir, 'research_experiments', 'jobs', 'exp_a.json'), JSON.stringify({
      job_id: 'exp_a', project_id: 'proj_a', label: 'A', status: 'COMPLETED',
      config: { budget: 4096, fold_count: 5, mode: 'TEST_ONLY_SYNTHETIC_FIXTURE' },
    }));
    writeFileSync(join(f.scheduleDir, 'proposal_view.json'), JSON.stringify({
      revision: 7,
      pending_changesets: [
        { changeset_id: 'cs_a', risk_level: 'MEDIUM', diff: { added: [], moved: [], removed: [] } },
        { changeset_id: 'cs_b', risk_level: 'HIGH', diff: { added: [], moved: [], removed: [] } },
      ],
    }));
    writeFileSync(join(f.uosDir, 'research_loop', 'receipts', 'receipt_a.json'), JSON.stringify({
      receipt_id: 'receipt_a', project_ref: { id: 'proj_a' }, execution_status: 'Succeeded',
      verification_status: 'Verified', accepted_status: 'Pending', issued_at: '2026-12-16T01:05:00Z',
      artifact_refs: [{ id: 'artifact_a' }],
    }));
    const context = buildResearchContext({ dataDir: f.dataDir, projectId: 'proj_a', env: f.env });
    assert.equal(context.schema, 'personal-os.research-context.v1');
    assert.deepEqual(context.workflow_runs.map((run) => run.run_id), ['run_a']);
    assert.deepEqual(context.drafts.map((draft) => draft.draft_id), ['draft_a']);
    assert.equal(context.critic_reviews[0].verdict, 'NeedsEvidence');
    assert.deepEqual(context.pending_proposals.map((item) => item.changeset_id), ['cs_a']);
    assert.deepEqual(context.experiments.map((item) => item.job_id), ['exp_a']);
    assert.deepEqual(context.receipts.map((item) => item.receipt_id), ['receipt_a']);
    assert.equal(JSON.stringify(context).includes(f.root), false);
    assert.equal(buildResearchContext({ dataDir: f.dataDir, projectId: 'bad id', env: f.env }), null);
  } finally {
    rmSync(f.root, { recursive: true, force: true });
  }
});

test('workspace proposal decision writes the same inbox envelope as schedule-loop', async () => {
  const f = fixture();
  try {
    const inbox = join(f.root, 'inbox');
    f.env.SCHEDULE_LOOP_INBOX_DIR = inbox;
    let body = {
      decision: 'approve',
      changeset_id: 'cs_route',
      edited_diff: { added: [], moved: [], removed: [], learning_tasks: { added: [] } },
      note: 'reviewed in workspace',
    };
    let delivered = null;
    const routes = createWorkspaceRoutes({
      sendJson: (res, status, payload) => { delivered = { res, status, payload }; return payload; },
      sendError: (res, status, message) => { delivered = { res, status, payload: { ok: false, error: message } }; return delivered.payload; },
      readBody: async () => body,
      dataDir: f.dataDir,
      modulesDir: f.modulesDir,
      healthOptions: { env: f.env },
    });
    const result = await routes.handle(
      { method: 'POST' },
      {},
      { pathname: '/api/workspace/proposals/cs_route/decision', searchParams: new URLSearchParams() },
    );
    assert.equal(result.ok, true);
    assert.equal(result.queued, true);
    const files = readdirSync(inbox).filter((name) => name.endsWith('.json'));
    assert.equal(files.length, 1);
    const stored = JSON.parse(readFileSync(join(inbox, files[0]), 'utf8'));
    assert.equal(stored.schema, 'personal-os.schedule-loop.decision.v1');
    assert.equal(stored.decision, 'approve');
    assert.equal(stored.changeset_id, 'cs_route');
    assert.equal(stored.edited_diff.learning_tasks.added.length, 0);

    body = { decision: 'approve', changeset_id: 'cs_other' };
    const mismatch = await routes.handle(
      { method: 'POST' },
      {},
      { pathname: '/api/workspace/proposals/cs_route/decision', searchParams: new URLSearchParams() },
    );
    assert.equal(mismatch.ok, false);
    assert.match(mismatch.error, /does not match/);
  } finally {
    rmSync(f.root, { recursive: true, force: true });
  }
});

test('research evidence proposals require completed project runs and preserve TEST_ONLY scope', async () => {
  const f = fixture();
  try {
    const intake = join(f.root, 'research-intake.jsonl');
    f.env.SCHEDULE_LOOP_INTAKE_PATH = intake;
    let body = {
      project_id: 'rproj_test',
      task_id: 'task_research01',
      kind: 'decision',
      evidence_run_ids: ['rrun_fixture'],
      title: 'Fixture comparison',
      reason: 'Human reviewed the fixture comparison; it is not a real benchmark claim.',
    };
    let delivered = null;
    const runs = [
      {
        id: 'rrun_fixture', project_id: 'rproj_test', status: 'COMPLETED',
        fixture_mode: 'TEST_ONLY_SYNTHETIC_FIXTURE', result_status: 'TEST_ONLY',
        configuration: { job_id: 'exp_1' }, label: 'Config A',
      },
      {
        id: 'rrun_real_wait', project_id: 'rproj_test', status: 'WAITING_FOR_APPROVAL',
      },
    ];
    const routes = createWorkspaceRoutes({
      sendJson: (res, status, payload) => { delivered = { status, payload }; return payload; },
      sendError: (res, status, message) => {
        delivered = { status, payload: { ok: false, error: message } };
        return delivered.payload;
      },
      readBody: async () => body,
      researchAction: async (action, payload) => {
        assert.equal(action, 'get_research_project');
        assert.equal(payload.project_id, 'rproj_test');
        return { ok: true, data: { project: { id: 'rproj_test' }, runs } };
      },
      dataDir: f.dataDir,
      modulesDir: f.modulesDir,
      healthOptions: { env: f.env },
    });
    const url = { pathname: '/api/workspace/research-decisions/propose', searchParams: new URLSearchParams() };
    const queued = await routes.handle({ method: 'POST' }, {}, url);
    assert.equal(queued.ok, true);
    assert.equal(queued.data.task_type, 'research_decision');
    assert.equal(queued.data.evidence_scope, 'TEST_ONLY_SYNTHETIC_FIXTURE');
    const line = JSON.parse(readFileSync(intake, 'utf8').trim());
    assert.equal(line.task_type, 'research_decision');
    assert.equal(line.payload.evidence_scope, 'TEST_ONLY_SYNTHETIC_FIXTURE');
    assert.equal(line.payload.evidence_run_ids[0], 'rrun_fixture');
    assert.equal(line.payload.task_id, 'task_research01');

    body = { ...body, evidence_run_ids: ['rrun_real_wait'] };
    const waiting = await routes.handle({ method: 'POST' }, {}, url);
    assert.equal(waiting.ok, false);
    assert.equal(delivered.status, 409);
    assert.match(waiting.error, /not completed\/reproduced/);
  } finally {
    rmSync(f.root, { recursive: true, force: true });
  }
});

test('learning goal intake, mtime-cached loop view and explicit receipt acceptance use loop files', async () => {
  const f = fixture();
  try {
    const intake = join(f.root, 'learning-intake.jsonl');
    f.env.SCHEDULE_LOOP_INTAKE_PATH = intake;
    mkdirSync(join(f.uosDir, 'learning_loop', 'receipts'), { recursive: true });
    const receiptId = 'rcpt_learning_0123456789abcdef';
    writeFileSync(join(f.uosDir, 'learning_loop', 'index.json'), JSON.stringify({
      schema: 'personal-os.learning-loop-state.v1',
      generated_at: '2026-12-16T04:00:00Z',
      revision: 3,
      tasks: [
        { task_id: 'task_learn_1', project_ref: 'lp_course', course_ref: 'STAT1000J', title: 'Review hypothesis tests' },
        { task_id: 'task_other', project_ref: 'lp_other', title: 'Other' },
      ],
      blocks: [
        { block_id: 'blk_learn_1', task_id: 'task_learn_1', task_kind: 'learning' },
      ],
      artifacts: [
        { artifact_id: 'learning_prep_cs_1', project_ref: { kind: 'learning_project', id: 'lp_course' }, tasks: [{ task_id: 'task_learn_1' }] },
      ],
      receipts: [
        { receipt_id: receiptId, task_id: 'task_learn_1', project_ref: { id: 'lp_course' }, execution_status: 'Succeeded', verification_status: 'Verified', accepted_status: 'Pending', stale: false },
      ],
      runs: [],
    }));
    writeFileSync(join(f.uosDir, 'learning_loop', 'receipts', `${receiptId}.json`), JSON.stringify({
      schema: 'personal-os.execution-receipt.v1', receipt_id: receiptId, task_id: 'task_learn_1',
      execution_status: 'Succeeded', verification_status: 'Verified', accepted_status: 'Pending', stale: false,
    }));
    writeFileSync(join(f.scheduleDir, 'proposal_view.json'), JSON.stringify({
      revision: 8,
      pending_changesets: [
        { changeset_id: 'cs_learning_pending', proposed_by: 'learning-handler', diff: { added: [], moved: [], removed: [], learning_tasks: { added: [{ task_id: 'task_learn_2', project_ref: 'lp_course' }] } } },
        { changeset_id: 'cs_other', proposed_by: 'planner-agent', diff: { added: [], moved: [], removed: [] } },
      ],
    }));
    let body = {
      goal: '复习 STAT1000J 假设检验',
      project_id: 'lp_course',
      course_ref: 'STAT1000J',
      deadline: '2026-12-20T18:00:00+08:00',
      estimated_minutes: 90,
    };
    let delivered = null;
    const routes = createWorkspaceRoutes({
      sendJson: (res, status, payload) => { delivered = { status, payload }; return payload; },
      sendError: (res, status, message) => {
        delivered = { status, payload: { ok: false, error: message } };
        return delivered.payload;
      },
      readBody: async () => body,
      dataDir: f.dataDir,
      modulesDir: f.modulesDir,
      healthOptions: { env: f.env },
    });
    const postUrl = { pathname: '/api/workspace/learning-loop/goals', searchParams: new URLSearchParams() };
    const first = await routes.handle({ method: 'POST' }, {}, postUrl);
    const second = await routes.handle({ method: 'POST' }, {}, postUrl);
    assert.equal(first.ok, true);
    assert.equal(first.data.task_type, 'learning');
    assert.equal(first.data.idempotency_key, second.data.idempotency_key);
    const lines = readFileSync(intake, 'utf8').trim().split('\n').map((line) => JSON.parse(line));
    assert.equal(lines[0].task_type, 'learning');
    assert.equal(lines[0].trigger, undefined);
    assert.equal(lines[0].payload.course_ref, 'STAT1000J');

    const view = await routes.handle(
      { method: 'GET' },
      {},
      new URL('http://local/api/workspace/learning-loop?project_id=lp_course'),
    );
    assert.equal(view.ok, true);
    assert.equal(view.data.tasks.length, 1);
    assert.equal(view.data.tasks[0].task_id, 'task_learn_1');
    assert.equal(view.data.pending_proposals.length, 1);
    assert.equal(view.data.receipts[0].accepted_status, 'Pending');

    body = {};
    const accepted = await routes.handle(
      { method: 'POST' },
      {},
      { pathname: `/api/workspace/learning-loop/receipts/${receiptId}/accept`, searchParams: new URLSearchParams() },
    );
    assert.equal(accepted.ok, true);
    assert.equal(accepted.data.accepted_status, 'Accepted');
    assert.equal(accepted.data.accepted_by, 'user');

    const receiptPath = join(f.uosDir, 'learning_loop', 'receipts', `${receiptId}.json`);
    writeFileSync(receiptPath, JSON.stringify({
      schema: 'personal-os.execution-receipt.v1', receipt_id: receiptId,
      execution_status: 'Succeeded', verification_status: 'Verified',
      accepted_status: 'Pending', stale: true,
    }));
    const rejectedStale = await routes.handle(
      { method: 'POST' },
      {},
      { pathname: `/api/workspace/learning-loop/receipts/${receiptId}/accept`, searchParams: new URLSearchParams() },
    );
    assert.equal(rejectedStale.ok, false);
    assert.equal(delivered.status, 409);
    assert.match(rejectedStale.error, /stale or failed receipt/);
  } finally {
    rmSync(f.root, { recursive: true, force: true });
  }
});

