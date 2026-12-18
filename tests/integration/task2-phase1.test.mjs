import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import { createTask2SourceOwner } from '../../apps/cairn/lib/task2/source-owner.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
const UOS_ROOT = join(ROOT, 'systems', 'university-os');
const RELAY_ROOT = join(ROOT, 'services', 'agent-relay');
const PYTHON = process.env.PERSONAL_OS_PYTHON || 'python';
const COURSE_EXTERNAL = 'course:97780';

function cleanEnv() {
  const env = { ...process.env };
  for (const key of Object.keys(env)) {
    if (key.startsWith('SCHEDULE_LOOP') || key.startsWith('GIT_CONFIG_') || [
      'COLLAB_CONFIG_PATH', 'UNIVERSITY_OS_DATA', 'UOS_DATA_DIR',
    ].includes(key)) delete env[key];
  }
  env.PYTHONPATH = UOS_ROOT;
  return env;
}

function uosApi(dataDir, command, input = {}, { expectOk = true } = {}) {
  const proc = spawnSync(
    PYTHON,
    ['-X', 'utf8', '-m', 'university_os.task2_api', '--data-dir', dataDir],
    {
      cwd: UOS_ROOT,
      env: cleanEnv(),
      input: JSON.stringify({ command, input }),
      encoding: 'utf8',
      timeout: 60000,
    },
  );
  let payload;
  try { payload = JSON.parse(proc.stdout.trim()); } catch {
    throw new Error(`UOS API invalid JSON: ${proc.stdout}\n${proc.stderr}`);
  }
  if (expectOk) {
    assert.equal(proc.status, 0, `${command}: ${proc.stdout}\n${proc.stderr}`);
    assert.equal(payload.ok, true);
  }
  return payload;
}

function coordinator(dataDir, request, { expectOk = true } = {}) {
  const proc = spawnSync(
    PYTHON,
    ['-X', 'utf8', '-m', 'schedule_agents.task2_coordinator', '--data-dir', dataDir, '--python', PYTHON],
    {
      cwd: RELAY_ROOT,
      env: cleanEnv(),
      input: JSON.stringify(request),
      encoding: 'utf8',
      timeout: 60000,
    },
  );
  let payload;
  try { payload = JSON.parse(proc.stdout.trim()); } catch {
    throw new Error(`Relay coordinator invalid JSON: ${proc.stdout}\n${proc.stderr}`);
  }
  if (expectOk) assert.equal(proc.status, 0, `${proc.stdout}\n${proc.stderr}`);
  return payload;
}

function coordinatorFromCairn(env, sourceEventId, extra = {}) {
  const proc = spawnSync(
    PYTHON,
    [
      '-X', 'utf8', '-m', 'schedule_agents.task2_coordinator',
      '--data-dir', env.uosDir, '--python', PYTHON,
      '--cairn-data-dir', env.cairnDir, '--node', process.execPath,
    ],
    {
      cwd: RELAY_ROOT,
      env: cleanEnv(),
      input: JSON.stringify({ action: 'coordinate_source', source_event_id: sourceEventId, ...extra }),
      encoding: 'utf8',
      timeout: 60000,
    },
  );
  let payload;
  try { payload = JSON.parse(proc.stdout.trim()); } catch {
    throw new Error(`Relay source coordinator invalid JSON: ${proc.stdout}\n${proc.stderr}`);
  }
  assert.equal(proc.status, 0, `${proc.stdout}\n${proc.stderr}`);
  return payload;
}

function validateContract(name, instance) {
  const proc = spawnSync(
    PYTHON,
    ['-X', 'utf8', join(ROOT, 'tests', 'integration', 'validate_json_schema.py'),
      '--schema', join(ROOT, 'platform', 'contracts', 'v1', `task2-${name}.v1.schema.json`)],
    {
      cwd: ROOT,
      env: cleanEnv(),
      input: JSON.stringify(instance),
      encoding: 'utf8',
      timeout: 30000,
    },
  );
  assert.equal(proc.status, 0, `${name}: ${proc.stdout}\n${proc.stderr}`);
}

