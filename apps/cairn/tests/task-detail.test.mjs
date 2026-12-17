import assert from 'node:assert/strict';
import test from 'node:test';

import {
  deriveWorkflowStage,
  normalizeWorkflowSteps,
} from '../public/task-detail-view.js';

test('workflow steps normalize executor, attempt and status fields from real Run records', () => {
  const steps = normalizeWorkflowSteps({
    steps: [
      { step_id: 'intake', name: 'Intake', executor: { kind: 'system', label: 'Cairn Intake' }, status: 'succeeded', duration_ms: 12 },
      { step_id: 'fix', name: 'Fix login test', executor: { kind: 'agent', label: 'Fix agent' }, status: 'running', attempts: 1, max_attempts: 2, duration_ms: 1400 },
    ],
  });
  assert.equal(steps.length, 2);
  assert.deepEqual(steps[1], {
    id: 'fix',
    name: 'Fix login test',
    executorKind: 'agent',
    executorLabel: 'Fix agent',
    status: 'running',
    attempts: 1,
    maxAttempts: 2,
    durationMs: 1400,
    error: '',
    receiptRef: null,
  });
});

test('overall and detail stages come from the recorded active Workflow node', () => {
  const running = deriveWorkflowStage({
    steps: [
      { step_id: 'plan', name: 'Plan patch', executor: { kind: 'agent', label: 'Planner' }, status: 'succeeded' },
      { step_id: 'fix', name: 'Fix login test', executor: { kind: 'agent', label: 'Fix agent' }, status: 'running', attempts: 1, max_attempts: 2 },
      { step_id: 'review', name: 'Your review', executor: { kind: 'human', label: 'User' }, status: 'queued' },
    ],
  });
  assert.equal(running.overall, 'Fix login test');
  assert.match(running.detail, /Fix agent · running/);
  assert.match(running.detail, /第 1\/2 次尝试/);

  const waiting = deriveWorkflowStage({
    steps: [
      { step_id: 'review', name: 'Approve change', executor: { kind: 'human', label: 'User' }, status: 'waiting_approval' },
    ],
  });
  assert.equal(waiting.overall, 'Approve change');
  assert.match(waiting.detail, /User · waiting approval/);
});

test('failed and final stages remain truthful when no step is active', () => {
  const failed = deriveWorkflowStage({
    steps: [
      { step_id: 'plan', name: 'Plan', executor: { kind: 'agent', label: 'Planner' }, status: 'succeeded' },
      { step_id: 'verify', name: 'Verify fix', executor: { kind: 'ability', label: 'Verifier' }, status: 'failed', error: 'two tests failed' },
    ],
  });
  assert.equal(failed.overall, 'Verify fix');
  assert.match(failed.detail, /two tests failed/);

  const complete = deriveWorkflowStage({
    steps: [
      { step_id: 'plan', name: 'Plan', executor: { kind: 'agent', label: 'Planner' }, status: 'succeeded' },
      { step_id: 'review', name: 'Accept output', executor: { kind: 'human', label: 'User' }, status: 'succeeded' },
      { step_id: 'skip', name: 'Unused cleanup', executor: { kind: 'agent', label: 'Cleaner' }, status: 'skipped' },
    ],
  });
  assert.equal(complete.overall, 'Accept output');
  assert.equal(deriveWorkflowStage({ steps: [] }).overall, 'Run 尚无步骤记录');
});

test('legacy node-shaped traces remain graph-readable', () => {
  const steps = normalizeWorkflowSteps({
    nodes: [
      { id: 'intake', role: 'Intake/Trigger', status: 'done' },
      { id: 'hitl_gate', role: 'HITL Gate', status: 'waiting' },
    ],
  });
  assert.equal(steps[0].name, 'Intake/Trigger');
  assert.equal(steps[0].executorLabel, 'System');
  assert.equal(steps[1].status, 'waiting');
});
