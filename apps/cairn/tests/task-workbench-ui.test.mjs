import assert from 'node:assert/strict';
import test from 'node:test';

import { mountTaskWorkbench } from '../modules/workspace-hub/task-workbench-view.js';
import { TaskCanvas } from '../modules/workspace-hub/task-canvas.js';
import { TaskListPane } from '../modules/workspace-hub/task-list-pane.js';
import { WorkflowSidePanel } from '../modules/workspace-hub/workflow-side-panel.js';
import { WorkspaceContextStore } from '../public/platform/workspace-store.js';
import { researchTaskAdapter } from '../modules/research-hub/research-task-adapter.js';
import { buildResearchTaskContent } from '../modules/research-hub/research-task-content.js';
import { learningTaskAdapter } from '../modules/learning-hub/learning-task-adapter.js';
import { buildLearningTaskContent } from '../modules/learning-hub/learning-task-content.js';

class MiniNode {
  constructor(tag = 'div', doc = null) {
    this.tagName = String(tag).toUpperCase();
    this.nodeType = 1;
    this.ownerDocument = doc;
    this.children = [];
    this.parent = null;
    this.dataset = {};
    this.attributes = new Map();
    this.listeners = new Map();
    this.className = '';
    this._text = '';
    this._classes = new Set();
    this.classList = {
      add: (...names) => names.forEach((name) => this._classes.add(name)),
      remove: (...names) => names.forEach((name) => this._classes.delete(name)),
      toggle: (name, force) => {
        const next = force === undefined ? !this._classes.has(name) : Boolean(force);
        if (next) this._classes.add(name);
        else this._classes.delete(name);
        return next;
      },
    };
  }

  set textContent(value) {
    this._text = String(value ?? '');
    this.children = [];
  }

  get textContent() {
    return this._text;
  }

  get text() {
    return `${this._text}${this.children.map((child) => child.text).join(' ')}`;
  }

  get firstChild() {
    return this.children[0] || null;
  }

  append(...nodes) {
    for (const node of nodes) {
      if (typeof node === 'string') {
        this._text += node;
        continue;
      }
      node.parent = this;
      this.children.push(node);
    }
  }

  replaceChildren(...nodes) {
    for (const child of this.children) child.parent = null;
    this.children = [];
    this._text = '';
    this.append(...nodes);
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }

  removeAttribute(name) {
    this.attributes.delete(name);
  }

  addEventListener(type, listener) {
    const rows = this.listeners.get(type) || [];
    rows.push(listener);
    this.listeners.set(type, rows);
  }

  dispatch(type, event = {}) {
    for (const listener of this.listeners.get(type) || []) {
      listener({
        target: this,
        preventDefault() {},
        stopPropagation() {},
        ...event,
      });
    }
  }

  remove() {
    if (!this.parent) return;
    const index = this.parent.children.indexOf(this);
    if (index >= 0) this.parent.children.splice(index, 1);
    this.parent = null;
  }

  matches(predicate) {
    return predicate(this);
  }

  find(predicate) {
    if (predicate(this)) return this;
    for (const child of this.children) {
      const found = child.find(predicate);
      if (found) return found;
    }
    return null;
  }
}

class MiniDocument {
  createElement(tag) {
    return new MiniNode(tag, this);
  }
}

const task = {
  schema: 'personal-os.task.v1',
  task_id: 'task_research01',
  ref: { kind: 'task', id: 'task_research01' },
  project_ref: { kind: 'research_project', id: 'rproj_1' },
  domain: 'research',
  task_kind: 'literature',
  title: 'Read the paper',
  objective: 'Extract claims with page citations',
  task_status: 'planned',
  verification_status: 'verified',
  acceptance_status: 'pending',
  priority: 'HIGH',
  acceptance_criteria: ['Cite page and section'],
  evidence_refs: [],
  artifact_refs: [],
  source_ref: { source_id: 'cairn:manual' },
};