function fixture(t) {
  const root = mkdtempSync(join(tmpdir(), 'pos-task2-phase1-'));
  const cairnDir = join(root, 'cairn');
  mkdirSync(cairnDir, { recursive: true });
  const uosDir = join(root, 'uos');
  const cairn = createTask2SourceOwner({ dbPath: join(cairnDir, 'codex-planner.db') });
  t.after(() => {
    cairn.close();
    rmSync(root, { recursive: true, force: true });
  });
  const bootstrap = uosApi(uosDir, 'bootstrap_learning_course', {
    course_code: 'TASK2101', name: 'Task 2 Integration Course', semester: 'FA26',
  });
  const courseId = bootstrap.data.offering.id;
  const courseMapping = cairn.putMapping({
    source: 'canvas', connector_instance: 'canvas', entity_type: 'course',
    external_id: COURSE_EXTERNAL, status: 'resolved', basis: 'explicit_id',
    target_ref: { owner: 'uos.learning', kind: 'learning_course_offering', id: courseId },
  }).mapping;
  return { root, cairnDir, uosDir, cairn, courseId, courseMapping };
}

function assignmentEvent(env, {
  version = '2026-12-18T10:00:00Z',
  due = '2026-12-20T18:00:00+08:00',
  dueProvided = true,
  title = 'Lab 2 Report',
  status = 'active',
  artifactRefs = [],
} = {}) {
  const payload = {
    title,
    description: 'Write and submit the lab report',
    course_external_id: COURSE_EXTERNAL,
    course_id: '97780',
    status,
  };
  if (dueProvided) payload.due_at = due;
  return env.cairn.recordSourceEvent({
    source: 'canvas', connector_instance: 'canvas', entity_type: 'assignment',
    external_id: 'assignment:97780-101', source_version: version, payload,
    raw_status: status === 'cancelled' ? 'cancelled' : 'active',
    relations: [{ type: 'belongs_to', target_ref: { kind: 'external_course', id: COURSE_EXTERNAL } }],
    artifact_refs: artifactRefs,
  }).source_event;
}

function assignmentResolution(env, assignmentId = '') {
  const resolution = { course_mapping: env.courseMapping };
  if (assignmentId) {
    resolution.target_mapping = env.cairn.putMapping({
      source: 'canvas', connector_instance: 'canvas', entity_type: 'assignment',
      external_id: 'assignment:97780-101', status: 'resolved', basis: 'explicit_id',
      target_ref: { owner: 'uos.learning', kind: 'learning_assignment', id: assignmentId },
    }).mapping;
  }
  return resolution;
}

function artifactEvent(env, { version, digest, filename }) {
  const sourceEvent = env.cairn.recordSourceEvent({
    source: 'canvas', connector_instance: 'canvas', entity_type: 'artifact',
    external_id: 'file:9001', source_version: version,
    payload: { filename, content_sha256: digest, course_external_id: COURSE_EXTERNAL },
    relations: [
      { type: 'attachment_of', target_ref: { kind: 'external_assignment', id: 'assignment:97780-101' } },
    ],
  }).source_event;
  const artifact = env.cairn.registerArtifactVersion({
    source: 'canvas', connector_instance: 'canvas', external_id: 'file:9001',
    version, content_sha256: digest, filename, media_type: 'application/pdf',
    size_bytes: 1200 + digest.length, source_event_id: sourceEvent.source_event_id,
    course_external_id: COURSE_EXTERNAL,
    assignment_external_id: 'assignment:97780-101',
    storage_ref: `test://artifact/${version}`,
  });
  return { sourceEvent, artifact };
}

function examinationEvent(env, {
  version, title = 'CS101 Midterm', start = '2026-12-21T09:00:00+08:00',
  end = '2026-12-21T11:00:00+08:00', classification = 'EXAMINATION',
  status = 'active',
} = {}) {
  const payload = {
    title, course_external_id: COURSE_EXTERNAL, calendar_external_id: '55',
    academic_classification: classification, start_at: start, end_at: end,
    status,
  };
  if (status === 'cancelled') {
    delete payload.start_at;
    delete payload.end_at;
  }
  return env.cairn.recordSourceEvent({
    source: 'canvas', connector_instance: 'canvas', entity_type: 'examination',
    external_id: 'calendar_event:55', source_version: version, payload,
    raw_status: status === 'cancelled' ? 'cancelled' : 'active',
    relations: [
      { type: 'belongs_to', target_ref: { kind: 'external_course', id: COURSE_EXTERNAL } },
      { type: 'scheduled_as', target_ref: { kind: 'external_calendar_event', id: '55' } },
    ],
  }).source_event;
}

