import {
  artifactRef,
  projectRootRef,
  taskRef,
  workflowRunRef,
} from './refs.js';

export const CONTEXT_SCHEMA = 'personal-os.workspace-context.v2';
export const CONTEXT_VIEWS = Object.freeze([
  'home', 'projects', 'tasks', 'inbox', 'task-workbench',
]);
export const SIDE_PANEL_TYPES = Object.freeze(['workflow', 'activity', 'artifact', 'none']);

function strings(value) {
  return [...new Set((Array.isArray(value) ? value : [])
    .map((item) => String(item ?? '').trim())
    .filter(Boolean))];
}

function cleanFilters(input) {
  const source = input && typeof input === 'object' ? input : {};
  const out = {};
  for (const key of ['task_status', 'domain', 'priority']) {
    const values = strings(source[key]);
    if (values.length) out[key] = values;
  }
  if (source.query) out.query = String(source.query).slice(0, 500);
  if (source.saved_view) out.saved_view = String(source.saved_view).slice(0, 100);
  return out;
}

export function normalizeWorkspaceContext(input = {}, { now = () => new Date() } = {}) {
  const source = input && typeof input === 'object' ? input : {};
  const domain = source.domain ? String(source.domain).slice(0, 80) : null;
  const selected = source.side_panel && typeof source.side_panel === 'object'
    ? source.side_panel
    : {};
  const panelType = SIDE_PANEL_TYPES.includes(selected.type) ? selected.type : 'workflow';
  return {
    schema: CONTEXT_SCHEMA,
    domain,
    project_ref: projectRootRef(source.project_ref?.kind, source.project_ref?.id, source.project_ref?.label),
    task_ref: taskRef(source.task_ref?.id, source.task_ref?.label),
    workflow_run_ref: workflowRunRef(source.workflow_run_ref?.id, source.workflow_run_ref?.label),
    artifact_ref: artifactRef(source.artifact_ref?.id, source.artifact_ref?.label),
    view: CONTEXT_VIEWS.includes(source.view) ? source.view : 'projects',
    filters: cleanFilters(source.filters),
    side_panel: {
      type: panelType,
      selected_run_ref: workflowRunRef(
        selected.selected_run_ref?.id,
        selected.selected_run_ref?.label,
      ),
    },
    return_to: String(source.return_to || '').slice(0, 2000),
    updated_at: source.updated_at || now().toISOString(),
  };
}

export function mergeWorkspaceContext(current, patch = {}, { now = () => new Date() } = {}) {
  const next = { ...current, ...patch };
  if (Object.prototype.hasOwnProperty.call(patch, 'filters')) {
    next.filters = { ...(current.filters || {}), ...(patch.filters || {}) };
  }
  if (Object.prototype.hasOwnProperty.call(patch, 'side_panel')) {
    next.side_panel = { ...(current.side_panel || {}), ...(patch.side_panel || {}) };
  }
  return normalizeWorkspaceContext(next, { now });
}

export function publicContext(context) {
  return structuredClone(normalizeWorkspaceContext(context, { now: () => ({ toISOString: () => context.updated_at || '' }) }));
}
