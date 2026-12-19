import { spawn } from 'node:child_process';
import {
  cpSync,
  existsSync,
  mkdirSync,
  readFileSync,
  writeFileSync,
} from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const WORKSPACE = resolve(ROOT, '..');
const OUTPUT = join(WORKSPACE, 'outputs', 'POS-RESEARCH-G2-R1-2026-11-22');
const SCRATCH = join(ROOT, '.scratch', `g2r1-research-browser-${Date.now()}`);
const CAIRN_DATA = join(SCRATCH, 'cairn-data');
const UOS_DATA = join(SCRATCH, 'uos-data');
const PROFILE = join(SCRATCH, 'chrome-profile');
const EXPORT_ROOT = join(SCRATCH, 'Learning Exports');
const PORT = Number(process.env.G2R1_BROWSER_PORT || 34652);
const PYTHON = process.env.UNIVERSITY_OS_PYTHON || 'python';
const RUN_PY = resolve(WORKSPACE, 'university-os', 'run.py');
const CHROME = process.env.CHROME_PATH || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const LIVE_UOS = join(WORKSPACE, 'university-os', 'personal');

mkdirSync(join(OUTPUT, 'screenshots'), { recursive: true });
mkdirSync(join(OUTPUT, 'logs'), { recursive: true });
mkdirSync(join(CAIRN_DATA, 'capabilities'), { recursive: true });
mkdirSync(join(UOS_DATA, 'store'), { recursive: true });
mkdirSync(join(UOS_DATA, 'events'), { recursive: true });
mkdirSync(PROFILE, { recursive: true });
mkdirSync(EXPORT_ROOT, { recursive: true });

cpSync(join(LIVE_UOS, 'store', 'research_workspace.json'), join(UOS_DATA, 'store', 'research_workspace.json'));
cpSync(join(LIVE_UOS, 'store', 'research_workspace.lock'), join(UOS_DATA, 'store', 'research_workspace.lock'));
cpSync(join(LIVE_UOS, 'events', 'research_workspace.jsonl'), join(UOS_DATA, 'events', 'research_workspace.jsonl'));

writeFileSync(join(CAIRN_DATA, 'capabilities', '_uos.json'), JSON.stringify({
  python: PYTHON,
  run_py: RUN_PY,
  data_dir: UOS_DATA,
  flags: ['-X', 'utf8'],
}, null, 2));
writeFileSync(join(CAIRN_DATA, 'paths.json'), JSON.stringify({
  learning_exports_dir: EXPORT_ROOT,
}, null, 2));

const checks = [];
const runtimeErrors = [];
const cspErrors = [];
let server = null;
let chrome = null;
let socket = null;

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
    await sleep(150);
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
  await waitHttp(`http://127.0.0.1:${PORT}/api/health`);
  return { child, base: `http://127.0.0.1:${PORT}` };
}

