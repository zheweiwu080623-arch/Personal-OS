// Real Chrome E2E for Personal OS Frontend Redesign v1.3.
// Runs an isolated Cairn server and browser profile; never touches port 3210.

import { spawn } from 'node:child_process';
import {
  existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const CAIRN = join(dirname(fileURLToPath(import.meta.url)), '..');
const REPO = join(CAIRN, '..', '..');
const UOS_RUN = join(REPO, 'systems', 'university-os', 'run.py');
const CHROME = process.env.CHROME_PATH || (process.platform === 'win32'
  ? 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe'
  : 'google-chrome');
const PORT = Number(process.env.UI_REDESIGN_E2E_PORT || (34700 + (process.pid % 500)));
const BASE = `http://127.0.0.1:${PORT}`;
const TMP = mkdtempSync(join(tmpdir(), 'personal-os-v13-e2e-'));
const DATA = join(TMP, 'cairn-data');
const UOS = join(TMP, 'uos');
const PROFILE = join(TMP, 'chrome-profile');
const SCREENSHOT_DIR = String(process.env.UI_REDESIGN_SCREENSHOT_DIR || '').trim();
const READABILITY_JSON = String(process.env.UI_REDESIGN_READABILITY_JSON || '').trim();
const PDF_FIXTURE = join(TMP, 'local-handout.pdf');
const NOTE_FIXTURE = join(TMP, 'builder-notes.md');

mkdirSync(DATA, { recursive: true });
mkdirSync(join(DATA, 'capabilities'), { recursive: true });
mkdirSync(join(UOS, 'store'), { recursive: true });
mkdirSync(PROFILE, { recursive: true });
writeFileSync(join(DATA, 'capabilities', '_uos.json'), JSON.stringify({
  python: process.env.UOS_PYTHON || 'python',
  run_py: UOS_RUN,
  data_dir: UOS,
  flags: ['-X', 'utf8'],
}, null, 2), 'utf8');

function minimalPdfFixture() {
  const stream = (title, subtitle) => `BT /F1 24 Tf 72 710 Td (${title}) Tj 0 -40 Td /F1 13 Tf (${subtitle}) Tj ET`;
  const content1 = stream('Personal OS - Local Source Handout', 'Page 1 - Vector fields, divergence and curl');
  const content2 = stream('Personal OS - Local Source Handout', 'Page 2 - Compare the field around one point');
  const objects = [
    null,
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 5 0 R /Resources << /Font << /F1 7 0 R >> >> >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 6 0 R /Resources << /Font << /F1 7 0 R >> >> >>',
    `<< /Length ${content1.length} >>\nstream\n${content1}\nendstream`,
    `<< /Length ${content2.length} >>\nstream\n${content2}\nendstream`,
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
  ];
  let pdf = '%PDF-1.4\n';
  const offsets = [0];
  for (let id = 1; id < objects.length; id += 1) {
    offsets[id] = Buffer.byteLength(pdf, 'ascii');
    pdf += `${id} 0 obj\n${objects[id]}\nendobj\n`;
  }
  const xref = Buffer.byteLength(pdf, 'ascii');
  pdf += `xref\n0 ${objects.length}\n0000000000 65535 f \n`;
  for (let id = 1; id < objects.length; id += 1) {
    pdf += `${String(offsets[id]).padStart(10, '0')} 00000 n \n`;
  }
  pdf += `trailer\n<< /Size ${objects.length} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  return pdf;
}

writeFileSync(PDF_FIXTURE, minimalPdfFixture(), 'ascii');
writeFileSync(NOTE_FIXTURE, '# Builder source\n\nA local metadata-only fixture.\n', 'utf8');

const results = [];
const readabilityRows = [];
let failures = 0;
function ok(label, condition, detail = '') {
  const pass = Boolean(condition);
  if (!pass) failures += 1;
  results.push({ label, pass, detail: String(detail || '') });
  console.log(`${pass ? 'PASS' : 'FAIL'} ${label}${!pass && detail ? ` — ${detail}` : ''}`);
}
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

const cleanEnv = { ...process.env };
for (const key of Object.keys(cleanEnv)) {
  if (key.startsWith('SCHEDULE_LOOP_')
    || key.startsWith('LEARNING_LOOP_')
    || key.startsWith('WORKSPACE_')
    || key.startsWith('GIT_CONFIG_')) delete cleanEnv[key];
}
const serverEnv = {
  ...cleanEnv,
  PORT: String(PORT),
  MOBILE_PORT: String(PORT + 1),
  PLANNER_DATA_DIR: DATA,
  UNIVERSITY_OS_DATA: UOS,
  UOS_DATA_DIR: UOS,
  OPEN: '0',
  SCHEDULE_LOOP_BRIDGE: 'off',
};
const serverLog = [];
const server = spawn(process.execPath, ['server.mjs'], {
  cwd: CAIRN,
  env: serverEnv,
  windowsHide: true,
  stdio: ['ignore', 'pipe', 'pipe'],
});
server.stdout.on('data', (chunk) => serverLog.push(String(chunk)));
server.stderr.on('data', (chunk) => serverLog.push(String(chunk)));

let browser = null;
let socket = null;

try {
  let ready = false;
  for (let attempt = 0; attempt < 200; attempt += 1) {
    try {
      const response = await fetch(`${BASE}/api/health`);
      if (response.ok) { ready = true; break; }
    } catch { /* server starting */ }
    await sleep(100);
  }
  if (!ready) throw new Error(`Cairn did not start: ${serverLog.join('').slice(-1800)}`);
  if (!existsSync(CHROME)) throw new Error(`Chrome not found: ${CHROME}`);

  browser = spawn(CHROME, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--disable-background-networking', '--remote-debugging-address=127.0.0.1',
    '--remote-debugging-port=0', `--user-data-dir=${PROFILE}`, '--window-size=1440,1000',
    'about:blank',
  ], { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });

  let debugPort = 0;
  const portFile = join(PROFILE, 'DevToolsActivePort');
  for (let attempt = 0; attempt < 200; attempt += 1) {
    if (existsSync(portFile)) {
      const parsed = Number(readFileSync(portFile, 'utf8').split(/\r?\n/)[0]);
      if (parsed) { debugPort = parsed; break; }
    }
    await sleep(100);
  }
  if (!debugPort) throw new Error('Chrome DevTools port unavailable');
  const targets = await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json();
  const page = targets.find((target) => target.type === 'page');
  if (!page) throw new Error('Chrome page target unavailable');
  socket = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    socket.addEventListener('open', resolve, { once: true });
    socket.addEventListener('error', reject, { once: true });
  });

  let nextId = 1;
  const pending = new Map();
  const exceptions = [];
  const failedRequests = [];
  socket.addEventListener('message', (event) => {
    const message = JSON.parse(String(event.data));
    if (message.id && pending.has(message.id)) {
      const callbacks = pending.get(message.id);
      pending.delete(message.id);
      if (message.error) callbacks.reject(new Error(message.error.message));
      else callbacks.resolve(message.result);
    } else if (message.method === 'Runtime.exceptionThrown') {
      exceptions.push(message.params?.exceptionDetails?.exception?.description
        || message.params?.exceptionDetails?.text || 'Runtime exception');
    } else if (message.method === 'Network.loadingFailed' && !message.params?.canceled) {
      failedRequests.push(message.params?.errorText || 'request failed');
    }
  });
  const call = (method, params = {}) => new Promise((resolve, reject) => {
    const id = nextId++;
    pending.set(id, { resolve, reject });
    socket.send(JSON.stringify({ id, method, params }));
  });
  const evaluate = async (expression) => {
    const output = await call('Runtime.evaluate', {
      expression, awaitPromise: true, returnByValue: true, userGesture: true,
    });
    if (output.exceptionDetails) {
      throw new Error(output.exceptionDetails.exception?.description || output.exceptionDetails.text);
    }
    return output.result?.value;
  };
  const waitFor = async (expression, timeoutMs = 15000) => {
    const deadline = Date.now() + timeoutMs;
    let last;
    while (Date.now() < deadline) {
      try {
        last = await evaluate(expression);
        if (last) return last;
      } catch (error) { last = String(error); }
      await sleep(80);
    }
    throw new Error(`wait timeout: ${expression}; last=${String(last)}`);
  };
  const viewport = async (width, height) => {
    await call('Emulation.setDeviceMetricsOverride', {
      width, height, deviceScaleFactor: 1, mobile: false,
    });
    await sleep(100);
  };
  const navigate = async (hash, waitExpression = 'document.body.dataset.route') => {
    await call('Page.navigate', { url: `${BASE}/redesign.html?demo=1${hash}` });
    await waitFor(`document.readyState === "complete" && ${waitExpression}`, 20000);
  };
  const navigateLive = async (hash, waitExpression = 'document.body.dataset.route') => {
    await call('Page.navigate', { url: `${BASE}/redesign.html${hash}` });
    await waitFor(`document.readyState === "complete" && ${waitExpression}`, 20000);
  };
  const click = async (selector) => {
    const clicked = await evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); if (!el) return false; el.click(); return true; })()`);
    if (!clicked) throw new Error(`click target not found: ${selector}`);
    await sleep(100);
  };
  const setValue = async (selector, value) => {
    const changed = await evaluate(`(() => {
      const el = document.querySelector(${JSON.stringify(selector)});
      if (!el) return false;
      const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype
        : el instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, "value").set.call(el, ${JSON.stringify(String(value))});
      el.dispatchEvent(new Event("input", { bubbles: true }));
      el.dispatchEvent(new Event("change", { bubbles: true }));
      return true;
    })()`);
    if (!changed) throw new Error(`input target not found: ${selector}`);
    await sleep(80);
  };
  const setFile = async (selector, path) => {
    const documentNode = await call('DOM.getDocument', { depth: -1, pierce: true });
    const node = await call('DOM.querySelector', {
      nodeId: documentNode.root.nodeId, selector,
    });
    if (!node.nodeId) throw new Error(`file input not found: ${selector}`);
    await call('DOM.setFileInputFiles', { nodeId: node.nodeId, files: [path] });
    await sleep(150);
  };
  const screenshot = async (name) => {
    if (!SCREENSHOT_DIR) return;
    mkdirSync(SCREENSHOT_DIR, { recursive: true });
    const shot = await call('Page.captureScreenshot', { format: 'png', fromSurface: true });
    writeFileSync(join(SCREENSHOT_DIR, name), Buffer.from(shot.data, 'base64'));
  };
  const measureReadability = async (page, fields) => {
    const measured = await evaluate(`(() => {
      const fields = ${JSON.stringify(fields)};
      return Object.entries(fields).map(([element, selector]) => {
        const node = document.querySelector(selector);
        if (!node) return { page: ${JSON.stringify(page)}, element, selector, missing: true };
        const style = getComputedStyle(node);
        return {
          page: ${JSON.stringify(page)},
          element,
          selector,
          fontSizePx: Number.parseFloat(style.fontSize),
          lineHeightPx: Number.parseFloat(style.lineHeight) || null,
          sample: String(node.textContent || "").replace(/\\s+/g, " ").trim().slice(0, 100),
        };
      });
    })()`);
    readabilityRows.push(...measured);
  };
  const theme = () => evaluate('document.body.dataset.theme');

  await call('Page.enable');
  await call('Runtime.enable');
  await call('Network.enable');
  await call('DOM.enable');
  await viewport(1440, 1000);

  // R1 default entry: one unified Shell with Today as the global home.
  await call('Page.navigate', { url: `${BASE}/` });
  await waitFor('location.pathname === "/redesign.html" && location.hash === "#/today" && document.body.dataset.route === "today" && !!document.querySelector("[data-page=today]")', 20000);
  ok('Root entry redirects to Unified Today and the legacy Task-first landing is not default',
    await evaluate(`location.pathname === "/redesign.html"
      && location.hash === "#/today"
      && document.querySelector('[data-page="today"] h1')?.textContent === "Today"
      && !document.querySelector("[data-page=tasks]")`));
  if (await evaluate('!!document.querySelector("[data-onboarding-action=dismiss]")')) {
    await click('[data-onboarding-action="dismiss"]');
    await waitFor('!document.querySelector("#unified-onboarding-gate")');
  }
  await call('Page.navigate', { url: `${BASE}/redesign.html?demo=1#/projects` });
  await waitFor('location.pathname === "/redesign.html" && new URLSearchParams(location.search).get("demo") === "1" && !!document.querySelector(".v13-project-card[data-project-card=rproj_alpha]")', 20000);
  ok('Project Catalog exposes Research and Learning roots with owner-native IDs',
    await evaluate(`document.querySelector('[data-project-card="rproj_alpha"]')?.textContent.includes("research_project:rproj_alpha")
      && document.querySelector('[data-project-card="course_stats01"]')?.textContent.includes("course:course_stats01")`));
  await screenshot('p5-01-project-catalog.png');
  await measureReadability('Project Catalog (design mode)', {
    pageTitle: '[data-page="projects"] h1',
    pageSubtitle: '[data-page="projects"] .v13-page-subtitle',
    nav: '.v13-nav-item.is-active',
    projectTitle: '.v13-project-card h3',
    projectBody: '.v13-project-card > p:not(.v13-project-owner)',
    metadata: '.v13-project-card-foot',
    primaryButton: '.v13-btn--primary',
  });
  await navigate('#/home', 'document.querySelector("[data-page=home]")');
  ok('Control Room is available as an auxiliary Home surface without replacing Project-first entry',
    await evaluate('document.querySelector("[data-page=home]")?.textContent.toLowerCase().includes("continue learning") && location.hash === "#/home"'));
  await screenshot('p5-00-control-room.png');
  await navigate('#/projects', 'document.querySelector("[data-page=projects]")');

  await click('[data-domain="research"]');
  await waitFor('location.hash === "#/projects?domain=research" && document.querySelectorAll(".v13-project-card").length === 2');
  ok('Research domain lens filters Projects rather than opening a global Task list',
    await evaluate('document.querySelectorAll(".v13-project-card").length === 2 && !document.querySelector(".v13-task-table")'));
  await screenshot('p5-02-research-catalog.png');

  await click('[data-domain="learning"]');
  await waitFor('location.hash === "#/projects?domain=learning" && document.querySelectorAll(".v13-project-card").length === 2');
  ok('Learning domain lens presents Course Offerings as Projects',
    await evaluate('document.querySelector("[data-project-card=course_stats01]") && document.querySelector("[data-project-card=course_ai_agents]")'));
  await screenshot('p5-03-learning-catalog.png');

  await click('[data-domain="all"]');
  await waitFor('location.hash === "#/projects" && document.querySelectorAll(".v13-project-card").length === 4');
  await click('[data-project-card="rproj_alpha"]');
  await waitFor('location.hash.includes("research_project:rproj_alpha") && !!document.querySelector("[data-page=research]")');
  ok('Selecting a Research Project enters its real Project Workspace context',
    await evaluate('location.hash.includes("research_project:rproj_alpha") && document.querySelector(".v13-project-header-card")?.textContent.includes("Memory Research")'));
  await screenshot('p5-04-research-workspace.png');
  await measureReadability('Research Workspace', {
    pageTitle: '[data-page="research"] h1',
    panelTitle: '[data-page="research"] .v13-panel h2',
    taskTitle: '.v13-task-row b',
    taskMetadata: '.v13-task-row small',
    eyebrow: '.v13-eyebrow',
  });

  await click('a[href="#/projects/research_project:rproj_alpha/tasks/task_lit_alpha"]');
  await waitFor('document.body.dataset.route === "projects" && document.querySelector("[data-page=research-literature]")');
  ok('Project task selection opens the literature Task Workspace with exact TaskRef context',
    await evaluate('document.querySelector("[data-page=research-literature] .v13-task-meta-bar")?.textContent.includes("Memory Research")'));
  await screenshot('p5-05-research-task.png');
  await click('button[data-action="toast"]');
  await waitFor('document.querySelector(".v13-toast")');
  ok('Explicit prototype boundaries respond with a visible toast',
    await evaluate('document.querySelector(".v13-toast")?.textContent.includes("No Research owner write")'));

  // Learning overview, requirements and course hierarchy.
  await navigate('#/learning', 'document.body.dataset.route === "learning" && document.querySelector("[data-page=learning-overview]")');
  ok('Learning Overview separates formal requirements from independent interactive courses',
    await evaluate('document.querySelector("[data-page=learning-overview]")?.textContent.toLowerCase().includes("formal course requirements") && document.querySelector(".v13-learning-subnav")?.textContent.includes("Course Builder")'));
  await screenshot('p5-06-learning-overview.png');
  await measureReadability('Learning Overview', {
    pageTitle: '[data-page="learning-overview"] h1',
    courseTitle: '.v13-learning-course-card h3',
    courseBody: '.v13-learning-course-card small',
    requirementTitle: '.v13-requirement-preview b',
    requirementMetadata: '.v13-requirement-preview small',
  });

  await click('a[data-learning-nav="requirements"]');
  await waitFor('document.querySelector("[data-page=learning-requirements]")');
  const beforeReq = await evaluate('document.querySelector(".v13-requirement-row b")?.textContent');
  await click('[data-action="toggle-requirement"]');
  await waitFor('document.querySelector(".v13-requirement-row")?.classList.contains("is-done")');
  ok('Course Requirements checkbox persists user-confirmed completion locally',
    await evaluate(`document.querySelector(".v13-requirement-row")?.classList.contains("is-done")
      && JSON.parse(localStorage.getItem("personal-os.v13.state.v1")).learning.requirements[0].status === "done"`));
  await screenshot('p5-07-course-requirements.png');
  await click('[data-action="toggle-requirement"]');
  await waitFor('!document.querySelector(".v13-requirement-row").classList.contains("is-done")');
  ok('Unchecking a requirement restores its previous local status', await evaluate(`JSON.parse(localStorage.getItem("personal-os.v13.state.v1")).learning.requirements[0].status === "in_progress"`));

  await navigate('#/learning/courses/course_calc', 'document.querySelector("[data-page=course-detail]")');
  ok('Course Detail renders Track → Course → Module → Unit → Lesson hierarchy from authoritative sample course',
    await evaluate('document.querySelector("[data-course-detail=course_calc]") && document.querySelectorAll(".v13-module-card").length >= 4 && document.querySelector(".v13-lesson-row")'));
  await screenshot('p5-08-course-detail.png');

  // Interactive Learning Canvas.
  await navigate('#/learning/canvas?course=course_calc&lesson=lesson_div_curl&step=0', '!!document.querySelector(".lc-shell")');
  ok('Interactive Learning Canvas mounts a three-rail notebook, textbook and Tutor layout',
    await evaluate('!!document.querySelector(".lc-outline") && !!document.querySelector(".lc-document") && !!document.querySelector(".lc-tutor")'));
  ok('Divergence lesson contains source, editable code/PDF slots, derivation, live field and checkpoint cells',
    await evaluate(`!!document.querySelector("[data-vector-svg=divergence]")
      && !!document.querySelector("[data-pdf-cell]")
      && !!document.querySelector("[data-derivation-cell]")
      && !!document.querySelector("[data-checkpoint-cell]")`));
  await setValue('[data-interactive-cell="lesson_div_curl:vf_div_curl"] [data-cell-param="curl"]', '1.5');
  await waitFor('document.querySelector("[data-readout=curl]")?.textContent === "3"');
  ok('Vector-field sliders recompute the live SVG model and numeric readout',
    await evaluate(`window.__PERSONAL_OS_V13__.getState().learning.cellState["lesson_div_curl:vf_div_curl"].curl === 1.5
      && document.querySelector("[data-readout=curl]").textContent === "3"
      && document.querySelectorAll("[data-vector-svg=curl] .lc-arrow--curl").length > 20`));

  const hiddenBefore = await evaluate('document.querySelectorAll("[data-derivation-line].is-hidden").length');
  await click('[data-action="derivation-next"]');
  ok('Math derivation reveals one step at a time and persists the reveal count',
    await evaluate(`document.querySelectorAll("[data-derivation-line].is-hidden").length === ${hiddenBefore - 1}
      && Object.entries(window.__PERSONAL_OS_V13__.getState().learning.cellState)
        .find(([key]) => key.startsWith("lesson_div_curl:deriv_"))?.[1]?.revealed === 2`));

  await setFile('[data-pdf-input]', PDF_FIXTURE);
  await waitFor('document.querySelector("[data-pdf-frame]")?.src.startsWith("blob:")');
  await click('[data-action="pdf-page"][data-delta="1"]');
  await click('[data-action="pdf-zoom"][data-delta="25"]');
  await setValue('[data-pdf-note]', 'p. 2 · compare local rotation with the vector plot.');
  ok('Local PDF source preview stays browser-only and records page, zoom and annotation state',
    await evaluate(`document.querySelector("[data-pdf-name]")?.textContent === "local-handout.pdf"
      && document.querySelector("[data-pdf-page]")?.textContent === "2"
      && document.querySelector("[data-pdf-zoom]")?.textContent === "125"
      && window.__PERSONAL_OS_V13__.getState().learning.cellState["lesson_div_curl:pdf_handout"].note.includes("local rotation")`));

  await click('[data-checkpoint-cell] input[value="sink"]');
  await click('[data-action="checkpoint-submit"]');
  await waitFor('document.querySelector("[data-checkpoint-cell]")?.classList.contains("is-wrong")');
  ok('Wrong checkpoint answers preserve the attempt, explain the misconception and record a weak concept',
    await evaluate(`document.querySelector(".lc-feedback")?.textContent.includes("sink is negative divergence")
      && window.__PERSONAL_OS_V13__.getState().learning.checkpoints["course_calc:lesson_div_curl"].weakConcepts.includes("Geometric meaning of divergence")`));
  await click('[data-action="checkpoint-retry"]');
  await click('[data-checkpoint-cell] input[value="source"]');
  await click('[data-action="checkpoint-submit"]');
  await waitFor('document.querySelector("[data-checkpoint-cell]")?.classList.contains("is-correct")');
  ok('Correct retry demonstrates the concept while retaining attempt history',
    await evaluate(`window.__PERSONAL_OS_V13__.getState().learning.attempts.length >= 2
      && !window.__PERSONAL_OS_V13__.getState().learning.checkpoints["course_calc:lesson_div_curl"].weakConcepts.includes("Geometric meaning of divergence")`));
  await click('[data-action="tutor-prompt"]');
  await waitFor('document.querySelector(".lc-tutor-message")?.textContent.includes("geometric meaning")');
  ok('Contextual Tutor responds from the current lesson without contacting an LLM',
    await evaluate('document.querySelector(".lc-tutor-message")?.textContent.includes("divergence is outward/inward flow")'));
  await screenshot('p5-09-learning-canvas.png');
  await measureReadability('Interactive Learning Canvas', {
    lessonTitle: '.lc-document-title h1',
    body: '.lc-document .lc-block p',
    sourceExcerpt: '.lc-source-excerpt p',
    checkpointOption: '.lc-option',
    tutorMessage: '.lc-tutor-message',
    outlineLesson: '.lc-outline-lesson > a',
    metadata: '.lc-save-state',
  });

  // Code and complex-number cells.
  await navigate('#/learning/canvas?course=course_python&lesson=lesson_python_map&step=0', '!!document.querySelector("[data-code-cell]")');
  await setValue('[data-code-input]', `const values = [1, 2, 3, 4, 5];
const factor = 3;
const scaled = values.map(x => x * factor);
console.log(scaled.join(', '));`);
  await click('[data-action="code-run"]');
  await waitFor('document.querySelector("[data-code-output]")?.classList.contains("is-ok")');
  ok('Editable teaching code runs in the controlled interpreter and renders output directly beneath the cell',
    await evaluate('document.querySelector("[data-code-output]")?.textContent.includes("3, 6, 9, 12, 15")'));
  await screenshot('p5-10-code-cell.png');

  await navigate('#/learning/canvas?course=course_complex&lesson=lesson_complex_mul&step=0', '!!document.querySelector("[data-complex-svg]")');
  const complexBefore = await evaluate('document.querySelector("[data-complex-result=angle]")?.textContent');
  await setValue('[data-interactive-cell="lesson_complex_mul:complex_mul"] [data-cell-param="angle"]', '90');
  await waitFor(`document.querySelector("[data-complex-result=angle]")?.textContent !== ${JSON.stringify(complexBefore)}`);
  ok('Complex-plane visualization responds directly to modulus/angle manipulation',
    await evaluate(`document.querySelector("[data-complex-result=angle]")?.textContent !== ${JSON.stringify(complexBefore)}
      && window.__PERSONAL_OS_V13__.getState().learning.cellState["lesson_complex_mul:complex_mul"].angle === 90`));
  await screenshot('p5-11-complex-plane.png');

  // Three-question lesson checkpoint and evidence diagnosis.
  await navigate('#/learning/canvas?course=course_calc&lesson=lesson_div_curl&step=2', 'document.querySelectorAll("[data-lesson-question]").length === 3');
  ok('Final lesson step exposes a three-question checkpoint tied to the lesson concepts',
    await evaluate('document.querySelectorAll("[data-lesson-question]").length === 3'));
  await click('input[data-question="q_divergence_meaning"][value="sink"]');
  await click('input[data-question="q_curl_zero"][value="zero"]');
  await click('input[data-question="q_field_type"][value="curl"]');
  await click('[data-action="lesson-checkpoint-submit"]');
  await waitFor('document.querySelector(".lc-score-card strong")?.textContent === "2 / 3"');
  ok('Three-question checkpoint gives a score, weak-point diagnosis and durable attempt history',
    await evaluate(`document.querySelector(".lc-diagnosis")?.textContent.includes("Geometric meaning of divergence")
      && JSON.parse(localStorage.getItem("personal-os.v13.state.v1")).learning.attempts[0].score === 2`));
  await screenshot('p5-12-lesson-checkpoint.png');
  await click('[data-action="lesson-checkpoint-retry"]');
  await click('input[data-question="q_divergence_meaning"][value="source"]');
  await click('input[data-question="q_curl_zero"][value="zero"]');
  await click('input[data-question="q_field_type"][value="curl"]');
  await click('[data-action="lesson-checkpoint-submit"]');
  await waitFor('document.querySelector(".lc-score-card strong")?.textContent === "3 / 3"');
  ok('Retesting can demonstrate all concepts without erasing earlier attempts',
    await evaluate('window.__PERSONAL_OS_V13__.getState().learning.attempts.filter(a => a.kind === "lesson_checkpoint").length >= 2'));

  // Builder, review/edit and accept.
  await navigate('#/learning/builder', 'document.querySelector("[data-builder-form]")');
  await setValue('[data-builder-field="title"]', 'Linear Algebra for Learning');
  await setValue('[data-builder-field="goal"]', 'See matrices as transformations and test each idea.');
  await setFile('[data-builder-file]', NOTE_FIXTURE);
  await waitFor('document.querySelector(".v13-builder-material-list")?.textContent.includes("builder-notes.md")');
  ok('Native file control stays visually hidden behind the themed chooser label',
    await evaluate('getComputedStyle(document.querySelector("[data-builder-file]")).display === "none"'));
  await click('[data-action="builder-generate"]');
  await waitFor('document.querySelector("[data-outline-field=moduleTitle]")');
  ok('Course Builder turns local metadata and a goal into a transparent deterministic editable outline',
    await evaluate('document.querySelector(".v13-generated-banner")?.textContent.includes("no model/API call") && document.querySelector("[data-outline-field=lessonTitle]")?.value.includes("Linear Algebra")'));
  await screenshot('p5-13-course-builder.png');
  await setValue('[data-outline-field="moduleTitle"]', 'Module 1 · Transformations');
  await click('[data-action="builder-accept"]');
  await waitFor('document.querySelector("[data-page=course-detail]") && document.querySelector(".v13-course-hero")?.textContent.includes("Linear Algebra for Learning")');
  ok('Accepted generated course persists in local state, preserves material provenance and opens its real route',
    await evaluate(`Object.keys(window.__PERSONAL_OS_V13__.getState().learning.courses).length === 4
      && document.querySelector(".v13-module-card h2")?.textContent === "Module 1 · Transformations"
      && document.querySelector(".v13-course-note")?.textContent.includes("no AI service called")`));

  // Workflow Studio interactions and proposed companion workspaces.
  await navigate('#/workflow', 'document.querySelector("[data-page=workflow]")');
  await click('[data-action="workflow-select"][data-node="loop"]');
  await waitFor('document.querySelector(".v13-workflow-inspector h2")?.textContent === "Bounded Retry"');
  ok('Workflow Studio renders an explicit multi-branch graph and node inspection changes with selection',
    await evaluate('document.querySelectorAll(".v13-wf-node").length >= 8 && document.querySelector(".v13-workflow-inspector")?.textContent.includes("maximum attempt count")'));
  await screenshot('p5-14-workflow-studio.png');
  await measureReadability('Workflow Studio', {
    pageTitle: '[data-page="workflow"] h1',
    panelTitle: '.v13-workflow-inspector h2',
    nodeTitle: '.v13-wf-node b',
    nodeMetadata: '.v13-wf-node small',
    inspectorBody: '.v13-workflow-inspector p',
  });

  await navigate('#/documents', 'document.querySelector("[data-page=documents]")');
  ok('Documents is presented as a proposed Companion Sidebar with illustrative native preview and disabled write controls',
    await evaluate(`document.querySelector(".v13-proposed-banner")?.textContent.includes("NO DOCUMENT OWNER")
      && document.querySelector(".v13-companion-sidebar")?.textContent.includes("Project / Task context")
      && document.querySelectorAll(".v13-native-workspace button:disabled").length >= 2`));
  await screenshot('p5-15-documents-companion.png');

  // Search, notifications and persistence.
  await navigate('#/projects', 'document.querySelector("[data-page=projects]")');
  await click('[data-action="open-search"]');
  await setValue('[data-search-input]', 'memory');
  ok('Command search filters across pages, courses, Projects and Tasks',
    await evaluate('document.querySelector("[data-search-input]")?.value === "memory" && [...document.querySelectorAll("[data-search-result]")].some(r => !r.hidden) && [...document.querySelectorAll("[data-search-result]")].some(r => r.hidden && r.dataset.label.toLowerCase().includes("course"))'));
  await call('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Escape', code: 'Escape' });
  await call('Input.dispatchKeyEvent', { type: 'keyUp', key: 'Escape', code: 'Escape' });
  await waitFor('!document.querySelector(".v13-command-palette")');
  await click('[data-action="notifications"]');
  await waitFor('!!document.querySelector(".v13-side-popover")');
  ok('Notifications and More destinations are auxiliary overlays, not competing landing pages',
    await evaluate('!!document.querySelector(".v13-side-popover") && document.querySelector("[data-action=toggle-more]")'));
  await call('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Escape', code: 'Escape' });
  await call('Input.dispatchKeyEvent', { type: 'keyUp', key: 'Escape', code: 'Escape' });

  await navigate('#/learning/canvas?course=course_python&lesson=lesson_python_map&step=0', '!!document.querySelector("[data-code-cell]")');
  ok('Reload restores interactive cell values, generated course and learning evidence from versioned localStorage',
    await evaluate(`document.querySelector("[data-code-input]")?.value.includes("const factor = 3")
      && Object.keys(window.__PERSONAL_OS_V13__.getState().learning.courses).length === 4
      && window.__PERSONAL_OS_V13__.getState().learning.attempts.length >= 4`));

  // P3R theme parity and screenshots.
  await click('[data-action="toggle-theme"]');
  await waitFor('document.body.dataset.theme === "p3r"');
  ok('Theme switch preserves page structure, route, state and persists P3R preference',
    await evaluate('document.body.dataset.theme === "p3r" && localStorage.getItem("planner-theme") === "p3r" && !!document.querySelector(".lc-shell")'));
  await screenshot('p3r-01-code-canvas.png');
  await navigate('#/projects', 'document.querySelector("[data-page=projects]")');
  await screenshot('p3r-02-project-catalog.png');
  await navigate('#/learning', 'document.querySelector("[data-page=learning-overview]")');
  await screenshot('p3r-03-learning-overview.png');
  await navigate('#/learning/requirements', 'document.querySelector("[data-page=learning-requirements]")');
  await screenshot('p3r-04-course-requirements.png');
  await navigate('#/learning/canvas?course=course_calc&lesson=lesson_div_curl&step=0', '!!document.querySelector(".lc-shell")');
  ok('P3R keeps the same Learning Canvas cells and interaction state as P5',
    await evaluate('document.body.dataset.theme === "p3r" && !!document.querySelector("[data-vector-svg=divergence]") && window.__PERSONAL_OS_V13__.getState().learning.cellState["lesson_div_curl:vf_div_curl"].curl === 1.5'));
  await screenshot('p3r-05-learning-canvas.png');
  await navigate('#/workflow', 'document.querySelector("[data-page=workflow]")');
  await screenshot('p3r-06-workflow-studio.png');
  await navigate('#/documents', 'document.querySelector("[data-page=documents]")');
  await screenshot('p3r-07-documents-companion.png');

  // Responsive drawers and overflow checks.
  await viewport(1024, 900);
  await navigate('#/learning/canvas?course=course_calc&lesson=lesson_div_curl&step=0', '!!document.querySelector(".lc-shell")');
  ok('At 1024px the Learning Canvas keeps content within the viewport and moves Tutor into an on-demand drawer',
    await evaluate(`document.documentElement.scrollWidth <= innerWidth
      && getComputedStyle(document.querySelector(".lc-tutor")).display === "none"`));
  await click('[data-action="toggle-drawer"][data-drawer="tutor"]');
  await waitFor('getComputedStyle(document.querySelector(".lc-tutor")).display !== "none"');
  ok('Tutor drawer opens predictably at tablet width', await evaluate('document.querySelector(".lc-shell")?.dataset.drawer === "tutor"'));
  await screenshot('p3r-08-canvas-tablet-drawer.png');

  await viewport(768, 900);
  await navigate('#/learning/canvas?course=course_calc&lesson=lesson_div_curl&step=0', '!!document.querySelector(".lc-shell")');
  await click('[data-action="toggle-drawer"][data-drawer="outline"]');
  await waitFor('getComputedStyle(document.querySelector(".lc-outline")).display !== "none"');
  ok('At 768px Outline and Tutor become drawers and the page has no horizontal overflow',
    await evaluate(`document.querySelector(".lc-shell")?.dataset.drawer === "outline"
      && document.documentElement.scrollWidth <= innerWidth`));
  await screenshot('p3r-09-canvas-mobile-outline.png');
  await click('[data-action="toggle-drawer"][data-drawer="outline"]');
  await navigate('#/projects', 'document.querySelector("[data-page=projects]")');
  ok('Project Catalog collapses cleanly on mobile without horizontal page overflow',
    await evaluate(`document.documentElement.scrollWidth <= innerWidth
      && getComputedStyle(document.querySelector(".v13-primary-nav")).position === "fixed"
      && document.querySelector(".v13-primary-nav").getBoundingClientRect().bottom >= innerHeight - 2
      && document.querySelector(".v13-brand-mark").getBoundingClientRect().top >= 0`));
  await screenshot('p3r-10-project-catalog-mobile.png');

  // Live owner-backed desktop integration (default mode, no ?demo=1).
  await viewport(1440, 1000);
  await navigateLive('#/projects', '!!document.querySelector("[data-page=projects][data-source=owner-live]") && ["ready","partial"].includes(window.__PERSONAL_OS_V13__.getState().runtime.live.status)');
  ok('Default v1.3 Catalog reads the owner hierarchy instead of sample Projects',
    await evaluate(`document.querySelector("[data-page=projects]")?.dataset.source === "owner-live"
      && !document.querySelector('[data-project-card="rproj_alpha"]')
      && !!document.querySelector('[data-form="live-research-create"]')`));
  await measureReadability('Project Catalog (live owner mode)', {
    pageTitle: '[data-page="projects"] h1',
    pageSubtitle: '[data-page="projects"] .v13-page-subtitle',
    badge: '[data-page="projects"] .v13-badge',
    formLabel: '.v13-stack-form label > span',
    formInput: '.v13-stack-form input',
  });
  await screenshot('p3r-12-live-project-catalog.png');

  await setValue('[data-form="live-research-create"] [name="title"]', 'Null Result Methods');
  await setValue('[data-form="live-research-create"] [name="researchArea"]', 'Agent evaluation');
  await setValue('[data-form="live-research-create"] [name="motivation"]', 'Trace why a negative result occurred.');
  await evaluate('document.querySelector("[data-form=live-research-create]").requestSubmit(); true');
  try {
    await waitFor('document.querySelector("[data-page=live-project]")?.textContent.includes("Null Result Methods")', 30000);
  } catch (error) {
    console.log('RESEARCH_CREATE_DIAGNOSTIC', await evaluate(`JSON.stringify({ hash: location.hash, route: document.body.dataset.route, live: window.__PERSONAL_OS_V13__.getState().runtime.live.status, errors: window.__PERSONAL_OS_V13__.getState().runtime.live.errors, toasts: [...document.querySelectorAll('.v13-toast')].map(node => node.textContent), page: document.querySelector('[data-page]')?.dataset.page })`));
    throw error;
  }
  ok('Creating a Research Project goes through /api/research/projects and returns a real owner-backed route',
    await evaluate(`document.querySelector("[data-page=live-project] .v13-page-header")?.textContent.includes("RESEARCH")
      && location.hash.startsWith("#/projects/research_project:rproj_")`));
  await measureReadability('Live Project Workspace', {
    pageTitle: '[data-page="live-project"] h1',
    pageSubtitle: '[data-page="live-project"] .v13-page-subtitle',
    objective: '.v13-project-goal b',
    formLabel: '.v13-stack-form label > span',
    help: '.v13-help',
  });
  await screenshot('p3r-13-live-research-project.png');

  await navigateLive('#/projects', '!!document.querySelector("[data-form=live-learning-create]") && ["ready","partial"].includes(window.__PERSONAL_OS_V13__.getState().runtime.live.status)');
  await setValue('[data-form="live-learning-create"] [name="title"]', 'Evaluation Methods Lab');
  await setValue('[data-form="live-learning-create"] [name="objective"]', 'Explain and apply evidence-based evaluation.');
  await setValue('[data-form="live-learning-create"] [name="motivation"]', 'Build a reusable learning project.');
  await evaluate('document.querySelector("[data-form=live-learning-create]").requestSubmit(); true');
  await waitFor('document.querySelector("[data-page=live-project]")?.textContent.includes("Evaluation Methods Lab")', 30000);
  ok('Creating a Learning Project uses the University OS Learning owner API',
    await evaluate(`document.querySelector("[data-page=live-project] .v13-page-header")?.textContent.includes("LEARNING")
      && !!document.querySelector('[data-form="live-task-intent"]')`));

  await setValue('[data-form="live-project-update"] [name="title"]', 'Evaluation Methods Lab · Updated');
  await evaluate('document.querySelector("[data-form=live-project-update]").requestSubmit(); true');
  await waitFor('document.querySelector("[data-page=live-project] h1")?.textContent === "Evaluation Methods Lab · Updated"', 30000);
  ok('Project edit persists through PATCH and is re-read from the owner hierarchy',
    await evaluate('document.querySelector("[data-page=live-project] h1")?.textContent === "Evaluation Methods Lab · Updated"'));

  await setValue('[data-form="live-task-intent"] [name="objective"]', 'Draft an evidence rubric for the lab');
  await setValue('[data-form="live-task-intent"] [name="constraint"]', 'Keep claims tied to exact evidence ids');
  await evaluate('document.querySelector("[data-form=live-task-intent]").requestSubmit(); true');
  await waitFor('[...document.querySelectorAll(".v13-toast")].some(node => node.textContent.includes("TaskIntent") && node.textContent.includes("queued"))', 15000);
  const intakePath = join(DATA, 'schedule-loop', 'intake.jsonl');
  ok('New Task form submits a durable user-explicit TaskIntent without optimistic Task insertion',
    existsSync(intakePath) && readFileSync(intakePath, 'utf8').includes('Draft an evidence rubric for the lab'));

  await navigateLive('#/tasks', '!!document.querySelector("[data-page=tasks][data-source=owner-live]")');
  await screenshot('p3r-14-live-tasks.png');
  await navigateLive('#/inbox', '!!document.querySelector("[data-page=activity][data-source=owner-live]")');
  await screenshot('p3r-15-live-action-inbox.png');

  await navigateLive('#/learning/canvas?course=course_calc&lesson=lesson_div_curl&step=0', '!!document.querySelector("[data-pdf-input]") && !!document.querySelector(".lc-shell")');
  await setFile('[data-pdf-input]', PDF_FIXTURE);
  await waitFor('window.__PERSONAL_OS_V13__.getState().learning.cellState["lesson_div_curl:pdf_handout"]?.storageState === "durable-owner-stored"', 30000);
  const ownerPdfState = await evaluate(`(() => {
    const row = window.__PERSONAL_OS_V13__.getState().learning.cellState["lesson_div_curl:pdf_handout"];
    return { materialId: row.materialId, materialRef: row.materialRef, sha: row.contentSha256 };
  })()`);
  ok('PDF upload persists through Cairn durable learning-material intake and links to the UOS Learning inbox',
    /^lm_[a-f0-9]{16}$/.test(ownerPdfState.materialId || '')
      && String(ownerPdfState.materialRef || '').startsWith('cairn:learning-material:lm_')
      && /^[A-F0-9]{64}$/.test(ownerPdfState.sha || ''));
  await call('Page.reload');
  await waitFor('document.querySelector("[data-pdf-frame]")?.src.includes("/api/learning/materials/lm_") && !!document.querySelector(".lc-shell")', 30000);
  const ownerPdfReopen = await evaluate(`fetch(document.querySelector("[data-pdf-frame]").src.split("#")[0]).then(async response => ({ status: response.status, type: response.headers.get("content-type"), size: (await response.arrayBuffer()).byteLength }))`);
  ok('Refresh reopens the stored PDF through a bounded Cairn material-file route instead of a dead blob URL',
    ownerPdfReopen.status === 200 && ownerPdfReopen.type === 'application/pdf' && ownerPdfReopen.size > 100);
  await screenshot('p3r-11-live-learning-pdf-owner-stored.png');

  ok('No uncaught browser runtime exceptions or failed module/API requests occurred',
    exceptions.length === 0 && failedRequests.length === 0,
    JSON.stringify({ exceptions, failedRequests }).slice(0, 1600));
  void beforeReq;
} catch (error) {
  ok('Browser E2E harness completed without an exception', false, error?.stack || String(error));
} finally {
  try { if (socket) socket.close(); } catch { /* no-op */ }
  try { if (browser) browser.kill(); } catch { /* no-op */ }
  try { server.kill(); } catch { /* no-op */ }
  if (process.env.UI_REDESIGN_E2E_KEEP !== '1') {
    try { rmSync(TMP, { recursive: true, force: true }); } catch { /* Windows profile lock */ }
  } else {
    console.log(`Kept fixture: ${TMP}`);
  }
}

if (READABILITY_JSON) {
  mkdirSync(dirname(READABILITY_JSON), { recursive: true });
  writeFileSync(READABILITY_JSON, `${JSON.stringify({
    schema: 'personal-os.ui-readability-measurements.v1',
    generated_at: new Date().toISOString(),
    rows: readabilityRows,
  }, null, 2)}\n`, 'utf8');
}

const summary = {
  total: results.length,
  passed: results.length - failures,
  failed: failures,
  results,
};
if (process.env.UI_REDESIGN_RESULTS_JSON) {
  writeFileSync(process.env.UI_REDESIGN_RESULTS_JSON, `${JSON.stringify(summary, null, 2)}\n`, 'utf8');
}
console.log(JSON.stringify(summary));
process.exitCode = failures ? 1 : 0;