function examinationResolution(env, examinationId = '') {
  const resolution = { course_mapping: env.courseMapping };
  if (examinationId) {
    resolution.target_mapping = env.cairn.putMapping({
      source: 'canvas', connector_instance: 'canvas', entity_type: 'examination',
      external_id: 'calendar_event:55', status: 'resolved', basis: 'explicit_id',
      target_ref: { owner: 'uos.learning', kind: 'learning_examination', id: examinationId },
    }).mapping;
  }
  return resolution;
}

test('Canvas Assignment create, duplicate delivery and due-date projection update', (t) => {
  const env = fixture(t);
  const first = assignmentEvent(env);
  const created = coordinatorFromCairn(env, first.source_event_id);
  assert.equal(created.status, 'APPLIED');
  assert.deepEqual(created.change_set.operations.map((op) => op.operation), [
    'upsert_assignment', 'sync_assignment_deadline_projection',
  ]);
  assert.equal(created.receipts.length, 2);
  assert.equal(created.verifications.length, 2);
  const assignmentId = created.receipts.find((row) => row.owner === 'uos.learning').target_ref.id;
  assignmentResolution(env, assignmentId);
  const assignment = uosApi(env.uosDir, 'get_assignment', { assignment_id: assignmentId }).data;
  assert.equal(assignment.due_at, '2026-12-20T18:00:00+08:00');
  assert.equal(assignment.revision, 1);
  const projected = uosApi(env.uosDir, 'list_calendar_events').data.filter((row) => row.kind === 'assignment_deadline');
  assert.equal(projected.length, 1);
  assert.equal(projected[0].start_at, assignment.due_at);
  assert.equal(projected[0].read_only, true);
  assert.equal(projected[0].projection_source_revision, assignment.revision);
  validateContract('source-event', env.cairn.getSourceEvent(first.source_event_id));
  validateContract('entity-mapping', env.courseMapping);
  validateContract('state-change-set', created.change_set);
  for (const receipt of created.receipts) validateContract('action-receipt', receipt);
  for (const verification of created.verifications) validateContract('verification-result', verification);
  const directProjectionEdit = uosApi(env.uosDir, 'owner_command', {
    command: {
      schema: 'personal-os.owner-command.v1', command_id: 'cmd_direct_projection_cancel',
      correlation_id: 'test:projection-read-only', state_change_set_id: 'scs_direct',
      operation_id: 'op_direct', owner: 'uos.calendar', action: 'cancel_external_event',
      target_ref: { kind: 'calendar_event', id: projected[0].event_id }, expected_revision: 1,
      idempotency_key: 'test:direct-projection-cancel', submitted_at: '2026-12-18T10:10:00Z',
      payload: {},
    },
  }, { expectOk: false });
  assert.equal(directProjectionEdit.code, 'READ_ONLY_PROJECTION');
  assert.equal(
    uosApi(env.uosDir, 'get_calendar_event', { event_id: projected[0].event_id }).data.status,
    'ACTIVE',
  );

  const duplicate = coordinatorFromCairn(env, first.source_event_id);
  assert.equal(duplicate.status, 'APPLIED');
  assert.equal(uosApi(env.uosDir, 'list_learning_assessments').data.assignments.length, 1);

  const moved = assignmentEvent(env, {
    version: '2026-12-18T11:00:00Z', due: '2026-12-22T18:00:00+08:00',
  });
  const updated = coordinatorFromCairn(env, moved.source_event_id);
  assert.equal(updated.status, 'APPLIED');
  const read = uosApi(env.uosDir, 'get_assignment', { assignment_id: assignmentId }).data;
  assert.equal(read.due_at, '2026-12-22T18:00:00+08:00');
  assert.equal(read.revision, 2);
  const projections = uosApi(env.uosDir, 'list_calendar_events').data.filter((row) => row.kind === 'assignment_deadline');
  assert.equal(projections.length, 1);
  assert.equal(projections[0].event_id, projected[0].event_id);
  assert.equal(projections[0].start_at, read.due_at);
  assert.equal(projections[0].projection_source_revision, 2);
});

