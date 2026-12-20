import { createHash, randomUUID } from 'node:crypto';
import { appendFileSync, existsSync, mkdirSync, readdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';

import { entityRef, projectRef, taskRef } from './refs.mjs';
import { getTask, taskReceipts } from './read-models.mjs';
import { resolveWorkspacePaths } from './snapshot.mjs';

const TASK_TYPES = new Set(['schedule', 'research', 'learning']);
const SOURCES = new Set(['user', 'agent', 'workflow', 'system']);
const COMMANDS = new Set([
  'mark_ready', 'start', 'block', 'unblock', 'request_review', 'complete', 'cancel',
]);
const SAFE_KEY = /^[A-Za-z0-9_.:-]{3,160}$/;

function failure(status, error, code = 'workspace_command_invalid') {
  return { ok: false, status, error, code };
}

function digest(value, length = 24) {
  return createHash('sha256').update(String(value), 'utf8').digest('hex').slice(0, length);
}

function isPlainObject(value) {
  return Boolean(value && typeof value === 'object' && !Array.isArray(value));
}

function validateEntityRef(value) {
  if (!isPlainObject(value)) return null;
  const ref = entityRef(value.kind, value.id, value.label);
  return ref;
}

function readIntakeLines(path) {
  if (!existsSync(path)) return [];
  try {
    return readFileSync(path, 'utf8').split(/\r?\n/).filter(Boolean).map((line) => JSON.parse(line));
  } catch {
    return [];
  }
}

function atomicJson(path, payload) {
  mkdirSync(dirname(path), { recursive: true });
  const tmp = `${path}.${randomUUID()}.tmp`;
  writeFileSync(tmp, `${JSON.stringify(payload, null, 2)}\n`, 'utf8');
  renameSync(tmp, path);
}

function inboxDirectory({ dataDir = '', env = process.env } = {}) {
  return String(env.SCHEDULE_LOOP_INBOX_DIR || join(dataDir, 'schedule-loop-inbox'));
}

export function submitTaskIntent(body, {
  dataDir = '',
  env = process.env,
  now = () => new Date(),
} = {}) {
  if (!isPlainObject(body) || body.schema !== 'personal-os.task-intent.v1') {
    return failure(400, 'schema must be personal-os.task-intent.v1');
  }
  const taskType = String(body.task_type || '');
  if (!TASK_TYPES.has(taskType)) return failure(400, 'task_type must be schedule | research | learning');
  const source = String(body.source || '');
  if (!SOURCES.has(source)) return failure(400, 'source must be user | agent | workflow | system');
  const objective = String(body.objective || '').trim();
  if (!objective || objective.length > 4000) return failure(400, 'objective is required and at most 4000 characters');
  const idempotencyKey = String(body.idempotency_key || '').trim();
  if (!SAFE_KEY.test(idempotencyKey)) return failure(400, 'idempotency_key must be a bounded stable key');
  if (!Array.isArray(body.context_refs) || body.context_refs.length > 20) {
    return failure(400, 'context_refs must be an array with at most 20 typed references');
  }
  const contextRefs = body.context_refs.map(validateEntityRef);
  if (contextRefs.some((ref) => !ref)) return failure(400, 'context_refs entries require kind and id');
  const constraints = body.constraints === undefined ? [] : body.constraints;
  if (!Array.isArray(constraints) || constraints.some((item) => typeof item !== 'string' || item.length > 1000)) {
    return failure(400, 'constraints must be an array of bounded strings');
  }
  if (!isPlainObject(body.payload)) return failure(400, 'payload must be an object');
  const intentId = `intent_${digest(idempotencyKey)}`;
  const paths = resolveWorkspacePaths({ dataDir, env });
  const existing = readIntakeLines(paths.intake).find((line) => line?.id === intentId);
  if (existing) {
    return {
      ok: true,
      status: 200,
      data: { intent_id: intentId, status: 'queued', idempotency_key: idempotencyKey },
    };
  }
  const createdAt = now().toISOString();
  const intent = {
    schema: 'personal-os.task-intent.v1',
    intent_id: intentId,
    task_type: taskType,
    source,
    objective,
    context_refs: contextRefs,
    constraints,
    idempotency_key: idempotencyKey,
    payload: body.payload,
    status: 'queued',
    created_at: createdAt,
  };
  const linkedProject = contextRefs.find((ref) => projectRef(ref.kind, ref.id, ref.label));
  const payload = {
    ...body.payload,
    creation_mode: source === 'user' ? 'user_explicit' : 'agent_proposal',
    task_intent: intent,
  };
  if (linkedProject && !payload.project_id) payload.project_id = linkedProject.id;
  const line = {
    schema: 'personal-os.schedule-loop.intake.v1',
    id: intentId,
    ts: createdAt,
    source: `cairn:workspace:${source}`,
    task_type: taskType,
    text: objective,
    context_refs: contextRefs,
    constraints,
    payload,
  };
  try {
    mkdirSync(dirname(paths.intake), { recursive: true });
    appendFileSync(paths.intake, `${JSON.stringify(line)}\n`, 'utf8');
  } catch {
    return failure(503, 'intake is unavailable', 'intake_unavailable');
  }
  return {
    ok: true,
    status: 202,
    data: { intent_id: intentId, status: 'queued', idempotency_key: idempotencyKey },
  };
}

export function submitTaskCommand(taskId, body, snapshot, {
  dataDir = '',
  env = process.env,
  now = () => new Date(),
} = {}) {
  if (!taskRef(taskId)) return failure(400, 'invalid task id');
  if (!getTask(snapshot, taskId)) return failure(404, 'task not found', 'task_not_found');
  if (!isPlainObject(body) || (body.schema && body.schema !== 'personal-os.workspace-command.v1')) {
    return failure(400, 'schema must be personal-os.workspace-command.v1');
  }
  const command = String(body.command || '');
  if (!COMMANDS.has(command)) return failure(400, 'unsupported task command');
  if (!Number.isInteger(body.expected_revision) || body.expected_revision < 0) {
    return failure(400, 'expected_revision must be a non-negative integer');
  }
  const key = String(body.idempotency_key || '').trim();
  if (!SAFE_KEY.test(key)) return failure(400, 'idempotency_key must be a bounded stable key');
  const note = String(body.note || '').slice(0, 2000);
  const currentRevision = snapshot.revisions.task_ledger_revision;
  if (!Number.isInteger(currentRevision)) {
    return failure(503, 'Task ledger revision is unavailable; command was not queued', 'revision_unavailable');
  }
  if (body.expected_revision !== currentRevision) {
    return failure(409, 'Task ledger revision changed; refresh before retrying', 'revision_conflict');
  }
  const commandId = `cmd_${digest(`${taskId}:${key}`)}`;
  const path = join(inboxDirectory({ dataDir, env }), `command-${commandId}.json`);
  const payload = {
    schema: 'personal-os.workspace-command.v1',
    command_id: commandId,
    task_id: taskId,
    command,
    expected_revision: body.expected_revision,
    idempotency_key: key,
    note,
    commanded_at: now().toISOString(),
    commanded_by: 'user',
  };
  if (!existsSync(path)) {
    try {
      atomicJson(path, payload);
    } catch {
      return failure(503, 'owner command inbox is unavailable', 'inbox_unavailable');
    }
  }
  return {
    ok: true,
    status: 202,
    data: { command_id: commandId, status: 'queued', task_id: taskId },
  };
}

export function submitReceiptAcceptance(taskId, receiptId, snapshot, {
  dataDir = '',
  env = process.env,
  now = () => new Date(),
} = {}) {
  if (!taskRef(taskId)) return failure(400, 'invalid task id');
  const receipt = taskReceipts(snapshot, taskId)?.find((row) => row.receipt_id === receiptId);
  if (!receipt) return failure(404, 'receipt not found for this task', 'receipt_not_found');
  if (receipt.acceptance_status === 'accepted') {
    return { ok: true, status: 200, data: { receipt_id: receiptId, accepted_status: 'Accepted', status: 'accepted' } };
  }
  if (receipt.stale || receipt.execution_status !== 'Succeeded' || receipt.verification_status !== 'verified') {
    return failure(409, 'stale, failed or unverified receipt cannot be accepted', 'receipt_not_acceptable');
  }
  const acceptId = `accept_${digest(`${taskId}:${receiptId}`)}`;
  const path = join(inboxDirectory({ dataDir, env }), `receipt-${acceptId}.json`);
  const payload = {
    schema: 'personal-os.workspace-receipt-accept.v1',
    accept_id: acceptId,
    task_id: taskId,
    receipt_id: receiptId,
    requested_at: now().toISOString(),
    requested_by: 'user',
  };
  if (!existsSync(path)) {
    try {
      atomicJson(path, payload);
    } catch {
      return failure(503, 'owner command inbox is unavailable', 'inbox_unavailable');
    }
  }
  return {
    ok: true,
    status: 202,
    data: { accept_id: acceptId, receipt_id: receiptId, task_id: taskId, status: 'queued' },
  };
}

/**
 * Read-only view of the existing owner command inbox. Presence of a file is a
 * durable queued request; it is never interpreted as an applied Task change.
 */
export function listTaskCommands(taskId, {
  dataDir = '',
  env = process.env,
} = {}) {
  if (!taskRef(taskId)) return { ok: false, error: 'invalid task id' };
  const directory = inboxDirectory({ dataDir, env });
  const items = [];
  if (existsSync(directory)) {
    for (const name of readdirSync(directory)) {
      if (!/^(command|receipt)-[A-Za-z0-9_.:-]+\.json$/.test(name)) continue;
      try {
        const row = JSON.parse(readFileSync(join(directory, name), 'utf8'));
        if (row?.task_id !== taskId) continue;
        if (row.schema === 'personal-os.workspace-command.v1') {
          items.push({
            receipt_kind: 'command',
            receipt_id: row.command_id,
            command: row.command,
            status: 'queued',
            task_id: taskId,
            expected_revision: row.expected_revision,
            idempotency_key: row.idempotency_key,
            note: row.note || '',
            commanded_at: row.commanded_at || null,
            commanded_by: row.commanded_by || 'user',
            source: 'schedule-loop.command-inbox',
          });
        } else if (row.schema === 'personal-os.workspace-receipt-accept.v1') {
          items.push({
            receipt_kind: 'receipt_acceptance_request',
            receipt_id: row.accept_id,
            target_receipt_id: row.receipt_id,
            command: 'accept_receipt',
            status: 'queued',
            task_id: taskId,
            requested_at: row.requested_at || null,
            requested_by: row.requested_by || 'user',
            source: 'schedule-loop.command-inbox',
          });
        }
      } catch {
        // A malformed or concurrently replaced inbox file is not proof of success.
      }
    }
  }
  items.sort((left, right) => String(right.commanded_at || right.requested_at || '').localeCompare(String(left.commanded_at || left.requested_at || '')));
  return { ok: true, items };
}
