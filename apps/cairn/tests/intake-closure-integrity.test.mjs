// Intake closure regression: connector-event identity, trigger intent
// idempotency/concurrency/failure recovery, and read-projection dedupe.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import {
  appendFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const FILE = fileURLToPath(import.meta.url);
const ROOT = resolve(dirname(FILE), '..');
const worker = process.argv[2] === '--emit-worker';
const sandbox = worker ? dirname(dirname(process.env.SCHEDULE_LOOP_INTAKE_PATH)) : mkdtempSync(join(tmpdir(), 'cairn-intake-closure-'));
const dataDir = worker ? process.env.PLANNER_DATA_DIR : join(sandbox, 'data');
const intake = worker ? process.env.SCHEDULE_LOOP_INTAKE_PATH : join(sandbox, 'schedule-loop', 'intake.jsonl');
if (!worker) {
  mkdirSync(dataDir, { recursive: true });
  process.env.PLANNER_DATA_DIR = dataDir;
  process.env.SCHEDULE_LOOP_INTAKE_PATH = intake;
}

let passed = 0;
function ok(label, condition, detail = '') {
  assert.ok(condition, `${label}${detail ? ` :: ${detail}` : ''}`);
  passed += 1;
  console.log(`PASS ${label}`);
}

if (worker) {
  const mod = await import(pathToFileURL(join(ROOT, 'lib', 'collab-triggers.mjs')).href);
  const result = mod.emitTriggerEvent({
    dataDir,
    event: {
      name: 'literature_imported', task_type: 'research', source: 'trigger:literature',
      objective: 'AUDIT concurrent trigger', anchor: 'rproj:rlit',
      fingerprint: 'concurrent-fingerprint', payload: { literature_id: 'rlit' },
    },
  });
  process.stdout.write(JSON.stringify(result));
  process.exit(0);
}