const linkedRun = {
  run_id: 'it_linked_1',
  ref: { kind: 'workflow_run', id: 'it_linked_1' },
  task_ref: { kind: 'task', id: 'task_research01' },
  task_type: 'research',
  run_status: 'failed',
  verification_status: 'unverified',
  acceptance_status: 'pending',
  steps: [{ step_id: 's1', name: 'Read sources', status: 'failed', executor: { label: 'Researcher' } }],
  started_at: '2026-12-16T01:00:00Z',
  finished_at: '2026-12-16T01:01:00Z',
};

function workspace(overrides = {}) {
  return {
    task,
    source_revisions: { task_ledger_revision: 7 },
    domain_payload: { boundary: 'read_only', data: {} },
    workflow_runs: [linkedRun],
    artifacts: [],
    receipts: [{
      receipt_id: 'rcpt_1', task_id: task.task_id, execution_status: 'Succeeded',
      verification_status: 'verified', acceptance_status: 'pending', stale: false,
    }],
    activity: [],
    warnings: [],
    ...overrides,
  };
}

test('TaskCanvas and side panel keep Task, Run, verification and acceptance axes separate', () => {
  const document = new MiniDocument();
  const canvas = new TaskCanvas({ document });
  canvas.update({ task, workspace: workspace(), domainContent: null });
  assert.match(canvas.element.text, /planned/);
  assert.match(canvas.element.text, /verified/);
  assert.match(canvas.element.text, /acceptance: pending/);
  assert.match(canvas.element.text, /Cite page and section/);
  assert.equal(canvas.element.text.includes('%'), false);
  const commands = [];
  const buttons = [];
  const visit = (node) => {
    if (node.tagName === 'BUTTON' && node.dataset.command) buttons.push(node.dataset.command);
    for (const child of node.children) visit(child);
  };
  visit(canvas.element);
  assert.deepEqual(buttons, ['mark_ready', 'cancel']);
  void commands;

  const side = new WorkflowSidePanel({ document });
  const otherRun = {
    ...linkedRun,
    run_id: 'it_other_1',
    ref: { kind: 'workflow_run', id: 'it_other_1' },
    task_ref: { kind: 'task', id: 'task_learning01' },
  };
  const unlinked = {
    ...linkedRun,
    run_id: 'it_unlinked_1',
    task_ref: null,
    link_state: 'unlinked',
  };
  side.update({
    task,
    workspace: workspace({ workflow_runs: [linkedRun, otherRun, unlinked] }),
  });
  assert.match(side.element.text, /it_linked_1/);
  assert.equal(side.element.text.includes('it_other_1'), false);
  assert.equal(side.element.text.includes('it_unlinked_1'), false);
  assert.match(side.element.text, /Accept receipt/);
  assert.match(side.element.text, /Retry unavailable/);
  side.update({ task, workspace: workspace({ workflow_runs: [otherRun, unlinked] }) });
  assert.match(side.element.text, /No Run linked to this Task yet/);
});

test('TaskListPane accepts only formal Task records and separates the New Task form from the list', () => {
  const document = new MiniDocument();
  let selected = null;
  const pane = new TaskListPane({
    document,
    onSelect: (value) => { selected = value; },
    onFilter: () => {},
    onCreate: async () => ({ intent_id: 'intent_12345678' }),
  });
  pane.update({ items: [task], total: 1, projects: [], selectedTaskId: task.task_id });
  assert.match(pane.list.textContent + pane.list.text, /Read the paper/);
  assert.equal(pane.element.text.includes('intent_12345678'), false);
  const titleButton = pane.list.find((node) => node.className === 'wb-task-row__title');
  titleButton.dispatch('click');
  assert.equal(selected.task_id, task.task_id);
});

