// Unified Learning-area structure and privacy guard.

import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

import { scanModules } from '../lib/modules.mjs';

let failures = 0;
const ok = (label, condition, detail = '') => {
  if (condition) console.log(`  PASS ${label}`);
  else {
    failures += 1;
    console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`);
  }
};

const root = join(import.meta.dirname, '..');
const modules = scanModules(join(root, 'modules'));
const learning = modules.find((m) => m.id === 'learning-hub');
const course = modules.find((m) => m.id === 'course-assist-view');

console.log('learning-hub-fusion.test.mjs');

ok('Learning module is a registered view',
  !!learning && learning.kind === 'view' && !learning.error);
ok('Learning module is the sole navigation entry',
  learning?.name === '学习' && learning?.sub?.includes('课程') && learning?.sub?.includes('Evidence'));
ok('Course assistance is merged and hidden from the main navigation',
  course?.nav === false && course?.merged_into === 'learning-hub' && course?.settings === true);

const view = await import(pathToFileURL(join(root, 'modules', 'learning-hub', 'view.js')).href);
const loop = await import(pathToFileURL(join(root, 'modules', 'learning-hub', 'learning-loop.js')).href);
const shell = view.renderUnifiedShell('overview');
ok('Learning shell contains the six simplified primary destinations',
  ['学习总览', '我的课程', '长期学习', '学习资料', '讲义库', '学习评估']
    .every((label) => shell.includes(label))
    && ['overview', 'courses', 'domains', 'materials', 'handbooks', 'assessment']
      .every((id) => shell.includes(`id="lh-surface-${id}"`)));
ok('Legacy project, dialogue and course tool surfaces remain available as contextual views',
  shell.includes('id="lh-surface-projects"')
    && shell.includes('id="lh-surface-dialogue"')
    && shell.includes('id="lh-surface-course"'));
ok('Learning shell mounts the task list, central loop surface and right progress rail',
  shell.includes('id="lh-learning-task-list"')
    && shell.includes('id="lh-learning-loop-panel"')
    && shell.includes('id="lh-learning-progress"'));

const sampleLoop = loop.renderLearningLoopState({
  tasks: [{
    task_id: 'task_learning_demo', title: '复习假设检验', course_ref: 'STAT1000J',
    execution_status: 'InProgress', estimated_minutes: 90,
    prerequisites: ['lu_base'], acceptance_criteria: ['完成两道题'],
    source_ref: { raw_excerpt: '复习假设检验', origin: 'manual' },
  }],
  blocks: [{ block_id: 'blk_l1', task_id: 'task_learning_demo', start_time: '2026-12-16T13:00:00+08:00', end_time: '2026-12-16T13:45:00+08:00', status: 'Planned' }],
  pending_proposals: [],
  artifacts: [{ artifact_id: 'learning_prep_cs_1', checksum: 'ABC123', tasks: [{ task_id: 'task_learning_demo' }] }],
  receipts: [{ receipt_id: 'rcpt_learning_0123456789abcdef', task_id: 'task_learning_demo', execution_status: 'Succeeded', verification_status: 'Verified', accepted_status: 'Pending' }],
}, 'task_learning_demo');
ok('Learning loop renders selected task execution, prerequisites, blocks, artifact and receipt',
  sampleLoop.mainHtml.includes('复习假设检验')
    && sampleLoop.mainHtml.includes('lu_base')
    && sampleLoop.mainHtml.includes('13:00–13:45')
    && sampleLoop.progressHtml.includes('learning_prep_cs_1')
    && sampleLoop.progressHtml.includes('接受产物'));

const projectsSource = readFileSync(join(root, 'modules', 'learning-hub', 'learning-projects.js'), 'utf8');
const dialogueSource = readFileSync(join(root, 'modules', 'learning-hub', 'learning-dialogue.js'), 'utf8');
const portfolioSource = readFileSync(join(root, 'modules', 'learning-hub', 'learning-portfolio.js'), 'utf8');
const captureSource = readFileSync(join(root, 'modules', 'learning-hub', 'learning-capture.js'), 'utf8');
const rendererSource = readFileSync(join(root, 'modules', 'learning-hub', 'learning-render.js'), 'utf8');
const learningUiSource = projectsSource + '\n' + dialogueSource + '\n' + portfolioSource
  + '\n' + captureSource;
for (const token of [
  '/api/learning/home',
  '/api/learning/projects',
  '/api/learning/units/',
  '/api/learning/sessions/',
  '/evidence',
  '/compiler/compile',
  '/execute',
  '/auto-builder/start',
  '/auto-builder/proposals/',
  '/approve',
  '/api/learning/portfolio/bootstrap',
  '/api/learning/portfolio',
  '/api/learning/courses/batch',
  '/api/learning/courses/resources/sync',
  '/completion-review',
  '/api/learning/activities/preview',
  '/api/learning/activities',
  '/undo-status',
  '/workflow',
]) {
  ok(`Learning UI wires ${token}`, learningUiSource.includes(token));
}

const courseSource = readFileSync(join(root, 'modules', 'course-assist-view', 'view.js'), 'utf8');
for (const label of ['资料目录', '生成资料索引', '周巩固包', '在课件里找一段话', '公式转 LaTeX', '六项能力']) {
  ok(`Course capability remains present: ${label}`, courseSource.includes(label));
}

const publicFiles = [
  'public/app.js',
  'public/index.html',
  'modules/learning-hub/view.js',
  'modules/learning-hub/learning-dialogue.js',
  'modules/learning-hub/learning-projects.js',
  'modules/learning-hub/learning-portfolio.js',
  'modules/learning-hub/learning-capture.js',
  'modules/learning-hub/learning-render.js',
  'modules/course-assist-view/view.js',
  'lib/routes/learning.mjs',
];
ok('Static methodology templates are explicitly separated as read-only guidance',
  readFileSync(join(root, 'modules', 'learning-hub', 'view.js'), 'utf8').includes('Read-only 模板 · 不代表当前学习状态 · 无写操作'));
const learningReadme = readFileSync(join(root, 'modules', 'learning-hub', 'README.md'), 'utf8');
ok('Learning module documentation no longer mislabels the whole module as read-only',
  learningReadme.includes('Real & Verified') && learningReadme.includes('never writes `codex-planner.db`'));
const forbiddenPromptMarkers = [
  'POS-CAIRN-LEARNING-MERGE-P1-R1',
  '内部执行提示词',
  '① 学习导师 Prompt',
  '② 能力考官 Prompt',
  '③ 课程设计 + 文献地图 Prompt',
  '查看 LearningTaskSpec 与最终 Agent Prompt',
  'Compiled Prompt',
  '三个 Prompt',
];
const leakedPrompt = publicFiles.filter((rel) => {
  const text = readFileSync(join(root, rel), 'utf8');
  return forbiddenPromptMarkers.some((marker) => text.includes(marker));
});
ok('Internal formulaic prompt is absent from UI and API code',
  leakedPrompt.length === 0, leakedPrompt.join(', '));

const privatePrompts = JSON.parse(readFileSync(
  join(root, '..', '..', 'work', 'ops', 'prompts', 'LEARNING_ROLE_PROMPTS.json'),
  'utf8',
));
ok('Legacy learning role prompts remain saved in an internal file',
  privatePrompts.visibility === 'internal_file_only'
    && Array.isArray(privatePrompts.prompts)
    && privatePrompts.prompts.length === 3
    && privatePrompts.prompts.every((item) => item.id && item.text));

ok('Learning uses a local KaTeX-based renderer rather than regex-only math',
  rendererSource.includes('globalThis.katex')
    && rendererSource.includes('renderToString')
    && rendererSource.includes('DOMPurify')
    && rendererSource.includes('marked'));
const indexSource = readFileSync(join(root, 'public', 'index.html'), 'utf8');
ok('Markdown and math runtime is bundled locally',
  indexSource.includes('/vendor/katex/katex.min.js')
    && indexSource.includes('/vendor/marked/marked.umd.js')
    && indexSource.includes('/vendor/dompurify/purify.min.js')
    && !/cdn\.jsdelivr|unpkg\.com|cdnjs/i.test(indexSource));

console.log('');
console.log(failures === 0 ? 'learning-hub-fusion.test: PASS' : `learning-hub-fusion.test: FAIL (${failures})`);
process.exit(failures === 0 ? 0 : 1);