test('Artifact versions update the same external artifact and remain associated with Assignment and Course', (t) => {
  const env = fixture(t);
  const first = assignmentEvent(env);
  const created = coordinatorFromCairn(env, first.source_event_id);
  const assignmentId = created.receipts.find((row) => row.owner === 'uos.learning').target_ref.id;
  assignmentResolution(env, assignmentId);

  const v1 = artifactEvent(env, { version: 'v1', digest: 'A'.repeat(64), filename: 'rubric-v1.pdf' });
  const firstArtifact = coordinatorFromCairn(env, v1.sourceEvent.source_event_id);
  assert.equal(firstArtifact.status, 'APPLIED');
  const v2 = artifactEvent(env, { version: 'v2', digest: 'B'.repeat(64), filename: 'rubric-v2.pdf' });
  assert.equal(v2.artifact.artifact_id, v1.artifact.artifact_id);
  const secondArtifact = coordinatorFromCairn(env, v2.sourceEvent.source_event_id);
  assert.equal(secondArtifact.status, 'APPLIED');

  const assignment = uosApi(env.uosDir, 'get_assignment', { assignment_id: assignmentId }).data;
  assert.deepEqual(
    new Set(assignment.artifact_refs.map((ref) => ref.version_id)),
    new Set([v1.artifact.ref.version_id, v2.artifact.ref.version_id]),
  );
  const artifact = env.cairn.getArtifact(v1.artifact.artifact_id);
  assert.equal(artifact.current_version_id, v2.artifact.ref.version_id);
  assert.equal(artifact.course_external_id, COURSE_EXTERNAL);
  assert.equal(artifact.assignment_external_id, 'assignment:97780-101');
  assert.equal(artifact.versions.find((row) => row.version === 'v1').status, 'superseded');
  assert.equal(artifact.versions.find((row) => row.version === 'v2').status, 'available');
  validateContract('artifact-version', artifact.versions.find((row) => row.version === 'v2'));
  assert.equal(
    uosApi(env.uosDir, 'list_calendar_events').data.find((row) => row.kind === 'assignment_deadline').projection_source_revision,
    assignment.revision,
  );
});

test('Examination requires approval/rejection and updates or cancels the same Calendar event', (t) => {
  const env = fixture(t);
  const first = examinationEvent(env, { version: '2026-12-18T10:00:00Z' });
  const awaiting = coordinatorFromCairn(env, first.source_event_id);
  assert.equal(awaiting.status, 'AWAITING_APPROVAL');
  assert.equal(uosApi(env.uosDir, 'list_learning_assessments').data.examinations.length, 0);
  assert.equal(uosApi(env.uosDir, 'list_calendar_events').data.filter((row) => row.kind === 'examination').length, 0);

  const rejected = coordinatorFromCairn(env, first.source_event_id, {
    approval_decision: 'reject', approval_reason: 'not authorized',
  });
  assert.equal(rejected.status, 'REJECTED');
  assert.equal(uosApi(env.uosDir, 'list_learning_assessments').data.examinations.length, 0);

  const second = examinationEvent(env, {
    version: '2026-12-18T10:01:00Z', title: 'CS101 Midterm — confirmed',
  });
  const approved = coordinatorFromCairn(env, second.source_event_id, {
    approval_decision: 'approve', approval_reason: 'explicit examination import',
  });
  assert.equal(approved.status, 'APPLIED');
  const examId = approved.receipts.find((row) => row.owner === 'uos.learning').target_ref.id;
  const exam = uosApi(env.uosDir, 'get_examination', { examination_id: examId }).data;
  assert.equal(exam.academic_classification, 'EXAMINATION');
  assert.equal(Object.hasOwn(exam, 'start_at'), false);
  const firstCalendar = uosApi(env.uosDir, 'find_calendar_event', {
    source_system: 'canvas', external_id: '55', kind: 'examination',
  }).data;
  assert.equal(firstCalendar.learning_exam_id, examId);
  assert.equal(firstCalendar.revision, 1);

  const moved = examinationEvent(env, {
    version: '2026-12-18T11:00:00Z', title: 'CS101 Midterm (moved)',
    start: '2026-12-22T09:00:00+08:00', end: '2026-12-22T11:00:00+08:00',
  });
  examinationResolution(env, examId);
  const rescheduled = coordinatorFromCairn(env, moved.source_event_id, {
    approval_decision: 'approve', approval_reason: 'confirmed reschedule',
  });
  assert.equal(rescheduled.status, 'APPLIED');
  const eventsAfterMove = uosApi(env.uosDir, 'list_calendar_events').data.filter((row) => row.kind === 'examination');
  assert.equal(eventsAfterMove.length, 1);
  assert.equal(eventsAfterMove[0].event_id, firstCalendar.event_id);
  assert.equal(eventsAfterMove[0].start_at, '2026-12-22T09:00:00+08:00');
  assert.equal(eventsAfterMove[0].revision, 2);

  const cancelled = examinationEvent(env, {
    version: '2026-12-18T12:00:00Z', title: 'CS101 Midterm', status: 'cancelled',
  });
  const cancelledResult = coordinatorFromCairn(env, cancelled.source_event_id, {
    approval_decision: 'approve', approval_reason: 'confirmed cancellation',
  });
  assert.equal(cancelledResult.status, 'APPLIED');
  const eventsAfterCancel = uosApi(env.uosDir, 'list_calendar_events').data.filter((row) => row.kind === 'examination');
  assert.equal(eventsAfterCancel.length, 1);
  assert.equal(eventsAfterCancel[0].event_id, firstCalendar.event_id);
  assert.equal(eventsAfterCancel[0].status, 'CANCELLED');
  assert.equal(uosApi(env.uosDir, 'get_examination', { examination_id: examId }).data.status, 'CANCELLED');
});