test('mounted TaskWorkbench calls repositories, preserves focus and never shows another Task Run', async () => {
  const document = new MiniDocument();
  const root = document.createElement('div');
  const store = new WorkspaceContextStore({}, { now: () => new Date('2026-12-16T04:00:00Z') });
  const router = { navigate: (patch) => store.navigate(patch) };
  const commands = [];
  const workspaceCalls = [];
  const learningTask = {
    ...task,
    task_id: 'task_learning01',
    ref: { kind: 'task', id: 'task_learning01' },
    project_ref: { kind: 'learning_project', id: 'lp_1' },
    domain: 'learning',
    title: 'Review tests',
  };
  const otherRun = {
    ...linkedRun,
    run_id: 'it_learning_1',
    ref: { kind: 'workflow_run', id: 'it_learning_1' },
    task_ref: learningTask.ref,
  };
  const repositories = {
    projects: { list: async () => ({ items: [], status: 'ok' }) },
    tasks: {
      list: async () => ({ items: [task, learningTask], total_count: 2, status: 'ok' }),
      workspace: async (taskId) => {
        workspaceCalls.push(taskId);
        return taskId === task.task_id
          ? workspace({ workflow_runs: [linkedRun, otherRun] })
          : workspace({ task: learningTask, workflow_runs: [otherRun], receipts: [], artifacts: [] });
      },
      command: async (taskId, body) => {
        commands.push({ taskId, body });
        return { command_id: 'cmd_queued', status: 'queued' };
      },
      submitIntent: async () => ({ intent_id: 'intent_12345678', status: 'queued' }),
    },
    inbox: { acceptReceipt: async () => ({ status: 'queued' }) },
  };
  const cleanupCallbacks = [];
  const handle = mountTaskWorkbench({
    root,
    document,
    signal: new AbortController().signal,
    registerCleanup: (callback) => cleanupCallbacks.push(callback),
    router,
    store,
    repositories,
    idFactory: () => 'fixed-id',
  });
  await new Promise((resolve) => setImmediate(resolve));
  await new Promise((resolve) => setImmediate(resolve));
  assert.match(root.text, /Read the paper/);
  assert.match(root.text, /Review tests/);
  assert.equal(root.text.includes('it_learning_1'), false);
  store.update({ task_ref: task.ref, project_ref: task.project_ref, view: 'task-workbench' });
  await new Promise((resolve) => setImmediate(resolve));
  await new Promise((resolve) => setImmediate(resolve));
  assert.match(root.text, /Extract claims with page citations/);
  assert.match(root.text, /it_linked_1/);
  assert.equal(root.text.includes('it_learning_1'), false);
  const start = root.find((node) => node.dataset?.command === 'mark_ready');
  assert.ok(start);
  start.dispatch('click');
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(commands.length, 1);
  assert.equal(commands[0].body.expected_revision, 7);
  assert.equal(commands[0].body.command, 'mark_ready');
  assert.equal(store.getSnapshot().task_ref.id, task.task_id, 'commands do not replace focus');
  assert.equal(cleanupCallbacks.length, 1);
  handle.unmount();
  assert.equal(root.children.length, 0);
  assert.deepEqual(workspaceCalls.slice(0, 1), [task.task_id]);
});

