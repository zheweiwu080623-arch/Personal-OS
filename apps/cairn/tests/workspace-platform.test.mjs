import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import {
  mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';

import { sortTasksInGroup } from '../lib/workspace/read-models.mjs';
import { readScheduleTasks } from '../lib/workspace/source-adapters/schedule-loop-tasks.mjs';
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
    projects: [{
      id: 'rproj_alpha', title: 'Memory research', motivation: 'Test memory',
      stage: 'LITERATURE_REVIEW', maturity: 'EARLY',
    }],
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
    course_profiles: [{
      id: 'profile_stats', code: 'STAT1000J', canonical_name: 'Statistics',
      offering_ids: ['course_stats01'],
    }],
    course_offerings: [{
      id: 'course_stats01', profile_id: 'profile_stats', project_id: 'lp_alpha',
      course_code: 'STAT1000J', semester: '2026-FALL', semester_label: 'FA26',
      status: 'ACTIVE', resource_state: 'INSPECTED', updated_at: '2026-12-16T03:49:00Z',
    }],
    units: [{
      id: 'lu_alpha', project_id: 'lp_alpha', title: 'Inference basics',
      objective: 'Explain confidence intervals', prerequisite_unit_refs: [],
      status: 'STUDYING', workflow_state: 'IN_PROGRESS', mastery: 'UNDERSTOOD',
      position: 1, updated_at: '2026-12-16T03:48:00Z',
    }],
  }]);
  writeJson(join(scheduleDir, 'proposal_view.json'), {
    revision: 17,
    tasks: [
      {
        task_id: 'task_research01', title: 'Read paper', objective: 'Extract evidence',
        domain: 'research', task_kind: 'literature',
        project_ref: { kind: 'research_project', id: 'rproj_alpha' },
        task_status: 'ready', verification_status: 'unverified', acceptance_status: 'pending',
        priority: 'HIGH', deadline: '2026-12-18T10:00:00Z',
        requires_user_action: true, required_action: 'Confirm extracted evidence',
        artifact_refs: [{ id: 'artifact_research01', label: 'Evidence table' }],
        evidence_refs: [], acceptance_criteria: ['Page-cited notes'], updated_at: '2026-12-16T03:00:00Z',
      },
      {
        task_id: 'task_learning01', title: 'Review tests', domain: 'learning', task_kind: 'learning',
        project_ref: { kind: 'learning_project', id: 'lp_alpha' },
        parent_ref: { kind: 'learning_unit', id: 'lu_alpha' },
        prerequisites: ['lu_alpha'],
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
        verification_status: 'unverified', acceptance_status: 'pending',
        steps: [{
          step_id: 'intake', name: 'Intake', executor: { kind: 'system', id: 'intake', label: 'Cairn Intake' },
          status: 'succeeded', attempts: 1, max_attempts: 2, duration_ms: 5,
          input_summary: { items: 1 }, output: { accepted: true }, diff: { added: 0 },
        }],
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

function walkNodes(roots) {
  const out = [];
  const visit = (node) => {
    if (!node) return;
    out.push(node);
    for (const child of node.children || []) visit(child);
  };
  for (const root of roots || []) visit(root);
  return out;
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

test('research and learning hierarchies use only explicit authoritative objects', async () => {
  const f = fixture();
  try {
    const harness = makeRoutes(f);
    const response = await request(harness, 'GET', '/api/workspace/hierarchies');
    assert.equal(response.status, 200);
    const view = response.payload.data;
    assert.equal(view.schema, 'personal-os.domain-hierarchy-view.v1');
    const domains = view.domains;
    assert.deepEqual(Object.keys(domains), ['research', 'learning', 'code', 'video', 'documents', 'workflows']);

    const research = domains.research;
    assert.deepEqual(research.roots.map((node) => node.node_ref.id), ['rproj_alpha']);
    assert.equal(research.roots[0].current_stage, 'LITERATURE_REVIEW');
    const researchNodes = walkNodes(research.roots);
    assert.equal(researchNodes.some((node) => node.node_kind === 'research_stage'), false);
    const researchTask = research.unassigned_stage.find((node) => node.node_ref.id === 'task_research01');
    assert.equal(researchTask.needs_context, true);
    assert.equal(researchTask.parent_ref, null);
    assert.ok(researchTask.children.some((node) => node.node_ref.id === 'artifact_research01'));
    assert.ok(research.warnings.some((warning) => warning.code === 'research_stage_unbound'));

    const learning = domains.learning;
    assert.equal(learning.mastery_progress, null);
    assert.equal(learning.roots.some((node) => node.node_kind === 'course'), true);
    const learningNodes = walkNodes(learning.roots).concat(learning.unassigned);
    assert.ok(learningNodes.some((node) => node.node_kind === 'course'));
    assert.ok(learningNodes.some((node) => node.node_kind === 'learning_unit' && node.node_ref.id === 'lu_alpha'));
    assert.ok(learningNodes.some((node) => node.node_kind === 'task' && node.node_ref.id === 'task_learning01'));
    assert.ok(learning.unassigned.some((node) => node.node_ref.id === 'task_index_only01'));
    assert.equal(
      learningNodes.some((node) => [
        'learning_topic', 'learning_objective', 'assignment', 'review', 'exercise',
      ].includes(node.node_kind)),
      false,
    );
    assert.ok(learning.warnings.some((warning) => warning.code === 'learning_mastery_progress_unavailable'));

    for (const domain of ['code', 'video', 'documents']) {
      assert.equal(domains[domain].status, 'unavailable');
      assert.equal(domains[domain].freshness, 'unavailable');
      assert.deepEqual(domains[domain].roots, []);
    }

    const workflows = domains.workflows;
    assert.deepEqual(workflows.definitions, []);
    assert.deepEqual(workflows.roots, []);
    assert.equal(workflows.workflow_runs.length, 3);
    const linked = workflows.workflow_runs.find((node) => node.node_ref.id === 'it_linked_01');
    assert.equal(linked.link_state, 'linked');
    assert.deepEqual(linked.task_ref, { kind: 'task', id: 'task_research01' });
    assert.equal(linked.steps[0].output.accepted, true);
    const unlinked = workflows.workflow_runs.find((node) => node.node_ref.id === 'it_unlinked_01');
    assert.equal(unlinked.link_state, 'unlinked');
    assert.equal(unlinked.task_ref, null);
    assert.ok(workflows.warnings.some((warning) => warning.code === 'workflow_definitions_source_unavailable'));

    assert.equal(view.source_revisions.sources.researchState.revision, '2026-12-16T03:50:00Z');
    assert.equal(view.source_revisions.sources.learningState.revision, '2026-12-16T03:51:00Z');
    assert.equal(view.source_revisions.sources.tasks.revision, 17);
    assert.notEqual(
      view.source_revisions.sources.researchState.revision,
      view.source_revisions.sources.learningState.revision,
    );
    const projects = await request(harness, 'GET', '/api/workspace/projects');
    assert.equal(projects.payload.data.items.find((item) => item.ref.id === 'lp_alpha').mastery_progress, null);
    const oneDomain = await request(harness, 'GET', '/api/workspace/hierarchies?domain=research');
    assert.equal(oneDomain.payload.data.domain, 'research');
    assert.equal(oneDomain.payload.data.hierarchy.domain, 'research');
    assert.equal((await request(harness, 'GET', '/api/workspace/hierarchies?domain=nope')).status, 400);
  } finally {
    rmSync(f.root, { recursive: true, force: true });
  }
});

test('task dependencies require exact task ids and stay distinct from learning prerequisites', () => {
  const source = {
    source: 'schedule-loop.tasks',
    status: 'available',
    updated_at: '2026-12-16T03:00:00Z',
    data: {
      revision: 9,
      tasks: [
        { task_id: 'task_done01', title: 'Done dependency', task_status: 'done', acceptance_status: 'pending' },
        { task_id: 'task_plan01', title: 'Planned dependency', task_status: 'planned', acceptance_status: 'pending' },
        {
          task_id: 'task_next01', title: 'Legacy exact dependency', task_status: 'ready',
          acceptance_status: 'pending', dependencies: ['task_done01'],
        },
        {
          task_id: 'task_obj001', title: 'Typed dependency', task_status: 'ready',
          acceptance_status: 'pending', dependencies: [{ kind: 'task', id: 'task_done01' }],
        },
        {
          task_id: 'task_wait01', title: 'Unmet dependency', task_status: 'ready',
          acceptance_status: 'pending', dependencies: ['task_plan01'],
        },
        {
          task_id: 'task_miss01', title: 'Unknown dependency', task_status: 'ready',
          acceptance_status: 'pending', dependencies: ['task_missing01', 'not-a-task-id'],
        },
        {
          task_id: 'task_learn01', title: 'Learning prerequisite only', domain: 'learning',
          task_kind: 'learning', task_status: 'ready', acceptance_status: 'pending',
          prerequisites: ['lu_known01'],
        },
      ],
    },
  };
  const result = readScheduleTasks(source, { knownLearningUnitIds: ['lu_known01'] });
  const byId = Object.fromEntries(result.tasks.map((task) => [task.task_id, task]));
  assert.deepEqual(byId.task_next01.dependencies, [{ kind: 'task', id: 'task_done01' }]);
  assert.equal(byId.task_next01.is_blocked_by_dependencies, false);
  assert.equal(
    byId.task_next01.relations.find((edge) => edge.relation_type === 'depends_on').confidence,
    'explicit_mapping',
  );
  assert.equal(
    byId.task_obj001.relations.find((edge) => edge.relation_type === 'depends_on').confidence,
    'authoritative',
  );
  assert.equal(byId.task_wait01.is_blocked_by_dependencies, true);
  assert.equal(byId.task_wait01.dependency_details[0].target_task_status, 'planned');
  assert.equal(byId.task_wait01.dependency_details[0].state, 'blocked');
  assert.equal(byId.task_miss01.is_blocked_by_dependencies, true);
  assert.equal(byId.task_miss01.unresolved_dependencies.length, 2);
  assert.ok(result.warnings.some((warning) => warning.code === 'task_dependency_unresolved'
    && warning.task_id === 'task_miss01'));
  assert.equal(byId.task_learn01.is_blocked_by_dependencies, false);
  assert.deepEqual(byId.task_learn01.dependencies, []);
  assert.deepEqual(byId.task_learn01.prerequisite_details[0].ref, {
    kind: 'learning_unit', id: 'lu_known01',
  });
  assert.equal(byId.task_learn01.prerequisite_details[0].resolved, true);
});

test('sortTasksInGroup keeps explicit actions and dependency blockers ahead of due dates', () => {
  const tasks = [
    {
      task_id: 'task_block01', task_status: 'ready', priority: 'HIGH',
      due_at: '2026-12-16T01:00:00Z', is_blocked_by_dependencies: true,
    },
    {
      task_id: 'task_unkn01', task_status: 'ready', priority: 'HIGH',
      due_at: '2026-12-16T00:30:00Z', dependencies: ['task_unresolved'],
    },
    { task_id: 'task_done01', task_status: 'done', priority: 'HIGH' },
    { task_id: 'task_ready01', task_status: 'ready', priority: 'LOW', due_at: '2026-12-20T01:00:00Z' },
    { task_id: 'task_wait01', task_status: 'waiting_review', priority: 'LOW' },
    { task_id: 'task_plan01', task_status: 'planned', priority: 'MEDIUM' },
    { task_id: 'task_actv01', task_status: 'in_progress', priority: 'LOW' },
    {
      task_id: 'task_user01', task_status: 'planned', priority: 'LOW',
      requires_user_action: true, due_at: null,
    },
  ];
  assert.deepEqual(sortTasksInGroup(tasks).map((task) => task.task_id), [
    'task_user01', 'task_actv01', 'task_ready01', 'task_wait01',
    'task_unkn01', 'task_block01', 'task_plan01', 'task_done01',
  ]);
  const sameBucket = sortTasksInGroup([
    { task_id: 'task_low001', task_status: 'ready', priority: 'LOW', due_at: '2026-12-16T01:00:00Z' },
    { task_id: 'task_high01', task_status: 'ready', priority: 'HIGH', due_at: '2026-12-20T01:00:00Z' },
    { task_id: 'task_high02', task_status: 'ready', priority: 'HIGH', due_at: '2026-12-18T01:00:00Z' },
  ]);
  assert.deepEqual(sameBucket.map((task) => task.task_id), [
    'task_high02', 'task_high01', 'task_low001',
  ]);
});

test('snapshot exposes explicit action inbox items and degrades one source without hiding others', async () => {
  const f = fixture();
  try {
    const harness = makeRoutes(f);
    const actions = await request(harness, 'GET', '/api/workspace/action-inbox');
    assert.equal(actions.status, 200);
    assert.equal(actions.payload.data.schema, 'personal-os.action-inbox.v1');
    const taskAction = actions.payload.data.items.find((item) => item.kind === 'task_user_action');
    assert.equal(taskAction.source_ref.id, 'task_research01');
    assert.equal(taskAction.requires_user_action, true);
    const approval = actions.payload.data.items.find((item) => item.kind === 'approval');
    assert.deepEqual(approval.source_ref, { kind: 'changeset', id: 'cs_pending01' });
    assert.equal(actions.payload.data.items.some((item) => item.task_ref?.id === 'task_learning01'), false);
    const listed = await request(harness, 'GET', '/api/workspace/tasks');
    const learningTask = listed.payload.data.items.find((task) => task.task_id === 'task_learning01');
    assert.equal(learningTask.requires_user_action, null);
    assert.equal(learningTask.requires_user_action_known, false);

    rmSync(join(f.uosDir, 'store', 'research_workspace.json'));
    const degraded = await request(harness, 'GET', '/api/workspace/hierarchies');
    assert.equal(degraded.status, 200);
    const data = degraded.payload.data;
    assert.equal(data.domains.research.roots.length, 0);
    assert.equal(data.domains.research.freshness, 'partial');
    assert.equal(data.domains.learning.roots.length, 1);
    assert.equal(data.domains.learning.roots[0].node_kind, 'course');
    assert.equal(data.source_revisions.sources.researchState.status, 'unavailable');
    assert.equal(data.source_revisions.sources.learningState.status, 'available');
    assert.ok(data.warnings.some((warning) => warning.source === 'university-os.research'
      && warning.status === 'unavailable'));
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