async function launchChrome() {
  const child = spawn(CHROME, [
    '--headless=new',
    '--disable-gpu',
    '--disable-background-networking',
    '--no-first-run',
    '--no-default-browser-check',
    '--remote-debugging-port=0',
    '--remote-debugging-address=127.0.0.1',
    `--user-data-dir=${PROFILE}`,
    '--window-size=1500,1100',
    'about:blank',
  ], { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
  const portFile = join(PROFILE, 'DevToolsActivePort');
  let debugPort = 0;
  for (let index = 0; index < 180; index += 1) {
    if (existsSync(portFile)) {
      try {
        debugPort = Number(readFileSync(portFile, 'utf8').split(/\r?\n/)[0]) || 0;
        if (debugPort) break;
      } catch { /* writing */ }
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

async function main() {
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
      expression,
      awaitPromise: true,
      returnByValue: true,
      userGesture: true,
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
      } catch (error) {
        last = String(error);
      }
      await sleep(180);
    }
    throw new Error(`wait timeout: ${label}; last=${String(last)}`);
  };
  const capture = async (filename) => {
    await sleep(150);
    const shot = await client.call('Page.captureScreenshot', {
      format: 'png',
      fromSurface: true,
      captureBeyondViewport: false,
    });
    writeFileSync(join(OUTPUT, 'screenshots', filename), Buffer.from(shot.data, 'base64'));
  };

  await client.call('Page.navigate', { url: `${server.base}/?classic=1` });
  await waitFor('typeof switchTab === "function"', 'Cairn loaded', 30000);
  await sleep(700);
  if (await evaluate('!!document.querySelector("#ob-skipall")')) {
    await evaluate('document.querySelector("#ob-skipall").click(); true');
    await waitFor('!document.querySelector("#onboarding-gate")', 'onboarding skipped');
  }
  await evaluate(`switchTab('research-hub'); true`);
  await waitFor(`document.querySelector('.rs-shell')?.textContent.includes('13 imported papers')`,
    'G2-R1 overview');

  ok('Overview separates imported, inspected and search-candidate counts',
    await evaluate(`document.querySelector('.rs-top-meta')?.textContent.includes('13 imported papers')
      && document.querySelector('.rs-top-meta')?.textContent.includes('13 inspected')
      && document.querySelector('.rs-top-meta')?.textContent.includes('11 search candidates')`));
  ok('Research remains at METHOD_DESIGN with literature-supported maturity',
    await evaluate(`document.querySelector('.rs-project-head')?.textContent.includes('方法设计')
      && document.querySelector('.rs-project-head')?.textContent.includes('有文献线索')`));
  await capture('G2R1_01_research_overview.png');

  await evaluate(`document.querySelector('[data-rs-nav="literature"]').click(); true`);
  await waitFor(`document.querySelectorAll('[data-rs-literature]').length === 13`, 'Literature Desk');
  ok('Literature Desk displays review status for preprints and peer-reviewed work',
    await evaluate(`document.querySelector('.rs-stage')?.textContent.includes('PEER_REVIEWED_PUBLISHED')
      && document.querySelector('.rs-stage')?.textContent.includes('ACCEPTED_CONFERENCE')
      && document.querySelector('.rs-stage')?.textContent.includes('PREPRINT')`));
  const amemSelected = await evaluate(`(() => {
    const button = [...document.querySelectorAll('[data-rs-literature]')]
      .find((row) => row.textContent.includes('A-MEM'));
    if (!button) return false;
    button.click();
    return true;
  })()`);
  ok('A-MEM extraction limitation is visible instead of silently trusted', amemSelected
    && await waitFor(`document.querySelector('.rs-reader')?.textContent.includes('Exceeded 5000 form XObject')`,
      'A-MEM extraction limitation'));
  await capture('G2R1_02_literature_status.png');

  await evaluate(`document.querySelector('[data-rs-nav="questions"]').click(); true`);
  await waitFor(`(() => {
    const section = [...document.querySelectorAll('.rs-section')]
      .find((node) => node.querySelector('h3')?.textContent.includes('候选研究问题'));
    return section?.querySelectorAll('.rs-question').length === 4;
  })()`, 'Question Lab');
  ok('Four candidate directions remain visible with the recommended routing question',
    await evaluate(`document.querySelector('.rs-stage')?.textContent.includes('query-feature router')
      && document.querySelector('.rs-stage')?.textContent.includes('evidence-state ledger')
      && document.querySelector('.rs-stage')?.textContent.includes('有文献线索')`));
  await capture('G2R1_03_question_scorecards.png');

  await evaluate(`document.querySelector('[data-rs-nav="experiments"]').click(); true`);
  await waitFor(`document.querySelector('.rs-stage')?.textContent.includes('NOT_FEASIBLE_CURRENTLY')`,
    'Experiment Studio');
  ok('Benchmark roles and feasibility are distinct from license',
    await evaluate(`document.querySelector('.rs-stage')?.textContent.includes('DIAGNOSTIC_ORACLE')
      && document.querySelector('.rs-stage')?.textContent.includes('PRIMARY')
      && document.querySelector('.rs-stage')?.textContent.includes('STRESS_TEST')
      && document.querySelector('.rs-stage')?.textContent.includes('MIT')`));
  ok('Protocol is reader-free, DRAFT and not auto-executed',
    await evaluate(`document.querySelector('.rs-stage')?.textContent.includes('reader-free')
      && document.querySelector('.rs-stage')?.textContent.includes('DRAFT')
      && !document.querySelector('.rs-stage')?.textContent.includes('RUNNING')`));
  await capture('G2R1_04_benchmark_audit.png');

  await evaluate(`document.querySelector('[data-rs-nav="writing"]').click(); true`);
  await waitFor(`[...document.querySelectorAll('[data-rs-memo]')].some((row) => row.textContent.includes('G2-R1'))`,
    'Decision Brief memo');
  ok('Decision Brief is versioned and visible in Results & Writing',
    await evaluate(`(() => {
      const button = [...document.querySelectorAll('[data-rs-memo]')]
        .find((row) => row.textContent.includes('G2-R1'));
      button.click();
      return true;
    })()`));
  await waitFor(`document.querySelector('.rs-markdown')?.textContent.includes('Candidate scorecard')`,
    'Decision Brief preview');
  ok('Decision Brief includes field map, scorecard and user gate',
    await evaluate(`document.querySelector('.rs-markdown')?.textContent.includes('Updated research field map')
      && document.querySelector('.rs-markdown')?.textContent.includes('Candidate scorecard')
      && document.querySelector('.rs-markdown')?.textContent.includes('User decision required')`));
  await capture('G2R1_05_decision_brief.png');

  ok('Browser emitted no runtime exceptions or CSP errors',
    runtimeErrors.length === 0 && cspErrors.length === 0,
    JSON.stringify({ runtimeErrors, cspErrors }));
}

let fatalError = '';
try {
  await main();
} catch (error) {
  fatalError = String(error?.stack || error);
  console.error(error);
  process.exitCode = 1;
} finally {
  try { socket?.close(); } catch { /* closed */ }
  try { chrome?.kill(); } catch { /* exited */ }
  try { server?.child?.kill(); } catch { /* exited */ }
  writeFileSync(join(OUTPUT, 'G2R1_BROWSER_RESULTS.json'), JSON.stringify({
    task: 'POS-RESEARCH-G2-R1',
    generated_at: new Date().toISOString(),
    checks,
    runtime_errors: runtimeErrors,
    csp_errors: cspErrors,
    source: 'copy of persisted live Research state',
    fatal_error: fatalError,
  }, null, 2));
}

console.log(!fatalError && checks.every((row) => row.pass)
  ? 'g2r1-research-browser: PASS'
  : 'g2r1-research-browser: FAIL');
