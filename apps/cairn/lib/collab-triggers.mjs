// Event trigger lines for the autonomous collab loop.
// Cairn only emits *events* (with a trigger descriptor) into the loop intake
// JSONL. Whether an event is acted on is decided by the Agent Relay trigger
// gate from collab-config.triggers; disabled triggers produce no work.

import { createHash } from 'node:crypto';
import { appendFileSync, mkdirSync } from 'node:fs';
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

export function buildTriggerLine({
  name, task_type = 'research', objective, payload = {}, source = 'trigger:event',
  anchor = '', ts = new Date().toISOString(),
} = {}) {
  const triggerName = String(name || '').trim();
  if (!triggerName) throw new Error('trigger name is required');
  const text = String(objective || '').trim().slice(0, 1200);
  const lineId = triggerLineId(triggerName, anchor || `${payload.project_id || ''}:${payload.literature_id || ''}:${text.slice(0, 80)}`);
  return {
    schema: INTAKE_SCHEMA,
    id: lineId,
    ts,
    source,
    task_type,
    text,
    trigger: { kind: 'event', name: triggerName },
    payload: { ...(payload && typeof payload === 'object' ? payload : {}), trigger: { kind: 'event', name: triggerName } },
  };
}

export function emitTriggerEvent({ dataDir, event, now = () => new Date().toISOString() } = {}) {
  const line = buildTriggerLine({ ...event, ts: now() });
  const path = resolveIntakePath(dataDir);
  try {
    mkdirSync(dirname(path), { recursive: true });
    appendFileSync(path, `${JSON.stringify(line)}\n`, 'utf8');
    return { emitted: true, id: line.id };
  } catch {
    return { emitted: false, id: line.id };
  }
}