try {
  const { store } = await import(pathToFileURL(join(ROOT, 'lib', 'store.mjs')).href);
  const base = {
    external_id: 'audit-ics@example.invalid', title: 'AUDIT Initial', notes: 'synthetic',
    start_at: '2030-01-02T09:00:00Z', end_at: '2030-01-02T10:00:00Z', source: 'ical',
  };
  const first = store.upsertConnectorEvent('ical', base);
  ok('first connector event creates one stable row', first.created && first.changed);
  const id = first.event.id;
  const unchanged = store.upsertConnectorEvent('ical', base);
  ok('same connector identity and payload is a no-op',
    !unchanged.created && !unchanged.changed && unchanged.event.id === id && store.listEvents().length === 1);
  const renamed = store.upsertConnectorEvent('ical', { ...base, title: 'AUDIT Renamed' });
  ok('rename updates the same event id',
    !renamed.created && renamed.changed && renamed.event.id === id && renamed.event.title === 'AUDIT Renamed');
  const moved = store.upsertConnectorEvent('ical', {
    ...base, title: 'AUDIT Renamed', start_at: '2030-01-03T11:00:00Z', end_at: '2030-01-03T12:00:00Z',
  });
  ok('reschedule keeps the same id and owner row count',
    moved.event.id === id && moved.event.start_at === '2030-01-03T11:00:00Z' && store.listEvents().length === 1);
  const otherCalendar = store.upsertConnectorEvent('ical#2', { ...base, title: 'AUDIT Other calendar' });
  ok('same external id in another connector/calendar remains a separate event',
    otherCalendar.created && otherCalendar.event.id !== id && store.listEvents().length === 2);

  store.db.exec(`CREATE TRIGGER audit_block_event_update BEFORE UPDATE ON events
                 BEGIN SELECT RAISE(ABORT, 'AUDIT_SYNTHETIC_WRITE_FAILURE'); END;`);
  let failed = false;
  try { store.upsertConnectorEvent('ical', { ...base, title: 'AUDIT Must rollback' }); }
  catch (error) { failed = /AUDIT_SYNTHETIC_WRITE_FAILURE/.test(String(error)); }
  store.db.exec('DROP TRIGGER audit_block_event_update');
  const afterFailure = store.getEvent(id);
  ok('failed update rolls back without duplicate or partial title',
    failed && afterFailure.title === 'AUDIT Renamed' && store.listEvents().length === 2);
  const retried = store.upsertConnectorEvent('ical', { ...base, title: 'AUDIT Must rollback' });
  ok('retry after failed update converges on the original event id',
    retried.event.id === id && retried.event.title === 'AUDIT Must rollback' && store.listEvents().length === 2);

  let uniqueRejected = false;
  try {
    store.db.prepare(`INSERT INTO events
      (id,title,start_at,source,external_id,created_at,updated_at)
      VALUES (?,?,?,?,?,?,?)`)
      .run('audit-duplicate-id', 'duplicate', base.start_at, 'connector:ical', base.external_id, 1, 1);
  } catch (error) { uniqueRejected = /UNIQUE|constraint/i.test(String(error)); }
  ok('database unique index rejects a duplicate connector identity', uniqueRejected);
  store.db.close();

  const triggers = await import(pathToFileURL(join(ROOT, 'lib', 'collab-triggers.mjs')).href);
  rmSync(intake, { force: true });
  const event = {
    name: 'literature_imported', task_type: 'research', source: 'trigger:literature',
    objective: 'AUDIT First metadata revision', anchor: 'rproj_audit:rlit_audit',
    fingerprint: 'revision-one', payload: { project_id: 'rproj_audit', literature_id: 'rlit_audit' },
  };
  const emitted = triggers.emitTriggerEvent({ dataDir, event, now: () => '2030-01-01T00:00:00.000Z' });
  const replay = triggers.emitTriggerEvent({ dataDir, event, now: () => '2030-01-01T00:00:01.000Z' });
  ok('same trigger source + fingerprint appends once',
    emitted.emitted && !replay.emitted && replay.deduplicated
      && readFileSync(intake, 'utf8').trim().split(/\r?\n/).length === 1);
  const failedAppend = triggers.emitTriggerEvent({
    dataDir, event: { ...event, objective: 'AUDIT failed append', fingerprint: 'revision-two' },
    appendImpl: () => { throw new Error('AUDIT synthetic append failure'); },
  });
  ok('failed trigger append leaves no intake line', !failedAppend.emitted);
  const recovered = triggers.emitTriggerEvent({
    dataDir, event: { ...event, objective: 'AUDIT failed append', fingerprint: 'revision-two' },
  });
  ok('retry after append failure writes the missing revision once',
    recovered.emitted && readFileSync(intake, 'utf8').trim().split(/\r?\n/).length === 2);
  const newRevision = triggers.emitTriggerEvent({
    dataDir, event: { ...event, objective: 'AUDIT revised metadata', fingerprint: 'revision-three' },
  });
  ok('a genuinely new metadata fingerprint creates a distinct intent',
    newRevision.emitted && newRevision.id !== emitted.id
      && readFileSync(intake, 'utf8').trim().split(/\r?\n/).length === 3);

  const children = Array.from({ length: 8 }, () => new Promise((resolveChild) => {
    const child = spawn(process.execPath, [FILE, '--emit-worker'], {
      env: { ...process.env, PLANNER_DATA_DIR: dataDir, SCHEDULE_LOOP_INTAKE_PATH: intake },
      windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'],
    });
    let out = '';
    let err = '';
    child.stdout.on('data', (chunk) => { out += String(chunk); });
    child.stderr.on('data', (chunk) => { err += String(chunk); });
    child.on('close', (code) => resolveChild({ code, out, err }));
  }));
  const concurrent = await Promise.all(children);
  const concurrentLines = readFileSync(intake, 'utf8').trim().split(/\r?\n/)
    .map((line) => JSON.parse(line)).filter((line) => line.text === 'AUDIT concurrent trigger');
  ok('concurrent trigger emitters produce exactly one intake line',
    concurrent.every((row) => row.code === 0) && concurrentLines.length === 1,
    JSON.stringify(concurrent));

  const snapshotMod = await import(pathToFileURL(join(ROOT, 'lib', 'workspace', 'snapshot.mjs')).href);
  const dupIntake = join(sandbox, 'duplicate-intents.jsonl');
  const duplicateLine = {
    schema: 'personal-os.schedule-loop.intake.v1', id: 'intent_legacy_duplicate',
    ts: '2030-01-01T00:00:00.000Z', source: 'cairn:workspace:system', task_type: 'research',
    text: 'AUDIT historical duplicate', payload: { task_intent: {
      intent_id: 'intent_legacy_duplicate', idempotency_key: 'legacy-key',
      task_type: 'research', source: 'system', objective: 'AUDIT historical duplicate',
      status: 'queued', created_at: '2030-01-01T00:00:00.000Z',
    } },
  };
  writeFileSync(dupIntake, `${JSON.stringify(duplicateLine)}\n${JSON.stringify(duplicateLine)}\n`, 'utf8');
  const snapshot = snapshotMod.loadWorkspaceSnapshot({
    dataDir: join(sandbox, 'empty-data'),
    env: { ...process.env, SCHEDULE_LOOP_INTAKE_PATH: dupIntake,
      WORKSPACE_RESEARCH_STATE_PATH: join(sandbox, 'missing-r.json'),
      WORKSPACE_LEARNING_STATE_PATH: join(sandbox, 'missing-l.json'),
      SCHEDULE_LOOP_PROJECTION_PATH: join(sandbox, 'missing-p.json') },
    now: () => Date.parse('2030-01-01T00:00:00.000Z'),
  });
  ok('read projection groups historical duplicate Intent identities without rewriting raw intake',
    snapshot.intents.length === 1 && snapshot.warnings.some((row) => row.code === 'intake_duplicate_intents_grouped')
      && readFileSync(dupIntake, 'utf8').trim().split(/\r?\n/).length === 2);
} finally {
  try { rmSync(sandbox, { recursive: true, force: true }); } catch { /* Windows profile/test cleanup */ }
}

console.log(`intake-closure-integrity.test: PASS (${passed})`);
