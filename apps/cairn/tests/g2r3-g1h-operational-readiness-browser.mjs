import { spawn } from 'node:child_process';
import {
  cpSync, existsSync, mkdirSync, readFileSync, writeFileSync,
} from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const WORKSPACE = resolve(ROOT, '..');
const OUTPUT = join(WORKSPACE, 'outputs', 'POS-G2-R3-G1-H-2026-11-23');
const SCRATCH = join(ROOT, '.scratch', `g2r3-g1h-browser-${Date.now()}`);
const CAIRN_DATA = join(SCRATCH, 'cairn-data');
const UOS_DATA = join(SCRATCH, 'uos-data');
const PROFILE = join(SCRATCH, 'chrome-profile');
const EXPORT_ROOT = join(SCRATCH, 'Learning Exports');
const PORT = Number(process.env.G2R3_BROWSER_PORT || 34673);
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
for (const name of ['research_workspace.json', 'learning_workspace.json', 'research_workspace.lock', 'learning_workspace.lock']) {
  const source = join(LIVE_UOS, 'store', name);
  if (existsSync(source)) cpSync(source, join(UOS_DATA, 'store', name));
}
for (const name of ['research_workspace.jsonl', 'learning_workspace.jsonl']) {
  const source = join(LIVE_UOS, 'events', name);
  if (existsSync(source)) cpSync(source, join(UOS_DATA, 'events', name));
}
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
    '--headless=new', '--disable-gpu', '--disable-background-networking',
    '--no-first-run', '--no-default-browser-check', '--remote-debugging-port=0',
    '--remote-debugging-address=127.0.0.1', `--user-data-dir=${PROFILE}`,
    '--window-size=1500,1100', 'about:blank',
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
      format: 'png', fromSurface: true, captureBeyondViewport: false,
    });
    writeFileSync(join(OUTPUT, 'screenshots', filename), Buffer.from(shot.data, 'base64'));
  };

  await client.call('Page.navigate', { url: `${server.base}/?classic=1` });
  await waitFor('typeof switchTab === "function"', 'Cairn loaded', 30000);
  await sleep(1200);
  if (await evaluate('!!document.querySelector("#ob-gate")')) {
    await evaluate(`(() => {
      document.querySelectorAll('#ob-skipall').forEach((node) => node.click());
      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
      return true;
    })()`);
    await waitFor('!document.querySelector("#ob-gate")', 'onboarding skipped');
  }

  await evaluate(`switchTab('research-hub'); true`);
  await waitFor(`document.querySelector('.rs-stage')?.textContent.includes('研究方向与研究组合')`,
    'research portfolio');
  ok('Portfolio shows one formal project and four RQs',
    await evaluate(`document.querySelector('.rs-stage')?.textContent.includes('Agent Memory & Context Continuity')
      && ['混合记忆','事实替换与来源','查询特征路由','工作流状态记忆'].every((text) => document.querySelector('.rs-stage')?.textContent.includes(text))`));
  ok('Portfolio separates Task-Adaptive Evaluation as a candidate direction',
    await evaluate(`document.querySelector('.rs-stage')?.textContent.includes('Task-Adaptive Evaluation for Agent Analysis')
      && document.querySelector('.rs-stage')?.textContent.includes('独立候选方向')`));
  await capture('G2R3_01_research_portfolio.png');

  await evaluate(`document.querySelector('[data-rs-nav="guide"]').click(); true`);
  await waitFor(`document.querySelector('.rs-stage')?.textContent.includes('Stage 与 Maturity 不是同一件事')`,
    'research guide');
  ok('Research Guide explains objects and the Stage/Maturity distinction',
    await evaluate(`document.querySelector('.rs-stage')?.textContent.includes('Research Project')
      && document.querySelector('.rs-stage')?.textContent.includes('Research Question')
      && document.querySelector('.rs-stage')?.textContent.includes('METHOD_DESIGN + LITERATURE_SUPPORTED')`));

  await evaluate(`document.querySelector('[data-rs-nav="start"]').click(); true`);
  await waitFor(`document.querySelector('.rs-stage')?.textContent.includes('启动清单')`,
    'start research wizard');
  ok('Start Research wizard reuses RQ, Protocol, dataset and approval gates',
    await evaluate(`document.querySelector('.rs-stage')?.textContent.includes('查询特征路由')
      && document.querySelector('.rs-stage')?.textContent.includes('LongMemEval-S')
      && document.querySelector('.rs-stage')?.textContent.includes('批准研究问题')
      && document.querySelector('.rs-stage')?.textContent.includes('Run Monitor')`));
  ok('Wizard exposes exact dataset token without auto-download',
    await evaluate(`document.querySelector('.rs-stage')?.textContent.includes('APPROVE_G2R2_LONGMEMEVAL_S_')
      && document.querySelector('.rs-stage')?.textContent.includes('不会立即联网')`));
  await capture('G2R3_02_start_research.png');

  await evaluate(`document.querySelector('[data-rs-nav="literature"]').click(); true`);
  await waitFor(`document.querySelectorAll('[data-rs-literature]').length >= 13`,
    'literature cards');
  await evaluate(`document.querySelector('[data-rs-literature]').click(); true`);
  await waitFor(`document.querySelector('.rs-reading-card')?.textContent.includes('中文阅读卡')`,
    'Chinese reading card');
  ok('Literature detail shows Chinese summary, priority and close-reading sections',
    await evaluate(`document.querySelector('.rs-reading-card')?.textContent.includes('优先级')
      && document.querySelector('.rs-reading-card')?.textContent.includes('读完要能回答')
      && document.querySelector('.rs-reading-card')?.textContent.includes('影响的 RQ')`));
  await evaluate(`document.querySelector('.rs-reading-card')?.scrollIntoView({block:'start'}); true`);
  await sleep(250);
  await capture('G2R3_03_literature_reading_card.png');

  await evaluate(`document.querySelector('[data-rs-nav="experiments"]').click(); true`);
  await waitFor(`document.querySelector('.rs-stage')?.textContent.includes('当前 Protocol v3 Run Plan')`,
    'current run plan');
  ok('Current v3 Run Plan and historical planned Run are separate',
    await evaluate(`document.querySelector('.rs-stage')?.textContent.includes('当前 Protocol v3 Run Plan')
      && document.querySelector('.rs-stage')?.textContent.includes('历史 Planned Run')
      && document.querySelector('.rs-stage')?.textContent.includes('NOT_APPROVED')`));
  ok('Results viewer remains empty before a real Run',
    await evaluate(`document.querySelector('.rs-stage')?.textContent.includes('NO RESULT')
      && document.querySelector('.rs-stage')?.textContent.includes('尚无真实结果')`));
  await capture('G2R3_04_run_monitor_results_empty.png');

  await evaluate(`switchTab('learning-hub'); true`);
  await waitFor(`document.querySelector('.lw-learning-shell')`, 'learning shell');
  await evaluate(`document.querySelector('[data-lh-surface="guide"]').click(); true`);
  await waitFor(`document.querySelector('#lh-surface-guide')?.textContent.includes('学习如何被记录')`,
    'learning guide');
  ok('Learning guide separates activity, evidence and mastery and states telemetry limits',
    await evaluate(`document.querySelector('#lh-surface-guide')?.textContent.includes('Activity state')
      && document.querySelector('#lh-surface-guide')?.textContent.includes('Learning evidence')
      && document.querySelector('#lh-surface-guide')?.textContent.includes('Knowledge mastery')
      && document.querySelector('#lh-surface-guide')?.textContent.includes('没有逐页阅读 telemetry')`));
  await capture('G2R3_05_learning_guide.png');

  await evaluate(`document.querySelector('[data-lh-surface="courses"]').click(); true`);
  await waitFor(`document.querySelectorAll('#lh-surface-courses [data-lp-action="open"]').length > 0`, 'course cards');
  await evaluate(`document.querySelector('#lh-surface-courses [data-lp-action="open"]').click(); true`);
  await waitFor(`!!document.querySelector('#lh-surface-projects .lp-project-tabs')`,
    'learning project shell');
  await waitFor(`document.querySelector('#lh-surface-projects')?.textContent.includes('为什么这样显示')`,
    'learning project state summary');
  ok('Learning project shows state layers, evidence basis and completion conditions',
    await evaluate(`document.querySelector('#lh-surface-projects')?.textContent.includes('活动状态')
      && document.querySelector('#lh-surface-projects')?.textContent.includes('为什么这样显示')
      && document.querySelector('#lh-surface-projects')?.textContent.includes('Unit 覆盖率')
      && document.querySelector('#lh-surface-projects')?.textContent.includes('当前 Unit 完成条件')`));
  ok('Learning view does not present an arbitrary mastery percentage',
    await evaluate(`!document.querySelector('#lh-surface-projects .lw-progress')
      && !document.querySelector('#lh-surface-projects .lp-progress-basis')?.textContent.includes('%')`));
  const openBefore = await (await fetch(`${server.base}/api/learning/home`)).json();
  ok('Legacy open sessions are visible with resume and explicit end controls',
    await evaluate(`document.querySelector('#lh-surface-projects .lw-open-sessions')?.textContent.includes('未结束的学习会话')
      && document.querySelectorAll('#lh-surface-projects [data-lw-action="study"][data-session]').length >= 2
      && document.querySelectorAll('#lh-surface-projects [data-lw-action="end-open-session"]').length >= 2`)
      && openBefore.data?.open_sessions?.length === 2);
  await capture('G2R3_06_learning_progress_basis.png');

  const firstOpenId = openBefore.data.open_sessions[0].id;
  await evaluate(`document.querySelector('#lh-surface-projects [data-lw-action="end-open-session"][data-session="${firstOpenId}"]')?.click(); true`);
  const firstDeadline = Date.now() + 20000;
  let afterFirst = null;
  while (Date.now() < firstDeadline) {
    afterFirst = await (await fetch(`${server.base}/api/learning/home`)).json();
    if ((afterFirst.data?.open_sessions || []).length === 1) break;
    await sleep(200);
  }
  const firstEnded = await (await fetch(
    `${server.base}/api/learning/sessions/${encodeURIComponent(firstOpenId)}`,
  )).json();
  ok('UI recovery control ends one stale session without creating Evidence',
    afterFirst?.data?.open_sessions?.length === 1
      && firstEnded.data?.status === 'CANCELLED'
      && firstEnded.data?.duration_minutes === 0);
  const secondOpenId = afterFirst.data.open_sessions[0].id;
  await fetch(`${server.base}/api/learning/sessions/${encodeURIComponent(secondOpenId)}/end`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: '{}',
  });
  const secondDeadline = Date.now() + 20000;
  let openAfter = null;
  while (Date.now() < secondDeadline) {
    openAfter = await (await fetch(`${server.base}/api/learning/home`)).json();
    if ((openAfter.data?.open_sessions || []).length === 0) break;
    await sleep(200);
  }
  await evaluate(`document.querySelector('[data-lh-surface="courses"]').click(); true`);
  await waitFor(`document.querySelectorAll('#lh-surface-courses [data-lp-action="open"]').length > 0`, 'course cards after recovery');
  await evaluate(`document.querySelector('#lh-surface-courses [data-lp-action="open"]').click(); true`);
  await waitFor(`!!document.querySelector('#lh-surface-projects .lp-project-tabs')`, 'project after recovery');
  await waitFor(`!document.querySelector('#lh-surface-projects .lw-open-sessions')`,
    'all legacy sessions reconciled');
  ok('Ending legacy sessions preserves history and removes the blocking state',
    openAfter.data?.open_sessions?.length === 0
      && openAfter.data?.counts?.activities === 0
      && openAfter.data?.counts?.evidence === 0);
  await evaluate(`document.querySelector('#lh-surface-projects [data-lw-action="start"]')?.click(); true`);
  await waitFor(`!!document.querySelector('#lh-surface-projects form[data-lw-form="evidence"]')`,
    'new session starts after recovery');
  ok('A new study session starts normally after the old sessions are resolved',
    await evaluate(`!document.body.textContent.includes('another study session is already open')`));

  ok('Browser emitted no runtime exceptions or CSP errors',
    runtimeErrors.length === 0 && cspErrors.length === 0,
    JSON.stringify({ runtimeErrors, cspErrors }));
} catch (error) {
  fatalError = String(error?.stack || error);
  console.error(error);
  process.exitCode = 1;
} finally {
  try { socket?.close(); } catch { /* closed */ }
  try { chrome?.kill(); } catch { /* exited */ }
  try { server?.child?.kill(); } catch { /* exited */ }
  writeFileSync(join(OUTPUT, 'G2R3_G1H_BROWSER_RESULTS.json'), JSON.stringify({
    task: 'POS-G2-R3-G1-H',
    generated_at: new Date().toISOString(),
    checks,
    runtime_errors: runtimeErrors,
    csp_errors: cspErrors,
    fatal_error: fatalError,
    source: 'copy of persisted Research and Learning state',
  }, null, 2));
}

console.log(!fatalError && checks.every((row) => row.pass)
  ? 'g2r3-g1h-browser: PASS'
  : 'g2r3-g1h-browser: FAIL');
