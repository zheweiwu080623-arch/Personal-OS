// Real-browser acceptance for the Winter Preparation learning surface.
// Uses an isolated copy of Learning state and the real Cairn -> University OS bridge.

import { spawn, spawnSync } from 'node:child_process';
import {
  cpSync, existsSync, mkdirSync, readFileSync, writeFileSync,
} from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const MONOREPO = resolve(ROOT, '..', '..');
const RUN_PY = resolve(MONOREPO, 'systems', 'university-os', 'run.py');
const LIVE_UOS = process.env.WINTER_LIVE_UOS
  || resolve('D:\\Personal OS establishment', 'university-os', 'personal');
const OUTPUT = process.env.WINTER_BROWSER_OUTPUT
  || join(ROOT, '.scratch', `winter-preparation-browser-${Date.now()}`);
const SCRATCH = join(ROOT, '.scratch', `winter-preparation-browser-${Date.now()}`);
const CAIRN_DATA = join(SCRATCH, 'cairn-data');
const UOS_DATA = join(SCRATCH, 'uos-data');
const PROFILE = join(SCRATCH, 'chrome-profile');
const PORT = Number(process.env.WINTER_BROWSER_PORT || 34819);
const PYTHON = process.env.UNIVERSITY_OS_PYTHON
  || 'C:\\Users\\75424\\scoop\\apps\\python\\3.14.7\\python.exe';
const CHROME = process.env.CHROME_PATH || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const USE_LIVE_STATE = process.env.WINTER_USE_LIVE_STATE === '1';

mkdirSync(join(OUTPUT, 'screenshots'), { recursive: true });
mkdirSync(join(OUTPUT, 'logs'), { recursive: true });
mkdirSync(join(CAIRN_DATA, 'capabilities'), { recursive: true });
mkdirSync(join(UOS_DATA, 'store'), { recursive: true });
mkdirSync(join(UOS_DATA, 'events'), { recursive: true });
mkdirSync(PROFILE, { recursive: true });
if (USE_LIVE_STATE) {
  for (const name of ['learning_workspace.json', 'learning_workspace.lock']) {
    const source = join(LIVE_UOS, 'store', name);
    if (existsSync(source)) cpSync(source, join(UOS_DATA, 'store', name));
  }
  const liveEvents = join(LIVE_UOS, 'events', 'learning_workspace.jsonl');
  if (existsSync(liveEvents)) cpSync(liveEvents, join(UOS_DATA, 'events', 'learning_workspace.jsonl'));
}
writeFileSync(join(CAIRN_DATA, 'capabilities', '_uos.json'), JSON.stringify({
  python: PYTHON,
  run_py: RUN_PY,
  data_dir: UOS_DATA,
  flags: ['-X', 'utf8'],
}, null, 2));
writeFileSync(join(CAIRN_DATA, 'paths.json'), JSON.stringify({}, null, 2));
if (!USE_LIVE_STATE) {
  const boot = spawnSync(PYTHON, [
    '-X', 'utf8', RUN_PY, '--data-dir', UOS_DATA, 'learning', 'api', '--stdin',
  ], {
    input: JSON.stringify({ action: 'winter_bootstrap', payload: {} }),
    encoding: 'utf8',
    windowsHide: true,
    timeout: 60000,
  });
  if (boot.status !== 0 || !JSON.parse(boot.stdout || '{}').ok) {
    throw new Error(`isolated Winter bootstrap failed: ${boot.stderr || boot.stdout}`);
  }
}

const checks = [];
const runtimeErrors = [];
const cspErrors = [];
const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
const ok = (label, condition, detail = '') => {
  const pass = Boolean(condition);
  checks.push({ label, pass, detail: String(detail || '') });
  console.log(`${pass ? 'PASS' : 'FAIL'} ${label}${!pass && detail ? ` -- ${detail}` : ''}`);
  if (!pass) process.exitCode = 1;
};

async function waitHttp(url, timeoutMs = 30000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      if ((await fetch(url)).ok) return;
    } catch { /* starting */ }
    await sleep(160);
  }
  throw new Error(`server did not start: ${url}`);
}

