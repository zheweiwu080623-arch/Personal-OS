export const STATE_KEY = 'personal-os.v13.state.v1';
export const STATE_VERSION = 1;
export const THEMES = Object.freeze({
  p5: { id: 'p5', label: 'Black / Red', short: 'P5' },
  p3r: { id: 'p3r', label: 'Blue / White', short: 'P3R' },
});

export const ROUTES = Object.freeze([
    ['today', '#/today', 'Today'],
    ['calendar', '#/calendar', 'Calendar'],
  ['home', '#/home', 'Control Room'],
  ['projects', '#/projects', 'Project Catalog'],
  ['research', '#/research', 'Research Workbench'],
  ['learning', '#/learning', 'Learning Overview'],
  ['workflow', '#/workflow', 'Workflow Studio'],
  ['documents', '#/documents', 'Documents Companion'],
  ['code', '#/code', 'Code Companion'],
  ['video', '#/video', 'Video Companion'],
  ['activity', '#/activity', 'Activity + Inbox'],
  ['courses', '#/learning/courses', 'My Courses'],
  ['requirements', '#/learning/requirements', 'Course Requirements'],
  ['tracks', '#/learning/tracks', 'Independent Tracks'],
  ['canvas', '#/learning/canvas?course=course_calc&lesson=lesson_div_curl&step=0', 'Learning Canvas'],
  ['builder', '#/learning/builder', 'Course Builder'],
  ['materials', '#/learning/materials', 'Materials Library'],
  ['practice', '#/learning/practice', 'Practice & Assessment'],
  ['progress', '#/learning/progress', 'Progress & Mastery'],
  ['tutor', '#/learning/tutor', 'Learning Tutor'],
]);

const clone = (value) => JSON.parse(JSON.stringify(value));

