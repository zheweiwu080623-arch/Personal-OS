import assert from 'node:assert/strict';
import test from 'node:test';

import * as backendRefs from '../lib/workspace/refs.mjs';
import { ApiClient, ApiError } from '../public/data/api-client.js';
import { createRepositories } from '../public/data/create-repositories.js';
import { ModuleHost } from '../public/platform/module-host.js';
import { buildProjectCatalog } from '../public/platform/project-catalog.js';
import * as publicRefs from '../public/platform/refs.js';
import { decodeRoute, encodeRoute } from '../public/platform/route-codec.js';
import { WorkspaceRouter } from '../public/platform/router.js';
import { WorkspaceContextStore } from '../public/platform/workspace-store.js';
import { WorkbenchShell } from '../public/shell/workbench-shell.js';

const NOW = () => new Date('2026-12-16T12:00:00Z');

test('browser and backend reference validators expose the same typed contract', () => {
  assert.deepEqual(publicRefs.PROJECT_KINDS, backendRefs.PROJECT_KINDS);
  assert.deepEqual(publicRefs.PROJECT_ROOT_KINDS, backendRefs.PROJECT_ROOT_KINDS);
  assert.deepEqual(publicRefs.PROJECT_ROOT_DOMAIN, backendRefs.PROJECT_ROOT_DOMAIN);
  assert.deepEqual(
    publicRefs.projectRef('research_project', 'rproj_1', ' Memory '),
    backendRefs.projectRef('research_project', 'rproj_1', ' Memory '),
  );
  assert.equal(publicRefs.projectRef('project', 'ambiguous'), null);
  assert.equal(publicRefs.taskRef('intent_12345678'), null);
  assert.deepEqual(publicRefs.taskRef('task_abc12345'), { kind: 'task', id: 'task_abc12345' });
});

test('ProjectRootRef is a navigation union without changing owner-native projectRef', () => {
  assert.deepEqual(backendRefs.projectRootRef('course', 'course_stats01', 'Statistics'), {
    kind: 'course', id: 'course_stats01', label: 'Statistics',
  });
  assert.deepEqual(publicRefs.projectRootRef('research_project', 'rproj_1'), {
    kind: 'research_project', id: 'rproj_1',
  });
  assert.equal(backendRefs.projectRef('course', 'course_stats01'), null);
  assert.equal(publicRefs.parseProjectRootRef('course:course_stats01').kind, 'course');
  assert.equal(publicRefs.parseProjectRootRef('learning_unit:lu_1'), null);
  assert.equal(backendRefs.isProjectRootRef({ kind: 'video_project', id: 'vp_1' }), true);
});