test('Research adapter covers five Task kinds only through explicit record bindings', async () => {
  const researchState = {
    id: 'current',
    projects: [{ id: 'rproj_1', title: 'Memory', motivation: 'Explain memory' }],
    literature: [
      { id: 'rlit_1', project_id: 'rproj_1', task_id: task.task_id, title: 'Memory paper', abstract: 'Evidence summary' },
      { id: 'rlit_unbound', project_id: 'rproj_1', title: 'Unrelated paper' },
    ],
    questions: [{ id: 'rq_1', project_id: 'rproj_1', text: 'Which mechanism matters?', status: 'CANDIDATE' }],
    protocols: [{ id: 'rprot_1', project_id: 'rproj_1', objective: 'Compare retrieval', status: 'DRAFT' }],
    runs: [{ id: 'rrun_1', project_id: 'rproj_1', label: 'Pilot', status: 'PLANNED', result_status: 'NO_RESULT' }],
    memos: [{ id: 'rmemo_1', project_id: 'rproj_1', title: 'Decision memo', excerpt: 'Bounded memo' }],
  };
  const literature = buildResearchTaskContent(task, researchState);
  assert.equal(literature.available, true);
  assert.equal(literature.record_id, 'rlit_1');
  assert.equal(literature.link_state, 'record_task_ref');
  assert.equal(literature.record.abstract, 'Evidence summary');
  const document = new MiniDocument();
  const host = document.createElement('div');
  const handle = researchTaskAdapter.renderContent(host, literature);
  assert.match(host.text, /Memory paper/);
  assert.match(host.text, /Evidence summary/);
  handle.unmount();
  assert.equal(host.text, '');

  for (const [kind, recordId, stateKey, marker] of [
    ['question', 'rq_1', 'questions', 'Which mechanism matters?'],
    ['protocol', 'rprot_1', 'protocols', 'Compare retrieval'],
    ['experiment', 'rrun_1', 'runs', 'Pilot'],
    ['memo', 'rmemo_1', 'memos', 'Decision memo'],
  ]) {
    const variant = {
      ...task,
      task_id: `task_${kind}01`,
      task_kind: kind,
      metadata: { target_ref: { kind: `research_${kind}`, id: recordId } },
      evidence_refs: [{ kind: `research_${kind}`, id: recordId }],
    };
    const content = buildResearchTaskContent(variant, researchState);
    assert.equal(content.available, true, kind);
    assert.equal(content.type, kind);
    assert.equal(content.record_id, recordId);
    assert.equal(content.link_state, 'explicit_target_ref');
    assert.match(JSON.stringify(content.record), new RegExp(marker, 'i'));
    assert.ok(content.evidence_refs.some((ref) => ref.id === recordId));
    assert.ok(researchTaskAdapter.supports(variant));
  }
  const unbound = buildResearchTaskContent({
    ...task,
    task_id: 'task_unbound01',
    metadata: {},
    source_ref: { source_id: 'research:unbound' },
  }, researchState);
  assert.equal(unbound.available, false);
  assert.equal(unbound.boundary, 'unavailable');
  assert.equal(unbound.record, null);
  assert.equal(unbound.link_state, 'unbound');

  const experimentTask = {
    ...task,
    task_kind: 'experiment',
    metadata: { experiment_job_id: 'exp_job_1' },
  };
  const researchRun = {
    ...linkedRun,
    domain: 'research',
    task_ref: { kind: 'task', id: task.task_id },
  };
  assert.equal(researchTaskAdapter.canRetryRun(experimentTask, researchRun), true);
  assert.equal(researchTaskAdapter.canRetryRun(experimentTask, { ...researchRun, task_ref: { kind: 'task', id: 'task_other01' } }), false);
  let posted = null;
  const retry = await researchTaskAdapter.retryRun(researchRun, {
    task: experimentTask,
    api: {
      post: async (path, body, options) => {
        posted = { path, body, options };
        return { ok: true, data: { job_id: 'exp_job_retry_1' } };
      },
    },
    signal: new AbortController().signal,
  });
  assert.equal(posted.path, '/api/research/experiments/exp_job_1/retry');
  assert.equal(retry.job_id, 'exp_job_retry_1');
  await assert.rejects(
    () => researchTaskAdapter.retryRun({ ...researchRun, task_ref: { kind: 'task', id: 'task_other01' } }, {
      task: experimentTask,
      api: { post: async () => { throw new Error('must not call'); } },
    }),
    /no explicit experiment_job_id binding/,
  );
});

