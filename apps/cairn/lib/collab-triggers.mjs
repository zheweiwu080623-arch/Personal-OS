// Event trigger lines for the autonomous collab loop.
// Cairn only emits *events* (with a trigger descriptor) into the loop intake
// JSONL. Whether an event is acted on is decided by the Agent Relay trigger
// gate from collab-config.triggers; disabled triggers produce no work.

import { createHash } from 'node:crypto';
import {
  appendFileSync, existsSync, mkdirSync, readFileSync, rmSync, statSync,
} from 'node:fs';
import { dirname, join } from 'node:path';

export const INTAKE_SCHEMA = 'personal-os.schedule-loop.intake.v1';
export const EVENT_TRIGGER_NAMES = Object.freeze([
  'canvas_ddl', 'research_topic_created', 'literature_imported',
  'learning_canvas_change', 'learning_material_changed',
]);

export function resolveIntakePath(dataDir) {
  return process.env.SCHEDULE_LOOP_INTAKE_PATH
    || join(String(dataDir || ''), 'schedule-loop', 'intake.jsonl');
}

export function triggerLineId(name, anchor) {
  const digest = createHash('sha256').update(`${name}\u001f${anchor || ''}`, 'utf8').digest('hex').slice(0, 24);
  return `trg_evt_${String(name).replace(/[^a-z0-9_]/gi, '')}_${digest}`;
}

export function triggerFingerprint(value) {
  return createHash('sha256')
    .update(JSON.stringify(value ?? null), 'utf8')
    .digest('hex')
    .slice(0, 24);
}

export function buildTriggerLine({
  name, task_type = 'research', objective, payload = {}, source = 'trigger:event',
  anchor = '', fingerprint = '', ts = new Date().toISOString(),
} = {}) {
  const triggerName = String(name || '').trim();
  if (!triggerName) throw new Error('trigger name is required');
  const text = String(objective || '').trim().slice(0, 1200);
  const baseIdentity = anchor || `${payload.project_id || ''}:${payload.literature_id || ''}:${text.slice(0, 80)}`;
  const lineId = triggerLineId(
    triggerName,
    fingerprint ? `${baseIdentity}\u001f${fingerprint}` : baseIdentity,
  );
  return {
    schema: INTAKE_SCHEMA,
    id: lineId,
    ts,
    source,
    task_type,
    text,
    trigger: { kind: 'event', name: triggerName },
    payload: {
      ...(payload && typeof payload === 'object' ? payload : {}),
      trigger: {
        kind: 'event', name: triggerName,
        ...(fingerprint ? { fingerprint } : {}),
      },
    },
  };
}

function intakeHasId(path, id) {
  if (!existsSync(path)) return false;
  try {
    return readFileSync(path, 'utf8').split(/\r?\n/).some((line) => {
      if (!line) return false;
      try { return JSON.parse(line)?.id === id; } catch { return false; }
    });
  } catch {
    return false;
  }
}

export function emitTriggerEvent({
  dataDir, event, now = () => new Date().toISOString(),
  appendImpl = appendFileSync,
} = {}) {
  const line = buildTriggerLine({ ...event, ts: now() });
  const path = resolveIntakePath(dataDir);
  const lockDir = `${path}.trigger-${line.id}.lock`;
  try {
    mkdirSync(dirname(path), { recursive: true });
    if (intakeHasId(path, line.id)) {
      return { emitted: false, deduplicated: true, id: line.id };
    }
    try {
      mkdirSync(lockDir);
    } catch (error) {
      if (error?.code !== 'EEXIST') throw error;
      if (intakeHasId(path, line.id)) {
        return { emitted: false, deduplicated: true, id: line.id };
      }
      const nowMs = Date.parse(now());
      const stale = Number.isFinite(nowMs)
        && nowMs - statSync(lockDir).mtimeMs > 2 * 60 * 1000;
      if (!stale) return { emitted: false, deduplicated: true, pending: true, id: line.id };
      rmSync(lockDir, { recursive: true, force: true });
      mkdirSync(lockDir);
    }
    try {
      if (intakeHasId(path, line.id)) {
        return { emitted: false, deduplicated: true, id: line.id };
      }
      appendImpl(path, `${JSON.stringify(line)}\n`, 'utf8');
      return { emitted: true, deduplicated: false, id: line.id };
    } finally {
      rmSync(lockDir, { recursive: true, force: true });
    }
  } catch {
    try { rmSync(lockDir, { recursive: true, force: true }); } catch { /* best effort */ }
    return { emitted: false, id: line.id };
  }
}
