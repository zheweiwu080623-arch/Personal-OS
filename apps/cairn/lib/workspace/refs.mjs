export const PROJECT_KINDS = Object.freeze([
  'research_project',
  'learning_project',
  'engineering_project',
]);

export const PROJECT_KIND_BY_DOMAIN = Object.freeze({
  research: 'research_project',
  learning: 'learning_project',
  engineering: 'engineering_project',
});

const ID_RE = /^[A-Za-z0-9_.:-]{1,160}$/;
const TASK_ID_RE = /^task_[A-Za-z0-9_]{6,96}$/;

function cleanId(value) {
  const id = String(value ?? '').trim();
  return ID_RE.test(id) ? id : '';
}

function cleanLabel(value) {
  const label = String(value ?? '').replace(/\s+/g, ' ').trim().slice(0, 300);
  return label || undefined;
}

function makeRef(kind, id, label) {
  const clean = cleanId(id);
  if (!clean) return null;
  const ref = { kind, id: clean };
  const text = cleanLabel(label);
  if (text) ref.label = text;
  return ref;
}

export function entityRef(kind, id, label) {
  const cleanKind = String(kind ?? '').trim().slice(0, 80);
  return cleanKind ? makeRef(cleanKind, id, label) : null;
}

export function projectRef(kind, id, label) {
  return PROJECT_KINDS.includes(kind) ? makeRef(kind, id, label) : null;
}

export function taskRef(id, label) {
  const clean = String(id ?? '').trim();
  return TASK_ID_RE.test(clean) ? makeRef('task', clean, label) : null;
}

export function workflowRunRef(id, label) {
  return makeRef('workflow_run', id, label);
}

export function artifactRef(id, label) {
  return makeRef('artifact', id, label);
}

export function sameRef(left, right) {
  return Boolean(
    left && right
    && String(left.kind || '') === String(right.kind || '')
    && String(left.id || '') === String(right.id || ''),
  );
}

export function typedProjectRef(value, label) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null;
  return projectRef(String(value.kind || ''), value.id, value.label || label);
}

/**
 * Resolve a legacy string only when the source adapter already knows its
 * domain. Prefixes and text similarity are deliberately not treated as proof.
 */
export function resolveProjectRef(value, { domain = '', label = '' } = {}) {
  const typed = typedProjectRef(value, label);
  if (typed) return { ref: typed, warning: null };
  if (typeof value === 'string' && value.trim()) {
    const kind = PROJECT_KIND_BY_DOMAIN[String(domain || '').toLowerCase()];
    const ref = kind ? projectRef(kind, value.trim(), label) : null;
    if (ref) return { ref, warning: null };
    return {
      ref: null,
      warning: {
        code: 'legacy_project_ref_untyped',
        source: String(domain || 'unknown'),
        status: 'partial',
        message: 'Legacy project_ref is retained as unassigned because its kind is not provable.',
      },
    };
  }
  return { ref: null, warning: null };
}