test('Learning adapter keeps segmented blocks, preparation Artifact, explicit receipts and read-only guides separate', async () => {
  const learningTask = {
    ...task,
    task_id: 'task_learning99',
    ref: { kind: 'task', id: 'task_learning99' },
    project_ref: { kind: 'learning_project', id: 'lp_1' },
    domain: 'learning',
    task_kind: 'learning',
    title: 'Review hypothesis tests',
    course_ref: 'STAT1000J',
    prerequisites: ['Normal distribution'],
    metadata: {
      static_guide_refs: [{ path: 'C:\\private\\guides\\Statistics Guide.md', label: 'Statistics Guide' }],
    },
  };
  const index = {
    blocks: [
      { block_id: 'blk_2', task_id: learningTask.task_id, start_time: '2026-12-17T12:00:00Z', end_time: '2026-12-17T12:25:00Z' },
      { block_id: 'blk_1', task_id: learningTask.task_id, start_time: '2026-12-17T11:00:00Z', end_time: '2026-12-17T11:25:00Z' },
      { block_id: 'blk_other', task_id: 'task_other01', start_time: '2026-12-17T10:00:00Z', end_time: '2026-12-17T10:25:00Z' },
    ],
    artifacts: [
      {
        schema: 'personal-os.learning-prep.v1', artifact_id: 'learning_prep_cs_1', changeset_id: 'cs_1',
        checksum: 'ABCDEF1234567890ABCDEF', tasks: [{ task_id: learningTask.task_id, title: learningTask.title }],
        scheduled_blocks: [{ block_id: 'blk_1', task_id: learningTask.task_id }],
        evidence_scope: 'LEARNING_PREPARATION_ONLY_NOT_ASSESSMENT_EVIDENCE',
      },
      {
        artifact_id: 'learning_prep_other', tasks: [{ task_id: 'task_other01' }],
        project_ref: { kind: 'learning_project', id: 'lp_1' },
      },
    ],
    receipts: [{
      receipt_id: 'rcpt_learning_0123456789abcdef', task_id: learningTask.task_id,
      execution_status: 'Succeeded', verification_status: 'Verified', accepted_status: 'Pending',
      artifact_refs: [{ id: 'learning_prep_cs_1' }], stale: false,
    }],
  };
  const content = buildLearningTaskContent(learningTask, { learningIndex: index, blocks: [] });
  assert.equal(content.available, true);
  assert.equal(content.boundary, 'read_only');
  assert.deepEqual(content.blocks.map((block) => block.block_id), ['blk_1', 'blk_2']);
  assert.deepEqual(content.blocks.map((block) => block.segment), [1, 2]);
  assert.deepEqual(content.artifacts.map((artifact) => artifact.artifact_id), ['learning_prep_cs_1']);
  assert.equal(content.receipts[0].acceptance_status, 'pending');
  assert.equal(content.evidence_scope, 'LEARNING_PREPARATION_ONLY_NOT_ASSESSMENT_EVIDENCE');
  assert.equal(content.references[0].ref, 'Statistics Guide.md');
  assert.equal(content.references[0].read_only, true);
  assert.equal(content.references[0].ref.includes('private'), false);
  assert.equal(learningTaskAdapter.supports(learningTask), true);

  const document = new MiniDocument();
  const host = document.createElement('div');
  const handle = learningTaskAdapter.renderContent(host, content, { task: learningTask });
  assert.match(host.text, /Segmented study blocks/);
  assert.match(host.text, /Preparation only/);
  assert.match(host.text, /acceptance pending/);
  assert.match(host.text, /read-only reference/i);
  assert.match(host.text, /not Assessment Evidence/i);
  assert.equal(host.text.includes('private'), false);
  handle.unmount();

  const stale = buildLearningTaskContent(learningTask, {
    learningIndex: {
      ...index,
      artifacts: [{ ...index.artifacts[0], stale: true, stale_reason: 'ledger_rollback_or_task_removed' }],
      receipts: [{ ...index.receipts[0], stale: true, stale_reason: 'ledger_rollback_or_task_removed' }],
    },
    blocks: [],
  });
  assert.equal(stale.boundary, 'stale');
  assert.equal(stale.stale_audit.old_artifacts_and_receipts_retained, true);
  assert.equal(stale.artifacts[0].stale, true);
  assert.equal(stale.receipts[0].acceptance_status, 'pending');
  const staleHandle = learningTaskAdapter.renderContent(host, stale, { task: learningTask });
  assert.match(host.text, /Rollback\/Stale/);
  assert.match(host.text, /STALE/);
  staleHandle.unmount();

  const loaded = await learningTaskAdapter.loadContent(learningTask, {
    workspace: {
      domain_payload: {
        domain: 'learning', type: 'learning_task_content', data: content,
      },
    },
  });
  assert.equal(loaded.type, 'learning_task_content');
});
