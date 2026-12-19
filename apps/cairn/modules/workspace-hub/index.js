import { element } from './dom.js';
import { mountHomeView } from './home-view.js';
import { mountInboxView } from './inbox-view.js';
import { mountProjectsView } from './projects-view.js';
import { mountTaskWorkbench } from './task-workbench-view.js';

const VIEWS = Object.freeze({
  home: { id: 'home', mount: mountHomeView },
  projects: { id: 'projects', mount: mountProjectsView },
  tasks: { id: 'task-workbench', mount: mountTaskWorkbench },
  'task-workbench': { id: 'task-workbench', mount: mountTaskWorkbench },
  inbox: { id: 'inbox', mount: mountInboxView },
});

function viewFor(snapshot) {
  return VIEWS[snapshot.view] || VIEWS.projects;
}

export async function mount(context) {
  const {
    root,
    document: doc = root.ownerDocument,
    store,
    ModuleHost,
  } = context;
  if (typeof ModuleHost !== 'function') throw new TypeError('workspace-hub requires ModuleHost in mount context');
  const viewport = element(doc, 'div', { className: 'wb-workspace-viewport' });
  root.append(viewport);
  const childHost = new ModuleHost({
    container: viewport,
    document: doc,
    onError: (error) => context.reportError?.(error),
  });
  let currentId = null;
  let generation = 0;
  let disposed = false;

  async function sync(snapshot = store.getSnapshot()) {
    if (disposed) return;
    const definition = viewFor(snapshot);
    if (definition.id === currentId) return;
    generation += 1;
    const mine = generation;
    currentId = definition.id;
    await childHost.unmount('view');
    if (disposed || mine !== generation) return;
    await childHost.mount('view', definition, {
      ...context,
      viewId: definition.id,
      reportError: (error) => context.reportError?.(error),
      taskAdapters: context.taskAdapters || [],
    });
  }

  const unsubscribe = store.subscribe((snapshot) => {
    sync(snapshot).catch((error) => context.reportError?.(error));
  });
  await sync();
  let cleaned = false;
  const cleanup = async () => {
    if (cleaned) return;
    cleaned = true;
    disposed = true;
    generation += 1;
    unsubscribe();
    await childHost.dispose();
    viewport.remove();
  };
  context.registerCleanup?.(cleanup);
  return {
    refresh: () => childHost.refresh('view'),
    unmount: cleanup,
  };
}
