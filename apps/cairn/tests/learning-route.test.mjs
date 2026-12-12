// Cairn ↔ University OS Learning bridge contract tests.

import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import {
  buildLearningArgv,
  createLearningRoutes,
  redactLearningResponse,
  runLearningAction,
} from '../lib/routes/learning.mjs';

let failures = 0;
const ok = (label, condition, detail = '') => {
  if (condition) console.log(`  PASS ${label}`);
  else {
    failures += 1;
    console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`);
  }
};

const root = mkdtempSync(join(process.env.PLANNER_TEST_TMP || tmpdir(), 'learning-route-'));
const fake = join(root, 'fake-learning.js');
writeFileSync(fake, `
let raw = '';
process.stdin.on('data', (chunk) => { raw += chunk; });
process.stdin.on('end', () => {
  const req = JSON.parse(raw || '{}');
  process.stdout.write(JSON.stringify({
    schema: 'uos.learning.bridge.v1',
    ok: true,
    action: req.action,
    data: { payload: req.payload || {} },
  }));
});
`, 'utf8');

console.log('learning-route.test.mjs');

const argv = buildLearningArgv({
  flags: ['-X', 'utf8'],
  runPy: '/uos/run.py',
  dataDir: '/uos/data',
});
ok('argv uses fixed Learning bridge subcommand',
  JSON.stringify(argv) === JSON.stringify([
    '-X', 'utf8', '/uos/run.py', '--data-dir', '/uos/data',
    'learning', 'api', '--stdin',
  ]), JSON.stringify(argv));

const bridge = await runLearningAction('create_project', { title: 'A' }, {
  runtime: {
    python: process.execPath,
    flags: [],
    runPy: fake,
    dataDir: root,
    missing: [],
  },
  timeoutMs: 3000,
});
ok('real stdin bridge preserves the action payload',
  bridge.ok === true && bridge.data.payload.title === 'A', JSON.stringify(bridge));

const rejected = await runLearningAction('drop_database', {}, {
  runtime: { python: 'never', runPy: 'never', dataDir: 'never', missing: [] },
});
ok('unknown Learning action is rejected before spawning',
  rejected.ok === false && rejected.code === 'VALIDATION_ERROR');

const redacted = redactLearningResponse({
  interaction: {
    id: 'lint_1',
    compiled_prompt: 'PRIVATE_COMPILED_PROMPT',
    task_spec: { task_type: 'EXPLAIN_CONCEPT' },
  },
  history: [{ compiled_prompt: 'PRIVATE_HISTORY_PROMPT', status: 'COMPLETED' }],
});
ok('Learning API responses omit the compiled prompt recursively',
  !JSON.stringify(redacted).includes('PRIVATE_')
    && redacted.interaction.id === 'lint_1'
    && redacted.interaction.task_spec.task_type === 'EXPLAIN_CONCEPT'
    && redacted.history[0].status === 'COMPLETED');

const calls = [];
const routes = createLearningRoutes({
  dataDir: root,
  sendJson: (res, code, body) => { res.code = code; res.body = body; },
  readBody: async (req) => req.body || {},
  runAction: async (action, payload, options) => {
    calls.push({ action, payload, options });
    if (action === 'get_project') {
      return { ok: false, code: 'NOT_FOUND', error: 'not found' };
    }
    return { ok: true, data: { action, payload } };
  },
});
const response = () => ({ code: null, body: null });
const request = (method, body) => ({ method, body });
const url = (path) => new URL(`http://127.0.0.1:3210${path}`);

const home = response();
await routes.handleLearning(request('GET'), home, url('/api/learning/home'));
ok('home routes to the UOS-owned home action',
  home.code === 200 && calls.at(-1)?.action === 'home');

const create = response();
await routes.handleLearning(request('POST', { title: '项目', objective: '目标' }),
  create, url('/api/learning/projects'));
ok('project creation posts bounded user fields through the bridge',
  create.code === 200 && calls.at(-1)?.action === 'create_project'
    && calls.at(-1)?.payload.title === '项目');

const addUnit = response();
await routes.handleLearning(request('POST', {
  title: '单元', objective: '学习', project_id: 'lp_override',
}),
  addUnit, url('/api/learning/projects/lp_123/units'));
ok('unit creation binds to the path project id',
  addUnit.code === 200 && calls.at(-1)?.action === 'add_unit'
    && calls.at(-1)?.payload.project_id === 'lp_123');

const start = response();
await routes.handleLearning(request('POST', {}), start,
  url('/api/learning/units/lu_123/start'));
ok('start session maps the unit id and rejects no arbitrary command',
  start.code === 200 && calls.at(-1)?.action === 'start_session'
    && calls.at(-1)?.payload.unit_id === 'lu_123');

const evidence = response();
await routes.handleLearning(request('POST', {
  answer: '原始回答', notes: '笔记', self_assessment: 'UNDERSTOOD',
}), evidence, url('/api/learning/sessions/ls_123/evidence'));
ok('evidence route preserves raw answer, notes and self assessment',
  evidence.code === 200 && calls.at(-1)?.action === 'save_evidence'
    && calls.at(-1)?.payload.answer === '原始回答');

const endSession = response();
await routes.handleLearning(request('POST', {
  note: '完成一次真实学习', self_assessment: 'FAMILIAR',
}), endSession, url('/api/learning/sessions/ls_123/end'));
ok('end-session route persists the optional note and binds the path id',
  endSession.code === 200 && calls.at(-1)?.action === 'end_session'
    && calls.at(-1)?.payload.session_id === 'ls_123'
    && calls.at(-1)?.payload.note === '完成一次真实学习');

const startAssessment = response();
await routes.handleLearning(request('POST', {
  session_id: 'ls_123',
  answer: '缩放控制方差。',
  assessment_operation_id: 'examiner-operation-1',
}), startAssessment, url('/api/learning/assessments'));
ok('assessment start is a closed operation with a stable client operation id',
  startAssessment.code === 200 && calls.at(-1)?.action === 'start_learning_assessment'
    && calls.at(-1)?.payload.assessment_operation_id === 'examiner-operation-1');

const executeAssessment = response();
await routes.handleLearning(request('POST', { force: false }), executeAssessment,
  url('/api/learning/assessments/lact_assessment/execute'));
ok('assessment execution preserves the operation id and long timeout',
  executeAssessment.code === 200
    && calls.at(-1)?.action === 'execute_learning_assessment'
    && calls.at(-1)?.payload.activity_id === 'lact_assessment'
    && calls.at(-1)?.options?.timeoutMs === 240000);

const getAssessment = response();
await routes.handleLearning(request('GET'), getAssessment,
  url('/api/learning/assessments/lact_assessment'));
ok('assessment status can be recovered after restart',
  getAssessment.code === 200 && calls.at(-1)?.action === 'get_learning_assessment'
    && calls.at(-1)?.payload.activity_id === 'lact_assessment');

const missing = response();
await routes.handleLearning(request('GET'), missing,
  url('/api/learning/projects/lp_missing'));
ok('UOS NOT_FOUND is returned as HTTP 404',
  missing.code === 404 && missing.body.code === 'NOT_FOUND');

const unknown = response();
await routes.handleLearning(request('DELETE'), unknown,
  url('/api/learning/projects/lp_123'));
ok('unsupported HTTP methods are a closed 404',
  unknown.code === 404 && unknown.body.code === 'NOT_FOUND');

const compile = response();
await routes.handleLearning(request('POST', { message: '为什么？' }), compile,
  url('/api/learning/compiler/compile'));
ok('compiler compile is exposed through a closed action',
  compile.code === 200 && calls.at(-1)?.action === 'compile_learning_request'
    && calls.at(-1)?.payload.message === '为什么？');

const bootstrap = response();
await routes.handleLearning(request('POST', {}), bootstrap,
  url('/api/learning/portfolio/bootstrap'));
ok('portfolio bootstrap is a closed idempotent action',
  bootstrap.code === 200 && calls.at(-1)?.action === 'bootstrap_learning_portfolio');

const portfolio = response();
await routes.handleLearning(request('GET'), portfolio,
  url('/api/learning/portfolio'));
ok('portfolio projection is read through the Learning bridge',
  portfolio.code === 200 && calls.at(-1)?.action === 'learning_portfolio');

const toeflBootstrap = response();
await routes.handleLearning(request('POST', { sources: [] }), toeflBootstrap,
  url('/api/learning/toefl/bootstrap'));
ok('TOEFL Pack bootstrap is a bounded UOS action',
  toeflBootstrap.code === 200 && calls.at(-1)?.action === 'bootstrap_toefl_pack');

const toeflProfile = response();
await routes.handleLearning(request('PATCH', { target_overall: 'UNKNOWN' }), toeflProfile,
  url('/api/learning/toefl/profile'));
ok('TOEFL profile updates preserve explicit fields',
  toeflProfile.code === 200 && calls.at(-1)?.action === 'update_toefl_profile'
    && calls.at(-1)?.payload.patch.target_overall === 'UNKNOWN');

const toeflSkill = response();
await routes.handleLearning(request('POST', {
  baseline_state: 'NOT_ASSESSED',
}), toeflSkill, url('/api/learning/toefl/skills/reading'));
ok('TOEFL four-skill state is updated through a closed action',
  toeflSkill.code === 200 && calls.at(-1)?.action === 'set_toefl_skill_baseline'
    && calls.at(-1)?.payload.skill === 'reading');

const materialList = response();
await routes.handleLearning(request('GET'), materialList,
  url('/api/learning/materials?state=PENDING&limit=20'));
ok('External Learning Inbox is available through the bridge',
  materialList.code === 200
    && calls.at(-1)?.action === 'list_external_materials'
    && calls.at(-1)?.payload.state === 'PENDING');

const materialClassify = response();
await routes.handleLearning(request('POST', {
  project_id: 'lp_toefl',
  toefl_skill: 'reading',
}), materialClassify, url('/api/learning/materials/lmat_path/classify'));
ok('Pending material classification is user-confirmed and project-bounded',
  materialClassify.code === 200
    && calls.at(-1)?.action === 'classify_external_material'
    && calls.at(-1)?.payload.patch.project_id === 'lp_toefl');

const adaptation = response();
await routes.handleLearning(request('GET'), adaptation,
  url('/api/learning/units/lu_path/adaptation'));
ok('Adaptive recommendation is a deterministic UOS action',
  adaptation.code === 200
    && calls.at(-1)?.action === 'recommend_learning_adaptation'
    && calls.at(-1)?.payload.unit_id === 'lu_path');

const adaptationDecision = response();
await routes.handleLearning(request('POST', {
  proposal: { id: 'lad_path', kind: 'TARGETED_REMEDIATION' },
  decision: 'ACCEPTED',
}), adaptationDecision, url('/api/learning/units/lu_path/adaptation/decide'));
ok('Adaptive path changes require an explicit decision',
  adaptationDecision.code === 200
    && calls.at(-1)?.action === 'decide_learning_adaptation'
    && calls.at(-1)?.payload.decision === 'ACCEPTED');

const addCourse = response();
await routes.handleLearning(request('POST', {
  course_code: 'CS2000J', semester: 'SP27',
}), addCourse, url('/api/learning/courses'));
ok('fast course onboarding posts a bounded course request',
  addCourse.code === 200 && calls.at(-1)?.action === 'add_course_offering'
    && calls.at(-1)?.payload.course_code === 'CS2000J');

const batchCourse = response();
await routes.handleLearning(request('POST', {
  courses: [{ course_code: 'BIO2000J', semester: 'SP27' }],
}), batchCourse, url('/api/learning/courses/batch'));
ok('batch course onboarding preserves the course list',
  batchCourse.code === 200 && calls.at(-1)?.action === 'batch_add_course_offerings'
    && calls.at(-1)?.payload.courses.length === 1);

const syncResources = response();
await routes.handleLearning(request('POST', {
  resources: [{ course_code: 'ENGL1000J', semester: 'FA26', resource_refs: [] }],
}), syncResources, url('/api/learning/courses/resources/sync'));
ok('course resource synchronization is a closed action',
  syncResources.code === 200 && calls.at(-1)?.action === 'sync_course_resources');

const archiveCourse = response();
await routes.handleLearning(request('PATCH', { status: 'ARCHIVED' }), archiveCourse,
  url('/api/learning/courses/lco_path'));
ok('course lifecycle update binds the path offering id',
  archiveCourse.code === 200 && calls.at(-1)?.action === 'update_course_offering'
    && calls.at(-1)?.payload.offering_id === 'lco_path');

const completion = response();
await routes.handleLearning(request('GET'), completion,
  url('/api/learning/courses/lco_path/completion-review'));
ok('completion review exposes evidence-backed lifecycle information',
  completion.code === 200 && calls.at(-1)?.action === 'completion_review'
    && calls.at(-1)?.payload.offering_id === 'lco_path');

const activityPreview = response();
await routes.handleLearning(request('POST', {
  original_text: '今天学习 Attention 40 分钟，理解了 QK 点积。',
}), activityPreview, url('/api/learning/activities/preview'));
ok('Quick Capture preview is a closed local action',
  activityPreview.code === 200 && calls.at(-1)?.action === 'preview_learning_activity');

const activitySave = response();
await routes.handleLearning(request('POST', {
  original_text: '今天学习 Attention 40 分钟，理解了 QK 点积。',
  project_id: 'lp_path',
  unit_id: 'lu_path',
}), activitySave, url('/api/learning/activities'));
ok('Quick Capture save preserves the original text and context',
  activitySave.code === 200 && calls.at(-1)?.action === 'save_learning_activity'
    && calls.at(-1)?.payload.original_text.includes('Attention 40'));

const activityList = response();
await routes.handleLearning(request('GET'), activityList,
  url('/api/learning/activities?limit=10'));
ok('Quick Capture activity history is available through the bridge',
  activityList.code === 200 && calls.at(-1)?.action === 'list_learning_activities'
    && calls.at(-1)?.payload.limit === 10);

const activityGet = response();
await routes.handleLearning(request('GET'), activityGet,
  url('/api/learning/activities/lact_path'));
ok('Quick Capture detail supports edit and history review',
  activityGet.code === 200 && calls.at(-1)?.action === 'get_learning_activity'
    && calls.at(-1)?.payload.activity_id === 'lact_path');

const activityUndo = response();
await routes.handleLearning(request('POST', {}), activityUndo,
  url('/api/learning/activities/lact_path/undo-status'));
ok('Quick Capture status correction is a closed action',
  activityUndo.code === 200 && calls.at(-1)?.action === 'undo_learning_activity_status'
    && calls.at(-1)?.payload.activity_id === 'lact_path');

const workflow = response();
await routes.handleLearning(request('POST', { workflow_state: 'NEEDS_REVIEW' }), workflow,
  url('/api/learning/units/lu_path/workflow'));
ok('Direct unit workflow action binds the path unit id',
  workflow.code === 200 && calls.at(-1)?.action === 'mark_unit_workflow'
    && calls.at(-1)?.payload.unit_id === 'lu_path');

const corrected = response();
await routes.handleLearning(request('POST', {
  interaction_id: 'lint_override',
  correction: { task_type: 'DERIVE_MATHEMATICS' },
}), corrected, url('/api/learning/compiler/interactions/lint_path/update'));
ok('compiler correction binds the path interaction id',
  corrected.code === 200 && calls.at(-1)?.action === 'update_learning_task'
    && calls.at(-1)?.payload.interaction_id === 'lint_path');

const executed = response();
await routes.handleLearning(request('POST', {}), executed,
  url('/api/learning/compiler/interactions/lint_path/execute'));
ok('compiler execution reserves the long Gateway timeout without a second compile call',
  executed.code === 200 && calls.at(-1)?.action === 'execute_learning_task'
    && calls.at(-1)?.options?.timeoutMs === 240000);

const autoStart = response();
await routes.handleLearning(request('POST', { demand: '学习 Transformer' }), autoStart,
  url('/api/learning/auto-builder/start'));
ok('auto-builder start is exposed',
  autoStart.code === 200 && calls.at(-1)?.action === 'start_learning_project_build');

const autoNext = response();
await routes.handleLearning(request('POST', {}), autoNext,
  url('/api/learning/auto-builder/proposals/lprop_path/next'));
ok('auto-builder next preserves ID and long model timeout',
  autoNext.code === 200 && calls.at(-1)?.action === 'run_learning_project_build_next'
    && calls.at(-1)?.payload.proposal_id === 'lprop_path'
    && calls.at(-1)?.options.timeoutMs === 300000);

const autoApprove = response();
await routes.handleLearning(request('POST', {}), autoApprove,
  url('/api/learning/auto-builder/proposals/lprop_path/approve'));
ok('auto-builder approval is a closed action',
  autoApprove.code === 200 && calls.at(-1)?.action === 'approve_learning_project_build'
    && calls.at(-1)?.payload.proposal_id === 'lprop_path');

console.log('');
console.log(failures === 0 ? 'learning-route.test: PASS' : `learning-route.test: FAIL (${failures})`);
process.exit(failures === 0 ? 0 : 1);
