export const RESEARCH_TASK_KINDS = Object.freeze([
  'literature', 'question', 'protocol', 'experiment', 'memo',
]);

const COLLECTIONS = Object.freeze({
  literature: ['literature'],
  question: ['questions'],
  protocol: ['protocols'],
  experiment: ['runs'],
  memo: ['memos'],
});

const FIELD_ALLOWLIST = Object.freeze({
  literature: [
    'id', 'title', 'abstract', 'source_state', 'reading', 'notes', 'publication_status',
    'venue', 'doi', 'arxiv_id', 'url', 'status', 'updated_at', 'created_at',
  ],
  question: [
    'id', 'text', 'background', 'motivation', 'status', 'candidate_gap',
    'expected_contribution', 'importance', 'feasibility', 'version', 'updated_at', 'created_at',
  ],
  protocol: [
    'id', 'objective', 'status', 'version', 'dataset_ref', 'dataset_version', 'split',
    'baselines', 'proposed_methods', 'control_variables', 'updated_at', 'created_at',
  ],
  experiment: [
    'id', 'run_id', 'label', 'status', 'result_status', 'result_summary', 'metrics',
    'configuration', 'created_at', 'started_at', 'finished_at', 'updated_at',
  ],
  memo: [
    'id', 'memo_id', 'title', 'memo_type', 'status', 'version', 'markdown', 'excerpt',
    'generated_at', 'created_at', 'updated_at',
  ],
});

function researchState(payload) {
  if (Array.isArray(payload)) {
    return payload.find((row) => row?.id === 'current') || payload[0] || null;
  }
  return payload && typeof payload === 'object' ? payload : null;
}

function kindName(value) {
  return String(value || '')
    .trim()
    .toLowerCase()
    .replace(/^research_/, '')
    .replace(/^uos_/, '');
}

export function researchTaskKind(task) {
  const kind = kindName(task?.task_kind);
  return RESEARCH_TASK_KINDS.includes(kind) ? kind : null;
}

function explicitTarget(task) {
  const candidates = [
    task?.metadata?.target_ref,
    task?.metadata?.research_ref,
    task?.source_ref?.target_ref,
    task?.source_ref?.research_record_ref,
  ];
  return candidates.find((value) => (
    value && typeof value === 'object'
    && String(value.id || '').trim()
    && RESEARCH_TASK_KINDS.includes(kindName(value.kind))
  )) || null;
}

function bounded(value, depth = 0) {
  if (depth > 5) return '[bounded]';
  if (typeof value === 'string') return value.slice(0, 4000);
  if (Array.isArray(value)) return value.slice(0, 50).map((item) => bounded(item, depth + 1));
  if (value && typeof value === 'object') {
    const out = {};
    for (const [key, item] of Object.entries(value).slice(0, 80)) {
      if (/token|secret|password|credential|authorization/i.test(key)) continue;
      out[key] = bounded(item, depth + 1);
    }
    return out;
  }
  return value;
}

function recordSummary(kind, record) {
  const summary = {};
  for (const key of FIELD_ALLOWLIST[kind] || []) {
    if (Object.prototype.hasOwnProperty.call(record, key)) summary[key] = bounded(record[key]);
  }
  return summary;
}

function normalizeEvidence(values, defaultKind = 'research_evidence') {
  const out = [];
  for (const value of Array.isArray(values) ? values : []) {
    if (value && typeof value === 'object') {
      const id = String(value.id || value.ref || value.run_id || '').trim();
      if (id) out.push({ ...bounded(value), kind: String(value.kind || defaultKind), id });
    } else if (String(value || '').trim()) {
      out.push({ kind: defaultKind, id: String(value).trim().slice(0, 240) });
    }
  }
  return out;
}

/**
 * Resolve domain content only from an explicit target reference or an owner
 * record carrying the exact task_id. Project identity alone is never enough.
 */
export function buildResearchTaskContent(task, sourcePayload) {
  const kind = researchTaskKind(task);
  if (!kind) {
    return {
      domain: 'research',
      type: String(task?.task_kind || 'research'),
      available: false,
      boundary: 'unavailable',
      record: null,
      evidence_refs: normalizeEvidence(task?.evidence_refs),
      link_state: 'unbound',
      reason: 'unsupported_research_task_kind',
    };
  }
  const state = researchState(sourcePayload);
  const rawTarget = explicitTarget(task);
  const target = rawTarget && kindName(rawTarget.kind) === kind ? rawTarget : null;
  const targetKind = kind;
  const collections = COLLECTIONS[targetKind] || [];
  let record = null;
  let linkState = 'unbound';
  for (const collection of collections) {
    const rows = Array.isArray(state?.[collection]) ? state[collection] : [];
    if (target) {
      record = rows.find((row) => String(row?.id || row?.run_id || '') === String(target.id)) || null;
      if (record) {
        linkState = 'explicit_target_ref';
        break;
      }
    }
    record = rows.find((row) => String(row?.task_id || '') === task.task_id) || null;
    if (record) {
      linkState = 'record_task_ref';
      break;
    }
  }
  const recordId = record ? String(record.id || record.run_id || task.metadata?.[`${targetKind}_id`] || '') : null;
  const recordEvidence = record ? normalizeEvidence(record.evidence_refs, 'research_evidence') : [];
  const evidenceRefs = [
    ...normalizeEvidence(task.evidence_refs),
    ...(target && record ? [{ kind: `research_${targetKind}`, id: String(target.id), label: recordSummary(targetKind, record).title || record.objective || record.text }] : []),
    ...recordEvidence,
  ];
  const uniqueEvidence = [];
  const seen = new Set();
  for (const ref of evidenceRefs) {
    const key = `${ref.kind}:${ref.id}`;
    if (seen.has(key)) continue;
    seen.add(key);
    uniqueEvidence.push(ref);
  }
  return {
    domain: 'research',
    type: targetKind,
    available: Boolean(record),
    boundary: record ? 'read_only' : 'unavailable',
    link_state: linkState,
    record_id: recordId,
    record: record ? recordSummary(targetKind, record) : null,
    evidence_refs: uniqueEvidence,
    reason: record ? null : (target ? 'explicit_research_record_not_found' : 'no_explicit_research_record_binding'),
  };
}