test('reference parsers keep Phase 1 entity kinds and canonical helpers in parity', () => {
  const required = [
    'course', 'learning_unit', 'learning_topic', 'learning_objective', 'assignment',
    'research_project', 'research_stage', 'code_repository', 'code_milestone', 'code_feature',
    'video_project', 'video_stage', 'document_collection', 'document_item',
    'workflow_definition', 'workflow_run', 'task', 'artifact', 'calendar_event',
  ];
  for (const kind of required) {
    assert.ok(backendRefs.ENTITY_KINDS.includes(kind), `${kind} missing on backend`);
    assert.ok(publicRefs.ENTITY_KINDS.includes(kind), `${kind} missing in browser mirror`);
  }
  for (const name of [
    'ENTITY_KINDS', 'READ_ONLY_REF_KINDS', 'RELATION_TYPES', 'RELATION_CONFIDENCES',
    'PROJECT_KIND_BY_DOMAIN',
  ]) {
    assert.deepEqual(publicRefs[name], backendRefs[name]);
  }
  const course = { kind: 'course', id: 'course_001', label: 'Statistics' };
  assert.deepEqual(backendRefs.parseEntityRef('course:course_001'), { kind: 'course', id: 'course_001' });
  assert.equal(backendRefs.formatEntityRef(course), 'course:course_001');
  assert.equal(backendRefs.isSameEntityRef(course, 'course:course_001'), true);
  assert.equal(backendRefs.isSameEntityRef(course, { kind: 'learning_project', id: 'course_001' }), false);
  assert.equal(backendRefs.parseEntityRef('lu_without_kind'), null);
  assert.deepEqual(
    backendRefs.parseEntityRef('lu_without_kind', { kind: 'learning_unit', label: 'Unit' }),
    { kind: 'learning_unit', id: 'lu_without_kind', label: 'Unit' },
  );
  assert.deepEqual(
    backendRefs.parseEntityRef('rproj_legacy', { domain: 'research' }),
    { kind: 'research_project', id: 'rproj_legacy' },
  );
  assert.equal(publicRefs.formatEntityRef(course), 'course:course_001');
  assert.equal(publicRefs.isSameEntityRef('calendar_event:cal_01', {
    kind: 'calendar_event', id: 'cal_01',
  }), true);
  assert.equal(publicRefs.isReadOnlyEntityRef({ kind: 'calendar_event', id: 'cal_01' }), true);
  assert.equal(publicRefs.isReadOnlyEntityRef({ kind: 'task', id: 'task_abc123' }), false);
  const parityCases = [
    ['parseEntityRef', 'course:course_001', {}],
    ['parseEntityRef', 'lu_without_kind', { kind: 'learning_unit', label: 'Unit' }],
    ['parseEntityRef', 'rproj_legacy', { domain: 'research' }],
    ['formatEntityRef', { kind: 'document_item', id: 'doc_item_01' }],
    ['isSameEntityRef', { kind: 'task', id: 'task_abc123' }, 'task:task_abc123'],
    ['resolveProjectRef', 'rproj_legacy', { domain: 'research' }],
  ];
  for (const [name, ...args] of parityCases) {
    assert.deepEqual(publicRefs[name](...args), backendRefs[name](...args), `${name} parity failed`);
  }
});

test('WorkspaceContextStore keeps refs across domain changes and keeps Run separate from Task', () => {
  const store = new WorkspaceContextStore({
    view: 'task-workbench',
    domain: 'research',
    project_ref: { kind: 'research_project', id: 'rproj_1' },
    task_ref: { kind: 'task', id: 'task_abc123' },
    filters: { priority: ['HIGH'] },
  }, { now: NOW });
  const seen = [];
  const stop = store.subscribe((value) => seen.push(value));
  store.setDomain('learning');
  let snapshot = store.getSnapshot();
  assert.equal(snapshot.domain, 'learning');
  assert.deepEqual(snapshot.project_ref, { kind: 'research_project', id: 'rproj_1' });
  assert.deepEqual(snapshot.task_ref, { kind: 'task', id: 'task_abc123' });
  assert.deepEqual(snapshot.filters, { priority: ['HIGH'] });
  store.setFilters({ query: 'memory', task_status: ['ready'] });
  snapshot = store.getSnapshot();
  assert.equal(snapshot.task_ref.id, 'task_abc123');
  assert.deepEqual(snapshot.filters, { priority: ['HIGH'], query: 'memory', task_status: ['ready'] });
  store.selectRun({ kind: 'workflow_run', id: 'it_run_1' });
  snapshot = store.getSnapshot();
  assert.equal(snapshot.task_ref.id, 'task_abc123');
  assert.equal(snapshot.workflow_run_ref.id, 'it_run_1');
  assert.equal(snapshot.side_panel.selected_run_ref.id, 'it_run_1');
  store.selectTask({ kind: 'task', id: 'task_def456' });
  snapshot = store.getSnapshot();
  assert.equal(snapshot.task_ref.id, 'task_def456');
  assert.equal(snapshot.workflow_run_ref, null);
  assert.equal(snapshot.side_panel.selected_run_ref, null);
  assert.deepEqual(snapshot.project_ref, { kind: 'research_project', id: 'rproj_1' });
  snapshot.task_ref.id = 'mutated';
  assert.equal(store.getSnapshot().task_ref.id, 'task_def456', 'snapshots are isolated copies');
  assert.equal(seen.length, 4);
  stop();
  store.setDomain(null);
  assert.equal(seen.length, 4);
});

