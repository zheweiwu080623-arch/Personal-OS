export const PROJECT_KINDS = Object.freeze([
  'research_project',
  'learning_project',
  'engineering_project',
]);

/**
 * Front-end navigation roots. These are a lightweight union over owner-native
 * entities; they do not replace each owner's canonical kind or storage model.
 */
export const PROJECT_ROOT_KINDS = Object.freeze([
  'research_project',
  'course',
  'learning_project',
  'code_repository',
  'video_project',
  'document_collection',
  'engineering_project',
]);

export const PROJECT_ROOT_DOMAIN = Object.freeze({
  research_project: 'research',
  course: 'learning',
  learning_project: 'learning',
  code_repository: 'code',
  engineering_project: 'code',
  video_project: 'video',
  document_collection: 'documents',
});

/**
 * Typed refs supported by the workspace read contract. The two legacy project
 * kinds stay listed because existing bridge payloads and workspace-context v2
 * records still use them.
 */
export const ENTITY_KINDS = Object.freeze([
  'course',
  'learning_unit',
  'learning_topic',
  'learning_objective',
  'assignment',
  'research_project',
  'research_stage',
  'code_repository',
  'code_milestone',
  'code_feature',
  'video_project',
  'video_stage',
  'document_collection',
  'document_item',
  'workflow_definition',
  'workflow_run',
  'task',
  'artifact',
  'calendar_event',
  'learning_project',
  'engineering_project',
]);

export const READ_ONLY_REF_KINDS = Object.freeze([
  'calendar_event',
]);

export const RELATION_TYPES = Object.freeze([
  'belongs_to',
  'derived_from',
  'blocks',
  'depends_on',
  'references',
]);

export const RELATION_CONFIDENCES = Object.freeze([
  'authoritative',
  'explicit_mapping',
  'unresolved',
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

function makeKnownRef(kind, id, label) {
  if (kind === 'task') return taskRef(id, label);
  return ENTITY_KINDS.includes(kind) ? makeRef(kind, id, label) : null;
}

export function entityRef(kind, id, label) {
  const cleanKind = String(kind ?? '').trim().slice(0, 80);
  return cleanKind ? makeRef(cleanKind, id, label) : null;
}

export function projectRef(kind, id, label) {
  return PROJECT_KINDS.includes(kind) ? makeRef(kind, id, label) : null;
}

export function projectRootRef(kind, id, label) {
  return PROJECT_ROOT_KINDS.includes(kind) ? makeRef(kind, id, label) : null;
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

/**
 * Parse a typed object or the canonical `kind:id` string. A bare legacy ID is
 * accepted only when the caller supplies an explicit kind/domain hint.
 */
export function parseEntityRef(value, { kind = '', domain = '', label = '' } = {}) {
  if (value && typeof value === 'object' && !Array.isArray(value)) {
    return makeKnownRef(String(value.kind || '').trim(), value.id, value.label || label);
  }
  if (typeof value !== 'string') return null;
  const text = value.trim();
  if (!text) return null;
  const separator = text.indexOf(':');
  if (separator > 0) {
    const embeddedKind = text.slice(0, separator).trim();
    const id = text.slice(separator + 1).trim();
    if (ENTITY_KINDS.includes(embeddedKind) && id) {
      return makeKnownRef(embeddedKind, id, label);
    }
  }
  let hintedKind = String(kind || '').trim();
  if (!hintedKind && domain) {
    hintedKind = PROJECT_KIND_BY_DOMAIN[String(domain).toLowerCase()] || '';
  }
  return hintedKind ? makeKnownRef(hintedKind, text, label) : null;
}

export function parseProjectRootRef(value, label = '') {
  const parsed = typeof value === 'object' && value && !Array.isArray(value)
    ? projectRootRef(String(value.kind || '').trim(), value.id, value.label || label)
    : parseEntityRef(value, { label });
  return parsed && PROJECT_ROOT_KINDS.includes(parsed.kind) ? parsed : null;
}

export function isProjectRootRef(value) {
  return Boolean(parseProjectRootRef(value));
}

export function formatEntityRef(value) {
  const ref = parseEntityRef(value);
  return ref ? `${ref.kind}:${ref.id}` : null;
}

export function isSameEntityRef(left, right) {
  const a = parseEntityRef(left);
  const b = parseEntityRef(right);
  return Boolean(a && b && a.kind === b.kind && a.id === b.id);
}

export function isReadOnlyEntityRef(value) {
  const ref = parseEntityRef(value);
  return Boolean(ref && READ_ONLY_REF_KINDS.includes(ref.kind));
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
  const canonical = typeof value === 'string' ? parseEntityRef(value, { label }) : null;
  if (canonical && PROJECT_KINDS.includes(canonical.kind)) {
    return { ref: canonical, warning: null };
  }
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
