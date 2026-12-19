// Closed Cairn bridge and pure Winter UI rendering checks.

import { createLearningRoutes } from '../lib/routes/learning.mjs';
import {
  filterTasks,
  formatMinutes,
  renderWinterApp,
} from '../modules/learning-hub/learning-winter.js';

let failures = 0;
const ok = (label, condition, detail = '') => {
  if (condition) console.log(`  PASS ${label}`);
  else {
    failures += 1;
    console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`);
  }
};

console.log('winter-preparation.test.mjs');

ok('duration formatter preserves hour/minute meaning',
  formatMinutes(75) === '1h 15m' && formatMinutes(120) === '2h' && formatMinutes(0) === '0 min');

const calls = [];
const routes = createLearningRoutes({
  dataDir: 'unused',
  sendJson: (res, code, body) => { res.code = code; res.body = body; },
  readBody: async (req) => req.body || {},
  runAction: async (action, payload, options) => {
    calls.push({ action, payload, options });
    return { ok: true, data: { action, payload } };
  },
});
const response = () => ({ code: null, body: null });
const request = (method, body) => ({ method, body });
const url = (path) => new URL(`http://127.0.0.1:3210${path}`);

const snapshot = response();
await routes.handleLearning(request('GET'), snapshot, url('/api/learning/winter'));
ok('winter snapshot is a closed read action',
  snapshot.code === 200 && calls.at(-1)?.action === 'winter_snapshot');

const bootstrap = response();
await routes.handleLearning(request('POST', {}), bootstrap, url('/api/learning/winter/bootstrap'));
ok('winter bootstrap is exposed as its own action',
  bootstrap.code === 200 && calls.at(-1)?.action === 'winter_bootstrap');

const workflow = response();
await routes.handleLearning(
  request('POST', { workflow_state: 'IN_PROGRESS', task_id: 'lu_override' }),
  workflow,
  url('/api/learning/winter/tasks/lu_winter/workflow'),
);
ok('task workflow binds the path task id and accepts only a state field',
  workflow.code === 200
    && calls.at(-1)?.action === 'winter_update_task'
    && calls.at(-1)?.payload.task_id === 'lu_winter'
    && calls.at(-1)?.payload.workflow_state === 'IN_PROGRESS'
    && !('task_id' in Object.fromEntries(Object.entries(calls.at(-1).payload).filter(([, value]) => value === 'lu_override'))));

const reorder = response();
await routes.handleLearning(
  request('POST', { ordered_task_ids: ['lu_1', 'lu_2'] }),
  reorder,
  url('/api/learning/winter/tracks/mathematical_foundations/reorder'),
);
ok('track reorder maps its bounded id and task array',
  reorder.code === 200
    && calls.at(-1)?.action === 'winter_reorder_tasks'
    && calls.at(-1)?.payload.track_id === 'mathematical_foundations'
    && calls.at(-1)?.payload.ordered_task_ids.length === 2);

const evidence = response();
await routes.handleLearning(
  request('POST', {
    task_id: 'lu_winter',
    evidence_type: 'EXPLANATION',
    outcome: 'SUCCESSFUL',
    scope: 'STANDARD',
    target_level: 1,
    content: 'A complete explanation.',
    concept_ids: ['kc_logic'],
  }),
  evidence,
  url('/api/learning/winter/evidence'),
);
ok('winter evidence flows through the fixed action allowlist',
  evidence.code === 200
    && calls.at(-1)?.action === 'winter_record_evidence'
    && calls.at(-1)?.payload.evidence_type === 'EXPLANATION'
    && calls.at(-1)?.payload.target_level === 1);

const unknown = response();
await routes.handleLearning(
  request('POST', {}),
  unknown,
  url('/api/learning/winter/run-arbitrary-command'),
);
ok('unknown winter paths stay closed', unknown.code === 404 && unknown.body.code === 'NOT_FOUND');

const uninitialized = renderWinterApp({ initialized: false, preview: { tasks: 43 } });
ok('uninitialized UI requires an explicit bootstrap and makes no progress claim',
  uninitialized.includes('初始化 Winter Preparation')
    && uninitialized.includes('不会创建任何 Evidence'));

const conceptBase = {
  id: 'kc_logic', concept_key: 'logic', title: 'Logic', summary: 'Truth tables.',
  target_level: 3, mastery_level: 0, needs_review: false, last_review_note: '',
  supporting_evidence_ids: [], mastery_history: [], evidence_count: 0,
  linked_task_keys: ['M1'], is_weak: true,
};
const taskBase = {
  id: 'lu_m1', task_key: 'M1', track_id: 'mathematical_foundations',
  title: 'Understand propositions', objective: 'Translate statements.', why_matters: 'Proofs need precise logic.',
  estimated_minutes: 75, optional: false, suggested_week: 1, priority: 10, order: 0,
  workflow_state: 'NOT_STARTED', derived_status: 'AVAILABLE', blocked_by_task_keys: [],
  prerequisite_tasks: [], prerequisite_concepts: [], steps: ['Read', 'Build', 'Rewrite'],
  required_exercises: ['Table', 'Example'], expected_output: 'Truth-table sheet.',
  acceptance_criteria: ['Complete', 'Correct', 'Clear'], resources: [], linked_concepts: [conceptBase],
  related_tasks: [], evidence_count: 0, successful_evidence_count: 0, evidence_missing: false,
  evidence: [], can_move_up: false, can_move_down: false,
};
const fixture = {
  initialized: true,
  generated_at: '2026-12-19T00:00:00Z',
  project: { id: 'lp_winter', title: 'Winter Preparation', objective: 'Foundations only.' },
  plan: { weeks: 6, weekly_target_minutes: [480, 600] },
  tracks: [{ id: 'mathematical_foundations', short_title: 'Mathematical Foundations', title: 'Mathematical Foundations', purpose: 'Logic.', icon: '∴' }],
  tasks: [taskBase, { ...taskBase, id: 'lu_m2', task_key: 'M2', title: 'Blocked task', derived_status: 'BLOCKED', blocked_by_task_keys: ['M1'] }],
  resources: [], concepts: [conceptBase], evidence: [],
  journey: [{ week: 1, label: 'Week 1', target_min_minutes: 480, target_max_minutes: 600, planned_minutes: 75, completed_minutes: 0, task_ids: ['lu_m1'], task_keys: ['M1'], mostly_completed: false }],
  progress: {
    completed_required: 0, required_total: 41, total_required_minutes: 3255,
    completed_required_minutes: 0, evidence_recorded: 0, needs_review_required: 0,
    available_required: 1, blocked_required: 1, mastery_distribution: { L0: 1, L1: 0, L2: 0, L3: 0 },
  },
  available_now: ['M1'], blocked: ['M2'], needs_review: [], evidence_missing: [],
  weak_concepts: [{ concept_key: 'logic', title: 'Logic', mastery_level: 0, target_level: 3, linked_task_keys: ['M1'] }],
  review_concepts: [],
  next_action: { kind: 'TASK', task_id: 'lu_m1', task_key: 'M1', title: 'Understand propositions', reason: 'Available.' },
  integration_project: { title: 'Integration', description: 'Small project.', tasks: [], task_keys: ['P1', 'P2', 'P3'] },
};

const taskHtml = renderWinterApp(fixture, { view: 'tasks', activeTaskId: 'lu_m1' });
for (const marker of [
  'WINTER PREPARATION',
  'Understand propositions',
  '学习目标',
  '为什么这个任务重要',
  '前置概念与先修任务',
  '关联讲义与资源',
  '推荐学习步骤',
  '要求练习',
  '预期产出',
  '完成标准',
  '关联概念与任务',
  '进度与掌握证据',
  '记录掌握证据',
]) {
  ok(`task-first renderer contains ${marker}`, taskHtml.includes(marker));
}
ok('default focus filter shows actionable tasks and hides blocked tasks',
  filterTasks(fixture, 'focus').map((task) => task.task_key).join(',') === 'M1');
ok('blocked filter exposes the dependency-blocked task',
  filterTasks(fixture, 'blocked').map((task) => task.task_key).join(',') === 'M2');
ok('unsafe task text is escaped',
  renderWinterApp({ ...fixture, project: { ...fixture.project, title: '<img src=x onerror=1>' } }, { activeTaskId: 'lu_m1' })
    .includes('&lt;img src=x onerror=1&gt;'));

const resources = renderWinterApp(fixture, { view: 'resources', activeTaskId: 'lu_m1' });
ok('resource view states the no-fabrication boundary',
  resources.includes('CENTRAL RESOURCE LIBRARY') && resources.includes('缺失的官方材料保持 PENDING'));
const concepts = renderWinterApp(fixture, { view: 'concepts', activeTaskId: 'lu_m1' });
ok('concept view separates evidence from task completion',
  concepts.includes('Task 完成不会自动升级概念') && concepts.includes('L0 · Unseen'));
const journey = renderWinterApp(fixture, { view: 'journey', activeTaskId: 'lu_m1' });
ok('journey view says winter only and no daily schedule',
  journey.includes('WINTER ONLY') && journey.includes('没有每日硬排程'));

if (failures) {
  console.error(`\n${failures} failure(s)`);
  process.exit(1);
}
console.log('  PASS all Winter Preparation route/render checks');
