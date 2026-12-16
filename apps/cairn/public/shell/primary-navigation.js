export const PRIMARY_NAVIGATION = Object.freeze([
  { view: 'home', label: 'Home' },
  { view: 'projects', label: 'Projects' },
  { view: 'tasks', label: 'Tasks' },
  { view: 'inbox', label: 'Inbox' },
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
    button.addEventListener('click', () => router.navigate({ view: item.view }), {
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
