import { badge, element } from '../workspace-hub/dom.js';

function timeRange(block) {
  const start = block.start_time ? new Date(block.start_time) : null;
  const end = block.end_time ? new Date(block.end_time) : null;
  if (!start || !end || Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) {
    return `${block.start_time || 'unknown start'} — ${block.end_time || 'unknown end'}`;
  }
  return `${start.toLocaleString()} — ${end.toLocaleTimeString()}`;
}

export function renderLearningTaskContent(root, content, { task, signal } = {}) {
  const doc = root.ownerDocument;
  const article = element(doc, 'article', {
    className: 'wb-domain-content wb-domain-content--learning',
    dataset: {
      domain: 'learning',
      boundary: content?.boundary || 'unavailable',
      evidenceScope: content?.evidence_scope || '',
    },
  });
  article.append(
    element(doc, 'p', { className: 'wb-eyebrow', text: `Learning · ${content?.task_kind || task?.task_kind || 'task'}` }),
    element(doc, 'h4', { text: task?.title || 'Learning Task' }),
  );
  const axes = element(doc, 'div', { className: 'wb-inline-actions' });
  axes.append(badge(doc, content?.boundary || 'unavailable', 'source'));
  if (content?.course_ref) axes.append(badge(doc, content.course_ref, 'domain'));
  article.append(axes);
  if (content?.stale_audit) {
    article.append(element(doc, 'p', {
      className: 'wb-message wb-message--warning',
      text: `Rollback/Stale: ${content.stale_audit.reason}. Old Artifact and Receipt audit records are retained and cannot be accepted.`,
    }));
  }

  article.append(element(doc, 'h5', { text: `Prerequisites · ${content?.prerequisites?.length || 0}` }));
  if (!content?.prerequisites?.length) {
    article.append(element(doc, 'p', { className: 'wb-empty-inline', text: 'No prerequisite reference is recorded on this Task.' }));
  } else {
    const list = element(doc, 'ul', { className: 'wb-detail-list' });
    for (const item of content.prerequisites) list.append(element(doc, 'li', { text: String(item) }));
    article.append(list);
  }

  article.append(element(doc, 'h5', { text: `Segmented study blocks · ${content?.blocks?.length || 0}` }));
  if (!content?.blocks?.length) {
    article.append(element(doc, 'p', { className: 'wb-empty-inline', text: 'No study block is linked to this Task.' }));
  } else {
    const list = element(doc, 'ol', { className: 'wb-segment-list' });
    for (const block of content.blocks) {
      const item = element(doc, 'li', { dataset: { blockId: block.block_id || '', segment: block.segment } });
      item.append(
        element(doc, 'strong', { text: `Segment ${block.segment}` }),
        element(doc, 'span', { text: ` · ${timeRange(block)} · ${block.status}` }),
        ...(block.is_human_locked ? [badge(doc, 'human locked', 'domain')] : []),
      );
      list.append(item);
    }
    article.append(list);
  }

  article.append(element(doc, 'h5', { text: `Preparation Artifacts · ${content?.artifacts?.length || 0}` }));
  if (!content?.artifacts?.length) {
    article.append(element(doc, 'p', { className: 'wb-empty-inline', text: 'No preparation Artifact is linked to this Task.' }));
  }
  for (const artifact of content?.artifacts || []) {
    const card = element(doc, 'div', {
      className: 'wb-learning-artifact',
      dataset: { artifactId: artifact.artifact_id, stale: artifact.stale ? 'true' : 'false' },
    });
    card.append(
      element(doc, 'strong', { text: artifact.artifact_id }),
      badge(doc, artifact.stale ? 'stale' : 'prepared', 'artifact'),
      element(doc, 'p', { text: `ChangeSet ${artifact.changeset_id || 'not recorded'} · checksum ${artifact.checksum ? `${artifact.checksum.slice(0, 16)}…` : 'not recorded'}` }),
      element(doc, 'p', {
        className: 'wb-help',
        text: 'Preparation only. This Artifact is not Assessment Evidence and does not grant mastery.',
      }),
    );
    article.append(card);
  }

  article.append(element(doc, 'h5', { text: `Preparation receipts · ${content?.receipts?.length || 0}` }));
  if (!content?.receipts?.length) {
    article.append(element(doc, 'p', { className: 'wb-empty-inline', text: 'No preparation receipt is linked to this Task.' }));
  }
  for (const receipt of content?.receipts || []) {
    const row = element(doc, 'p', {
      className: 'wb-learning-receipt',
      text: `${receipt.receipt_id} · execution ${receipt.execution_status} · verification ${receipt.verification_status} · acceptance ${receipt.acceptance_status}${receipt.stale ? ' · STALE' : ''}`,
    });
    article.append(row);
  }

  article.append(element(doc, 'h5', { text: 'Read-only reference' }));
  if (!content?.references?.length) {
    article.append(element(doc, 'p', { className: 'wb-empty-inline', text: 'No static Learning guide reference is attached.' }));
  } else {
    const list = element(doc, 'ul', { className: 'wb-guide-references' });
    for (const reference of content.references) {
      const item = element(doc, 'li', { dataset: { readOnly: 'true' } });
      item.append(
        element(doc, 'strong', { text: reference.label || reference.ref }),
        badge(doc, 'read-only reference', 'source'),
        element(doc, 'span', { text: ` · ${reference.ref}` }),
      );
      list.append(item);
    }
    article.append(list, element(doc, 'p', {
      className: 'wb-help',
      text: 'Static guides are isolated reference material. They are not Task Evidence, receipt state or an editable Learning record.',
    }));
  }
  root.replaceChildren(article);
  signal?.addEventListener('abort', () => root.replaceChildren(), { once: true });
  return { unmount: () => root.replaceChildren() };
}
