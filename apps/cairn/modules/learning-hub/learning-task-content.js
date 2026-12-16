function indexPayload(value) {
  return value && typeof value === 'object' ? value : {};
}

function taskIdFromArtifact(artifact) {
  if (artifact?.task_id) return String(artifact.task_id);
  const first = Array.isArray(artifact?.tasks) ? artifact.tasks[0] : null;
  return first?.task_id ? String(first.task_id) : '';
}

function artifactBoundToTask(artifact, taskId, receipts) {
  if (taskIdFromArtifact(artifact) === taskId) return true;
  if (Array.isArray(artifact?.tasks) && artifact.tasks.some((row) => row?.task_id === taskId)) return true;
  const id = String(artifact?.artifact_id || artifact?.id || '');
  return Boolean(id && receipts.some((receipt) => (
    receipt.task_id === taskId
    && (receipt.artifact_refs || []).some((ref) => String(ref?.id || '') === id)
  )));
}

function safeArtifact(artifact) {
  return {
    schema: artifact.schema || null,
    artifact_id: String(artifact.artifact_id || artifact.id || ''),
    changeset_id: artifact.changeset_id || null,
    generated_at: artifact.generated_at || artifact.updated_at || null,
    checksum: artifact.checksum || null,
    stale: artifact.stale === true,
    stale_reason: artifact.stale_reason || null,
    tasks: (artifact.tasks || []).map((task) => ({
      task_id: task.task_id || null,
      title: task.title || null,
      objective: task.objective || null,
      course_ref: task.course_ref || null,
      estimated_minutes: task.estimated_minutes ?? null,
    })),
    scheduled_blocks: (artifact.scheduled_blocks || []).map((block) => ({
      block_id: block.block_id || null,
      task_id: block.task_id || null,
      start_time: block.start_time || null,
      end_time: block.end_time || null,
      status: block.status || null,
    })),
    critic_review: artifact.critic_review && typeof artifact.critic_review === 'object'
      ? artifact.critic_review
      : {},
    evidence_scope: artifact.evidence_scope || null,
    boundary: artifact.stale === true ? 'stale' : 'read_only',
  };
}

function safeReceipt(receipt) {
  return {
    receipt_id: String(receipt.receipt_id || receipt.id || ''),
    task_id: receipt.task_id || null,
    changeset_id: receipt.changeset_id || null,
    execution_status: receipt.execution_status || null,
    verification_status: String(receipt.verification_status || 'unverified').toLowerCase(),
    acceptance_status: String(
      receipt.acceptance_status || receipt.accepted_status || 'pending'
    ).toLowerCase(),
    stale: receipt.stale === true,
    stale_reason: receipt.stale_reason || null,
    issued_at: receipt.issued_at || null,
    artifact_refs: Array.isArray(receipt.artifact_refs) ? receipt.artifact_refs : [],
  };
}

function staticReferences(task) {
  const raw = task?.metadata?.static_guide_refs || task?.metadata?.guide_refs || [];
  return (Array.isArray(raw) ? raw : []).slice(0, 20).map((value) => {
    if (typeof value === 'string') {
      const safe = /[\\/]/.test(value) ? value.split(/[\\/]/).at(-1) : value;
      return { kind: 'static_guide', ref: safe.slice(0, 300), read_only: true };
    }
    if (value && typeof value === 'object') {
      const rawRef = String(value.ref || value.id || value.path || '');
      const safeRef = /[\\/]/.test(rawRef) ? rawRef.split(/[\\/]/).at(-1) : rawRef;
      return {
        kind: 'static_guide',
        ref: safeRef.slice(0, 300),
        label: String(value.label || value.title || '').slice(0, 300) || undefined,
        read_only: true,
      };
    }
    return null;
  }).filter((row) => row?.ref);
}

/**
 * Learning content keeps preparation artifacts, blocks and receipts separate.
 * Only exact task_id/artifact task rows are used; Project siblings never fill
 * an empty Task.
 */
export function buildLearningTaskContent(task, { learningIndex, blocks = [] } = {}) {
  if (task?.domain !== 'learning') {
    return {
      domain: 'learning',
      type: 'learning_task_content',
      available: false,
      boundary: 'unavailable',
      reason: 'not_a_learning_task',
      blocks: [],
      artifacts: [],
      receipts: [],
      references: [],
    };
  }
  const index = indexPayload(learningIndex);
  const taskId = task.task_id;
  const exactReceipts = (Array.isArray(index.receipts) ? index.receipts : [])
    .filter((receipt) => receipt?.task_id === taskId)
    .map(safeReceipt);
  const exactArtifacts = (Array.isArray(index.artifacts) ? index.artifacts : [])
    .filter((artifact) => artifactBoundToTask(artifact, taskId, exactReceipts))
    .map(safeArtifact);
  const blockRows = Array.isArray(blocks) && blocks.length
    ? blocks
    : (Array.isArray(index.blocks) ? index.blocks : []);
  const exactBlocks = blockRows
    .filter((block) => block?.task_id === taskId)
    .slice()
    .sort((left, right) => String(left.start_time || '').localeCompare(String(right.start_time || '')))
    .map((block, indexValue) => ({
      block_id: block.block_id || null,
      segment: indexValue + 1,
      start_time: block.start_time || null,
      end_time: block.end_time || null,
      status: block.status || 'Planned',
      source: block.source || 'owner',
      is_human_locked: block.is_human_locked === true,
    }));
  const hasStale = exactArtifacts.some((artifact) => artifact.stale)
    || exactReceipts.some((receipt) => receipt.stale);
  return {
    domain: 'learning',
    type: 'learning_task_content',
    available: true,
    boundary: hasStale ? 'stale' : 'read_only',
    task_kind: task.task_kind || 'learning',
    course_ref: task.course_ref || null,
    prerequisites: Array.isArray(task.prerequisites) ? task.prerequisites : [],
    blocks: exactBlocks,
    artifacts: exactArtifacts,
    receipts: exactReceipts,
    references: staticReferences(task),
    stale_audit: hasStale
      ? {
        reason: exactReceipts.find((receipt) => receipt.stale_reason)?.stale_reason
          || exactArtifacts.find((artifact) => artifact.stale_reason)?.stale_reason
          || 'owner_marked_stale',
        old_artifacts_and_receipts_retained: true,
      }
      : null,
    evidence_scope: 'LEARNING_PREPARATION_ONLY_NOT_ASSESSMENT_EVIDENCE',
  };
}

export function learningTaskAdapterSupports(task) {
  return task?.domain === 'learning';
}
