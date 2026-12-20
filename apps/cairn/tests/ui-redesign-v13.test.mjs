import test from 'node:test';
import assert from 'node:assert/strict';

import {
  STATE_KEY,
  complexMultiply,
  courseById,
  createDefaultState,
  createGeneratedCourse,
  evaluateOption,
  flowDefinition,
  loadState,
  recordAttempt,
  recordStepViewed,
  routeFromHash,
  runControlledCode,
  saveState,
  setTheme,
  vectorFieldAt,
} from '../public/v13/model.js';
import { renderProjectCatalog, renderProgressMastery, renderWorkflowStudio } from '../public/v13/pages.js';
import { renderLearningCanvas, vectorFieldSvgMarkup } from '../public/v13/learning-canvas.js';
import {
  actionInboxFromView,
  isDemoMode,
  projectCardsFromHierarchy,
  tasksFromHierarchy,
} from '../public/v13/live.js';

function memoryStorage() {
  const values = new Map();
  return {
    getItem: (key) => values.has(key) ? values.get(key) : null,
    setItem: (key, value) => values.set(key, String(value)),
    raw: (key) => values.get(key),
  };
}

test('default state contains only authoritative sample roots and keeps Project-first routes', () => {
  const state = createDefaultState();
  assert.deepEqual(Object.keys(state.learning.courses).sort(), ['course_calc', 'course_complex', 'course_python']);
  assert.equal(state.projects.some((project) => project.domain === 'Code'), false);
  assert.equal(state.projects.some((project) => project.domain === 'Video'), false);
  assert.deepEqual(routeFromHash('#/projects').rootRef, null);
  assert.deepEqual(routeFromHash('#/projects?domain=learning'), {
    path: '/projects',
    segments: ['projects'],
    query: { domain: 'learning' },
    page: 'projects',
    rootRef: null,
    taskId: null,
  });
});

test('hash router decodes nested learning canvas and Project task routes predictably', () => {
  const canvas = routeFromHash('#/learning/canvas?course=course_calc&lesson=lesson_div_curl&step=2');
  assert.equal(canvas.page, 'learning');
  assert.equal(canvas.section, 'canvas');
  assert.deepEqual(canvas.query, { course: 'course_calc', lesson: 'lesson_div_curl', step: '2' });
  const task = routeFromHash('#/projects/research_project:rproj_alpha/tasks/task_lit_alpha');
  assert.equal(task.rootRef, 'research_project:rproj_alpha');
  assert.equal(task.taskId, 'task_lit_alpha');
});

test('theme contract preserves exactly P5 and P3R', () => {
  const state = createDefaultState();
  assert.equal(setTheme(state, 'p3r'), 'p3r');
  assert.equal(setTheme(state, 'unknown'), 'p5');
});

test('versioned localStorage round-trip strips process-local runtime handles', () => {
  const storage = memoryStorage();
  const state = createDefaultState();
  state.preferences.theme = 'p3r';
  state.runtime.pdfUrls = { local: 'blob:dead' };
  state.runtime.tutorReply = { text: 'transient' };
  assert.equal(saveState(state, storage), true);
  const persisted = JSON.parse(storage.raw(STATE_KEY));
  assert.equal('runtime' in persisted, false);
  const loaded = loadState(storage);
  assert.equal(loaded.preferences.theme, 'p3r');
  assert.equal(loaded.runtime.pdfUrls, undefined);
});

test('complex multiplication performs real scaling and rotation', () => {
  const result = complexMultiply(2, 90, { modulus: 1.5, angleDeg: 0 });
  assert.ok(Math.abs(result.result.x) < 1e-10);
  assert.ok(Math.abs(result.result.y - 3) < 1e-10);
  assert.ok(Math.abs(result.result.modulus - 3) < 1e-10);
  assert.ok(Math.abs(result.result.angleDeg - 90) < 1e-10);
});