test('Missing fields, ambiguous mappings and conflicting mappings fail closed without writes', (t) => {
  const env = fixture(t);
  const missing = assignmentEvent(env, { dueProvided: false });
  const needs = coordinatorFromCairn(env, missing.source_event_id);
  assert.equal(needs.status, 'NEEDS_CONTEXT');
  assert.equal(uosApi(env.uosDir, 'list_learning_assessments').data.assignments.length, 0);

  const ambiguous = env.cairn.putMapping({
    source: 'canvas', connector_instance: 'canvas', entity_type: 'course',
    external_id: 'course:ambiguous', status: 'ambiguous', basis: 'two_explicit_candidates',
    candidates: [
      { owner: 'uos.learning', kind: 'learning_course_offering', id: env.courseId },
      { owner: 'uos.learning', kind: 'learning_course_offering', id: 'lco_other' },
    ], reason: 'two explicit mappings require user context',
  }).mapping;
  const ambiguousEvent = env.cairn.recordSourceEvent({
    source: 'canvas', connector_instance: 'canvas', entity_type: 'assignment',
    external_id: 'assignment:ambiguous-1', source_version: 'v1',
    payload: { title: 'Ambiguous course item', due_at: null, course_external_id: 'course:ambiguous' },
  }).source_event;
  const ambiguousResult = coordinatorFromCairn(env, ambiguousEvent.source_event_id);
  assert.equal(ambiguousResult.status, 'NEEDS_CONTEXT');
  assert.equal(ambiguousResult.change_set.operations[0].classification, 'unresolved');
  assert.equal(ambiguousResult.change_set.context.mapping.status, 'ambiguous');

  assert.throws(() => env.cairn.putMapping({
    source: 'canvas', connector_instance: 'canvas', entity_type: 'course',
    external_id: COURSE_EXTERNAL, status: 'resolved', basis: 'conflicting_explicit_id',
    target_ref: { owner: 'uos.learning', kind: 'learning_course_offering', id: 'lco_conflict' },
  }), (error) => error.code === 'MAPPING_CONFLICT');
});

