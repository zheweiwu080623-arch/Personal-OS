import { element, replaceMessage } from './dom.js';
import { TaskCanvas } from './task-canvas.js';
import { TaskListPane } from './task-list-pane.js';
import { WorkflowSidePanel } from './workflow-side-panel.js';

function keyOfRef(ref) {
  return ref ? `${ref.kind}:${ref.id}` : '';
}

function newKey() {
  return globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export function mountTaskWorkbench({
  root,
  document: doc = root.ownerDocument,
  signal,
  registerCleanup = () => {},
  router,
  store,
  repositories,
  api,
  taskAdapters = [],
  idFactory = newKey,
}) {
  const wrapper = element(doc, 'div', { className: 'wb-task-workbench' });
  const banner = element(doc, 'div', { className: 'wb-source-banner', attrs: { 'aria-live': 'polite' } });
  const columns = element(doc, 'div', { className: 'wb-workbench-columns' });
  wrapper.append(banner, columns);
  root.append(wrapper);

  let listController = null;
  let detailController = null;
  let projectsController = null;
  let listGeneration = 0;
  let detailGeneration = 0;
  let projects = [];
  let workspace = null;
  let selectedTaskId = null;
  let sort = 'updated_desc';
  let filterChangeOwned = false;
  let domainAdapterHandle = null;
  let domainAdapterGeneration = 0;
  const timers = new Set();
  let cleaned = false;

  const schedule = (callback, delay) => {
    const timer = setTimeout(() => {
      timers.delete(timer);
      if (!cleaned) callback();
    }, delay);
    timers.add(timer);
    return timer;
  };

  const setBanner = (text = '', tone = 'neutral') => {
    if (!text) {
      banner.replaceChildren();
      banner.hidden = true;
      return;
    }
    banner.hidden = false;
    replaceMessage(doc, banner, text, tone);
  };

  const listPane = new TaskListPane({
    document: doc,
    idFactory,
    onCreate: (intent) => repositories.tasks.submitIntent(intent, { signal }),
    onSelect: (task) => {
      router.navigate({
        project_ref: task.project_ref || null,
        task_ref: task.ref,
        workflow_run_ref: null,
        artifact_ref: null,
        view: 'task-workbench',
        side_panel: { type: 'workflow', selected_run_ref: null },
      });
    },
    onFilter: (patch) => {
      if (Object.prototype.hasOwnProperty.call(patch, 'sort')) {
        sort = patch.sort;
        refreshList();
        return;
      }
      const filterPatch = { ...patch };
      filterChangeOwned = true;
      router.navigate({ filters: filterPatch });
      filterChangeOwned = false;
      if (Object.prototype.hasOwnProperty.call(filterPatch, 'query')) {
        schedule(refreshList, 220);
      } else {
        refreshList();
      }
    },
  });

  const canvas = new TaskCanvas({
    document: doc,
    onCommand: async (task, currentWorkspace, command) => {
      const revision = currentWorkspace?.source_revisions?.task_ledger_revision;
      if (!Number.isInteger(revision)) throw new Error('Task ledger revision is unavailable.');
      const result = await repositories.tasks.command(task.task_id, {
        schema: 'personal-os.workspace-command.v1',
        task_id: task.task_id,
        command,
        expected_revision: revision,
        idempotency_key: `workspace-${task.task_id}-${command}-${idFactory()}`,
      }, { signal });
      schedule(loadTask, 900);
      return result;
    },
  });

  const sidePanel = new WorkflowSidePanel({
    document: doc,
    onRunSelect: (run) => {
      router.navigate({
        workflow_run_ref: run.ref || { kind: 'workflow_run', id: run.run_id },
        artifact_ref: null,
        side_panel: {
          type: 'workflow',
          selected_run_ref: run.ref || { kind: 'workflow_run', id: run.run_id },
        },
      });
    },
    onReview: () => router.navigate({ view: 'inbox' }),
    onAcceptReceipt: async (task, receipt) => {
      const result = await repositories.inbox.acceptReceipt(task.task_id, receipt.receipt_id, { signal });
      schedule(loadTask, 900);
      return result;
    },
    canRetryRun: (run) => {
      const task = workspace?.task;
      const adapter = task ? taskAdapters.find((candidate) => candidate?.supports?.(task)) : null;
      return Boolean(adapter?.retryRun && (
        !adapter.canRetryRun || adapter.canRetryRun(task, run)
      ));
    },
    onRetryRun: async (run) => {
      const task = workspace?.task;
      const adapter = task ? taskAdapters.find((candidate) => candidate?.supports?.(task)) : null;
      if (!adapter?.retryRun) throw new Error('No domain retry adapter is bound to this Run.');
      const result = await adapter.retryRun(run, {
        task,
        workspace,
        repositories,
        api,
        signal,
      });
      schedule(loadTask, 900);
      return result;
    },
  });
  columns.append(listPane.element, canvas.element, sidePanel.element);

  const markDomainHandle = () => {
    domainAdapterHandle?.unmount?.();
    domainAdapterHandle = null;
  };

  async function loadTask() {
    const snapshot = store.getSnapshot();
    const taskId = snapshot.task_ref?.id || null;
    selectedTaskId = taskId;
    listPane.update({
      items: listPane.items,
      total: listPane.total || listPane.items.length,
      projects,
      selectedTaskId,
    });
    detailController?.abort();
    detailGeneration += 1;
    const generation = detailGeneration;
    markDomainHandle();
    domainAdapterGeneration += 1;
    workspace = null;
    if (!taskId) {
      canvas.update({ task: null, workspace: null });
      sidePanel.update({ task: null, workspace: null });
      return;
    }
    const controller = new AbortController();
    detailController = controller;
    try {
      const loaded = await repositories.tasks.workspace(taskId, { signal: controller.signal });
      if (controller.signal.aborted || generation !== detailGeneration) return;
      workspace = loaded;
      canvas.update({ task: loaded.task, workspace: loaded, domainContent: null });
      sidePanel.update({ task: loaded.task, workspace: loaded });
      const warning = loaded.warnings?.length
        ? `${loaded.status || 'partial'}: ${[...new Set(loaded.warnings.map((row) => row.source || row.code))].slice(0, 3).join(', ')}`
        : '';
      setBanner(warning, loaded.status === 'stale' ? 'warning' : 'neutral');
      const adapter = taskAdapters.find((candidate) => candidate?.supports?.(loaded.task));
      if (adapter?.loadContent && adapter?.renderContent) {
        const adapterGeneration = domainAdapterGeneration;
        const content = await adapter.loadContent(loaded.task, {
          signal: controller.signal,
          workspace: loaded,
          repositories,
          api,
        });
        if (controller.signal.aborted || adapterGeneration !== domainAdapterGeneration) return;
        const host = doc.createElement('div');
        const handle = await adapter.renderContent(host, content, {
          task: loaded.task,
          workspace: loaded,
          router,
          store,
          repositories,
          api,
          signal: controller.signal,
        });
        if (controller.signal.aborted || adapterGeneration !== domainAdapterGeneration) {
          handle?.unmount?.();
          return;
        }
        domainAdapterHandle = handle || null;
        canvas.update({ task: loaded.task, workspace: loaded, domainContent: host });
      }
    } catch (error) {
      if (controller.signal.aborted) return;
      canvas.update({ task: null, workspace: null });
      sidePanel.update({ task: null, workspace: null });
      setBanner(error?.message || 'Task workspace could not be loaded.', 'error');
    }
  }

  function queryFromContext(snapshot) {
    const filters = snapshot.filters || {};
    return {
      task_status: filters.task_status,
      domain: filters.domain?.length
        ? filters.domain
        : (snapshot.domain ? [snapshot.domain] : undefined),
      priority: filters.priority,
      q: filters.query,
      sort,
      limit: 100,
      project_kind: snapshot.project_ref?.kind,
      project_id: snapshot.project_ref?.id,
    };
  }

  async function refreshList() {
    if (cleaned) return;
    listController?.abort();
    listGeneration += 1;
    const generation = listGeneration;
    const controller = new AbortController();
    listController = controller;
    listPane.update({
      items: listPane.items,
      total: listPane.total || listPane.items.length,
      projects,
      selectedTaskId,
      loading: true,
    });
    try {
      const result = await repositories.tasks.list(
        queryFromContext(store.getSnapshot()),
        { signal: controller.signal },
      );
      if (controller.signal.aborted || generation !== listGeneration) return;
      listPane.total = result.total_count;
      listPane.update({
        items: result.items,
        total: result.total_count,
        projects,
        selectedTaskId,
        message: result.status === 'unavailable'
          ? 'Task source is unavailable. This is not an empty Task list.'
          : '',
      });
      listPane.total = result.total_count;
    } catch (error) {
      if (controller.signal.aborted) return;
      listPane.update({
        items: [],
        total: 0,
        projects,
        selectedTaskId,
        message: error?.message || 'Task list could not be loaded.',
      });
    }
  }

  async function loadProjects() {
    projectsController?.abort();
    projectsController = new AbortController();
    try {
      const result = await repositories.projects.list({ limit: 200 }, { signal: projectsController.signal });
      if (projectsController.signal.aborted || cleaned) return;
      projects = result.items || [];
      listPane.update({
        items: listPane.items,
        total: listPane.total || listPane.items.length,
        projects,
        selectedTaskId,
      });
    } catch (error) {
      if (projectsController.signal.aborted) return;
      projects = [];
      setBanner(error?.message || 'Projects are unavailable; Task reads may still be partial.', 'warning');
    }
  }

  let lastTaskId;
  let lastDomain;
  let lastProject;
  let lastFilters;
  const unsubscribe = store.subscribe((snapshot) => {
    const taskId = snapshot.task_ref?.id || null;
    const domain = snapshot.domain || '';
    const projectKey = keyOfRef(snapshot.project_ref);
    const filterKey = JSON.stringify(snapshot.filters || {});
    if (taskId !== lastTaskId) loadTask();
    if (domain !== lastDomain || projectKey !== lastProject) refreshList();
    else if (!filterChangeOwned && filterKey !== lastFilters) refreshList();
    lastTaskId = taskId;
    lastDomain = domain;
    lastProject = projectKey;
    lastFilters = filterKey;
  });

  const initial = store.getSnapshot();
  lastTaskId = initial.task_ref?.id || null;
  lastDomain = initial.domain || '';
  lastProject = keyOfRef(initial.project_ref);
  lastFilters = JSON.stringify(initial.filters || {});
  loadProjects();
  refreshList();
  loadTask();

  const cleanup = () => {
    if (cleaned) return;
    cleaned = true;
    unsubscribe();
    for (const timer of timers) clearTimeout(timer);
    timers.clear();
    listController?.abort();
    detailController?.abort();
    projectsController?.abort();
    markDomainHandle();
    wrapper.remove();
  };
  signal?.addEventListener('abort', cleanup, { once: true });
  registerCleanup(cleanup);
  return {
    refresh() {
      loadProjects();
      refreshList();
      loadTask();
    },
    unmount: cleanup,
  };
}