test('route codec roundtrips typed focus, filters and canonical routes; legacy workspace URLs migrate', () => {
  const original = {
    schema: 'personal-os.workspace-context.v2',
    domain: 'learning',
    project_ref: { kind: 'research_project', id: 'rproj_123', label: 'Memory' },
    task_ref: { kind: 'task', id: 'task_abc123' },
    workflow_run_ref: { kind: 'workflow_run', id: 'it_run_1' },
    artifact_ref: { kind: 'artifact', id: 'artifact_1' },
    view: 'task-workbench',
    filters: {
      task_status: ['ready'], domain: ['research'], priority: ['HIGH'], query: 'working memory', saved_view: 'mine',
    },
    side_panel: { type: 'workflow', selected_run_ref: { kind: 'workflow_run', id: 'it_run_1' } },
    return_to: '#/inbox',
  };
  const hash = encodeRoute(original);
  assert.match(hash, /^#\/projects\/research_project:rproj_123\/tasks\/task_abc123\?/);
  const decoded = decodeRoute(hash);
  assert.equal(decoded.migrated, false);
  assert.equal(decoded.context.domain, 'learning');
  assert.deepEqual(decoded.context.project_ref, { kind: 'research_project', id: 'rproj_123' });
  assert.deepEqual(decoded.context.task_ref, original.task_ref);
  assert.deepEqual(decoded.context.workflow_run_ref, original.workflow_run_ref);
  assert.deepEqual(decoded.context.filters, original.filters);
  assert.equal(decoded.context.side_panel.selected_run_ref.id, 'it_run_1');

  const legacy = decodeRoute('#/workspace?domain=research&project_ref=rproj_123&project_ref_kind=research_project&task_ref=task_abc123&task_ref_kind=task&view=task-workbench&filters=%7B%22priority%22%3A%5B%22HIGH%22%5D%7D');
  assert.equal(legacy.migrated, true);
  assert.equal(legacy.context.project_ref.kind, 'research_project');
  assert.equal(legacy.context.task_ref.id, 'task_abc123');
  assert.deepEqual(legacy.context.filters.priority, ['HIGH']);
  const invalid = decodeRoute('#/tasks/intent_12345678');
  assert.equal(invalid.context.task_ref, null);
});

test('Project-first routes accept Course Offering roots and default to Project Catalog', () => {
  const hash = encodeRoute({
    view: 'projects',
    domain: 'learning',
    project_ref: { kind: 'course', id: 'course_stats01', label: 'Statistics FA26' },
  });
  assert.equal(hash, '#/projects/course:course_stats01?domain=learning');
  const decoded = decodeRoute(hash);
  assert.equal(decoded.context.view, 'projects');
  assert.equal(decoded.context.domain, 'learning');
  assert.deepEqual(decoded.context.project_ref, {
    kind: 'course', id: 'course_stats01',
  });
  assert.equal(decodeRoute('').context.view, 'projects');
  assert.equal(encodeRoute({}), '#/projects');
  assert.equal(decodeRoute('#/home').context.view, 'home');
});

class FakeWindow {
  constructor(hash = '') {
    this.location = { hash };
    this.listeners = new Map();
    this.pushCount = 0;
    this.replaceCount = 0;
    this.history = {
      pushState: (_state, _title, hash) => {
        this.location.hash = hash;
        this.pushCount += 1;
      },
      replaceState: (_state, _title, hash) => {
        this.location.hash = hash;
        this.replaceCount += 1;
      },
    };
  }

  addEventListener(type, listener) {
    const set = this.listeners.get(type) || new Set();
    set.add(listener);
    this.listeners.set(type, set);
  }

  removeEventListener(type, listener) {
    this.listeners.get(type)?.delete(listener);
  }

  changeHash(hash) {
    this.location.hash = hash;
    for (const listener of [...(this.listeners.get('hashchange') || [])]) listener();
  }
}

test('WorkspaceRouter migrates legacy URLs and restores exact ProjectRef and TaskRef after refresh', () => {
  const win = new FakeWindow('#/workspace?domain=research&project_ref=rproj_123&project_ref_kind=research_project&task_ref=task_abc123&task_ref_kind=task&view=task-workbench');
  const firstStore = new WorkspaceContextStore({}, { now: NOW });
  const router = new WorkspaceRouter({ win, store: firstStore });
  const first = router.start();
  assert.equal(first.project_ref.kind, 'research_project');
  assert.equal(first.task_ref.id, 'task_abc123');
  assert.match(win.location.hash, /^#\/projects\/research_project:rproj_123\/tasks\/task_abc123/);
  router.navigate({ domain: 'learning' });
  assert.equal(firstStore.getSnapshot().project_ref.id, 'rproj_123');
  assert.equal(firstStore.getSnapshot().task_ref.id, 'task_abc123');
  assert.equal(win.pushCount, 1);
  router.dispose();
  assert.equal(win.listeners.get('hashchange')?.size || 0, 0);

  const refreshedStore = new WorkspaceContextStore({}, { now: NOW });
  const refreshedRouter = new WorkspaceRouter({ win, store: refreshedStore });
  const restored = refreshedRouter.start();
  assert.equal(restored.domain, 'learning');
  assert.equal(restored.project_ref.kind, 'research_project');
  assert.equal(restored.project_ref.id, 'rproj_123');
  assert.equal(restored.task_ref.id, 'task_abc123');
  win.changeHash('#/tasks/task_def456');
  assert.equal(refreshedStore.getSnapshot().task_ref.id, 'task_def456');
  assert.equal(refreshedStore.getSnapshot().project_ref, null);
  refreshedRouter.dispose();

  const defaultWin = new FakeWindow('');
  const defaultStore = new WorkspaceContextStore({}, { now: NOW });
  const defaultRouter = new WorkspaceRouter({ win: defaultWin, store: defaultStore });
  const defaultContext = defaultRouter.start();
  assert.equal(defaultContext.view, 'projects');
  assert.equal(defaultWin.location.hash, '#/projects');
  defaultRouter.dispose();
});

class FakeElement {
  constructor(tag = 'div') {
    this.tagName = String(tag).toUpperCase();
    this.children = [];
    this.parent = null;
    this.dataset = {};
    this.attributes = new Map();
    this.listeners = new Map();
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
      contains: (name) => this._classes.has(name),
    };
  }

  append(...children) {
    for (const child of children) {
      if (typeof child === 'string') continue;
      child.parent = this;
      this.children.push(child);
    }
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }

  removeAttribute(name) {
    this.attributes.delete(name);
  }

  replaceChildren(...children) {
    for (const child of this.children) child.parent = null;
    this.children = [];
    this.append(...children);
  }

  addEventListener(type, listener, options = {}) {
    const set = this.listeners.get(type) || new Set();
    set.add(listener);
    this.listeners.set(type, set);
    options.signal?.addEventListener('abort', () => set.delete(listener), { once: true });
  }

  dispatch(type) {
    for (const listener of [...(this.listeners.get(type) || [])]) listener({ target: this });
  }

  remove() {
    if (!this.parent) return;
    const index = this.parent.children.indexOf(this);
    if (index >= 0) this.parent.children.splice(index, 1);
    this.parent = null;
  }
}

class FakeDocument {
  createElement(tag) {
    return new FakeElement(tag);
  }
}

test('ModuleHost aborts and cleans duplicate, repeated and late-resolving mounts without leaks', async () => {
  const document = new FakeDocument();
  const container = document.createElement('main');
  const errors = [];
  const host = new ModuleHost({ container, document, onError: (error, detail) => errors.push({ error, detail }) });
  const aborted = [];
  const cleanups = [];
  let activeTimers = 0;
  const liveTimers = new Set();
  const module = ({ signal, registerCleanup, root }) => {
    activeTimers += 1;
    const timer = { root };
    liveTimers.add(timer);
    signal.addEventListener('abort', () => aborted.push(root));
    registerCleanup(() => {
      activeTimers -= 1;
      liveTimers.delete(timer);
      cleanups.push(root);
    });
    let unmounted = 0;
    return {
      unmount() {
        unmounted += 1;
        assert.equal(unmounted, 1);
      },
    };
  };
  const first = await host.mount('task-canvas', module);
  assert.equal(first.active, true);
  assert.equal(activeTimers, 1);
  const second = await host.mount('task-canvas', module);
  assert.equal(first.active, false);
  assert.equal(second.active, true);
  assert.equal(activeTimers, 1);
  assert.equal(aborted.length, 1);
  assert.equal(cleanups.length, 1);
  for (let index = 0; index < 10; index += 1) {
    await host.mount('task-canvas', module);
    await host.unmount('task-canvas');
  }
  assert.equal(host.size, 0);
  assert.equal(activeTimers, 0);
  assert.equal(liveTimers.size, 0);
  assert.equal(container.children.length, 0);
  assert.equal(aborted.length, 12);
  assert.equal(cleanups.length, 12);

  let release;
  let lateHandleUnmounted = 0;
  const gate = new Promise((resolve) => { release = resolve; });
  const pending = host.mount('slow', async ({ signal }) => {
    await gate;
    assert.equal(signal.aborted, true);
    return { unmount() { lateHandleUnmounted += 1; } };
  });
  await new Promise((resolve) => setImmediate(resolve));
  await host.unmount('slow');
  release();
  assert.equal(await pending, null);
  assert.equal(lateHandleUnmounted, 1);
  assert.equal(host.size, 0);
  assert.deepEqual(errors, []);
});

test('WorkbenchShell is Project-first while a Task lens preserves ProjectRef and TaskRef', () => {
  const document = new FakeDocument();
  const root = document.createElement('div');
  const win = new FakeWindow('#/projects/research_project:rproj_123/tasks/task_abc123');
  const store = new WorkspaceContextStore({}, { now: NOW });
  const router = new WorkspaceRouter({ win, store });
  router.start();
  const shell = new WorkbenchShell({ root, router, store, document });
  const handle = shell.mount();
  assert.equal(root.dataset.view, 'task-workbench');
  const header = root.children[0];
  const navHost = header.children[1];
  assert.equal(navHost.children[0].children[0].dataset.view, 'projects');
  assert.equal(navHost.children[0].children[0].dataset.priority, 'primary');
  assert.equal(navHost.children[0].children[3].dataset.view, 'tasks');
  assert.equal(navHost.children[0].children[3].dataset.priority, 'auxiliary');
  assert.equal(header.children[3].href, '/index.html?classic=1&tab=calendar');
  const domain = header.children[2];
  domain.value = 'learning';
  domain.dispatch('change');
  assert.equal(store.getSnapshot().domain, 'learning');
  assert.equal(store.getSnapshot().project_ref.id, 'rproj_123');
  assert.equal(store.getSnapshot().task_ref.id, 'task_abc123');
  assert.match(win.location.hash, /research_project:rproj_123/);
  navHost.children[0].children[0].dispatch('click');
  assert.equal(store.getSnapshot().view, 'projects');
  assert.equal(store.getSnapshot().project_ref.id, 'rproj_123');
  assert.equal(store.getSnapshot().task_ref, null);
  assert.ok(handle.content);
  handle.unmount();
  assert.equal(root.children.length, 0);
  router.dispose();
});

test('Project Catalog view model preserves owner kinds, deduplicates refs and separates Unassigned', () => {
  const hierarchy = {
    schema: 'personal-os.domain-hierarchy-view.v1',
    generated_at: '2026-12-18T12:00:00Z',
    status: 'partial',
    warnings: [{ code: 'source_partial', source: 'workspace', status: 'partial', message: 'fixture' }],
    domains: {
      research: {
        status: 'available',
        freshness: 'available',
        roots: [{
          node_ref: { kind: 'research_project', id: 'rproj_alpha', label: 'Memory Research' },
          node_kind: 'research_project',
          domain: 'research',
          title: 'Memory Research',
          objective: 'Study working memory.',
          current_stage: 'LITERATURE_REVIEW',
          status: 'ACTIVE',
          freshness: 'available',
          source: 'university-os.research',
          revision: 'rev-r1',
          updated_at: '2026-12-18T11:00:00Z',
        }, {
          node_ref: { kind: 'research_project', id: 'rproj_alpha' },
          node_kind: 'research_project',
          domain: 'research',
          title: 'Duplicate must not replace owner record',
        }, {
          node_ref: { kind: 'unknown_root', id: 'bad_1' },
          node_kind: 'unknown_root',
          domain: 'research',
          title: 'Unresolved root',
        }],
      },
      learning: {
        status: 'available',
        freshness: 'partial',
        roots: [{
          node_ref: { kind: 'course', id: 'course_stats01', label: 'STAT1000J FA26' },
          node_kind: 'course',
          domain: 'learning',
          title: 'Statistics FA26',
          course_code: 'STAT1000J',
          semester_label: 'FA26',
          project_ref: { kind: 'learning_project', id: 'lp_stats' },
          status: 'ACTIVE',
          freshness: 'partial',
          source: 'university-os.learning',
          revision: 'rev-l1',
          updated_at: '2026-12-18T11:05:00Z',
        }],
      },
      code: {
        status: 'unavailable',
        freshness: 'unavailable',
        roots: [],
        warnings: [{ code: 'code_domain_owner_unavailable', source: 'workspace.code', status: 'unavailable', message: 'not connected' }],
      },
    },
  };
  const tasks = {
    items: [
      {
        task_id: 'task_research01', title: 'Read paper', task_status: 'ready',
        project_ref: { kind: 'research_project', id: 'rproj_alpha' },
      },
      {
        task_id: 'task_learning01', title: 'Review tests', task_status: 'in_progress',
        project_ref: { kind: 'learning_project', id: 'lp_stats' },
      },
      { task_id: 'task_orphan01', title: 'No Project', task_status: 'planned', project_ref: null },
    ],
  };
  const catalog = buildProjectCatalog(hierarchy, tasks);
  assert.equal(catalog.schema, 'personal-os.project-catalog.v1');
  assert.deepEqual(catalog.projects.map((project) => project.root_kind), ['research_project', 'course']);
  const research = catalog.all_projects.find((project) => project.root_kind === 'research_project');
  assert.equal(research.title, 'Memory Research');
  assert.equal(research.owner, 'University OS · Research');
  assert.equal(research.owner_id, 'university-os.research');
  assert.equal(research.current_stage, 'LITERATURE_REVIEW');
  assert.deepEqual(research.task_counts, {
    available: true, state: 'exact', total: 1, open: 1, blocked: 0, waiting_review: 0, done: 0,
  });
  const learning = catalog.all_projects.find((project) => project.root_kind === 'course');
  assert.equal(learning.owner, 'University OS · Learning');
  assert.equal(learning.task_scope_source, 'course.project_ref');
  assert.deepEqual(learning.task_scope_ref, { kind: 'learning_project', id: 'lp_stats' });
  assert.equal(learning.task_counts.total, 1);
  assert.ok(catalog.processing_warnings.some((warning) => warning.code === 'duplicate_project_root_ref'));
  assert.ok(catalog.processing_warnings.some((warning) => warning.code === 'unresolved_project_root_ref'));
  const code = catalog.domain_groups.find((group) => group.id === 'code');
  assert.equal(code.available, false);
  assert.equal(code.status, 'unavailable');
  assert.equal(catalog.unassigned.count, 1);
  assert.equal(catalog.unassigned.items[0].task_ref.id, 'task_orphan01');
  assert.equal(catalog.unassigned.items[0].reason, 'missing_project_ref');
  const learningOnly = buildProjectCatalog(hierarchy, tasks, { domain: 'learning' });
  assert.deepEqual(learningOnly.projects.map((project) => project.root_ref.id), ['course_stats01']);
  const unknownDomain = buildProjectCatalog(hierarchy, tasks, { domain: 'not-a-domain' });
  assert.equal(unknownDomain.domain, 'unknown');
  assert.equal(unknownDomain.projects.length, 0);
  assert.equal(unknownDomain.all_projects.length, 2);

  const stageGap = buildProjectCatalog({
    domains: {
      research: {
        status: 'available',
        roots: [{
          node_ref: { kind: 'research_project', id: 'rproj_alpha' },
          domain: 'research',
          title: 'Memory Research',
          status: 'active',
          freshness: 'available',
        }],
        unassigned_stage: [{
          node_ref: { kind: 'task', id: 'task_stagegap01' },
          node_kind: 'task',
          title: 'Stage is unbound but Project is explicit',
          project_ref: { kind: 'research_project', id: 'rproj_alpha' },
          unassigned_reason: 'no_explicit_research_stage_ref',
          source: 'schedule-loop.tasks',
        }, {
          node_ref: { kind: 'task', id: 'task_noproject1' },
          node_kind: 'task',
          title: 'No Project',
          project_ref: null,
          unassigned_reason: 'no_explicit_research_stage_ref',
          source: 'schedule-loop.tasks',
        }],
      },
    },
  }, []);
  assert.deepEqual(stageGap.unassigned.items.map((item) => item.task_ref.id), ['task_noproject1']);
  assert.equal(stageGap.unassigned.items[0].reason, 'missing_project_ref');
  assert.equal(stageGap.unassigned.items[0].owner_unassigned_reason, 'no_explicit_research_stage_ref');

  const truncated = buildProjectCatalog(hierarchy, {
    items: [tasks.items[0]],
    total_count: 3,
    returned_count: 1,
    truncated: true,
    next_cursor: 'next-page',
  });
  assert.equal(truncated.all_projects.find((project) => project.root_kind === 'research_project').task_counts.state, 'partial');
  assert.ok(truncated.processing_warnings.some((warning) => warning.code === 'task_source_truncated'));

  const ambiguous = buildProjectCatalog({
    domains: {
      learning: {
        status: 'available',
        roots: [
          {
            node_ref: { kind: 'course', id: 'course_a' }, domain: 'learning', title: 'Course A',
            project_ref: { kind: 'learning_project', id: 'shared_project' }, source: 'university-os.learning',
          },
          {
            node_ref: { kind: 'course', id: 'course_b' }, domain: 'learning', title: 'Course B',
            project_ref: { kind: 'learning_project', id: 'shared_project' }, source: 'university-os.learning',
          },
        ],
      },
    },
  }, {
    items: [{
      task_id: 'task_ambig01',
      title: 'Task shared by ambiguous roots',
      task_status: 'ready',
      project_ref: { kind: 'learning_project', id: 'shared_project' },
    }],
  });
  assert.deepEqual(ambiguous.projects.map((project) => project.task_scope_state), ['ambiguous', 'ambiguous']);
  assert.ok(ambiguous.projects.every((project) => project.task_counts.state === 'ambiguous'));
  assert.ok(ambiguous.processing_warnings.some((warning) => warning.code === 'ambiguous_project_task_scope'));
  assert.ok(ambiguous.unassigned.items.some((item) => (
    item.task_ref?.id === 'task_ambig01' && item.reason === 'ambiguous_project_scope'
  )));
});

test('ApiClient and repositories keep context separate and send cancellable, typed requests', async () => {
  const calls = [];
  const responses = [
    { ok: true, status: 200, payload: { ok: true, data: { items: [{ task_id: 'task_abc123' }], truncated: false } } },
    { ok: true, status: 202, payload: { ok: true, data: { command_id: 'cmd_1', status: 'queued' } } },
    { ok: true, status: 200, payload: { ok: true, decision_id: 'decision-1', queued: true } },
    { ok: false, status: 409, payload: { ok: false, error: 'revision conflict' } },
  ];
  const fetchImpl = async (url, init) => {
    calls.push({ url, init });
    const next = responses.shift();
    return {
      ok: next.ok,
      status: next.status,
      headers: { get: () => 'application/json' },
      json: async () => next.payload,
    };
  };
  const api = new ApiClient({ fetchImpl });
  const repositories = createRepositories(api);
  const store = new WorkspaceContextStore({
    task_ref: { kind: 'task', id: 'task_abc123' },
    view: 'task-workbench',
  }, { now: NOW });
  const contextBefore = store.getSnapshot();
  const controller = new AbortController();
  const listed = await repositories.tasks.list({
    task_status: ['ready', 'blocked'], limit: 5, empty: '',
  }, { signal: controller.signal });
  assert.equal(listed.items[0].task_id, 'task_abc123');
  assert.equal(calls[0].url, '/api/workspace/tasks?task_status=ready%2Cblocked&limit=5');
  assert.equal(calls[0].init.method, 'GET');
  assert.equal(calls[0].init.signal, controller.signal);

  const queued = await repositories.tasks.command('task_abc123', {
    schema: 'personal-os.workspace-command.v1',
    command: 'start',
    expected_revision: 17,
    idempotency_key: 'start-1',
  });
  assert.equal(queued.status, 'queued');
  assert.equal(calls[1].url, '/api/workspace/tasks/task_abc123/commands');
  assert.equal(calls[1].init.method, 'POST');
  assert.equal(JSON.parse(calls[1].init.body).command, 'start');

  const decided = await repositories.inbox.decide('cs_1', { decision: 'approve' });
  assert.equal(decided.queued, true);
  assert.equal(JSON.parse(calls[2].init.body).changeset_id, 'cs_1');
  await assert.rejects(
    () => repositories.tasks.list(),
    (error) => error instanceof ApiError && error.status === 409 && /revision conflict/.test(error.message),
  );
  assert.deepEqual(store.getSnapshot(), contextBefore, 'repositories never mutate focus state');
  await assert.rejects(() => api.get('/health'), /only accepts \/api/);
});

test('HierarchyRepository consumes the existing Phase 1 project hierarchy endpoint', async () => {
  const calls = [];
  const api = new ApiClient({
    fetchImpl: async (url, init) => {
      calls.push({ url, init });
      return {
        ok: true,
        status: 200,
        headers: { get: () => 'application/json' },
        json: async () => ({
          ok: true,
          data: {
            schema: 'personal-os.domain-hierarchy-view.v1',
            domains: { research: { roots: [] }, learning: { roots: [] } },
          },
        }),
      };
    },
  });
  const repositories = createRepositories(api);
  const controller = new AbortController();
  const result = await repositories.hierarchies.get({ signal: controller.signal });
  assert.equal(calls[0].url, '/api/workspace/hierarchies');
  assert.equal(calls[0].init.signal, controller.signal);
  assert.equal(result.schema, 'personal-os.domain-hierarchy-view.v1');
});
