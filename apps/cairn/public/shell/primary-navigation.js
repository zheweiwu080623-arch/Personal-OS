export const PRIMARY_NAVIGATION = Object.freeze([
  { view: 'projects', label: 'Projects' },
  { view: 'home', label: 'Home' },
  { view: 'inbox', label: 'Inbox' },
  { view: 'tasks', label: 'All Tasks', auxiliary: true },
]);

function activeView(snapshot) {
  return snapshot.view === 'task-workbench' ? 'tasks' : snapshot.view;
}

export function renderPrimaryNavigation({ root, router, store, document: doc = root.ownerDocument }) {
  const controller = new AbortController();
  const buttons = new Map();
  const nav = doc.createElement('nav');
  nav.setAttribute('aria-label', 'Primary navigation');
  for (const item of PRIMARY_NAVIGATION) {
    const button = doc.createElement('button');
    button.type = 'button';
    button.textContent = item.label;
    button.dataset.view = item.view;
    button.dataset.priority = item.auxiliary ? 'auxiliary' : 'primary';
    if (item.auxiliary) button.classList.add('is-auxiliary');
    button.addEventListener('click', () => {
      const patch = { view: item.view };
      if (item.view === 'projects') {
        patch.task_ref = null;
        patch.workflow_run_ref = null;
        patch.artifact_ref = null;
        patch.side_panel = { type: 'workflow', selected_run_ref: null };
      } else if (item.view !== 'projects') {
        patch.project_ref = null;
        patch.task_ref = null;
        patch.workflow_run_ref = null;
        patch.artifact_ref = null;
        patch.side_panel = { type: 'workflow', selected_run_ref: null };
      }
      return router.navigate(patch);
    }, {
      signal: controller.signal,
    });
    buttons.set(item.view, button);
    nav.append(button);
  }
  root.replaceChildren(nav);
  const sync = (snapshot) => {
    const active = activeView(snapshot);
    for (const [view, button] of buttons) {
      const selected = view === active;
      button.classList.toggle('is-active', selected);
      if (selected) button.setAttribute('aria-current', 'page');
      else button.removeAttribute('aria-current');
    }
  };
  sync(store.getSnapshot());
  const stop = store.subscribe(sync);
  return {
    root: nav,
    unmount() {
      controller.abort();
      stop();
      root.replaceChildren();
    },
  };
}
