import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const WORKSPACE = resolve(ROOT, '..');
const OUTPUT = process.env.G2R0_BROWSER_OUT
  ? resolve(process.env.G2R0_BROWSER_OUT)
  : join(WORKSPACE, 'outputs', 'POS-RESEARCH-G2-R0-2026-11-22');
const SCRATCH = join(ROOT, '.scratch', `g2r0-research-browser-${Date.now()}`);
const CAIRN_DATA = join(SCRATCH, 'cairn-data');
const UOS_DATA = join(SCRATCH, 'uos-data');
const PROFILE = join(SCRATCH, 'chrome-profile');
const EXPORT_ROOT = join(SCRATCH, 'Learning Exports');
const PORT = Number(process.env.G2R0_BROWSER_PORT || 34651);
const PYTHON = process.env.UNIVERSITY_OS_PYTHON || 'python';
const RUN_PY = resolve(WORKSPACE, 'university-os', 'run.py');
const CHROME = process.env.CHROME_PATH || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';

mkdirSync(join(OUTPUT, 'screenshots'), { recursive: true });
mkdirSync(join(OUTPUT, 'artifacts'), { recursive: true });
mkdirSync(join(CAIRN_DATA, 'capabilities'), { recursive: true });
mkdirSync(UOS_DATA, { recursive: true });
mkdirSync(PROFILE, { recursive: true });
mkdirSync(EXPORT_ROOT, { recursive: true });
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
const serverLogs = [];
let server = null;
let browser = null;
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
  child.stdout.on('data', (chunk) => serverLogs.push(String(chunk)));
  child.stderr.on('data', (chunk) => serverLogs.push(String(chunk)));
  await waitHttp(`http://127.0.0.1:${PORT}/api/health`);
  return { child, base: `http://127.0.0.1:${PORT}` };
}

function seedResearchPack() {
  const result = spawnSync(
    PYTHON,
    ['-X', 'utf8', join(WORKSPACE, 'work', 'ops', 'install_g2r0_agent_memory_pack.py')],
    {
      cwd: WORKSPACE,
      windowsHide: true,
      encoding: 'utf8',
      timeout: 60000,
      env: { ...process.env, PYTHONUTF8: '1', G2R0_RESEARCH_DATA_DIR: UOS_DATA },
    },
  );
  if (result.status !== 0) {
    throw new Error(String(result.stdout || result.stderr || 'research seed failed').slice(0, 1000));
  }
  return JSON.parse(String(result.stdout || '{}'));
}