async function startServer() {
  const child = spawn(process.execPath, ['server.mjs'], {
    cwd: ROOT,
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'pipe'],
    env: {
      ...process.env,
      PORT: String(PORT),
      MOBILE_PORT: String(PORT + 1),
      PLANNER_DATA_DIR: CAIRN_DATA,
      OPEN: '0',
      UOS_PYTHON: PYTHON,
      UOS_RUN_PY: RUN_PY,
      UOS_DATA_DIR: UOS_DATA,
      UOS_CAIRN_BASE_URL: `http://127.0.0.1:${PORT}`,
    },
  });
  let stderr = '';
  child.stderr.on('data', (chunk) => { stderr += String(chunk); });
  await waitHttp(`http://127.0.0.1:${PORT}/api/health`);
  return { child, base: `http://127.0.0.1:${PORT}`, stderr: () => stderr };
}

async function launchChrome() {
  const child = spawn(CHROME, [
    '--headless=new', '--disable-gpu', '--disable-background-networking',
    '--no-first-run', '--no-default-browser-check', '--remote-debugging-port=0',
    '--remote-debugging-address=127.0.0.1', `--user-data-dir=${PROFILE}`,
    '--window-size=1720,1100', 'about:blank',
  ], { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
  const portFile = join(PROFILE, 'DevToolsActivePort');
  let debugPort = 0;
  for (let index = 0; index < 200; index += 1) {
    if (existsSync(portFile)) {
      try {
        debugPort = Number(readFileSync(portFile, 'utf8').split(/\r?\n/)[0]) || 0;
        if (debugPort) break;
      } catch { /* still writing */ }
    }
    await sleep(100);
  }
  if (!debugPort) throw new Error('Chrome debugging port unavailable');
  const targets = await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json();
  return { child, target: targets.find((item) => item.type === 'page') };
}

function cdpClient(url) {
  const ws = new WebSocket(url);
  const pending = new Map();
  let nextId = 1;
  ws.addEventListener('message', (event) => {
    const message = JSON.parse(String(event.data));
    if (message.id && pending.has(message.id)) {
      const item = pending.get(message.id);
      pending.delete(message.id);
      if (message.error) item.reject(new Error(message.error.message));
      else item.resolve(message.result);
      return;
    }
    if (message.method === 'Runtime.exceptionThrown') {
      runtimeErrors.push(message.params?.exceptionDetails?.text || 'Runtime exception');
    }
    if (message.method === 'Log.entryAdded') {
      const text = String(message.params?.entry?.text || '');
      if (/Content Security Policy|Refused to/i.test(text)) cspErrors.push(text);
    }
  });
  const opened = new Promise((done, fail) => {
    ws.addEventListener('open', done, { once: true });
    ws.addEventListener('error', fail, { once: true });
  });
  const call = (method, params = {}) => new Promise((done, fail) => {
    const id = nextId++;
    pending.set(id, { resolve: done, reject: fail });
    ws.send(JSON.stringify({ id, method, params }));
  });
  return { ws, opened, call };
}

let server = null;
let chrome = null;
let socket = null;
let fatalError = '';

try {
  server = await startServer();
  const chromeData = await launchChrome();
  chrome = chromeData.child;
  const client = cdpClient(chromeData.target.webSocketDebuggerUrl);
  socket = client.ws;
  await client.opened;
  await client.call('Page.enable');
  await client.call('Runtime.enable');
  await client.call('Log.enable');

  const evaluate = async (expression) => {
    const out = await client.call('Runtime.evaluate', {
      expression, awaitPromise: true, returnByValue: true, userGesture: true,
    });
    if (out.exceptionDetails) throw new Error(out.exceptionDetails.text || 'evaluation failed');
    return out.result?.value;
  };
  const waitFor = async (expression, label, timeoutMs = 45000) => {
    const deadline = Date.now() + timeoutMs;
    let last;
    while (Date.now() < deadline) {
      try {
        last = await evaluate(expression);
        if (last) return last;
      } catch (error) { last = String(error); }
      await sleep(180);
    }
    throw new Error(`wait timeout: ${label}; last=${String(last)}`);
  };
  const capture = async (filename) => {
    await sleep(220);
    const shot = await client.call('Page.captureScreenshot', {
      format: 'png', fromSurface: true, captureBeyondViewport: false,
    });
    const target = join(OUTPUT, 'screenshots', filename);
    writeFileSync(target, Buffer.from(shot.data, 'base64'));
    return target;
  };
  const snapshot = async () => {
    const response = await fetch(`${server.base}/api/learning/winter`);
    const body = await response.json();
    if (!response.ok || body?.ok === false || !body?.data) {
      throw new Error(`winter snapshot failed: HTTP ${response.status} ${JSON.stringify(body).slice(0, 800)}`);
    }
    return body.data;
  };
  const click = (selector) => evaluate(`(() => {
    const node = document.querySelector(${JSON.stringify(selector)});
    if (!node) return false;
    node.click();
    return true;
  })()`);
  const setValue = (selector, value) => evaluate(`(() => {
    const node = document.querySelector(${JSON.stringify(selector)});
    if (!node) return false;
    node.value = ${JSON.stringify(value)};
    node.dispatchEvent(new Event('input', { bubbles: true }));
    node.dispatchEvent(new Event('change', { bubbles: true }));
    return true;
  })()`);

  const waitSnapshot = async (predicate, label) => {
    const deadline = Date.now() + 60000;
    let data;
    let lastError = null;
    while (Date.now() < deadline) {
      try {
        data = await snapshot();
        lastError = null;
        if (predicate(data)) return data;
      } catch (error) {
        lastError = error;
      }
      await sleep(180);
    }
    throw new Error(`snapshot wait timeout: ${label}${lastError ? `; ${lastError.message}` : ''}`);
  };

  await client.call('Page.navigate', { url: `${server.base}/?classic=1` });
  await waitFor('document.body?.dataset?.appReady === "1" && typeof switchTab === "function"', 'Cairn loaded', 30000);
  await sleep(1000);
  if (await evaluate('!!document.querySelector("#ob-gate")')) {
    await evaluate(`(() => {
      document.querySelectorAll('#ob-skipall').forEach((node) => node.click());
      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
      return true;
    })()`);
    await waitFor('!document.querySelector("#ob-gate")', 'onboarding skipped');
  }

  await evaluate(`switchTab('learning-hub'); true`);
  await waitFor(`document.querySelector('.wp-shell[data-wp-view="tasks"]')`, 'Winter tasks surface');
  await waitFor(`document.querySelectorAll('.wp-task-row').length === 3`, 'initial available tasks');
  ok('Learning opens first on the Winter task-first surface',
    await evaluate(`document.querySelector('#view-learning-hub')?.dataset.learningMode === 'winter-preparation'
      && document.querySelector('.wp-shell[data-wp-view="tasks"]')
      && document.querySelector('.wp-hero h1')?.textContent.includes('Winter Preparation')`));
  ok('Initial visible tasks are the three tasks that can be done now',
    await evaluate(`Array.from(document.querySelectorAll('.wp-task-main b')).map((n) => n.textContent).join('|').includes('propositions')`));
  ok('Task detail exposes all ten learning decision areas',
    await evaluate(`['学习目标','为什么这个任务重要','前置概念与先修任务','关联讲义与资源','推荐学习步骤','要求练习','预期产出','完成标准','关联概念与任务','进度与掌握证据'].every((text) => document.querySelector('.wp-detail')?.textContent.includes(text))`));
  ok('Initial progress has no fake completion or mastery',
    await evaluate(`document.querySelector('.wp-side-card')?.textContent.length > 0
      && document.querySelector('.wp-hero-stats')?.textContent.includes('0/41')
      && document.querySelector('.wp-mastery-bars')?.textContent.includes('45')`));
  ok('Winter headings use the readable UI font rather than ultra-bold display type',
    await evaluate(`(() => {
      const hero = getComputedStyle(document.querySelector('.wp-hero h1'));
      const detail = getComputedStyle(document.querySelector('.wp-detail-title h2'));
      return Number(hero.fontWeight) <= 700
        && Number(detail.fontWeight) <= 700
        && !hero.fontFamily.includes('Arial Black')
        && !detail.fontFamily.includes('Arial Black')
        && parseFloat(hero.lineHeight) / parseFloat(hero.fontSize) >= 1.1;
    })()`));
  const desktopShot = await capture('01_winter_task_first_desktop.png');

  await click('[data-wp-action="view"][data-view="resources"]');
  await waitFor(`document.querySelector('.wp-shell[data-wp-view="resources"]') && document.querySelectorAll('.wp-resource-card').length === 9`,
    'resource library');
  ok('Resource library has one original MATH PDF, four official descriptions and four pending materials',
    await evaluate(`document.querySelectorAll('.wp-origin.original').length === 1
      && document.querySelectorAll('.wp-origin.official').length === 4
      && document.querySelectorAll('.wp-origin.pending').length === 4`));
  ok('Resource view separates original source information from generated learning notes',
    await evaluate(`document.querySelector('.wp-resource-card')?.textContent.includes('SHA-256')
      && document.querySelector('.wp-resource-card')?.textContent.includes('生成的学习提示 · 非原文')
      && document.querySelector('.wp-page')?.textContent.includes('不伪造文件或链接')`));
  const resourceShot = await capture('02_resource_library.png');

  await click('[data-wp-action="view"][data-view="concepts"]');
  await waitFor(`document.querySelector('.wp-shell[data-wp-view="concepts"]') && document.querySelectorAll('.wp-concept-card').length === 45`,
    'concept library');
  ok('Concept layer starts with all 45 concepts unseen and independent from tasks',
    await evaluate(`document.querySelectorAll('.wp-level-dot.l0').length === 1
      && document.querySelector('.wp-mastery-legend')?.textContent.includes('45 concepts')
      && document.querySelector('.wp-page')?.textContent.includes('Task 完成不会自动升级概念')`));
  const conceptShot = await capture('03_concept_mastery_l0_l3.png');

  await click('[data-wp-action="view"][data-view="journey"]');
  await waitFor(`document.querySelector('.wp-shell[data-wp-view="journey"]') && document.querySelectorAll('.wp-week-card').length === 6`,
    'six-week framework');
  ok('Journey shows six flexible 8–10h bands, four tracks and one small integration project',
    await evaluate(`document.querySelectorAll('.wp-week-card').length === 6
      && document.querySelectorAll('.wp-track-grid article').length === 4
      && document.querySelector('.wp-integration-card')?.textContent.includes('simple collection')
      && document.querySelector('.wp-page')?.textContent.includes('没有每日硬排程')
      && document.querySelector('.wp-scope-seal')?.textContent.includes('spring_timetable_created = false')`));
  const journeyShot = await capture('04_flexible_six_week_framework.png');

  await click('[data-wp-action="view"][data-view="tasks"]');
  await waitFor(`document.querySelector('.wp-shell[data-wp-view="tasks"]')`, 'back to tasks');
  const initial = await snapshot();
  const m1 = initial.tasks.find((task) => task.task_key === 'M1');
  const concepts = m1.linked_concepts;
  await click(`[data-wp-action="select-task"][data-task-id="${m1.id}"]`);
  await waitFor(`document.querySelector('.wp-detail h2')?.textContent.includes('propositions')`, 'M1 selected');
  ok('Start action is enabled for the selected available task',
    await evaluate(`document.querySelector('[data-wp-action="workflow"][data-workflow="IN_PROGRESS"]')?.disabled === false`));
  await click('[data-wp-action="workflow"][data-workflow="IN_PROGRESS"]');
  let data = await waitSnapshot((value) => value.tasks.find((task) => task.task_key === 'M1').derived_status === 'IN_PROGRESS',
    'M1 starts');
  ok('Real task start writes University OS workflow state', data.progress.in_progress_required === 1);

  await click('[data-wp-action="toggle-evidence"]');
  await waitFor(`!!document.querySelector('#wp-evidence-form')`, 'evidence form');
  await setValue('#wp-evidence-form select[name="evidence_type"]', 'EXPLANATION');
  await setValue('#wp-evidence-form select[name="outcome"]', 'SUCCESSFUL');
  await setValue('#wp-evidence-form select[name="scope"]', 'STANDARD');
  await setValue('#wp-evidence-form select[name="target_level"]', '1');
  await setValue('#wp-evidence-form select[name="verification"]', 'SELF_CHECK');
  await setValue('#wp-evidence-form input[name="title"]', '浏览器验收：蕴含真值表解释');
  await setValue('#wp-evidence-form textarea[name="content"]', 'I can explain why a complete truth table makes the implication truth conditions explicit and why the converse is a different statement.');
  await setValue('#wp-evidence-form textarea[name="reflection"]', '下一步用未见过的新命题检查迁移。');
  await evaluate(`(() => {
    const box = document.querySelector('#wp-evidence-form input[name="concept_ids"]');
    box.checked = true;
    box.dispatchEvent(new Event('change', { bubbles: true }));
    document.querySelector('#wp-evidence-form').requestSubmit();
    return true;
  })()`);
  data = await waitSnapshot((value) => value.progress.evidence_recorded === 1 && value.progress.mastery_distribution.L1 === 1,
    'evidence persisted');
  const afterEvidenceTask = data.tasks.find((task) => task.task_key === 'M1');
  const firstConcept = data.concepts.find((item) => item.id === concepts[0].id);
  const secondConcept = data.concepts.find((item) => item.id === concepts[1].id);
  ok('Evidence save persists a zero-duration capture Session and one raw Evidence record',
    afterEvidenceTask.evidence_count === 1
      && afterEvidenceTask.evidence[0].basis === 'USER_REPORTED'
      && data.progress.evidence_recorded === 1);
  ok('Only the explicitly selected linked concept upgrades from L0 to L1',
    firstConcept.mastery_level === 1
      && firstConcept.mastery_history.length === 1
      && secondConcept.mastery_level === 0);
  ok('Saving successful evidence does not auto-complete the task',
    afterEvidenceTask.derived_status === 'IN_PROGRESS'
      && data.progress.completed_required === 0);
  await waitFor(`document.querySelector('.wp-notice')?.textContent.includes('证据已写入 University OS')`, 'evidence notice');
  const evidenceShot = await capture('05_evidence_and_concept_upgrade.png');

  await waitFor(`!document.querySelector('[data-wp-action="workflow"][data-workflow="COMPLETED"]')?.disabled`, 'complete enabled');
  await click('[data-wp-action="workflow"][data-workflow="COMPLETED"]');
  data = await waitSnapshot((value) => value.tasks.find((task) => task.task_key === 'M1').derived_status === 'COMPLETED',
    'M1 completed');
  ok('Explicit completion succeeds after successful evidence and leaves untouched concepts at L0',
    data.progress.completed_required === 1
      && data.progress.completed_required_minutes === 75
      && data.concepts.find((item) => item.id === concepts[1].id).mastery_level === 0);
  ok('Completing M1 unlocks dependent learning tasks without creating a spring schedule',
    data.available_now.includes('M2')
      && data.available_now.includes('M3')
      && data.plan.spring_timetable_created === false);

  const m2 = data.tasks.find((task) => task.task_key === 'M2');
  await click(`[data-wp-action="select-task"][data-task-id="${m2.id}"]`);
  await waitFor(`document.querySelector('.wp-detail h2')?.textContent.includes('quantifiers')`, 'M2 selected');
  await click('[data-wp-action="move-task"][data-direction="down"]');
  data = await waitSnapshot((value) => value.tasks.find((task) => task.task_key === 'M2').order === 2,
    'M2 reordered after M3');
  ok('Task reorder is a persisted backend action and respects prerequisites',
    data.tasks.filter((task) => task.track_id === 'mathematical_foundations' && !task.optional)
      .sort((a, b) => a.order - b.order).slice(0, 3).map((task) => task.task_key).join(',') === 'M1,M3,M2');

  await client.call('Emulation.setDeviceMetricsOverride', {
    width: 430, height: 900, deviceScaleFactor: 1, mobile: true,
  });
  await sleep(350);
  ok('Narrow layout has no horizontal overflow in task-first mode',
    await evaluate(`document.documentElement.scrollWidth <= window.innerWidth + 2
      && document.querySelector('.wp-workspace')?.getBoundingClientRect().right <= window.innerWidth + 2`));
  const mobileShot = await capture('06_winter_mobile_task_first.png');
  await client.call('Emulation.clearDeviceMetricsOverride');
  await sleep(300);

  await evaluate(`switchTab('code-hub'); true`);
  await waitFor(`document.querySelector('#view-code-hub .tfl-shell')`, 'generic task-first domain remains available');
  ok('Other task-first domains keep the existing generic landing',
    await evaluate(`!document.querySelector('#view-code-hub .wp-shell')
      && document.querySelector('#view-code-hub .tfl-shell')?.dataset.domain === 'code'`));
  await evaluate(`switchTab('learning-hub'); true`);
  await waitFor(`document.querySelector('#view-learning-hub .wp-shell[data-wp-view="tasks"]')`, 'winter reachable again');
  await click(`[data-wp-action="filter"][data-filter="all"]`);
  await waitFor(`document.querySelectorAll('.wp-task-row').length === 43`, 'all tasks visible');
  ok('All 43 tasks remain selectable, including two optional explorations and the integration project',
    await evaluate(`document.querySelectorAll('.wp-task-row.optional').length === 2
      && document.querySelector('.wp-task-list')?.textContent.includes('P1')
      && document.querySelector('.wp-task-list')?.textContent.includes('P3')`));

  ok('Browser emitted no runtime exception or CSP error', runtimeErrors.length === 0 && cspErrors.length === 0,
    JSON.stringify({ runtimeErrors, cspErrors }));

  const beforeRestart = data;
  server.child.kill();
  await new Promise((done) => {
    const timer = setTimeout(done, 3000);
    server.child.once('exit', () => { clearTimeout(timer); done(); });
  });
  server = await startServer();
  const persisted = await snapshot();
  ok('State survives a real Cairn server restart and is still read from the same University OS store',
    persisted.progress.evidence_recorded === 1
      && persisted.progress.completed_required === 1
      && persisted.tasks.find((task) => task.task_key === 'M1').derived_status === 'COMPLETED'
      && persisted.tasks.find((task) => task.task_key === 'M2').order === 2
      && beforeRestart.progress.mastery_distribution.L1 === persisted.progress.mastery_distribution.L1);
  writeFileSync(join(OUTPUT, 'persisted_snapshot.json'), JSON.stringify({
    generated_at: persisted.generated_at,
    project: persisted.project,
    progress: persisted.progress,
    m1: persisted.tasks.find((task) => task.task_key === 'M1'),
    math_order: persisted.tasks.filter((task) => task.track_id === 'mathematical_foundations' && !task.optional)
      .sort((a, b) => a.order - b.order).slice(0, 3).map((task) => task.task_key),
  }, null, 2));

  console.log(JSON.stringify({ screenshots: [desktopShot, resourceShot, conceptShot, journeyShot, evidenceShot, mobileShot] }, null, 2));
} catch (error) {
  fatalError = String(error?.stack || error);
  console.error(error);
  process.exitCode = 1;
} finally {
  try { socket?.close(); } catch { /* closed */ }
  try { chrome?.kill(); } catch { /* exited */ }
  try { server?.child?.kill(); } catch { /* exited */ }
  writeFileSync(join(OUTPUT, 'WINTER_PREPARATION_BROWSER_RESULTS.json'), JSON.stringify({
    task: 'Winter Preparation Learning System',
    generated_at: new Date().toISOString(),
    checks,
    runtime_errors: runtimeErrors,
    csp_errors: cspErrors,
    fatal_error: fatalError,
    isolation: USE_LIVE_STATE
      ? 'copy of current University OS learning_workspace.json; no writes to live learner Evidence'
      : 'fresh isolated University OS data bootstrapped from the versioned manifest; no live data touched',
  }, null, 2));
}

console.log(!fatalError && checks.every((row) => row.pass)
  ? 'winter-preparation-browser: PASS'
  : 'winter-preparation-browser: FAIL');
