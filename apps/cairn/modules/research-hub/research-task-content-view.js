import { badge, element } from '../workspace-hub/dom.js';

const LABELS = Object.freeze({
  abstract: 'Abstract',
  background: 'Background',
  motivation: 'Motivation',
  candidate_gap: 'Candidate gap',
  expected_contribution: 'Expected contribution',
  objective: 'Objective',
  dataset_ref: 'Dataset reference',
  dataset_version: 'Dataset version',
  split: 'Split',
  baselines: 'Baselines',
  proposed_methods: 'Proposed methods',
  notes: 'Reading notes',
  reading: 'Reading state',
  status: 'Status',
  result_status: 'Result status',
  result_summary: 'Result summary',
  metrics: 'Metrics',
  configuration: 'Configuration',
  memo_type: 'Memo type',
  excerpt: 'Excerpt',
  markdown: 'Memo content',
});

function displayValue(value) {
  if (value === null || value === undefined || value === '') return '';
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  return JSON.stringify(value, null, 2);
}

export function renderResearchTaskContent(root, content, { signal } = {}) {
  const doc = root.ownerDocument;
  const article = element(doc, 'article', {
    className: 'wb-domain-content wb-domain-content--research',
    dataset: {
      domain: 'research',
      researchType: content?.type || 'research',
      boundary: content?.boundary || 'unavailable',
      linkState: content?.link_state || 'unbound',
    },
  });
  article.append(
    element(doc, 'p', {
      className: 'wb-eyebrow',
      text: `Research · ${content?.type || 'task'} · ${content?.link_state || 'unbound'}`,
    }),
  );
  if (!content?.available || !content.record) {
    article.append(
      element(doc, 'h4', { text: 'Research detail is not bound' }),
      element(doc, 'p', {
        text: content?.reason === 'explicit_research_record_not_found'
          ? 'The explicit Research record reference was not found in the owner state.'
          : 'No Research record is explicitly linked to this Task. Matching only the Project is deliberately not treated as a Task relationship.',
      }),
    );
    root.replaceChildren(article);
    return { unmount: () => root.replaceChildren() };
  }
  const record = content.record;
  const heading = record.title || record.objective || record.text || content.record_id || 'Research record';
  article.append(
    element(doc, 'h4', { text: heading }),
    element(doc, 'div', { className: 'wb-inline-actions' }),
  );
  const badges = article.children.at(-1);
  badges.append(badge(doc, content.record_id || 'record', 'source'));
  for (const value of [record.status, record.source_state, record.result_status, record.reading?.status]) {
    if (value) badges.append(badge(doc, value, 'domain'));
  }
  const fields = element(doc, 'dl', { className: 'wb-research-fields' });
  for (const [key, label] of Object.entries(LABELS)) {
    if (['title', 'objective', 'text', 'id', 'run_id', 'memo_id'].includes(key)) continue;
    const text = displayValue(record[key]);
    if (!text) continue;
    fields.append(element(doc, 'dt', { text: label }), element(doc, 'dd', { text }));
  }
  article.append(fields);
  const evidence = content.evidence_refs || [];
  article.append(element(doc, 'h5', { text: `Explicit evidence references · ${evidence.length}` }));
  if (!evidence.length) {
    article.append(element(doc, 'p', { className: 'wb-help', text: 'No explicit evidence reference is attached.' }));
  } else {
    const list = element(doc, 'ul', { className: 'wb-evidence-list' });
    for (const ref of evidence) {
      list.append(element(doc, 'li', { text: `${ref.kind || 'evidence'}:${ref.id}${ref.label ? ` · ${ref.label}` : ''}` }));
    }
    article.append(list);
  }
  root.replaceChildren(article);
  signal?.addEventListener('abort', () => root.replaceChildren(), { once: true });
  return { unmount: () => root.replaceChildren() };
}
