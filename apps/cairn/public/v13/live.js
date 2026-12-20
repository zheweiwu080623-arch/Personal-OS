const DOMAIN_OWNER = Object.freeze({
  research: 'University OS · Research',
  learning: 'University OS · Learning',
  code: 'Unavailable',
  video: 'Unavailable',
  documents: 'Unavailable',
});

async function api(path, { method = 'GET', body, signal } = {}) {
  const response = await fetch(path, {
    method,
    headers: body === undefined ? { Accept: 'application/json' } : {
      Accept: 'application/json',
      'Content-Type': 'application/json',
    },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    ...(signal ? { signal } : {}),
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok || !payload?.ok) {
    const error = new Error(payload?.error || `Request failed (${response.status})`);
    error.code = payload?.code || 'request_failed';
    error.status = response.status;
    error.payload = payload;
    throw error;
  }
  return payload.data ?? payload;
}

export function isDemoMode(search = globalThis.location?.search || '') {
  return new URLSearchParams(search).get('demo') === '1';
}

function walkTaskNodes(nodes, output = []) {
  for (const node of nodes || []) {
    if (node?.node_kind === 'task') output.push(node);
    walkTaskNodes(node?.children || [], output);
  }
  return output;
}

export function projectCardsFromHierarchy(view) {
  const domains = view?.domains || {};
  const cards = [];
  for (const domain of ['research', 'learning']) {
    const envelope = domains[domain] || {};
    for (const root of envelope.roots || []) {
      const tasks = walkTaskNodes(root.children || []);
      const ref = root.node_ref || {};
      cards.push({
        id: ref.id,
        kind: ref.kind,
        domain: domain === 'research' ? 'Research' : 'Learning',
        title: root.title || ref.id,
        owner: DOMAIN_OWNER[domain],
        source: root.source || envelope.source || `workspace.${domain}`,
        status: root.status || 'unknown',
        stage: root.current_stage || root.semester_label || root.node_kind || 'Project',
        summary: root.objective || 'No objective recorded by the owner.',
        objective: root.objective || '',
        motivation: root.motivation || root.objective || '',
        counts: `${tasks.length} linked task${tasks.length === 1 ? '' : 's'}`,
        freshness: `${root.freshness || envelope.freshness || 'unknown'} · rev ${root.revision ?? envelope.revision ?? '—'}`,
        revision: root.revision ?? envelope.revision ?? null,
        updatedAt: root.updated_at || null,
        sourceRef: ref,
        sample: false,
      });
    }
  }
  const allTasks = tasksFromHierarchy(view);
  for (const card of cards) {
    const count = allTasks.filter((task) => task.projectId === card.id && task.domain === card.domain).length;
    card.counts = `${count} explicitly linked task${count === 1 ? '' : 's'}`;
  }
  return cards;
}

export function tasksFromHierarchy(view) {
  const domains = view?.domains || {};
  const rows = [];
  for (const domain of ['research', 'learning']) {
    const envelope = domains[domain] || {};
    const nodes = [
      ...walkTaskNodes(envelope.roots || []),
      ...walkTaskNodes(envelope.unassigned || []),
    ];
    for (const node of nodes) {
      const ref = node.node_ref || {};
      const projectRef = node.project_ref || null;
      rows.push({
        id: ref.id,
        title: node.title || ref.id,
        domain: domain === 'research' ? 'Research' : 'Learning',
        projectId: projectRef?.id || null,
        projectKind: projectRef?.kind || null,
        status: node.task_status || 'unknown',
        verification: node.verification_status || 'unknown',
        acceptance: node.acceptance_status || 'unknown',
        execution: node.execution_status || 'unknown',
        due: node.due_at || '',
        priority: node.priority || 'UNKNOWN',
        kind: node.task_kind || 'task',
        freshness: node.freshness || 'unknown',
        revision: node.revision ?? null,
        source: node.source || '',
        needsContext: node.needs_context === true,
        requiresUserAction: node.requires_user_action_known === true ? node.requires_user_action : null,
        blocked: node.is_blocked_by_dependencies === true,
        dependencies: node.dependency_details || [],
        sourceRef: ref,
      });
    }
  }
  return rows;
}

export function actionInboxFromView(view) {
  return (view?.items || []).map((item) => ({
    id: item.action_id,
    kind: item.kind === 'task_user_action' ? 'Task action' : item.kind || 'Action',
    title: item.title || item.action_id,
    context: [item.source, item.source_ref ? `${item.source_ref.kind}:${item.source_ref.id}` : ''].filter(Boolean).join(' · '),
    why: item.reason || 'Explicit owner action request.',
    action: item.required_action || 'Review action',
    sourceRef: item.source_ref || null,
    projectRef: item.project_ref || null,
    taskRef: item.task_ref || null,
    freshness: item.freshness || 'unknown',
    sourceRevision: item.source_revision ?? null,
    updatedAt: item.updated_at || null,
  }));
}

export async function loadLiveWorkspace({ signal } = {}) {
  const [hierarchyResult, inboxResult] = await Promise.allSettled([
    api('/api/workspace/hierarchies', { signal }),
    api('/api/workspace/action-inbox', { signal }),
  ]);
  const hierarchy = hierarchyResult.status === 'fulfilled' ? hierarchyResult.value : null;
  const inbox = inboxResult.status === 'fulfilled' ? inboxResult.value : null;
  const errors = [];
  if (hierarchyResult.status === 'rejected') errors.push(`hierarchy: ${hierarchyResult.reason?.message || 'unavailable'}`);
  if (inboxResult.status === 'rejected') errors.push(`inbox: ${inboxResult.reason?.message || 'unavailable'}`);
  return {
    status: hierarchy || inbox ? (errors.length ? 'partial' : 'ready') : 'unavailable',
    loadedAt: new Date().toISOString(),
    hierarchy,
    inbox,
    taskLedgerRevision: hierarchy?.source_revisions?.task_ledger_revision
      ?? hierarchy?.source_revisions?.taskLedgerRevision
      ?? null,
    projects: hierarchy ? projectCardsFromHierarchy(hierarchy) : [],
    tasks: hierarchy ? tasksFromHierarchy(hierarchy) : [],
    actionInbox: inbox ? actionInboxFromView(inbox) : [],
    warnings: hierarchy?.warnings || [],
    errors,
  };
}

export async function submitTaskIntent({
  taskType,
  objective,
  projectRef = null,
  constraints = [],
  idempotencyKey,
}) {
  const contextRefs = projectRef ? [projectRef] : [];
  return api('/api/workspace/task-intents', {
    method: 'POST',
    body: {
      schema: 'personal-os.task-intent.v1',
      task_type: taskType,
      source: 'user',
      objective,
      context_refs: contextRefs,
      constraints,
      idempotency_key: idempotencyKey,
      payload: {
        requested_from: 'cairn.redesign.v13',
        ...(projectRef ? { project_id: projectRef.id, project_ref: projectRef } : {}),
      },
    },
  });
}

export async function submitTaskCommand(task, command, { expectedRevision, idempotencyKey }) {
  return api(`/api/workspace/tasks/${encodeURIComponent(task.id)}/commands`, {
    method: 'POST',
    body: {
      schema: 'personal-os.workspace-command.v1',
      command,
      expected_revision: expectedRevision,
      idempotency_key: idempotencyKey,
      note: `Requested from Personal OS desktop shell (${task.title || task.id})`,
    },
  });
}

export async function createResearchProject({ title, researchArea, motivation = '', stage = 'EXPLORATION' }) {
  return api('/api/research/projects', {
    method: 'POST',
    body: { title, research_area: researchArea, motivation, stage, maturity: 'IDEA_ONLY' },
  });
}

export async function updateResearchProject(projectId, patch) {
  return api(`/api/research/projects/${encodeURIComponent(projectId)}`, {
    method: 'PATCH',
    body: patch,
  });
}

export async function createLearningProject({ title, objective, motivation = '' }) {
  return api('/api/learning/projects', {
    method: 'POST',
    body: { title, objective, motivation },
  });
}

export async function updateLearningProject(projectId, patch) {
  return api(`/api/learning/projects/${encodeURIComponent(projectId)}`, {
    method: 'PATCH',
    body: patch,
  });
}

export async function uploadLearningMaterial(file, { accompanyingText = '' } = {}) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = '';
  const chunk = 0x8000;
  for (let offset = 0; offset < bytes.length; offset += chunk) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + chunk));
  }
  // btoa handles ASCII bytes; this loop avoids spreading large buffers into call args.
  const contentBase64 = btoa(binary);
  return api('/api/learning/materials/intake', {
    method: 'POST',
    body: {
      source: 'personal-os-desktop',
      event_id: `v13-${file.name}-${file.size}-${file.lastModified}`,
      attachment_id: `v13-${file.name}-${file.lastModified}`,
      original_filename: file.name,
      accompanying_text: accompanyingText,
      content_base64: contentBase64,
    },
  });
}

export async function listLearningMaterials({ state = '', limit = 50 } = {}) {
  const query = new URLSearchParams({ limit: String(limit) });
  if (state) query.set('state', state);
  return api(`/api/learning/materials?${query}`);
}
