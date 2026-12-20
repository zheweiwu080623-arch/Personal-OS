import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { listTaskCommands } from '../lib/workspace/command-service.mjs';
import { renderProjectEnrichment, renderTaskEnrichment, R2_OWNER_GAPS } from '../public/v13/r2-workspace.js';

test('R2 command inbox reader exposes queued command and acceptance request without claiming applied state', () => {
  const root = mkdtempSync(join(tmpdir(), 'personal-os-r2-command-reader-'));
  const inbox = join(root, 'schedule-loop-inbox');
  mkdirSync(inbox, { recursive: true });
  writeFileSync(join(inbox, 'command-cmd_test01.json'), JSON.stringify({
    schema: 'personal-os.workspace-command.v1', command_id: 'cmd_test01', task_id: 'task_test01',
    command: 'start', expected_revision: 7, idempotency_key: 'test-key-1', commanded_at: '2026-12-20T10:00:00Z', commanded_by: 'user',
  }));
  writeFileSync(join(inbox, 'receipt-accept_test01.json'), JSON.stringify({
    schema: 'personal-os.workspace-receipt-accept.v1', accept_id: 'accept_test01', task_id: 'task_test01',
    receipt_id: 'receipt_test01', requested_at: '2026-12-20T10:01:00Z', requested_by: 'user',
  }));
  try {
    const result = listTaskCommands('task_test01', { dataDir: root, env: {} });
    assert.equal(result.ok, true);
    assert.equal(result.items.length, 2);
    assert.equal(result.items.every((item) => item.status === 'queued'), true);
    assert.equal(result.items.some((item) => item.command === 'start'), true);
    assert.equal(result.items.some((item) => item.command === 'accept_receipt'), true);
    assert.equal(result.items.some((item) => item.status === 'applied'), false);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

test('R2 Project enrichment renders actual Owner fields and explicit unavailable collections', () => {
  const html = renderProjectEnrichment({
    detail: { project: { ref: { kind: 'research_project', id: 'r1' } }, task_counts: { open: 2, blocked: 1, done: 3, total: 5 }, unlinked_runs: [] },
    raw: { project: { research_area: 'HCI', motivation: 'Improve research continuity', stage: 'PILOT', maturity: 'LITERATURE_SUPPORTED', next_action: 'Run pilot', open_questions: ['Which baseline?'], updated_at: '2026-12-20T00:00:00Z' } },
    errors: [],
  });
  assert.match(html, /Improve research continuity/);
  assert.match(html, /PILOT/);
  assert.match(html, /Run pilot/);
  assert.match(html, /Which baseline/);
  assert.match(html, /Decisions/);
  assert.match(html, /Not exposed by the current Owner API/);
  assert.match(html, /OPEN<\/small><b>2/);
});

test('R2 Task enrichment separates observed state, Evidence, receipts and queued commands', () => {
  const html = renderTaskEnrichment({
    workspace: {
      task: { task_id: 'task_r2', objective: 'Close the owner-backed task loop' },
      domain_payload: { data: { next_action: 'Await owner readback' } },
      activity: [{ kind: 'execution_receipt', status: 'observed' }],
      evidence_refs: ['evidence:ev1'], artifacts: [{ artifact_id: 'artifact_1' }], workflow_runs: [{ run_id: 'run_1', run_status: 'Succeeded' }],
      receipts: [{ receipt_id: 'receipt_1', execution_status: 'Succeeded', verification_status: 'verified', acceptance_status: 'pending' }],
    },
    commandInbox: { items: [{ receipt_kind: 'command', receipt_id: 'cmd_1', command: 'request_review', status: 'queued' }] },
    errors: [],
  });
  assert.match(html, /Close the owner-backed task loop/);
  assert.match(html, /Await owner readback/);
  assert.match(html, /Evidence · evidence:ev1/);
  assert.match(html, /Artifact · artifact_1/);
  assert.match(html, /receipt_1/);
  assert.match(html, /request_review/);
  assert.match(html, /queued/);
  assert.match(html, /HTTP 202 and file presence do not mean the Task changed/);
  assert.equal(R2_OWNER_GAPS.includes('formal Task create from TaskIntent'), true);
});
