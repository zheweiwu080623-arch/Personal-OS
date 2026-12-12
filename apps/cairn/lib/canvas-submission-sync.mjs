const COMPLETED_SUBMISSION_STATES = new Set(['submitted', 'graded', 'pending_review']);

function parsePayload(value) {
  if (!value) return {};
  if (typeof value === 'object') return value;
  try {
    return JSON.parse(String(value));
  } catch {
    return {};
  }
}

function completionLabel(state) {
  if (state === 'graded') return '已评分';
  if (state === 'pending_review') return '待批改（已提交）';
  return '已提交';
}

function isCanvasSource(value) {
  return /^canvas(?:@|$)/.test(String(value || ''));
}

/**
 * Canvas submission state is a source fact, not a title guess.
 *
 * Reconciliation is deliberately monotonic: submitted-like states may close the
 * stable-linked task, but `unsubmitted` never reopens a task that the user or an
 * earlier poll already closed. No task is created here; task creation/approval
 * stays on the existing connector pipeline.
 */
export function reconcileCanvasSubmissionTasks(store, items = [], opts = {}) {
  const result = {
    checked: 0,
    completed: 0,
    already_done: 0,
    unlinked: 0,
    skipped: 0,
    failed: 0,
    completed_task_ids: [],
  };
  if (!store || !Array.isArray(items) || !items.length) return result;

  const allTasks = typeof store.listTasks === 'function' ? store.listTasks() : [];
  const observedAt = opts.now instanceof Date ? opts.now : new Date();

  for (const item of items) {
    const source = String(item && item.source || 'canvas');
    const payload = parsePayload(item && item.payload);
    const state = String(payload.submit_state || '').trim();
    const externalId = String(item && item.external_id || '').trim();
    if (!item || item.kind !== 'task' || !isCanvasSource(source) || !externalId) {
      result.skipped += 1;
      continue;
    }
    if (!COMPLETED_SUBMISSION_STATES.has(state)) {
      result.skipped += 1;
      continue;
    }

    result.checked += 1;
    try {
      const link = typeof store.getConnectorTaskLink === 'function'
        ? store.getConnectorTaskLink(source, externalId)
        : null;
      let task = link && link.task_id && typeof store.getTask === 'function'
        ? store.getTask(link.task_id)
        : null;

      // Compatibility for tasks created before connector_task_links existed.
      // Only an exact source + title with no conflicting external link is safe.
      if (!task) {
        const taskSource = `connector:${source}`;
        const candidate = allTasks.find((row) => row.source === taskSource && row.title === item.title);
        const prior = candidate && typeof store.getTaskExternalLink === 'function'
          ? store.getTaskExternalLink(candidate.id)
          : null;
        if (candidate && (!prior || prior.external_id === externalId)) task = candidate;
      }
      if (!task) {
        result.unlinked += 1;
        continue;
      }

      if (!link && typeof store.linkConnectorTask === 'function') {
        store.linkConnectorTask(source, externalId, task.id);
      }
      if (task.status === 'done') {
        result.already_done += 1;
        continue;
      }

      const currentNotes = String(item.notes || task.notes || '').trim();
      const evidence = `Canvas 巡检确认${completionLabel(state)}，自动标记完成（${observedAt.toISOString()}）。`;
      const notes = currentNotes.includes('Canvas 巡检确认')
        ? currentNotes
        : [currentNotes, evidence].filter(Boolean).join('\n');
      const updated = store.updateTask(task.id, { status: 'done', notes });
      if (!updated) {
        result.failed += 1;
        continue;
      }
      task.status = 'done';
      result.completed += 1;
      result.completed_task_ids.push(task.id);
    } catch {
      result.failed += 1;
    }
  }
  return result;
}