test('vector-field model keeps divergence and curl as independent components', () => {
  assert.deepEqual(vectorFieldAt(2, 3, { divergence: 1, curl: 0 }), {
    dx: 2, dy: 3, divergence: 2, curl: 0,
  });
  const curl = vectorFieldAt(2, 3, { divergence: 0, curl: 0.5 });
  assert.equal(curl.dx, -1.5);
  assert.equal(curl.dy, 1);
  assert.equal(curl.divergence, 0);
  assert.equal(curl.curl, 1);
});

test('checkpoint evaluation uses option-specific feedback', () => {
  const question = {
    answer: 'source',
    feedback: { source: 'Correct source.', sink: 'That is a sink.' },
  };
  assert.deepEqual(evaluateOption(question, 'source'), { correct: true, feedback: 'Correct source.' });
  assert.deepEqual(evaluateOption(question, 'sink'), { correct: false, feedback: 'That is a sink.' });
});

test('attempt evidence is append-only and weak concepts can be cleared by retesting', () => {
  const state = createDefaultState();
  recordAttempt(state, {
    kind: 'checkpoint', courseId: 'course_calc', lessonId: 'lesson_div_curl',
    stepIndex: 0, blockId: 'q_divergence_meaning', correct: false, concept: 'Geometric meaning of divergence',
  });
  assert.equal(state.learning.attempts.length, 1);
  assert.deepEqual(state.learning.checkpoints['course_calc:lesson_div_curl'].weakConcepts, ['Geometric meaning of divergence']);
  recordAttempt(state, {
    kind: 'checkpoint', courseId: 'course_calc', lessonId: 'lesson_div_curl',
    stepIndex: 0, blockId: 'q_divergence_meaning', correct: true, concept: 'Geometric meaning of divergence',
  });
  assert.equal(state.learning.attempts.length, 2);
  assert.deepEqual(state.learning.checkpoints['course_calc:lesson_div_curl'].weakConcepts, []);
  assert.equal(recordStepViewed(state, 'course_calc', 'lesson_div_curl', 1).viewed, true);
  assert.equal(state.learning.stepProgress['course_calc:lesson_div_curl:1'].viewed, true);
});

test('controlled code interpreter executes only the supported teaching subset', () => {
  const source = [
    'const values = [1, 2, 3, 4, 5];',
    'const factor = 2;',
    'const scaled = values.map(x => x * factor);',
    "console.log(scaled.join(', '));",
  ].join('\n');
  const result = runControlledCode(source);
  assert.equal(result.ok, true);
  assert.equal(result.output, '2, 4, 6, 8, 10');
  assert.equal(result.mode, 'controlled-demo-interpreter');
  const rejected = runControlledCode('while (true) { fetch("https://example.invalid") }');
  assert.equal(rejected.ok, false);
  assert.match(rejected.error, /expects/i);
});

test('workflow demo is an explicit multi-branch definition, not inferred from Runs', () => {
  const flow = flowDefinition();
  assert.ok(flow.nodes.some((node) => node.type === 'human'));
  assert.ok(flow.nodes.some((node) => node.type === 'parallel'));
  assert.ok(flow.nodes.some((node) => node.type === 'loop'));
  assert.ok(flow.edges.some(([from, to]) => from === 'router' && to === 'research'));
  assert.ok(flow.edges.some(([from, to]) => from === 'router' && to === 'learning'));
  assert.ok(flow.edges.some(([from, to]) => from === 'review' && to === 'fallback'));
});

test('generated course keeps provenance explicit and creates a navigable hierarchy', () => {
  const course = createGeneratedCourse({
    title: 'Linear Algebra Lab',
    goal: 'Understand transformations.',
    level: 'Intermediate',
    materials: [{ title: 'notes.pdf' }],
  });
  assert.equal(course.kind, 'independent');
  assert.equal(course.sourceMode, 'generated-demo');
  assert.match(course.sourceLabel, /no AI service called/i);
  assert.equal(course.modules[0].units[0].lessons[0].steps.length, 1);
  assert.match(course.modules[0].units[0].lessons[0].sourceRefs[0], /notes\.pdf/);
});

