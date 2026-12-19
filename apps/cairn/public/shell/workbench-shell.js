import { renderPrimaryNavigation } from './primary-navigation.js';
import { normalizeCatalogDomain } from '../platform/project-catalog.js';
import { PROJECT_ROOT_DOMAIN } from '../platform/refs.js';

const LABELS = Object.freeze({
  home: 'Home',
  projects: 'Projects',
  tasks: 'All Tasks',
  'task-workbench': 'Task Workspace',
  inbox: 'Inbox',
});

function breadcrumbItems(snapshot) {
  const items = snapshot.view === 'home'
    ? ['Home']
    : snapshot.view === 'inbox'
      ? ['Inbox']
      : snapshot.view === 'tasks'
        ? ['All Tasks']
        : ['Projects'];
  if (snapshot.view === 'projects' && !snapshot.project_ref) items.push('All Projects');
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
    brand.href = '#/projects';
    brand.textContent = 'Personal OS';
    brand.className = 'workbench-shell__brand';
    const navHost = doc.createElement('div');
    navHost.className = 'workbench-shell__nav';
    const domain = doc.createElement('select');
    domain.setAttribute('aria-label', 'Context domain');
    for (const [value, label] of [
      ['', 'All domains'],
      ['research', 'Research'],
      ['learning', 'Learning'],
      ['code', 'Code'],
      ['video', 'Video'],
      ['documents', 'Documents'],
    ]) {
      const option = doc.createElement('option');
      option.value = value;
      option.textContent = label;
      domain.append(option);
    }
    const calendar = doc.createElement('a');
    calendar.className = 'workbench-shell__calendar';
    calendar.href = '/index.html?classic=1&tab=calendar';
    calendar.textContent = 'Calendar';
    header.append(brand, navHost, domain, calendar);
    const breadcrumbs = doc.createElement('div');
    breadcrumbs.className = 'workbench-shell__breadcrumbs';
    const content = doc.createElement('main');
    content.className = 'workbench-shell__content';
    this.root.append(header, breadcrumbs, content);
    const nav = renderPrimaryNavigation({ root: navHost, router: this.router, store: this.store, document: doc });
    const controller = new AbortController();
    domain.addEventListener('change', () => {
      const nextDomain = normalizeCatalogDomain(domain.value);
      const normalized = nextDomain && nextDomain !== 'unknown' ? nextDomain : null;
      const snapshot = this.store.getSnapshot();
      if (snapshot.view === 'projects' && !snapshot.task_ref) {
        const projectDomain = snapshot.project_ref
          ? PROJECT_ROOT_DOMAIN[snapshot.project_ref.kind] || null
          : null;
        const keepProject = Boolean(snapshot.project_ref && (!normalized || projectDomain === normalized));
        this.router.navigate({
          view: 'projects',
          domain: normalized,
          ...(keepProject ? {} : {
            project_ref: null,
            workflow_run_ref: null,
            artifact_ref: null,
            side_panel: { selected_run_ref: null },
          }),
        });
      } else {
        // On a Task, changing the lens keeps its ProjectRef, TaskRef and canvas.
        this.router.navigate({ domain: normalized });
      }
    }, { signal: controller.signal });
    const sync = (snapshot) => {
      const normalized = normalizeCatalogDomain(snapshot.domain);
      domain.value = normalized && normalized !== 'unknown' ? normalized : '';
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
