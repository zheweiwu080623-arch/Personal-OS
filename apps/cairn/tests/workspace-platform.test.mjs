import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import {
  mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';

import { createWorkspaceRoutes } from '../lib/routes/workspace.mjs';

const NOW = Date.parse('2026-12-16T12:00:00+08:00');

function writeJson(path, value) {
  mkdirSync(join(path, '..'), { recursive: true });
  writeFileSync(path, `${JSON.stringify(value, null, 2)}\n`);
}

function fixture() {
  const root = mkdtempSync(join(tmpdir(), 'cairn-workbench-p1-'));
  const dataDir = join(root, 'cairn');
  const uosDir = join(root, 'uos');
  const scheduleDir = join(uosDir, 'schedule_loop');
  const inbox = join(root, 'inbox');
  const intake = join(root, 'intake.jsonl');
  mkdirSync(join(uosDir, 'store'), { recursive: true });
  mkdirSync(join(uosDir, 'learning_loop', 'receipts'), { recursive: true });
  mkdirSync(join(uosDir, 'research_loop', 'receipts'), { recursive: true });
  writeJson(join(uosDir, 'store', 'research_workspace.json'), [{
    id: 'current',
    updated_at: '2026-12-16T03:50:00Z',
    projects: [{ id: 'rproj_alpha', title: 'Memory research', motivation: 'Test memory' }],
    literature: [{
      id: 'rlit_alpha01', project_id: 'rproj_alpha', task_id: 'task_research01',
      title: 'Working Memory Paper', abstract: 'A bounded abstract', source_state: 'INSPECTED',
      reading: { status: 'READING' },
    }],
  }]);
  writeJson(join(uosDir, 'store', 'learning_workspace.json'), [{
    id: 'current',
    updated_at: '2026-12-16T03:51:00Z',
    projects: [{ id: 'lp_alpha', title: 'Statistics', objective: 'Learn inference', status: 'ACTIVE' }],
  }]);
  writeJson(join(scheduleDir, 'proposal_view.json'), {
    revision: 17,
    tasks: [
      {
        task_id: 'task_research01', title: 'Read paper', objective: 'Extract evidence',
        domain: 'research', task_kind: 'literature',
        project_ref: { kind: 'research_project', id: 'rproj_alpha' },
        task_status: 'ready', verification_status: 'unverified', acceptance_status: 'pending',
        priority: 'HIGH', deadline: '2026-12-18T10:00:00Z', artifact_refs: [],
        evidence_refs: [], acceptance_criteria: ['Page-cited notes'], updated_at: '2026-12-16T03:00:00Z',
      },
      {
        task_id: 'task_learning01', title: 'Review tests', domain: 'learning', task_kind: 'learning',
        project_ref: { kind: 'learning_project', id: 'lp_alpha' },
        task_status: 'in_progress', acceptance_status: 'pending', priority: 'MEDIUM',
        artifact_refs: [{ id: 'artifact_learning01' }], evidence_refs: [],
        acceptance_criteria: ['Complete proof'], updated_at: '2026-12-16T03:10:00Z',
      },
      {
        task_id: 'task_legacy01', title: 'Legacy task', domain: 'schedule', task_kind: 'general',
        project_ref: 'ambiguous_string', task_status: 'planned', acceptance_status: 'pending',
        priority: 'LOW', artifact_refs: [], evidence_refs: [], updated_at: '2026-12-16T03:20:00Z',
      },
    ],
    blocks: [{
      block_id: 'blk_research01', task_id: 'task_research01', start_time: '2026-12-17T09:00:00Z',
      end_time: '2026-12-17T10:00:00Z', status: 'Planned', source: 'human',
    }, {
      block_id: 'blk_learning01', task_id: 'task_learning01', start_time: '2026-12-17T11:00:00Z',
      end_time: '2026-12-17T11:25:00Z', status: 'Planned', source: 'agent',
    }, {
      block_id: 'blk_learning02', task_id: 'task_learning01', start_time: '2026-12-17T12:00:00Z',
      end_time: '2026-12-17T12:25:00Z', status: 'Planned', source: 'agent',
    }],
    pending_changesets: [{
      changeset_id: 'cs_pending01', proposed_by: 'research-handler', status: 'AwaitingApproval',
      risk_level: 'MEDIUM', diff: {
        added: [], moved: [], removed: [],
        task_changes: { added: [{
          task_id: 'task_proposed01', title: 'Proposed reading', task_kind: 'literature',
          project_ref: { kind: 'research_project', id: 'rproj_alpha' }, task_status: 'planned',
        }] },
      },
    }],
    recent_events: [
      { event_id: 'evt_1', ts: '2026-12-16T02:00:00Z', kind: 'task_status_changed', actor: 'user', refs: { task_id: 'task_learning01' } },
      { event_id: 'evt_2', ts: '2026-12-16T02:30:00Z', kind: 'applied', actor: 'human', refs: { changeset_id: 'cs_done01' } },
    ],
  });
  writeJson(join(scheduleDir, 'runs_trace.json'), {
    generated_at: '2026-12-16T03:55:00Z',
    runs: [
      {
        run_id: 'it_linked_01', task_type: 'research', domain: 'research',
        project_ref: { kind: 'research_project', id: 'rproj_alpha' },
        task_ref: { kind: 'task', id: 'task_research01' }, status: 'applied',
        verification_status: 'unverified', acceptance_status: 'pending', steps: [],
      },
      {
        run_id: 'it_unlinked_01', task_type: 'research', domain: 'research',
        project_ref: { kind: 'research_project', id: 'rproj_alpha' },
        task_id: 'task_research01', status: 'applied', steps: [],
      },
      {
        run_id: 'it_learning_01', task_type: 'learning', domain: 'learning',
        project_ref: { kind: 'learning_project', id: 'lp_alpha' },
        task_ref: { kind: 'task', id: 'task_learning01' }, status: 'applied', steps: [],
      },
    ],
  });
  writeJson(join(uosDir, 'learning_loop', 'index.json'), {
    generated_at: '2026-12-16T03:56:00Z',
    tasks: [{
      task_id: 'task_index_only01', title: 'Indexed backup task', domain: 'learning', task_kind: 'learning',
      project_ref: 'lp_alpha', task_status: 'planned', acceptance_status: 'pending', artifact_refs: [],
    }],
    artifacts: [{
      artifact_id: 'artifact_learning01', title: 'Study sheet',
      tasks: [{ task_id: 'task_learning01' }], project_ref: { kind: 'learning_project', id: 'lp_alpha' },
    }],
    receipts: [{
      receipt_id: 'rcpt_learning_01', task_id: 'task_learning01',
      execution_status: 'Succeeded', verification_status: 'Verified', accepted_status: 'Pending',
      artifact_refs: [{ id: 'artifact_learning01' }],
    }],
  });
  writeJson(join(uosDir, 'learning_loop', 'receipts', 'rcpt_learning_01.json'), {
    receipt_id: 'rcpt_learning_01', task_id: 'task_learning01',
    execution_status: 'Succeeded', verification_status: 'Verified', accepted_status: 'Pending',
    artifact_refs: [{ id: 'artifact_learning01' }],
  });
  writeJson(join(uosDir, 'research_loop', 'receipts', 'rcpt_research_01.json'), {
    receipt_id: 'rcpt_research_01', task_id: 'task_research01', project_ref: { kind: 'research_project', id: 'rproj_alpha' },
    changeset_id: 'cs_done01', execution_status: 'Succeeded', verification_status: 'Verified',
    accepted_status: 'Pending', artifact_refs: [],
  });
  writeFileSync(intake, `${JSON.stringify({
    schema: 'personal-os.schedule-loop.intake.v1', id: 'it_intake_01', ts: '2026-12-16T03:40:00Z',
    source: 'cairn:workspace:agent', task_type: 'research', text: 'Inspect this paper',
    payload: { task_intent: {
      schema: 'personal-os.task-intent.v1', intent_id: 'intent_intake01', task_type: 'research',
      source: 'agent', objective: 'Inspect this paper',
      context_refs: [{ kind: 'research_project', id: 'rproj_alpha' }],
      constraints: [], idempotency_key: 'intake-key-1', status: 'queued',
    } },
  })}\n`);
  const env = {
    UOS_DATA_DIR: uosDir,
    SCHEDULE_LOOP_PROJECTION_PATH: join(scheduleDir, 'proposal_view.json'),
    SCHEDULE_LOOP_RUNS_TRACE_PATH: join(scheduleDir, 'runs_trace.json'),
    SCHEDULE_LOOP_INTAKE_PATH: intake,
    SCHEDULE_LOOP_INBOX_DIR: inbox,
    WORKSPACE_SOURCE_STALE_MS: '9999999999999',
  };
  return { root, dataDir, uosDir, scheduleDir, inbox, intake, env };
}

async function call(routes, method, rawUrl, body = undefined) {
  let delivered = null;
  const previousJson = routes.__sendJson;
  void previousJson;
  const req = { method };
  const res = {};
  const url = new URL(rawUrl, 'http://local');
  const result = await routes.handle(req, res, url, body);
  return { result, delivered, url };
}

function makeRoutes(f, { readBody } = {}) {
  let delivered = null;
  const routes = createWorkspaceRoutes({
    sendJson: (_res, status, payload) => {
      delivered = { status, payload };
      return payload;
    },
    sendError: (_res, status, message) => {
      delivered = { status, payload: { ok: false, error: message } };
      return delivered.payload;
    },
    readBody: readBody || (async () => ({})),
    dataDir: f.dataDir,
    healthOptions: { env: f.env, now: () => NOW },
  });
  return {
    routes,
    take: () => {
      const value = delivered;
      delivered = null;
      return value;
    },
  };
}

async function request(harness, method, path, body = undefined) {
  if (body !== undefined) harness.body = body;
  await harness.routes.handle(
    { method },
    {},
    new URL(path, 'http://local'),
  );
  return harness.take();
}

function fileDigest(root) {
  const rows = [];
  const visit = (dir) => {
    for (const name of readdirSync(dir).sort()) {
      const path = join(dir, name);
      const stat = statSync(path);
      if (stat.isDirectory()) visit(path);
      else rows.push(`${path}:${stat.mtimeMs}:${createHash('sha256').update(readFileSync(path)).digest('hex')}`);
    }
  };
  visit(root);
  return rows;
}

test('workspace read models aggregate typed Projects, Tasks, Runs, Artifacts and Inbox without writes', async () => {
  const f = fixture();
  try {
    const harness = makeRoutes(f);
    const before = fileDigest(f.root);
    const projects = await request(harness, 'GET', '/api/workspace/projects');
    assert.equal(projects.status, 200);
    assert.equal(projects.payload.ok, true);
    assert.deepEqual(projects.payload.data.items.map((item) => item.ref.kind).sort(), ['learning_project', 'research_project']);
    assert.deepEqual(
      projects.payload.data.items.find((item) => item.ref.id === 'rproj_alpha').task_counts,
      { open: 1, blocked: 0, done: 0, total: 1 },
    );
    const tasks = await request(harness, 'GET', '/api/workspace/tasks?limit=2&sort=updated_desc');
    assert.equal(tasks.status, 200);
    assert.equal(tasks.payload.data.items.length, 2);
    assert.equal(tasks.payload.data.total_count, 4);
    assert.equal(tasks.payload.data.truncated, true);
    assert.ok(tasks.payload.data.next_cursor);
    const second = await request(harness, 'GET', `/api/workspace/tasks?limit=2&cursor=${tasks.payload.data.next_cursor}`);
    assert.equal(second.payload.data.items.length, 2);
    const legacy = second.payload.data.items.find((task) => task.task_id === 'task_legacy01')
      || tasks.payload.data.items.find((task) => task.task_id === 'task_legacy01');
    assert.equal(legacy.project_ref, null);
    const projectTasks = await request(harness, 'GET', '/api/workspace/projects/research_project/rproj_alpha/tasks');
    assert.deepEqual(projectTasks.payload.data.items.map((task) => task.task_id), ['task_research01']);
    const project = await request(harness, 'GET', '/api/workspace/projects/research_project/rproj_alpha');
    assert.deepEqual(project.payload.data.unlinked_runs.map((run) => run.run_id), ['it_unlinked_01']);
    const workspace = await request(harness, 'GET', '/api/workspace/tasks/task_research01/workspace');
    assert.equal(workspace.payload.data.schema, 'personal-os.task-workspace.v1');
    assert.equal(workspace.payload.data.domain_payload.type, 'research_task_content');
    assert.equal(workspace.payload.data.domain_payload.data.record_id, 'rlit_alpha01');
    assert.equal(workspace.payload.data.domain_payload.data.available, true);
    assert.equal(workspace.payload.data.domain_payload.data.link_state, 'record_task_ref');
    assert.deepEqual(workspace.payload.data.workflow_runs.map((run) => run.run_id), ['it_linked_01']);
    assert.equal(workspace.payload.data.receipts[0].verification_status, 'verified');
    assert.equal(workspace.payload.data.receipts[0].acceptance_status, 'pending');
    assert.equal(workspace.payload.data.schedule_blocks.length, 1);
    assert.ok(workspace.payload.data.warnings.some((warning) => warning.code === 'legacy_project_ref_untyped'));
    const learningWorkspace = await request(harness, 'GET', '/api/workspace/tasks/task_learning01/workspace');
    assert.deepEqual(learningWorkspace.payload.data.artifacts.map((item) => item.id), ['artifact_learning01']);
    assert.equal(learningWorkspace.payload.data.domain_payload.type, 'learning_task_content');
    assert.equal(learningWorkspace.payload.data.domain_payload.data.artifacts[0].artifact_id, 'artifact_learning01');
    assert.equal(learningWorkspace.payload.data.domain_payload.data.receipts[0].acceptance_status, 'pending');
    assert.equal(learningWorkspace.payload.data.domain_payload.data.blocks.length, 2);
    assert.equal(learningWorkspace.payload.data.receipts[0].receipt_id, 'rcpt_learning_01');
    assert.deepEqual(learningWorkspace.payload.data.workflow_runs.map((run) => run.run_id), ['it_learning_01']);
    const inbox = await request(harness, 'GET', '/api/workspace/inbox');
    assert.equal(inbox.payload.data.intents[0].intent_id, 'intent_intake01');
    assert.equal(inbox.payload.data.proposals[0].changeset_id, 'cs_pending01');
    assert.deepEqual(inbox.payload.data.proposals[0].task_ref, { kind: 'task', id: 'task_proposed01' });
    assert.equal(inbox.payload.data.decisions[0].decision, 'apply');
    assert.deepEqual(fileDigest(f.root), before, 'GET aggregation must not change any owner file or mtime');
  } finally {
    rmSync(f.root, { recursive: true, force: true });
  }
});

test('missing primary and optional sources are reported as unavailable, not empty success', async () => {
  const f = fixture();
  try {
    rmSync(f.uosDir, { recursive: true, force: true });
    const harness = makeRoutes(f);
    const tasks = await request(harness, 'GET', '/api/workspace/tasks');
    assert.equal(tasks.status, 503);
    assert.equal(tasks.payload.code, 'task_source_unavailable');
    const projects = await request(harness, 'GET', '/api/workspace/projects');
    assert.equal(projects.status, 503);
    const missingRuns = await request(harness, 'GET', '/api/workspace/tasks/task_research01/runs');
    assert.equal(missingRuns.status, 503);
    const inbox = await request(harness, 'GET', '/api/workspace/inbox');
    assert.equal(inbox.status, 200);
    assert.ok(inbox.payload.data.warnings.some((warning) => warning.source === 'schedule-loop.tasks'));
    assert.match(inbox.payload.data.status, /partial|stale|unavailable/);
  } finally {
    rmSync(f.root, { recursive: true, force: true });
  }
});

test('task intent, CAS command and receipt acceptance only enter existing owner inboxes', async () => {
  const f = fixture();
  try {
    let requestBody = {};
    const routes = createWorkspaceRoutes({
      sendJson: (_res, status, payload) => { routes.last = { status, payload }; return payload; },
      sendError: (_res, status, message) => { routes.last = { status, payload: { ok: false, error: message } }; return routes.last.payload; },
      readBody: async () => requestBody,
      dataDir: f.dataDir,
      healthOptions: { env: f.env, now: () => NOW },
    });
    const send = async (method, path, body = {}) => {
      requestBody = body;
      routes.last = null;
      await routes.handle({ method }, {}, new URL(path, 'http://local'));
      return routes.last;
    };
    const intent = {
      schema: 'personal-os.task-intent.v1', task_type: 'research', source: 'agent',
      objective: 'Assess the paper', context_refs: [{ kind: 'research_project', id: 'rproj_alpha' }],
      constraints: [], idempotency_key: 'intent-key-agent-1', payload: { task_kind: 'literature' },
    };
    const queued = await send('POST', '/api/workspace/task-intents', intent);
    assert.equal(queued.status, 202);
    assert.equal(queued.payload.data.status, 'queued');
    const line = JSON.parse(readFileSync(f.intake, 'utf8').trim().split('\n').at(-1));
    assert.equal(line.payload.creation_mode, 'agent_proposal');
    assert.equal(line.payload.project_id, 'rproj_alpha');
    assert.equal(line.payload.task_intent.idempotency_key, 'intent-key-agent-1');
    const oldLength = readFileSync(f.intake, 'utf8').length;
    assert.equal((await send('POST', '/api/workspace/task-intents', intent)).status, 200);
    assert.equal(readFileSync(f.intake, 'utf8').length, oldLength);

    const command = {
      schema: 'personal-os.workspace-command.v1', command: 'start', expected_revision: 17,
      idempotency_key: 'start-task-research-1', note: 'Begin reading',
    };
    const accepted = await send('POST', '/api/workspace/tasks/task_research01/commands', command);
    assert.equal(accepted.status, 202);
    assert.equal(accepted.payload.data.status, 'queued');
    const commandFiles = readdirSync(f.inbox).filter((name) => name.startsWith('command-'));
    assert.equal(commandFiles.length, 1);
    const envelope = JSON.parse(readFileSync(join(f.inbox, commandFiles[0]), 'utf8'));
    assert.equal(envelope.schema, 'personal-os.workspace-command.v1');
    assert.equal(envelope.task_id, 'task_research01');
    assert.equal((await send('POST', '/api/workspace/tasks/task_research01/commands', {
      ...command, idempotency_key: 'stale-start-1', expected_revision: 16,
    })).status, 409);
    assert.equal(readdirSync(f.inbox).filter((name) => name.startsWith('command-')).length, 1);

    const receipt = await send(
      'POST',
      '/api/workspace/tasks/task_research01/receipts/rcpt_research_01/accept',
      {},
    );
    assert.equal(receipt.status, 202);
    assert.equal(receipt.payload.data.status, 'queued');
    assert.equal(readdirSync(f.inbox).filter((name) => name.startsWith('receipt-')).length, 1);
    const missing = await send(
      'POST',
      '/api/workspace/tasks/task_research01/receipts/rcpt_learning_01/accept',
      {},
    );
    assert.equal(missing.status, 404);
    writeJson(join(f.uosDir, 'research_loop', 'receipts', 'rcpt_research_stale.json'), {
      receipt_id: 'rcpt_research_stale', task_id: 'task_research01', execution_status: 'Succeeded',
      verification_status: 'Verified', accepted_status: 'Pending', stale: true,
    });
    const stale = await send(
      'POST',
      '/api/workspace/tasks/task_research01/receipts/rcpt_research_stale/accept',
      {},
    );
    assert.equal(stale.status, 409);
  } finally {
    rmSync(f.root, { recursive: true, force: true });
  }
});

test('query validation rejects invalid limits and cursors', async () => {
  const f = fixture();
  try {
    const harness = makeRoutes(f);
    assert.equal((await request(harness, 'GET', '/api/workspace/tasks?limit=500')).status, 400);
    assert.equal((await request(harness, 'GET', '/api/workspace/tasks?cursor=not-a-cursor')).status, 400);
  } finally {
    rmSync(f.root, { recursive: true, force: true });
  }
});