function sampleCourseDefinitions() {
  const qDivergence = {
    id: 'q_divergence_meaning',
    concept: 'Geometric meaning of divergence',
    question: 'What is the geometric meaning of positive divergence?',
    options: [
      { id: 'sink', label: 'A sink' },
      { id: 'source', label: 'A source' },
      { id: 'rotation', label: 'A rotation' },
    ],
    answer: 'source',
    feedback: {
      source: 'Correct. Positive divergence means vectors flow outward around the point: a source.',
      sink: 'A sink is negative divergence: vectors flow inward.',
      rotation: 'Rotation comes from curl, not divergence.',
    },
  };
  const qCurl = {
    id: 'q_curl_zero',
    concept: 'Curl and rotation',
    question: 'If the field F(x,y) = (x, y), what is its curl?',
    options: [
      { id: 'one', label: '1 everywhere' },
      { id: 'zero', label: '0 everywhere' },
      { id: 'varies', label: 'It depends on x and y' },
    ],
    answer: 'zero',
    feedback: {
      zero: 'Correct. The pure radial field has divergence but no rotation: ∂Q/∂x − ∂P/∂y = 0.',
      one: 'The field expands everywhere, but it does not rotate.',
      varies: 'For this field the rotation terms cancel everywhere.',
    },
  };
  const qField = {
    id: 'q_field_type',
    concept: 'Reading vector fields',
    question: 'A field circulates around the origin but its arrows do not spread outward. Which part dominates?',
    options: [
      { id: 'div', label: 'Divergence' },
      { id: 'curl', label: 'Curl' },
      { id: 'neither', label: 'Neither' },
    ],
    answer: 'curl',
    feedback: {
      curl: 'Correct. Circulation indicates a nonzero curl; no outward spread indicates zero divergence.',
      div: 'Outward spread would indicate positive divergence.',
      neither: 'Circulation is direct evidence of rotational behavior.',
    },
  };
  return {
    course_calc: {
      id: 'course_calc',
      trackId: 'track_math',
      title: 'Multivariable Calculus',
      subtitle: 'Advanced Mathematics',
      code: 'MATH · Independent',
      kind: 'independent',
      status: 'active',
      accent: '#e60012',
      goal: 'Build geometric intuition for fields, flow, divergence and curl, then use it to read and reason about physical models.',
      level: 'Advanced',
      sourceMode: 'sample',
      sourceLabel: 'Frontend demo curriculum · source-linked sample excerpts',
      modules: [
        {
          id: 'm1', title: 'Module 1 · Vector Calculus', units: [
            {
              id: 'u1', title: '1.1 Vector Fields and Their Properties', lessons: [
                {
                  id: 'lesson_fields', title: '1.1 Vector Fields and Their Properties', seededProgress: 100,
                  objectives: ['Read a vector field geometrically', 'Distinguish position from direction'],
                  steps: [
                    {
                      id: 'fields_intro', title: 'What is a vector field?',
                      blocks: [
                        { type: 'explanation', paragraphs: ['A vector field assigns a vector to every point in a region. The arrows show both direction and relative magnitude.', 'In two dimensions we write F(x, y) = (P(x, y), Q(x, y)).'] },
                        { type: 'key_idea', title: 'Geometry before formulas', body: 'Look for spreading, converging, rotation and shear before computing a single derivative.' },
                        { type: 'summary', bullets: ['Vector fields attach arrows to points.', 'We will classify local behavior with divergence and curl.'] },
                      ],
                    },
                  ],
                },
                {
                  id: 'lesson_gradient', title: '1.2 The Gradient', seededProgress: 100,
                  objectives: ['Interpret the gradient as steepest ascent'],
                  steps: [
                    { id: 'gradient_intro', title: 'Direction of steepest ascent', blocks: [{ type: 'explanation', paragraphs: ['The gradient points toward the fastest increase of a scalar function. Its magnitude is the rate of increase.'] }, { type: 'summary', bullets: ['Gradient lives on a scalar field and produces a vector field.'] }] },
                  ],
                },
                {
                  id: 'lesson_div_curl', title: '1.3 Divergence and Curl',
                  objectives: ['Explain divergence as source/sink behavior', 'Explain curl as local rotation', 'Read both quantities directly from a field'],
                  sourceRefs: ['Local sample handout · Calculus Volume 3 §6.5', 'Personal notes · Vector field intuition'],
                  steps: [
                    {
                      id: 'step_intuition', title: 'Step 1: Intuition & Definition',
                      blocks: [
                        { type: 'explanation', paragraphs: ['Divergence measures the “source” or “sink” behavior of a vector field, while curl measures the “rotation” of the field.', 'For a two-dimensional field F(x,y) = (P,Q), positive divergence means arrows spread outward near a point. Curl describes the tendency to circulate around it.'] },
                        { type: 'source_excerpt', source: 'Calculus Volume 3 · §6.5', locator: 'pp. 610–612 (sample locator)', excerpt: 'A vector field can expand, contract, or circulate. Divergence isolates expansion or contraction; curl isolates circulation.', label: 'Original source excerpt · frontend sample' },
                        { type: 'pdf_source', id: 'pdf_handout', label: 'Read the original PDF handout', locator: 'Local handout · page / section locator appears after import' },
                        { type: 'math_derivation', title: 'Two local measurements', prompt: 'Reveal the coordinate formulas one line at a time.', label: 'AI-assisted derivation', lines: ['div F = ∂P/∂x + ∂Q/∂y', 'curl F = ∂Q/∂x − ∂P/∂y  (scalar curl in 2D)', 'For F(x,y) = (d·x − c·y, d·y + c·x):', 'div F = 2d', 'curl F = 2c'] },
                        { type: 'interactive_visual', id: 'vf_div_curl', model: 'vector_field', title: 'Divergence and Curl', params: [{ id: 'divergence', label: 'Divergence strength', min: 0, max: 2, step: 0.1, value: 1 }, { id: 'curl', label: 'Curl (rotation)', min: 0, max: 2.4, step: 0.1, value: 0 }], explanation: 'Try adjusting the sliders to see how divergence and curl affect the vector field.', caveat: '2D vector field only · 3D mode is not implemented in this demo.' },
                        { type: 'checkpoint', ...qDivergence },
                        { type: 'summary', bullets: ['Divergence: outward/inward balance.', 'Curl: local circulation.', 'The formula is a way to quantify what the arrows show.'] },
                      ],
                    },
                    {
                      id: 'step_measure', title: 'Step 2: Geometric Meaning',
                      blocks: [
                        { type: 'explanation', paragraphs: ['The parameter d controls radial expansion. The parameter c controls rotation. Setting both to zero produces a constant zero field in this model.', 'Because divergence and curl are local measurements, a field can have neither globally simple behavior nor uniform magnitude across a region.'] },
                        { type: 'interactive_visual', id: 'vf_compare', model: 'vector_field', title: 'Compare expansion and rotation', params: [{ id: 'divergence', label: 'Divergence strength', min: 0, max: 2, step: 0.1, value: 0.4 }, { id: 'curl', label: 'Curl (rotation)', min: 0, max: 2.4, step: 0.1, value: 1.4 }], explanation: 'Can you make one side expand while the other rotates? The decomposition is independent in this model.', caveat: '2D vector field only.' },
                        { type: 'checkpoint', ...qCurl },
                      ],
                    },
                    {
                      id: 'step_practice', title: 'Step 3: Computation Practice',
                      blocks: [
                        { type: 'worked_example', title: 'Worked example', prompt: 'Use F(x,y) = (2x − y, 2y + x).', steps: ['Identify P = 2x − y and Q = 2y + x.', 'Compute ∂P/∂x = 2 and ∂Q/∂y = 2, so div F = 4.', 'Compute ∂Q/∂x = 1 and ∂P/∂y = −1, so curl F = 2.', 'Interpret: the field expands twice as strongly as this model’s unit d and rotates with strength c = 1.'] },
                        { type: 'checkpoint', ...qField },
                        { type: 'summary', bullets: ['You can now connect arrows, formulas and local behavior.', 'Complete the 3-question lesson check to consolidate the concept.'] },
                      ],
                    },
                  ],
                },
                { id: 'lesson_integrals', title: '1.4 Integral Theorems', seededProgress: 0, objectives: ['Connect local and global statements'], steps: [{ id: 'theorem_intro', title: 'From local to global', blocks: [{ type: 'explanation', paragraphs: ['Integral theorems connect a local derivative of a field with a measurement over a boundary or region.'] }, { type: 'summary', bullets: ['Divergence theorem and Stokes’ theorem are previewed after local geometry.'] }] }] },
              ],
            },
          ],
        },
        { id: 'm2', title: 'Module 2 · Multiple Integrals', units: [{ id: 'u2', title: '2.1 Double Integrals over Rectangles', lessons: [{ id: 'double_rect', title: '2.1 Double Integrals', steps: [{ id: 'double_intro', title: 'Adding slices', blocks: [{ type: 'explanation', paragraphs: ['A double integral sums a density over a two-dimensional region.'] }, { type: 'summary', bullets: ['Start with rectangles, then generalize the boundary.'] }] }] }] }] },
        { id: 'm3', title: 'Module 3 · Stokes’ Theorem', units: [] },
        { id: 'm4', title: 'Module 4 · Applications', units: [] },
      ],
    },
    course_complex: {
      id: 'course_complex', trackId: 'track_math', title: 'Complex Numbers: Geometry of Multiplication', subtitle: 'Visual mathematics', code: 'MATH · Independent', kind: 'independent', status: 'active', accent: '#e60012',
      goal: 'See complex multiplication as simultaneous scaling and rotation rather than a rule to memorize.',
      level: 'Intermediate', sourceMode: 'sample', sourceLabel: 'Frontend demo lesson',
      modules: [{
        id: 'cm1', title: 'Module 1 · The Complex Plane',
        units: [{
          id: 'cu1', title: 'Multiplication as transformation',
          lessons: [{
            id: 'lesson_complex_mul', title: '1.1 Complex Multiplication',
            objectives: ['See multiplication as scaling and rotation', 'Connect modulus/argument to coordinates'],
            sourceRefs: ['Frontend sample visual model'],
            steps: [{
              id: 'complex_visual', title: 'Multiply without losing geometry',
              blocks: [
                { type: 'explanation', paragraphs: ['Multiplying by a complex number scales the plane and rotates it. The multiplier’s modulus sets the scale; its argument sets the rotation.', 'The product vector is drawn from the origin beside the original vector.'] },
                { type: 'interactive_visual', id: 'complex_mul', model: 'complex_multiplication', title: 'Complex multiplication', params: [{ id: 'modulus', label: 'Multiplier modulus', min: 0.3, max: 2.2, step: 0.05, value: 1.4 }, { id: 'angle', label: 'Multiplier angle', min: -120, max: 120, step: 1, value: 55 }], explanation: 'Change the multiplier. The blue vector scales and rotates while the original remains fixed.', caveat: '2D complex plane · direct manipulation.' },
                { type: 'checkpoint', id: 'q_complex', concept: 'Complex multiplication geometry', question: 'Multiplying by 2∠90° does what to a vector?', options: [{ id: 'scale', label: 'Doubles its length and rotates 90°' }, { id: 'rotate', label: 'Only rotates 90°' }, { id: 'translate', label: 'Translates it upward' }], answer: 'scale', feedback: { scale: 'Correct. The modulus 2 scales by 2; +90° rotates by a quarter turn.', rotate: 'The angle rotates it, but modulus 2 also scales it.', translate: 'Multiplication about the origin cannot translate a vector.' } },
                { type: 'summary', bullets: ['Modulus multiplies length.', 'Argument adds rotation.'] },
              ],
            }],
          }],
        }],
      }],
    },
    course_python: {
      id: 'course_python', trackId: 'track_code', title: 'Python Foundations', subtitle: 'Programming · Algorithms', code: 'CS · Independent', kind: 'independent', status: 'active', accent: '#e60012',
      goal: 'Build programming fluency through visible, executable teaching code and immediate output.',
      level: 'Beginner', sourceMode: 'sample', sourceLabel: 'Frontend demo lesson · controlled interpreter',
      modules: [{
        id: 'pm1', title: 'Module 1 · Functions and Data',
        units: [{
          id: 'pu1', title: 'Mapping and transforming values',
          lessons: [{
            id: 'lesson_python_map', title: '1.1 Mapping Values',
            objectives: ['Read a mapped transformation', 'Edit code and inspect output'],
            sourceRefs: ['Frontend sample code cell'],
            steps: [{
              id: 'python_map', title: 'Transform every item in a list',
              blocks: [
                { type: 'explanation', paragraphs: ['A map applies one transformation to every value. The visible teaching code is the material you are learning, so it stays editable here.', 'This demo uses a small controlled interpreter. It supports a numeric array, a map multiplication/addition expression, and console.log on the transformed array.'] },
                { type: 'code_cell', id: 'code_map', language: 'javascript', label: 'Teaching code · visible and editable', safety: 'Controlled demo interpreter · arbitrary code is not executed', code: "const values = [1, 2, 3, 4, 5];\nconst factor = 2;\nconst scaled = values.map(x => x * factor);\nconsole.log(scaled.join(', '));" },
                { type: 'checkpoint', id: 'q_map', concept: 'Map transformation', question: 'What does values.map(x => x * factor) produce?', options: [{ id: 'same', label: 'The original values unchanged' }, { id: 'each', label: 'A new array with each value multiplied by factor' }, { id: 'one', label: 'Only one multiplied value' }], answer: 'each', feedback: { each: 'Correct. map returns a new array with the transformation applied to each element.', same: 'The callback would have to return x unchanged for that result.', one: 'map processes every item, not just one.' } },
                { type: 'summary', bullets: ['Educational code is visible.', 'Run output appears directly beneath the cell.'] },
              ],
            }],
          }],
        }],
      }],
    },
  };
}

