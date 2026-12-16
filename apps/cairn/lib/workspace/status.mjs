export const TASK_STATUSES = Object.freeze([
  'planned', 'ready', 'in_progress', 'blocked', 'waiting_review', 'done', 'cancelled',
]);
export const RUN_STATUSES = Object.freeze([
  'queued', 'running', 'waiting_approval', 'succeeded', 'failed', 'cancelled', 'blocked',
]);
export const VERIFICATION_STATUSES = Object.freeze([
  'unverified', 'partial', 'verified', 'rejected', 'stale',
]);
export const ACCEPTANCE_STATUSES = Object.freeze(['pending', 'accepted', 'rejected']);

function oneOf(value, allowed, fallback) {
  const normalized = String(value ?? '').trim();
  return allowed.includes(normalized) ? normalized : fallback;
}

export function taskStatus(task = {}) {
  const explicit = oneOf(task.task_status, TASK_STATUSES, '');
  if (explicit) return explicit;
  if (task.acceptance_status === 'Accepted' || task.execution_status === 'Completed') return 'done';
  return {
    Pending: 'planned',
    InProgress: 'in_progress',
    Paused: 'blocked',
    Blocked: 'blocked',
  }[task.execution_status] || 'planned';
}

export function runStatus(run = {}) {
  const explicit = oneOf(run.run_status, RUN_STATUSES, '');
  if (explicit) return explicit;
  return {
    queued: 'queued',
    running: 'running',
    awaiting_approval: 'waiting_approval',
    waiting: 'waiting_approval',
    applied: 'succeeded',
    noop: 'succeeded',
    succeeded: 'succeeded',
    verified: 'succeeded',
    accepted: 'succeeded',
    failed: 'failed',
    blocked: 'blocked',
    rejected: 'cancelled',
    cancelled: 'cancelled',
    rolled_back: 'cancelled',
  }[String(run.status || '').toLowerCase()] || 'blocked';
}

export function verificationStatus(value, fallback = 'unverified') {
  return oneOf(String(value ?? '').toLowerCase(), VERIFICATION_STATUSES, fallback);
}

export function acceptanceStatus(taskOrReceipt = {}, fallback = 'pending') {
  const explicit = String(taskOrReceipt.acceptance_status || taskOrReceipt.accepted_status || '').toLowerCase();
  if (ACCEPTANCE_STATUSES.includes(explicit)) return explicit;
  return {
    Accepted: 'accepted',
    Rejected: 'rejected',
    Pending: 'pending',
  }[taskOrReceipt.acceptance_status || taskOrReceipt.accepted_status] || fallback;
}
