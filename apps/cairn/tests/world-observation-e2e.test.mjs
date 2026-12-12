// End-to-end synthetic slice:
// file + fake Canvas state -> UOS evidence/observation -> attention.v1.
// Requires UOS_PYTHON to point at the University OS interpreter.
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { buildAttention } from '../lib/attention.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, '..', '..');
const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'uos-cairn-e2e-'));
const out = path.join(temp, 'feed.json');
const python = process.env.UOS_PYTHON || 'python';
const helper = path.join(root, 'university-os', 'tests', 'e2e_observation_feed.py');
let failures = 0;
let checks = 0;
const ok = (label, cond, detail = '') => {
  checks += 1;
  if (!cond) { failures += 1; console.log('  FAIL ' + label + (detail ? ' -- ' + detail : '')); }
};

console.log('world-observation-e2e.test.mjs');
try {
  const stdout = execFileSync(python, [
    '-X', 'utf8', helper, '--data-dir', temp, '--out', out,
  ], { encoding: 'utf8', timeout: 30000 });
  ok('Python UOS E2E helper reports ok', JSON.parse(stdout.trim()).ok === true, stdout);
  const payload = JSON.parse(fs.readFileSync(out, 'utf8'));
  const feed = payload.feed;
  const canvas = feed.data.items.find((row) => row.canonical_item_id === 'canvas:97780-2299');
  const file = feed.data.items.find((row) => String(row.canonical_item_id || '').startsWith('filesystem:'));
  ok('Canvas item resolves after submitted state', canvas.status === 'RESOLVED');
  ok('Canvas evidence remains attached', canvas.evidence_refs.length >= 2);
  ok('file modification remains a separate canonical item', file.change_type === 'modified');
  ok('two observation runs have stable IDs', payload.runs.length === 2 && payload.runs[0] !== payload.runs[1]);

  const now = new Date(2026, 9, 23, 9, 0, 0, 0).getTime();
  const title = payload.fixture.canvas_title;
  const store = {
    listTasks: () => [{
      id: 'task-e2e', title, due_at: '2026-10-23T20:00', priority: 1,
      status: 'todo', source: 'connector:canvas', created_at: now - 86400000,
    }],
    listNotifications: () => [{
      id: 'notif-e2e', title, message: 'synthetic', source: 'connector:canvas',
      external_id: '97780-2299', trigger_at: new Date(now - 3600000).toISOString(),
      enabled: 1, is_deleted: 0, created_at: now - 3600000,
    }],
    listEvents: () => [], listCourses: () => [], listAcademic: () => [],
    listConnectors: () => [{ source: 'canvas', status: 'ok', last_sync: now }],
    listPending: () => [], listDecisions: () => [],
    listConnectorData: () => [{
      source: 'canvas', kind: 'task', external_id: '97780-2299', title, is_deleted: 0,
    }],
  };
  const attention = buildAttention({
    store, now, observations: feed.data.items,
    observationFeed: { ok: true, available: true, error: '', items: feed.data.items },
  });
  const cards = attention.now.items.filter((row) => row.canonical_item_id === 'canvas:97780-2299');
  ok('one unified Canvas card reaches attention', cards.length === 1, JSON.stringify(cards));
  ok('task remains primary while evidence is linked',
    cards[0].ref_kind === 'task' && cards[0].evidence_refs.length >= 2);
  ok('attention says source resolved without claiming task completion',
    cards[0].decision_kind === 'source_resolved'
      && cards[0].next_action === 'review_task_completion');
} finally {
  fs.rmSync(temp, { recursive: true, force: true });
}

if (failures) {
  console.log('\nFAILURES: ' + failures);
  process.exit(1);
}
console.log('ALL PASS');
console.log('CHECKS: ' + checks);