export function createDefaultState() {
  return {
    version: STATE_VERSION,
    preferences: { theme: 'p5' },
    learning: {
      lastPosition: { courseId: 'course_calc', lessonId: 'lesson_div_curl', stepIndex: 0 },
      tracks: [
        { id: 'track_math', title: 'Applied Mathematics', goal: 'Geometry-first multivariable calculus', level: 'Advanced', status: 'active', courseIds: ['course_calc', 'course_complex'], fixture: true },
        { id: 'track_code', title: 'Programming Foundations', goal: 'Read, modify and test small programs', level: 'Beginner', status: 'active', courseIds: ['course_python'], fixture: true },
      ],
      courses: sampleCourseDefinitions(),
      requirements: [
        { id: 'req_stat_ps4', term: 'FA26', course: 'STAT1000J · Statistics', title: 'Problem Set 4 · Sampling distributions', type: 'Assignment', due: 'Fri 23:59', status: 'in_progress', source: 'Frontend demo course requirement', linkedTask: 'task_learning01' },
        { id: 'req_stat_read', term: 'FA26', course: 'STAT1000J · Statistics', title: 'Read §7.2 Confidence intervals', type: 'Reading', due: 'Before Thu lecture', status: 'todo', source: 'Frontend demo course requirement' },
        { id: 'req_stat_quiz', term: 'FA26', course: 'STAT1000J · Statistics', title: 'Quiz 5 · Sampling distributions', type: 'Assessment', due: 'Dec 22', status: 'todo', source: 'Frontend demo course requirement' },
        { id: 'req_engr_lab', term: 'FA26', course: 'ENGR1010J · AI & Agents', title: 'Lab 6 · Evaluation notebook', type: 'Lab', due: 'Dec 23', status: 'blocked', source: 'Frontend demo course requirement' },
      ],
      materials: [
        { id: 'mat_calc', title: 'Vector Calculus · annotated sample handout', kind: 'pdf', courseId: 'course_calc', status: 'indexed', source: 'Frontend demo material', version: 'v1' },
        { id: 'mat_notes', title: 'Divergence & curl intuition notes', kind: 'markdown', courseId: 'course_calc', status: 'indexed', source: 'Frontend demo material', version: 'v2' },
        { id: 'mat_python', title: 'Map and transform teaching snippets', kind: 'code', courseId: 'course_python', status: 'ready', source: 'Frontend demo material', version: 'v1' },
      ],
      stepProgress: {},
      cellState: {},
      checkpoints: {},
      attempts: [],
      lastScroll: {},
    },
    projects: [
      { id: 'rproj_alpha', kind: 'research_project', domain: 'Research', title: 'Memory Research', owner: 'University OS · Research', status: 'active', stage: 'Literature review', summary: 'Understand how working-memory interference changes retrieval.', counts: '7 open · 2 blocked', freshness: 'fresh 2m', sample: true },
      { id: 'rproj_eval', kind: 'research_project', domain: 'Research', title: 'Adaptive Assessment', owner: 'University OS · Research', status: 'planning', stage: 'Method design', summary: 'Define a reproducible evaluation for memory-aware reasoning.', counts: '3 open', freshness: 'fresh 1d', sample: true },
      { id: 'course_stats01', kind: 'course', domain: 'Learning', title: 'STAT1000J · Statistics', owner: 'University OS · Learning', status: 'active', stage: 'FA26 · 8 units', summary: 'Reason with evidence under uncertainty.', counts: '4 open', freshness: 'fresh 4m', sample: true },
      { id: 'course_ai_agents', kind: 'course', domain: 'Learning', title: 'ENGR1010J · AI & Agents', owner: 'University OS · Learning', status: 'active', stage: 'FA26 · 6 units', summary: 'Understand agent architecture, evaluation and responsible use.', counts: '2 open', freshness: 'fresh 12m', sample: true },
    ],
    tasks: [
      { id: 'task_lit_alpha', title: 'Synthesize working-memory evidence', domain: 'Research', projectId: 'rproj_alpha', status: 'ready', due: 'Today', priority: 'High', kind: 'Literature review', sample: true },
      { id: 'task_exp_alpha', title: 'Analyze interference pilot results', domain: 'Research', projectId: 'rproj_alpha', status: 'in_progress', due: 'Dec 21', priority: 'High', kind: 'Experiment / Analysis', sample: true },
      { id: 'task_learning01', title: 'Problem Set 4 · Sampling distributions', domain: 'Learning', projectId: 'course_stats01', status: 'in_progress', due: 'Fri 23:59', priority: 'High', kind: 'Assignment', sample: true },
    ],
    activity: [
      { id: 'run_lit', kind: 'AgentRun', title: 'Literature evidence synthesis', status: 'running', context: 'Memory Research · task_lit_alpha', detail: 'Extracting claims with page references', time: '10:08', color: 'green' },
      { id: 'run_class', kind: 'AgentRun', title: 'Course update preparation', status: 'waiting_approval', context: 'STAT1000J · Assignment mapping', detail: 'Draft ChangeSet waiting for approval', time: '10:02', color: 'yellow' },
      { id: 'resp_weekly', kind: 'Responsibility', title: 'Weekly Research review', status: 'completed', context: 'Memory Research · goal health', detail: 'Read-only check · one finding ready', time: '09:40', color: 'blue' },
    ],
    inbox: [
      { id: 'ap_followup', kind: 'Approval', title: 'Send follow-up to Dr. Chen?', context: 'Memory Research · Task · waiting 1m', why: 'The draft is ready and follows the current project instruction.', action: 'Review action' },
      { id: 'q_dataset', kind: 'Question', title: 'Which dataset should be primary?', context: 'Adaptive Assessment · Responsibility', why: 'The choice affects three planned tasks.', action: 'Answer question' },
      { id: 'dec_plan', kind: 'Decision', title: 'Approve revised literature plan?', context: 'Proposed by Agent · 3 Task changes', why: 'Three tasks and one dependency would change.', action: 'Review proposal' },
    ],
    runtime: { liveProjects: 0, sources: 'Demo + local', wallpaper: null },
  };
}