test('Owner CAS and idempotency semantics reject stale or conflicting commands', (t) => {
  const env = fixture(t);
  const command = {
    schema: 'personal-os.owner-command.v1', command_id: 'cmd_owner_1',
    correlation_id: 'test:owner-cas', state_change_set_id: 'scs_test', operation_id: 'op_test',
    owner: 'uos.learning', action: 'upsert_assignment',
    target_ref: { kind: 'learning_assignment', id: null }, expected_revision: 0,
    idempotency_key: 'owner-cas:create-assignment', submitted_at: '2026-12-18T10:00:00Z',
    payload: {
      course_offering_id: env.courseId, title: 'CAS Assignment',
      due_at: '2026-12-23T18:00:00+08:00', status: 'OPEN',
    },
  };
  const first = uosApi(env.uosDir, 'owner_command', { command });
  const assignmentId = first.target_ref.id;
  const replay = uosApi(env.uosDir, 'owner_command', { command });
  assert.equal(replay.idempotent, true);
  assert.equal(replay.target_ref.id, assignmentId);
  const conflictKey = uosApi(env.uosDir, 'owner_command', {
    command: { ...command, command_id: 'cmd_owner_same_key', payload: { ...command.payload, title: 'Changed' } },
  }, { expectOk: false });
  assert.equal(conflictKey.ok, false);
  assert.equal(conflictKey.code, 'IDEMPOTENCY_CONFLICT');
  const stale = uosApi(env.uosDir, 'owner_command', {
    command: {
      ...command,
      command_id: 'cmd_owner_stale', idempotency_key: 'owner-cas:stale-update',
      action: 'upsert_assignment', target_ref: { kind: 'learning_assignment', id: assignmentId },
      expected_revision: 99, payload: { title: 'Stale write' },
    },
  }, { expectOk: false });
  assert.equal(stale.ok, false);
  assert.equal(stale.code, 'REVISION_CONFLICT');
  assert.equal(uosApi(env.uosDir, 'get_assignment', { assignment_id: assignmentId }).data.title, 'CAS Assignment');
});

test('Cross-owner PARTIAL recovery retries only the failed Calendar operation and verifies read-back', (t) => {
  const env = fixture(t);
  const first = assignmentEvent(env);
  const created = coordinatorFromCairn(env, first.source_event_id);
  const assignmentId = created.receipts.find((row) => row.owner === 'uos.learning').target_ref.id;
  assignmentResolution(env, assignmentId);
  const projection = uosApi(env.uosDir, 'list_calendar_events').data.find((row) => row.kind === 'assignment_deadline');

  const moved = assignmentEvent(env, {
    version: '2026-12-18T13:00:00Z', due: '2026-12-24T18:00:00+08:00',
  });
  const planned = uosApi(env.uosDir, 'submit_source_event', {
    source_event: moved, resolution: assignmentResolution(env, assignmentId),
  });
  assert.equal(planned.change_set.status, 'APPROVED');

  // A concurrent owner-side projection rebuild advances the Calendar revision.
  const concurrent = uosApi(env.uosDir, 'owner_command', {
    command: {
      schema: 'personal-os.owner-command.v1', command_id: 'cmd_concurrent_projection',
      correlation_id: 'test:concurrent', state_change_set_id: 'scs_concurrent', operation_id: 'op_concurrent',
      owner: 'uos.calendar', action: 'sync_assignment_deadline_projection',
      target_ref: { kind: 'calendar_event', id: projection.event_id }, expected_revision: 1,
      idempotency_key: 'concurrent:projection-bump', submitted_at: '2026-12-18T13:00:01Z',
      payload: {
        assignment_id: assignmentId, title: 'Lab 2 Report', due_at: '2026-12-20T18:00:00+08:00',
        assignment_status: 'OPEN', assignment_revision: 2,
      },
    },
  });
  assert.equal(concurrent.applied_revision, 2);

  const partial = coordinatorFromCairn(env, moved.source_event_id);
  assert.equal(partial.status, 'PARTIAL');
  const learningReceipt = partial.receipts.find((row) => row.owner === 'uos.learning');
  const calendarReceipt = partial.receipts.find((row) => row.owner === 'uos.calendar');
  assert.equal(learningReceipt.execution_status, 'Succeeded');
  assert.equal(calendarReceipt.execution_status, 'Failed');
  assert.equal(calendarReceipt.error_code, 'REVISION_CONFLICT');
  const afterPartial = uosApi(env.uosDir, 'read_change_set', {
    change_set_id: partial.change_set.change_set_id,
  }).transaction;
  assert.equal(afterPartial.change_set.status, 'PARTIAL');
  assert.equal(afterPartial.recoveries[0].status, 'Partial');

  const recovered = coordinator(env.uosDir, {
    action: 'resume', change_set_id: partial.change_set.change_set_id,
    revision_overrides: { [calendarReceipt.operation_id]: 2 },
  });
  assert.equal(recovered.status, 'APPLIED');
  const finalState = uosApi(env.uosDir, 'read_change_set', {
    change_set_id: partial.change_set.change_set_id,
  }).transaction;
  assert.equal(finalState.change_set.status, 'APPLIED');
  assert.equal(finalState.recoveries.at(-1).status, 'Recovered');
  validateContract('recovery-record', finalState.recoveries.at(-1));
  assert.ok(finalState.recoveries.at(-1).skipped_succeeded_operations.includes(learningReceipt.operation_id));
  assert.deepEqual(finalState.recoveries.at(-1).retried_operation_ids, [calendarReceipt.operation_id]);
  assert.ok(finalState.verifications.some((row) => row.owner === 'uos.calendar' && row.status === 'verified'));
  const assignment = uosApi(env.uosDir, 'get_assignment', { assignment_id: assignmentId }).data;
  const projections = uosApi(env.uosDir, 'list_calendar_events').data.filter((row) => row.kind === 'assignment_deadline');
  assert.equal(projections.length, 1);
  assert.equal(projections[0].event_id, projection.event_id);
  assert.equal(projections[0].start_at, assignment.due_at);
  assert.equal(projections[0].projection_source_revision, assignment.revision);
  assert.equal(assignment.revision, 2);
});