test('page renderers expose owner-native roots, proposed boundaries and local evidence states', () => {
  const state = createDefaultState();
  const catalog = renderProjectCatalog(state, routeFromHash('#/projects'));
  assert.match(catalog, /research_project:rproj_alpha/);
  assert.match(catalog, /Unassigned \/ Needs Context/);
  assert.doesNotMatch(catalog, /data-project-card="code_/);
  const progress = renderProgressMastery(state);
  assert.match(progress, /Viewed, Practiced, Demonstrated, Mastered and Needs Review/);
  assert.match(progress, /Interactive cells/);
  assert.doesNotMatch(progress, /undefined/);
  const workflow = renderWorkflowStudio(state);
  assert.match(workflow, /HUMAN-IN-THE-LOOP/);
  assert.match(workflow, /no workflow definition is inferred from Run history/i);
});

test('Learning Canvas renders the source, interactive field, derivation and checkpoint as distinct cells', () => {
  const state = createDefaultState();
  const route = routeFromHash('#/learning/canvas?course=course_calc&lesson=lesson_div_curl&step=0');
  const html = renderLearningCanvas(state, route);
  assert.match(html, /PDF SOURCE CELL/);
  assert.match(html, /INTERACTIVE VISUALIZATION · 2D/);
  assert.match(html, /MATH \/ DERIVATION/);
  assert.match(html, /CHECK YOUR UNDERSTANDING/);
  assert.match(html, /data-cell-param="divergence"/);
  assert.match(vectorFieldSvgMarkup('curl', { curl: 1.2 }), /lc-arrow--curl/);
});

test('course lookup does not synthesize missing owners', () => {
  const state = createDefaultState();
  assert.equal(courseById(state, 'course_calc').title, 'Multivariable Calculus');
  assert.equal(courseById(state, 'course_missing'), null);
});

test('live hierarchy adapter preserves owner-native roots and explicit Task axes', () => {
  const view = {
    domains: {
      research: {
        status: 'ok',
        freshness: 'available',
        revision: 3,
        roots: [{
          node_ref: { kind: 'research_project', id: 'rproj_live' },
          node_kind: 'research_project',
          title: 'Live Research', objective: 'Question from owner', status: 'active',
          source: 'university-os.research', freshness: 'available', revision: 3,
          children: [],
        }],
        unassigned: [{
          node_ref: { kind: 'task', id: 'task_live' },
          node_kind: 'task', title: 'Explicit research task',
          project_ref: { kind: 'research_project', id: 'rproj_live' },
          task_status: 'ready', execution_status: 'Pending',
          verification_status: 'unverified', acceptance_status: 'pending',
          source: 'schedule-loop.tasks', freshness: 'available', revision: 9,
          needs_context: true, is_blocked_by_dependencies: false,
          children: [],
        }],
      },
      learning: { status: 'ok', freshness: 'available', roots: [], unassigned: [] },
    },
  };
  const projects = projectCardsFromHierarchy(view);
  assert.equal(projects.length, 1);
  assert.equal(projects[0].owner, 'University OS · Research');
  assert.equal(projects[0].counts, '1 explicitly linked task');
  const tasks = tasksFromHierarchy(view);
  assert.equal(tasks.length, 1);
  assert.deepEqual(
    [tasks[0].status, tasks[0].execution, tasks[0].verification, tasks[0].acceptance],
    ['ready', 'Pending', 'unverified', 'pending'],
  );
  assert.equal(tasks[0].needsContext, true);
  assert.equal(tasks[0].requiresUserAction, null);
});

test('live inbox adapter only projects explicit owner action items', () => {
  const rows = actionInboxFromView({
    items: [{
      action_id: 'approval:change_1', kind: 'approval', title: 'Review proposal',
      source: 'schedule-loop.projection', source_ref: { kind: 'changeset', id: 'change_1' },
      required_action: 'review_proposal', reason: 'risk:medium', freshness: 'available',
    }],
  });
  assert.equal(rows.length, 1);
  assert.equal(rows[0].action, 'review_proposal');
  assert.equal(rows[0].sourceRef.kind, 'changeset');
});

test('design samples require explicit demo query and are never the live default', () => {
  assert.equal(isDemoMode('?demo=1'), true);
  assert.equal(isDemoMode('?theme=p3r'), false);
  assert.equal(isDemoMode(''), false);
});