export function loadState(storage = globalThis.localStorage) {
  const base = createDefaultState();
  try {
    const raw = storage?.getItem(STATE_KEY);
    if (!raw) return base;
    const saved = JSON.parse(raw);
    if (!saved || saved.version !== STATE_VERSION) return base;
    return {
      ...base,
      ...saved,
      preferences: { ...base.preferences, ...(saved.preferences || {}) },
      learning: { ...base.learning, ...(saved.learning || {}) },
      projects: Array.isArray(saved.projects) ? saved.projects : base.projects,
      tasks: Array.isArray(saved.tasks) ? saved.tasks : base.tasks,
      runtime: { ...base.runtime, ...(saved.runtime || {}) },
    };
  } catch {
    return base;
  }
}

export function saveState(state, storage = globalThis.localStorage) {
  try {
    // Object URLs, backend diagnostics and transient selections are process-local.
    const { runtime: _runtime, ...persisted } = state;
    storage?.setItem(STATE_KEY, JSON.stringify(persisted));
    return true;
  } catch {
    return false;
  }
}

export function setTheme(state, theme) {
  state.preferences.theme = THEMES[theme] ? theme : 'p5';
  return state.preferences.theme;
}

export function routeFromHash(hash = '') {
  const raw = String(hash || '').replace(/^#/, '') || '/today';
  const [pathPart, queryPart = ''] = raw.split('?');
  const path = pathPart.startsWith('/') ? pathPart : `/${pathPart}`;
  const segments = path.split('/').filter(Boolean);
  const query = Object.fromEntries(new URLSearchParams(queryPart).entries());
  const root = segments[0] || 'today';
  if (root === 'learning') {
    return { path, segments, query, page: 'learning', section: segments[1] || 'overview', id: segments[2] || null };
  }
  if (root === 'projects') {
    return { path, segments, query, page: 'projects', rootRef: segments[1] || null, taskId: segments[3] || null };
  }
  return { path, segments, query, page: root, section: segments[1] || null, id: segments[2] || null };
}

export function courseById(state, courseId) {
  return state.learning.courses?.[courseId] || Object.values(state.learning.courses || {}).find((c) => c.id === courseId) || null;
}

export function lessonById(course, lessonId) {
  for (const module of course?.modules || []) {
    for (const unit of module.units || []) {
      for (const lesson of unit.lessons || []) {
        if (lesson.id === lessonId) return { lesson, module, unit };
      }
    }
  }
  return null;
}

export function complexMultiply(modulus, angleDeg, base = { modulus: 1.8, angleDeg: 25 }) {
  const r = Number(modulus);
  const a = Number(angleDeg) * Math.PI / 180;
  const br = Number(base.modulus);
  const ba = Number(base.angleDeg) * Math.PI / 180;
  const x = r * Math.cos(a);
  const y = r * Math.sin(a);
  const bx = br * Math.cos(ba);
  const by = br * Math.sin(ba);
  const xr = bx * x - by * y;
  const yr = bx * y + by * x;
  return {
    input: { x: bx, y: by, modulus: br, angleDeg: base.angleDeg },
    multiplier: { x, y, modulus: r, angleDeg: Number(angleDeg) },
    result: { x: xr, y: yr, modulus: Math.hypot(xr, yr), angleDeg: Math.atan2(yr, xr) * 180 / Math.PI },
  };
}

export function vectorFieldAt(x, y, { divergence = 1, curl = 0 } = {}) {
  const d = Number(divergence);
  const c = Number(curl);
  return { dx: d * x - c * y, dy: d * y + c * x, divergence: 2 * d, curl: 2 * c };
}

export function evaluateOption(question, optionId) {
  const correct = optionId === question.answer;
  return { correct, feedback: question.feedback?.[optionId] || (correct ? 'Correct.' : 'Not quite. Try another option.') };
}

export function recordAttempt(state, attempt) {
  const row = { id: `attempt_${Date.now()}_${state.learning.attempts.length + 1}`, at: new Date().toISOString(), ...attempt };
  state.learning.attempts.unshift(row);
  state.learning.attempts = state.learning.attempts.slice(0, 100);
  const key = `${attempt.courseId}:${attempt.lessonId}`;
  const cp = state.learning.checkpoints[key] || { attempts: [], best: null, weakConcepts: [] };
  cp.attempts.unshift(row);
  cp.best = attempt.kind === 'lesson_checkpoint' ? Math.max(cp.best ?? 0, attempt.correct || 0) : cp.best;
  if (!attempt.correct && attempt.concept && !cp.weakConcepts.includes(attempt.concept)) cp.weakConcepts.unshift(attempt.concept);
  if (attempt.correct && attempt.concept) cp.weakConcepts = cp.weakConcepts.filter((c) => c !== attempt.concept);
  state.learning.checkpoints[key] = cp;
  return row;
}

export function recordStepViewed(state, courseId, lessonId, stepIndex) {
  const key = `${courseId}:${lessonId}:${stepIndex}`;
  const current = state.learning.stepProgress[key] || { viewed: false, practiced: false, demonstrated: false, needsReview: false };
  current.viewed = true;
  current.lastViewedAt = new Date().toISOString();
  state.learning.stepProgress[key] = current;
  state.learning.lastPosition = { courseId, lessonId, stepIndex: Number(stepIndex) || 0 };
  return current;
}

export function markStepEvidence(state, courseId, lessonId, stepIndex, evidence) {
  const key = `${courseId}:${lessonId}:${stepIndex}`;
  const current = state.learning.stepProgress[key] || { viewed: true, practiced: false, demonstrated: false, needsReview: false };
  if (evidence.practiced) current.practiced = true;
  if (evidence.demonstrated) current.demonstrated = true;
  if (evidence.needsReview === true) current.needsReview = true;
  if (evidence.needsReview === false) current.needsReview = false;
  state.learning.stepProgress[key] = current;
  return current;
}

export function flowDefinition() {
  return {
    nodes: [
      { id: 'trigger', type: 'trigger', label: 'Trigger', x: 40, y: 176 },
      { id: 'router', type: 'router', label: 'Intent Router', x: 190, y: 176 },
      { id: 'research', type: 'agent', label: 'Research Specialist', x: 380, y: 84 },
      { id: 'learning', type: 'agent', label: 'Learning Specialist', x: 380, y: 176 },
      { id: 'code', type: 'agent', label: 'Code Specialist', x: 380, y: 268 },
      { id: 'parallel', type: 'parallel', label: 'Join Results', x: 574, y: 176 },
      { id: 'review', type: 'human', label: 'Human Approval', x: 718, y: 176 },
      { id: 'verify', type: 'verify', label: 'Independent Verify', x: 862, y: 176 },
      { id: 'fallback', type: 'fallback', label: 'Retry / Fallback', x: 718, y: 64 },
      { id: 'loop', type: 'loop', label: 'Bounded Retry', x: 574, y: 292 },
    ],
    edges: [
      ['trigger', 'router'], ['router', 'research'], ['router', 'learning'], ['router', 'code'],
      ['research', 'parallel'], ['learning', 'parallel'], ['code', 'parallel'], ['parallel', 'review'],
      ['review', 'verify'], ['review', 'fallback'], ['fallback', 'loop'], ['loop', 'research'],
    ],
  };
}

export function runControlledCode(source) {
  const started = Date.now();
  const code = String(source || '');
  try {
    const valuesMatch = code.match(/const\s+values\s*=\s*\[([^\]]*)\]/);
    if (!valuesMatch) throw new Error('Demo interpreter expects: const values = [ ... ];');
    const values = valuesMatch[1].split(',').map((v) => v.trim()).filter(Boolean).map(Number);
    if (!values.length || values.some((n) => !Number.isFinite(n))) throw new Error('values must contain finite numbers.');
    const factorMatch = code.match(/const\s+factor\s*=\s*([-+]?\d+(?:\.\d+)?)/);
    const factor = factorMatch ? Number(factorMatch[1]) : 1;
    const mapMatch = code.match(/const\s+(\w+)\s*=\s*values\.map\(\s*(\w+)\s*=>\s*\2\s*([*+])\s*(\w+|\d+(?:\.\d+)?)\s*\)/);
    if (!mapMatch) throw new Error('Demo interpreter supports values.map(x => x * factor) or x + factor.');
    const [, resultName, , op, operandRaw] = mapMatch;
    const operand = operandRaw === 'factor' ? factor : Number(operandRaw);
    if (!Number.isFinite(operand)) throw new Error('map operand is not numeric.');
    const mapped = values.map((x) => op === '*' ? x * operand : x + operand);
    const logMatch = code.match(/console\.log\((.*)\)\s*;?/);
    if (!logMatch) throw new Error('Demo interpreter expects one console.log(...) statement.');
    const expr = logMatch[1].trim();
    let output = '';
    if (expr === `${resultName}.join(', ')` || expr === `${resultName}.join(",")`) output = mapped.join(', ');
    else if (expr === resultName) output = mapped.join(', ');
    else if (expr === `${resultName}.length`) output = String(mapped.length);
    else if (expr === 'values.length') output = String(values.length);
    else throw new Error('console.log supports the mapped variable, .length, or .join(\', \').');
    return { ok: true, output, error: null, durationMs: Math.max(1, Date.now() - started), mode: 'controlled-demo-interpreter' };
  } catch (error) {
    return { ok: false, output: '', error: String(error.message || error), durationMs: Math.max(1, Date.now() - started), mode: 'controlled-demo-interpreter' };
  }
}

