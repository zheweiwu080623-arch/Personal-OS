import {
  artifactRef,
  projectRootRef,
  taskRef,
  workflowRunRef,
} from './refs.js';
import { normalizeWorkspaceContext } from './context.js';

function encodeRef(ref) {
  if (!ref) return '';
  return `${encodeURIComponent(ref.kind)}:${encodeURIComponent(ref.id)}`;
}

function decodeRef(value, factory) {
  const text = String(value || '');
  const split = text.indexOf(':');
  if (split < 1) return null;
  let kind = '';
  let id = '';
  try {
    kind = decodeURIComponent(text.slice(0, split));
    id = decodeURIComponent(text.slice(split + 1));
  } catch {
    return null;
  }
  return factory(kind, id);
}

function splitRoute(hash) {
  const raw = String(hash || '').replace(/^#/, '') || '/projects';
  const [path, query = ''] = raw.split('?', 2);
  return { path: path.startsWith('/') ? path : `/${path}`, params: new URLSearchParams(query) };
}

function appendFilters(params, context) {
  if (context.domain) params.set('domain', context.domain);
  const filters = context.filters || {};
  for (const key of ['task_status', 'domain', 'priority']) {
    if (filters[key]?.length) params.set(key === 'domain' ? 'filter_domain' : key, filters[key].join(','));
  }
  if (filters.query) params.set('q', filters.query);
  if (filters.saved_view) params.set('saved_view', filters.saved_view);
  if (context.workflow_run_ref) params.set('run', encodeRef(context.workflow_run_ref));
  if (context.artifact_ref) params.set('artifact', encodeRef(context.artifact_ref));
  if (context.side_panel?.type && context.side_panel.type !== 'workflow') {
    params.set('panel', context.side_panel.type);
  }
  if (context.side_panel?.selected_run_ref) params.set('selected_run', encodeRef(context.side_panel.selected_run_ref));
  if (context.return_to) params.set('return_to', context.return_to);
}

export function encodeRoute(input = {}) {
  const context = normalizeWorkspaceContext(input);
  let path = '/projects';
  if (context.view === 'home') {
    path = '/home';
  } else if (context.view === 'inbox') {
    path = '/inbox';
  } else if (context.view === 'projects') {
    if (context.project_ref) {
      path = `/projects/${encodeRef(context.project_ref)}`;
      if (context.task_ref) path += `/tasks/${encodeURIComponent(context.task_ref.id)}`;
    } else {
      path = '/projects';
    }
  } else if (context.view === 'tasks' || context.view === 'task-workbench') {
    if (context.task_ref) {
      path = context.project_ref
        ? `/projects/${encodeRef(context.project_ref)}/tasks/${encodeURIComponent(context.task_ref.id)}`
        : `/tasks/${encodeURIComponent(context.task_ref.id)}`;
    } else {
      path = '/tasks';
    }
  }
  const params = new URLSearchParams();
  appendFilters(params, context);
  const query = params.toString();
  return `#${path}${query ? `?${query}` : ''}`;
}

function fromLegacy(text, params) {
  const read = (key) => {
    const id = params.get(key);
    if (!id) return null;
    return { kind: params.get(`${key}_kind`) || '', id, label: params.get(`${key}_label`) || undefined };
  };
  let filters = {};
  try {
    filters = JSON.parse(params.get('filters') || '{}') || {};
  } catch {
    filters = {};
  }
  const view = params.get('view') || 'home';
  return normalizeWorkspaceContext({
    domain: params.get('domain') || null,
    project_ref: read('project_ref'),
    task_ref: read('task_ref'),
    workflow_run_ref: read('workflow_run_ref'),
    artifact_ref: read('artifact_ref'),
    view: ['home', 'projects', 'tasks', 'inbox', 'task-workbench'].includes(view) ? view : 'home',
    filters,
    return_to: params.get('return_to') || '',
  });
}

export function decodeRoute(hash = '') {
  const { path, params } = splitRoute(hash);
  if (path === '/workspace') {
    const context = fromLegacy(hash, params);
    return { context, migrated: true, legacy: true };
  }
  const segments = path.split('/').filter(Boolean).map((part) => {
    try { return decodeURIComponent(part); } catch { return ''; }
  });
  let context = normalizeWorkspaceContext({ view: 'projects' });
  if (segments[0] === 'home') {
    context = normalizeWorkspaceContext({ view: 'home' });
  } else if (segments[0] === 'projects') {
    context = normalizeWorkspaceContext({ view: 'projects' });
    if (segments[1]) context = { ...context, project_ref: decodeRef(segments[1], (kind, id) => projectRootRef(kind, id)) };
    if (segments[2] === 'tasks' && segments[3]) {
      context = { ...context, task_ref: taskRef(segments[3]), view: segments[3] ? 'task-workbench' : 'projects' };
    }
  } else if (segments[0] === 'tasks') {
    context = normalizeWorkspaceContext({
      view: segments[1] ? 'task-workbench' : 'tasks',
      task_ref: segments[1] ? { kind: 'task', id: segments[1] } : null,
    });
  } else if (segments[0] === 'inbox') {
    context = normalizeWorkspaceContext({ view: 'inbox' });
  } else if (segments[0] === 'workflows' && segments[1] === 'runs' && segments[2]) {
    context = normalizeWorkspaceContext({
      view: 'task-workbench',
      workflow_run_ref: { kind: 'workflow_run', id: segments[2] },
      side_panel: { type: 'workflow', selected_run_ref: { kind: 'workflow_run', id: segments[2] } },
    });
  }
  const filters = { ...context.filters };
  for (const key of ['task_status', 'priority']) {
    if (params.get(key)) filters[key] = params.get(key).split(',').filter(Boolean);
  }
  if (params.get('filter_domain')) filters.domain = params.get('filter_domain').split(',').filter(Boolean);
  if (params.get('q')) filters.query = params.get('q');
  if (params.get('saved_view')) filters.saved_view = params.get('saved_view');
  context = normalizeWorkspaceContext({
    ...context,
    domain: params.get('domain') || context.domain,
    filters,
    workflow_run_ref: params.get('run')
      ? decodeRef(params.get('run'), (kind, id) => kind === 'workflow_run' ? workflowRunRef(id) : null)
      : context.workflow_run_ref,
    artifact_ref: params.get('artifact')
      ? decodeRef(params.get('artifact'), (kind, id) => kind === 'artifact' ? artifactRef(id) : null)
      : context.artifact_ref,
    side_panel: {
      type: params.get('panel') || context.side_panel?.type || 'workflow',
      selected_run_ref: params.get('selected_run')
        ? decodeRef(params.get('selected_run'), (kind, id) => kind === 'workflow_run' ? workflowRunRef(id) : null)
        : context.side_panel?.selected_run_ref,
    },
    return_to: params.get('return_to') || context.return_to,
  });
  return { context, migrated: false, legacy: false };
}
