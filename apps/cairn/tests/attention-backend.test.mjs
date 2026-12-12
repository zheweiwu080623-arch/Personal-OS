// Canonical Canvas task + notification + UOS observation merge.
//   node tests/attention-backend.test.mjs
import { buildAttention, createAttentionRoutes } from '../lib/attention.mjs';

let failures = 0;
let checks = 0;
const ok = (label, cond, detail = '') => {
  checks += 1;
  if (!cond) {
    failures += 1;
    console.log('  FAIL ' + label + (detail ? ' -- ' + detail : ''));
  }
};
const eq = (label, a, b) => ok(label, JSON.stringify(a) === JSON.stringify(b),
  'got ' + JSON.stringify(a) + ' want ' + JSON.stringify(b));

const NOW = new Date(2026, 9, 23, 9, 0, 0, 0).getTime();
const TITLE = 'MATH1860J · Assignment 2';
const CANON = 'canvas:97780-2201';
const baseTask = {
  id: 'task-canvas-1', title: TITLE, due_at: '2026-10-23T20:00',
  priority: 1, status: 'todo', source: 'connector:canvas',
  created_at: NOW - 86400000, updated_at: NOW - 3600000,
};
const baseNotification = {
  id: 'n-canvas-1', title: TITLE, message: 'Canvas says unsubmitted',
  source: 'connector:canvas', external_id: '97780-2201',
  trigger_at: new Date(NOW - 7200000).toISOString(), enabled: 1,
  is_deleted: 0, created_at: NOW - 7200000, updated_at: NOW - 7200000,
};
const connectorRows = [{
  id: 'row-1', source: 'canvas', kind: 'task', external_id: '97780-2201',
  title: TITLE, due_at: '2026-10-23T20:00', is_deleted: 0,
  linked_task_id: 'task-canvas-1',
}];
const observation = (status, submitState, changeType = 'created') => ({
  id: 'obs_canvas_1', canonical_item_id: CANON,
  summary: TITLE + ' · ' + submitState, change_type: changeType,
  source: 'cairn:canvas', source_type: 'EXTERNAL_API',
  observed_at: '2026-10-23T01:00:00+00:00',
  last_changed_at: '2026-10-23T01:00:00+00:00',
  status, submit_state: submitState, previous_state: submitState === 'submitted' ? 'unsubmitted' : '',
  action_required: status !== 'RESOLVED', decision_kind: 'source_status',
  related_task_ref: 'ext:cairn:task:task-canvas-1',
  evidence_refs: ['ev_canvas_0001', 'ev_canvas_0002'],
  possible_task: { authority: 'MAPPED', confidence: 0.95 },
  possible_deadline: { date: '2026-10-23', time: '20:00' },
  confidence: 'MEDIUM', relevance: { score: 0.85, reasons: ['explicit Canvas mapping'] },
});

const store = (tasks = [baseTask], notifications = [baseNotification]) => {
  const writes = [];
  return {
    writes,
    listTasks: () => tasks,
    listEvents: () => [],
    listNotifications: () => notifications,
    listCourses: () => [],
    listAcademic: () => [],
    listConnectors: () => [{ source: 'canvas', status: 'ok', last_sync: NOW }],
    listPending: () => [],
    listDecisions: () => [],
    listConnectorData: () => connectorRows,
    createTask: (...a) => writes.push(['createTask', a]),
    updateTask: (...a) => writes.push(['updateTask', a]),
    createNotification: (...a) => writes.push(['createNotification', a]),
    updateNotification: (...a) => writes.push(['updateNotification', a]),
  };
};

console.log('attention-backend.test.mjs');