export function createGeneratedCourse(draft) {
  const title = String(draft?.title || 'New Learning Track').trim();
  const goal = String(draft?.goal || 'Build a practical understanding through guided interactive lessons.').trim();
  const slug = title.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '') || 'custom';
  const id = `course_custom_${slug}_${Date.now().toString(36)}`;
  const sourceTitle = draft?.materials?.[0]?.title || 'Imported local material';
  return {
    id, trackId: `track_custom_${slug}`, title, subtitle: `${draft?.level || 'Intermediate'} · User-created Track`, code: 'USER TRACK', kind: 'independent', status: 'active', accent: 'var(--accent)',
    goal, level: draft?.level || 'Intermediate', sourceMode: 'generated-demo', sourceLabel: 'Frontend demo adapter · deterministic sample outline (no AI service called)',
    modules: [{
      id: `${id}_m1`, title: 'Module 1 · Orientation and Core Ideas', units: [{
        id: `${id}_u1`, title: 'Unit 1 · Build the mental model', lessons: [{
          id: `${id}_lesson1`, title: `1.1 Start with ${title}`, objectives: [`Explain the goal: ${goal}`, 'Use one worked example and one interactive check'], sourceRefs: [sourceTitle],
          steps: [{
            id: `${id}_step1`, title: 'Orient, explain, check', blocks: [
              { type: 'explanation', paragraphs: [`This lesson was created from your local draft for “${title}”.`, `Learning goal: ${goal}`, 'Frontend demo adapter: this outline is deterministic and was not generated by a model. Edit it before accepting if it does not fit your materials.'] },
              { type: 'source_excerpt', source: sourceTitle, locator: sourceTitle.includes('sample') ? 'Local file · locator pending parser' : 'Local material · locator pending parser', excerpt: 'Material indexing is metadata-only in this frontend demo. A real parser should extract and cite the selected source passage here.', label: 'Material slot · parser not connected' },
              { type: 'checkpoint', id: `${id}_q1`, concept: 'Orientation', question: 'What should you be able to do after this orientation?', options: [{ id: 'goal', label: 'Explain the learning goal in your own words' }, { id: 'memorize', label: 'Memorize every sentence of the source' }], answer: 'goal', feedback: { goal: 'Correct. Start with the mental model and purpose.', memorize: 'The goal is usable understanding, not verbatim recall.' } },
              { type: 'summary', bullets: ['Replace this sample explanation with source-grounded cells after the material parser is connected.'] },
            ],
          }],
        }],
      }],
    }],
  };
}