async function launchChrome() {
  const child = spawn(CHROME, [
    '--headless=new', '--disable-gpu', '--disable-background-networking',
    '--no-first-run', '--no-default-browser-check',
    '--remote-debugging-port=0', '--remote-debugging-address=127.0.0.1',
    `--user-data-dir=${PROFILE}`, '--window-size=1500,1100', 'about:blank',
  ], { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
  const log = [];
  child.stdout.on('data', (chunk) => log.push(String(chunk)));
  child.stderr.on('data', (chunk) => log.push(String(chunk)));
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
  if (!debugPort) throw new Error(`Chrome unavailable\n${log.join('').slice(-2000)}`);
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
  const seed = seedResearchPack();
  server = await startServer();
  const chrome = await launchChrome();
  browser = chrome.child;
  const client = cdpClient(chrome.target.webSocketDebuggerUrl);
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
    await sleep(150);
    const shot = await client.call('Page.captureScreenshot', {
      format: 'png', fromSurface: true, captureBeyondViewport: false,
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
  await waitFor(`document.querySelector('.rs-shell')?.textContent.includes('Agent Memory & Context Continuity')`,
    'Research overview');
  ok('Research is a separate top-level workspace, not a Learning domain',
    await evaluate(`document.querySelector('.rs-nav')?.textContent.includes('文献桌')
      && document.querySelector('.rs-nav')?.textContent.includes('实验工作室')
      && document.querySelector('.rs-nav')?.textContent.includes('结果与写作')`));
  ok('Initial research project opens at METHOD_DESIGN with literature-supported maturity',
    await evaluate(`document.querySelector('.rs-project-head')?.textContent.includes('方法设计')
      && document.querySelector('.rs-project-head')?.textContent.includes('有文献线索')`));
  const overviewCount = await evaluate(`(() => ({
    papers: document.querySelectorAll('.rs-paper').length,
    decisions: document.querySelectorAll('.rs-section:last-of-type .rs-row').length
  }))()`);
  ok('Overview shows bounded papers and pending research decisions',
    overviewCount.papers >= 6 && overviewCount.decisions >= 5,
    JSON.stringify(overviewCount));
  await capture('G2R0_01_research_overview.png');

  await evaluate(`document.querySelector('[data-rs-nav="literature"]').click(); true`);
  await waitFor(`!!document.querySelector('[data-rs-literature]')`, 'Literature Desk');
  await evaluate(`document.querySelector('[data-rs-literature]').click(); true`);
  await waitFor(`!!document.querySelector('.rs-reader .rs-notes')`, 'structured paper notes');
  ok('Literature record exposes stable identity, source state and exact page/section references',
    await evaluate(`document.querySelector('.rs-reader')?.textContent.includes('arXiv:')
      && document.querySelector('.rs-reader')?.textContent.includes('页码 / 章节证据')
      && document.querySelector('.rs-reader')?.textContent.includes('p. ' )`));
  ok('Claim–Evidence Matrix distinguishes supporting and contradicting literature',
    await evaluate(`document.querySelector('.rs-stage')?.textContent.includes('Claim–Evidence Matrix')
      && document.querySelector('.rs-stage')?.textContent.includes('反证：')`));
  ok('Imported literature and search candidates use separate counters',
    await evaluate(`document.querySelector('.rs-top-meta')?.textContent.includes('7 imported papers')
      && document.querySelector('.rs-top-meta')?.textContent.includes('7 inspected')
      && document.querySelector('.rs-top-meta')?.textContent.includes('0 search candidates')`));
  await evaluate(`document.querySelector('form[data-rs-form="discover"]').requestSubmit(); true`);
  await waitFor(`!!document.querySelector('[data-rs-import-candidate]')`,
    'Research literature discovery', 60000);
  ok('Literature Desk uses the existing Cairn arXiv source for bounded discovery',
    await evaluate(`document.querySelector('.rs-stage')?.textContent.includes('检索候选')
      && document.querySelectorAll('[data-rs-import-candidate]').length >= 1`));
  ok('Persisted search candidates do not increase imported or inspected counts',
    await evaluate(`(() => {
      const text = document.querySelector('.rs-top-meta')?.textContent || '';
      return text.includes('7 imported papers')
        && text.includes('7 inspected')
        && !text.includes('0 search candidates');
    })()`));
  await evaluate(`document.querySelector('[data-rs-import-candidate]').click(); true`);
  await waitFor(`document.querySelector('.rs-message.ok')?.textContent.includes('论文元数据已加入')`,
    'Research literature metadata import', 30000);
  ok('A discovered paper can be imported as metadata without claiming full-text inspection',
    await evaluate(`document.querySelectorAll('[data-rs-literature]').length >= 8
      && document.querySelector('.rs-stage')?.textContent.includes('元数据已取')
      && document.querySelector('.rs-top-meta')?.textContent.includes('8 imported papers')
      && document.querySelector('.rs-top-meta')?.textContent.includes('7 inspected')`));
  await capture('G2R0_02_literature_desk.png');

  await evaluate(`document.querySelector('[data-rs-nav="questions"]').click(); true`);
  await waitFor(`document.querySelectorAll('.rs-question').length >= 3`, 'Question Lab');
  ok('Three candidate research questions are present and no novelty claim is asserted',
    await evaluate(`document.querySelectorAll('.rs-question').length >= 3
      && document.querySelector('.rs-stage')?.textContent.includes('Agent 只能提议')`));
  await evaluate(`(() => {
    window.__rsOriginalFetch = window.fetch;
    window.fetch = (...args) => new Promise((resolve) => {
      setTimeout(() => resolve(window.__rsOriginalFetch(...args)), 800);
    });
    return true;
  })()`);
  await evaluate(`(() => {
    const button = document.querySelector('[data-rs-decision="QUESTION"][data-decision="ACCEPTED"]');
    button.closest('.rs-decision-actions').querySelector('.rs-decision-reason').value =
      'Approved the bounded hybrid comparison for a pilot review.';
    button.click();
    return true;
  })()`);
  const busyProof = await evaluate(`(() => {
    const nodes = Array.from(document.querySelectorAll('.rs-stage button, .rs-stage input'));
    return {
      ariaBusy: document.querySelector('.rs-shell')?.getAttribute('aria-busy'),
      busyNote: Boolean(document.querySelector('.rs-busy-note')),
      total: nodes.length,
      disabled: nodes.filter((node) => node.disabled).length
    };
  })()`);
  ok('Critical research actions enter an in-flight state and disable duplicate submission',
    busyProof.ariaBusy === 'true'
      && busyProof.busyNote
      && busyProof.total > 0
      && busyProof.disabled === busyProof.total,
    JSON.stringify(busyProof));
  await waitFor(`document.querySelector('.rs-message.ok')?.textContent.includes('研究决定已记录')`,
    'question accepted');
  await evaluate(`window.fetch = window.__rsOriginalFetch; true`);
  ok('User approval preserves the other candidate questions and records a reason',
    await evaluate(`document.querySelector('.rs-stage')?.textContent.includes('用户已批准')
      && document.querySelectorAll('.rs-question').length >= 3`));
  await capture('G2R0_03_question_lab.png');

  await evaluate(`document.querySelector('[data-rs-nav="experiments"]').click(); true`);
  await waitFor(`document.querySelector('.rs-stage')?.textContent.includes('LongMemEval cleaned oracle')`,
    'Experiment Studio');
  ok('Experiment Studio shows a real MIT-licensed dataset snapshot and a draft protocol',
    await evaluate(`document.querySelector('.rs-stage')?.textContent.includes('MIT')
      && document.querySelector('.rs-stage')?.textContent.includes('DRAFT')
      && document.querySelector('.rs-stage')?.textContent.includes('LongMemEval')`));
  ok('Run Registry records a planned run without claiming experimental support',
    await evaluate(`document.querySelector('.rs-stage')?.textContent.includes('Run Registry')
      && document.querySelector('.rs-stage')?.textContent.includes('PLANNED')
      && document.querySelector('.rs-stage')?.textContent.includes('成功执行 ≠ 科研支持')`));
  await capture('G2R0_04_experiment_studio.png');

  await evaluate(`document.querySelector('[data-rs-nav="writing"]').click(); true`);
  await waitFor(`!!document.querySelector('[data-rs-memo]')`, 'Research Memo list');
  await evaluate(`document.querySelector('[data-rs-memo]').click(); true`);
  await waitFor(`!!document.querySelector('.rs-markdown')`, 'Memo preview');
  ok('Research Memo is generated from stored records with evidence and limitations',
    await evaluate(`document.querySelector('.rs-markdown')?.textContent.includes('Literature evidence')
      && document.querySelector('.rs-markdown')?.textContent.includes('Unknowns and limitations')
      && document.querySelector('.rs-markdown')?.textContent.includes('Next decision')`));
  await evaluate(`document.querySelector('form[data-rs-form="memo"]').requestSubmit(); true`);
  await waitFor(`document.querySelector('.rs-message.ok')?.textContent.includes('Research Memo 新版本')`,
    'Memo v2 generated');
  await evaluate(`document.querySelector('[data-rs-memo]').click(); true`);
  await waitFor(`document.querySelector('.rs-reader .rs-eyebrow')?.textContent.includes('v2')`,
    'Memo v2 selected');
  await evaluate(`document.querySelector('[data-rs-publish]').click(); true`);
  await waitFor(`document.querySelector('.rs-message.ok')?.textContent.includes('外部 PDF')`,
    'Memo published', 90000);
  await waitFor(`document.querySelector('.rs-stage')?.textContent.includes('已发布')`,
    'publication receipt');
  const pdfFiles = [];
  const stack = [EXPORT_ROOT];
  while (stack.length) {
    const folder = stack.pop();
    for (const name of readdirSync(folder)) {
      const path = join(folder, name);
      if (statSync(path).isDirectory()) stack.push(path);
      else if (/\.pdf$/i.test(path)) pdfFiles.push(path);
    }
  }
  ok('Published Research Memo creates a non-empty external PDF and latest.pdf',
    pdfFiles.some((path) => /latest\.pdf$/i.test(path))
      && pdfFiles.some((path) => !/latest\.pdf$/i.test(path)),
    JSON.stringify(pdfFiles));
  const latestPdf = pdfFiles.find((path) => /latest\.pdf$/i.test(path));
  const inspectCode = 'import json,sys;from pypdf import PdfReader;'
    + 'r=PdfReader(sys.argv[1]);t="\\n".join((p.extract_text() or "") for p in r.pages);'
    + 'print(json.dumps({"pages":len(r.pages),"researchLabel":"Research Memo" in t,'
    + '"limitations":"Unknowns and limitations" in t,"learningLabel":"学习讲义" in t},ensure_ascii=False))';
  const inspected = spawnSync(PYTHON, ['-c', inspectCode, latestPdf], {
    encoding: 'utf8',
    windowsHide: true,
  });
  const pdfProof = JSON.parse(String(inspected.stdout || '{}'));
  ok('Research Memo PDF uses the shared pipeline without a Learning-specific label',
    pdfProof.pages >= 1
      && pdfProof.researchLabel === true
      && pdfProof.limitations === true
      && pdfProof.learningLabel === false,
    JSON.stringify(pdfProof));
  await capture('G2R0_05_results_writing.png');
  ok('Browser emitted no runtime exceptions or CSP errors',
    runtimeErrors.length === 0 && cspErrors.length === 0,
    JSON.stringify({ runtimeErrors, cspErrors }));
}

try {
  await main();
} catch (error) {
  process.exitCode = 1;
  console.error(`g2r0-research-browser: ERROR ${error?.stack || error}`);
  console.error(serverLogs.join('').slice(-6000));
} finally {
  try { socket?.close(); } catch { /* ignore */ }
  try { if (browser && !browser.killed) browser.kill(); } catch { /* ignore */ }
  try { if (server?.child && !server.child.killed) server.child.kill(); } catch { /* ignore */ }
  writeFileSync(join(OUTPUT, 'research-browser-results.json'), JSON.stringify({
    task: 'POS-RESEARCH-G2-R0',
    generated_at: new Date().toISOString(),
    checks,
    runtime_errors: runtimeErrors,
    csp_errors: cspErrors,
    isolated_data: true,
  }, null, 2));
}