test('Examination overlapping a locked Calendar event is classified as conflict and never silently overwritten', (t) => {
  const env = fixture(t);
  const locked = uosApi(env.uosDir, 'owner_command', {
    command: {
      schema: 'personal-os.owner-command.v1', command_id: 'cmd_locked_event',
      correlation_id: 'test:locked-event', state_change_set_id: 'scs_user', operation_id: 'op_user',
      owner: 'uos.calendar', action: 'upsert_external_event',
      target_ref: { kind: 'calendar_event', id: null }, expected_revision: 0,
      idempotency_key: 'test:create-locked-event', submitted_at: '2026-12-18T09:00:00Z',
      payload: {
        kind: 'calendar_event', source_system: 'user', external_id: 'appointment:1',
        title: 'Locked appointment', start_at: '2026-12-21T10:00:00+08:00',
        end_at: '2026-12-21T12:00:00+08:00', status: 'SCHEDULED', is_locked: true,
      },
    },
  });
  assert.equal(locked.applied_revision, 1);
  const exam = examinationEvent(env, { version: '2026-12-18T10:00:00Z' });
  const conflict = coordinatorFromCairn(env, exam.source_event_id, {
    approval_decision: 'reject', approval_reason: 'keep locked appointment',
  });
  assert.equal(conflict.status, 'REJECTED');
  assert.equal(conflict.change_set.operations.find((row) => row.owner === 'uos.calendar').classification, 'conflict');
  assert.deepEqual(conflict.change_set.context.conflicts.map((row) => row.event_id), [locked.target_ref.id]);
  assert.equal(uosApi(env.uosDir, 'list_learning_assessments').data.examinations.length, 0);
  const events = uosApi(env.uosDir, 'list_calendar_events').data;
  assert.equal(events.filter((row) => row.kind === 'examination').length, 0);
  assert.equal(events.find((row) => row.event_id === locked.target_ref.id).title, 'Locked appointment');
});

test('Relay coordinator contains no private-store writes and only calls the UOS API', () => {
  const source = readFileSync(join(RELAY_ROOT, 'schedule_agents', 'task2_coordinator.py'), 'utf8');
  assert.doesNotMatch(source, /from university_os\.(store|learning|calendar_schedule)|import (sqlite3|university_os\.store)/);
  assert.doesNotMatch(source, /open\([^\n]*['"](?:w|a)['"]|\.write_(?:text|bytes)\(|sqlite3\.connect/);
  assert.match(source, /"university_os\.task2_api"/);
  const runLoop = readFileSync(join(RELAY_ROOT, 'schedule_agents', 'run_loop.py'), 'utf8');
  assert.doesNotMatch(runLoop, /from university_os\.schedule_loop import (projection|writeback)/);
  assert.match(runLoop, /ScheduleLoopOwnerAPI/);
  assert.match(runLoop, /owner_api\.sync_projection\(args\.writeback_dir\)/);
});
