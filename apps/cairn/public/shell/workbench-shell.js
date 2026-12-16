import { renderPrimaryNavigation } from './primary-navigation.js';

const LABELS = Object.freeze({
  home: 'Home',
  projects: 'Projects',
  tasks: 'Tasks',
  'task-workbench': 'Tasks',
  inbox: 'Inbox',
});

function breadcrumbItems(snapshot) {
  const items = [LABELS[snapshot.view === 'task-workbench' ? 'tasks' : snapshot.view] || 'Home'];
  if (snapshot.project_ref) {
    items.push(snapshot.project_ref.label || `${snapshot.project_ref.kind}:${snapshot.project_ref.id}`);
  }
  if (snapshot.task_ref) items.push(snapshot.task_ref.label || snapshot.task_ref.id);
  return items;
}

/**
 * Persistent navigation frame. Modules are mounted by ModuleHost into
 * `content`; this object owns no Project/Task data.
 */
export class WorkbenchShell {
  constructor({ root, router, store, document: doc = root.ownerDocument } = {}) {
    if (!root || !router || !store) throw new TypeError('WorkbenchShell requires root, router and store');
    this.root = root;
    this.router = router;
    this.store = store;
    this.doc = doc;
    this.content = null;
    this.handle = null;
  }

  mount() {
    const doc = this.doc;
    this.root.replaceChildren();
    this.root.classList.add('workbench-shell');
    const header = doc.createElement('header');
    header.className = 'workbench-shell__header';
    const brand = doc.createElement('a');
    brand.href = '#/home';
    brand.textContent = 'Personal OS';
    brand.className = 'workbench-shell__brand';
    const navHost = doc.createElement('div');
    navHost.className = 'workbench-shell__nav';
    const domain = doc.createElement('select');
    domain.setAttribute('aria-label', 'Context domain');
    for (const [value, label] of [['', 'All domains'], ['research', 'Research'], ['learning', 'Learning']]) {
      const option = doc.createElement('option');
      option.value = value;
      option.textContent = label;
      domain.append(option);
    }
    header.append(brand, navHost, domain);
    const breadcrumbs = doc.createElement('div');
    breadcrumbs.className = 'workbench-shell__breadcrumbs';
    const content = doc.createElement('main');
    content.className = 'workbench-shell__content';
    this.root.append(header, breadcrumbs, content);
    const nav = renderPrimaryNavigation({ root: navHost, router: this.router, store: this.store, document: doc });
    const controller = new AbortController();
    domain.addEventListener('change', () => {
      // Domain is only a filter/view lens; refs stay attached to the shell.
      this.store.setDomain(domain.value || null);
    }, { signal: controller.signal });
    const sync = (snapshot) => {
      domain.value = snapshot.domain || '';
      breadcrumbs.replaceChildren();
      breadcrumbItems(snapshot).forEach((label, index) => {
        if (index) breadcrumbs.append(' / ');
        breadcrumbs.append(label);
      });
      this.root.dataset.view = snapshot.view;
    };
    sync(this.store.getSnapshot());
    const unsubscribe = this.store.subscribe(sync);
    this.content = content;
    this.handle = {
      content,
      unmount: () => {
        controller.abort();
        unsubscribe();
        nav.unmount();
        this.root.replaceChildren();
        this.content = null;
        this.handle = null;
      },
    };
    return this.handle;
  }
}