{
  const s = store();
  const payload = buildAttention({
    store: s, now: NOW, observations: [observation('ACTIONABLE', 'unsubmitted')],
    observationFeed: { ok: true, available: true, items: [], error: '' },
  });
  const cards = payload.now.items.filter((it) => it.canonical_item_id === CANON);
  eq('one canonical Canvas card', cards.length, 1);
  eq('task is primary authority', cards[0].ref_kind, 'task');
  ok('UOS observation is attached, not duplicated',
    cards[0].source_refs.includes('uos:observation:obs_canvas_1'));
  ok('evidence refs are attached',
    cards[0].evidence_refs.includes('uos:evidence:ev_canvas_0002'));
  ok('notification remains expandable in inbox',
    payload.inbox.items.some((it) => it.id === 'n-canvas-1'
      && it.canonical_item_id === CANON));
  ok('no second Canvas NOW card from notification',
    payload.now.items.filter((it) => it.ref_kind === 'notification'
      && it.canonical_item_id === CANON).length === 0);
  ok('read-only: no store write was called', s.writes.length === 0, JSON.stringify(s.writes));
  ok('observation feed availability is explicit', payload.observations.available === true);
}

{
  const s = store();
  const payload = buildAttention({
    store: s, now: NOW,
    observations: [observation('RESOLVED', 'submitted', 'status_changed')],
    observationFeed: { ok: true, available: true, items: [], error: '' },
  });
  const card = payload.now.items.find((it) => it.canonical_item_id === CANON);
  ok('submitted updates the same Canvas attention item', Boolean(card));
  eq('source resolution is explicit', card.decision_kind, 'source_resolved');
  eq('task completion is not claimed', card.next_action, 'review_task_completion');
  ok('why says completion remains contract-governed', card.why.includes('任务完成仍由判据决定'));
  eq('still one canonical Canvas card',
    payload.now.items.filter((it) => it.canonical_item_id === CANON).length, 1);
  ok('no write from submitted state', s.writes.length === 0);
}

{
  const rows = [
    { ...observation('ACTIONABLE', 'unsubmitted'), id: 'obs_a', canonical_item_id: 'canvas:1-1',
      summary: '同名作业', possible_deadline: { date: '2026-10-23' } },
    { ...observation('ACTIONABLE', 'unsubmitted'), id: 'obs_b', canonical_item_id: 'canvas:2-2',
      summary: '同名作业', possible_deadline: { date: '2026-10-23' } },
  ];
  const payload = buildAttention({ store: store([], []), now: NOW, observations: rows });
  const obsCards = payload.now.items.filter((it) => it.ref_kind === 'observation');
  eq('same title with different stable ids stays separate', obsCards.length, 2);
  ok('their canonical ids differ',
    new Set(obsCards.map((it) => it.canonical_item_id)).size === 2);
}

{
  const renamed = connectorRows.map((row) => ({ ...row, title: TITLE + ' (renamed)' }));
  const s = store();
  s.listConnectorData = () => renamed;
  const payload = buildAttention({
    store: s, now: NOW, observations: [observation('ACTIONABLE', 'unsubmitted')],
  });
  ok('stable linked task id survives an assignment title change',
    payload.now.items.filter((it) => it.canonical_item_id === CANON).length === 1
      && payload.now.items.find((it) => it.canonical_item_id === CANON).ref_kind === 'task');
}

{
  const sameTitleTask = { ...baseTask, id: 'unrelated', source: 'app' };
  const payload = buildAttention({
    store: store([sameTitleTask], []), now: NOW,
    observations: [observation('ACTIONABLE', 'unsubmitted')],
  });
  ok('topic similarity alone does not merge a task',
    payload.now.items.some((it) => it.ref_kind === 'task' && !it.canonical_item_id)
      && payload.now.items.some((it) => it.ref_kind === 'observation'
        && it.canonical_item_id === CANON));
}

{
  const seen = [];
  const write = (res, code, value) => seen.push({ code, value });
  const routes = createAttentionRoutes({
    store: store([], []), sendJson: write, readBody: async () => ({}),
    observationReader: async () => ({
      ok: true, available: true, error: '',
      items: [observation('ACTIONABLE', 'unsubmitted')],
    }),
  });
  await routes.handle({ method: 'GET' }, {});
  eq('route returns attention.v1', seen[0].value.schema, 'attention.v1');
  eq('route consumed the UOS observation feed',
    seen[0].value.observations.total, 1);
}

if (failures) {
  console.log('\nFAILURES: ' + failures);
  process.exit(1);
}
console.log('ALL PASS');
console.log('CHECKS: ' + checks);
