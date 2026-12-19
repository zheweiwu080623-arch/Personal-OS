// G1-B real-browser acceptance for natural-language Project Auto-Builder.
// Uses an isolated Cairn/UOS store and an explicit test-only model fixture.

import { spawn, spawnSync } from 'node:child_process';
import { copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const G1F_ONLY = process.env.G1F_ONLY === '1';
const G1G_ONLY = process.env.G1G_ONLY === '1';
const PYTHON = process.env.UNIVERSITY_OS_PYTHON || 'python';
const RUN_PY = process.env.UNIVERSITY_OS_RUN_PY
  || resolve(ROOT, '..', 'university-os', 'run.py');
const CHROME = process.env.CHROME_PATH
  || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const OUTPUT = process.env.G1B_BROWSER_OUT
  ? resolve(process.env.G1B_BROWSER_OUT)
  : G1G_ONLY
    ? resolve(ROOT, '..', 'outputs', 'POS-LC-LD-G1-G-CONTEXTUAL-TOEFL-PDF-QQ-2026-11-21')
  : G1F_ONLY
    ? resolve(ROOT, '..', 'outputs', 'POS-LC-LD-G1-F-LEARNING-INTERACTION-2026-11-20')
    : resolve(ROOT, '..', 'outputs', 'POS-LC-LD-G1-B-AUTO-BUILDER-2026-11-19');
const SCRATCH = join(
  ROOT,
  '.scratch',
  `${G1G_ONLY ? 'g1g' : G1F_ONLY ? 'g1f' : 'g1b'}-browser-${Date.now()}`,
);
const CAIRN_DATA = join(SCRATCH, 'cairn-data');
const UOS_DATA = join(SCRATCH, 'uos-data');
const COURSE_ROOT = join(SCRATCH, 'course-materials');
const PROFILE = join(SCRATCH, 'chrome-profile');
const PORT_ONE = Number(
  (G1G_ONLY ? process.env.G1G_BROWSER_PORT : '')
    || (G1F_ONLY ? process.env.G1F_BROWSER_PORT : '')
    || process.env.G1B_BROWSER_PORT || 34451,
);
const PORT_TWO = PORT_ONE + 11;
const REAL_MODEL = process.env.G1B_REAL_MODEL === '1';
const G1D_ONLY = process.env.G1D_ONLY === '1';
const G1B_ONLY = process.env.G1B_ONLY === '1';
const G1E_ONLY = process.env.G1E_ONLY === '1';

mkdirSync(join(OUTPUT, 'screenshots'), { recursive: true });
mkdirSync(join(OUTPUT, 'artifacts'), { recursive: true });
mkdirSync(join(CAIRN_DATA, 'capabilities'), { recursive: true });
mkdirSync(UOS_DATA, { recursive: true });
mkdirSync(join(COURSE_ROOT, 'ENGR1010J'), { recursive: true });
mkdirSync(PROFILE, { recursive: true });
writeFileSync(join(COURSE_ROOT, 'ENGR1010J', 'Attention-GPT-notes.md'), `
# Attention and GPT course notes

Transformer Attention uses Query, Key, Value, scaled dot-product, softmax and sqrt(d_k).
The scaling factor controls dot-product variance and softmax saturation.
An encoder/decoder implementation needs tensor shape checks and causal masks.
A basic GPT project combines embedding, multi-head attention, residual connections,
layer normalization, an MLP block and a training loop.
`, 'utf8');
writeFileSync(join(CAIRN_DATA, 'capabilities', '_uos.json'), JSON.stringify({
  python: PYTHON,
  run_py: RUN_PY,
  data_dir: UOS_DATA,
  timeout_ms: 8000,
}, null, 2), 'utf8');

const checks = [];
const runtimeErrors = [];
const cspErrors = [];
const serverLogs = [];
let server = null;
let browser = null;
let socket = null;

function ok(label, condition, detail = '') {
  const pass = Boolean(condition);
  checks.push({ label, pass, detail: String(detail || '') });
  console.log(`${pass ? 'PASS' : 'FAIL'} ${label}${!pass && detail ? ` -- ${detail}` : ''}`);
  if (!pass) process.exitCode = 1;
}

const sleep = (ms) => new Promise((done) => setTimeout(done, ms));

async function waitHttp(url, timeoutMs = 25000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(url);
      if (response.ok) return;
    } catch { /* starting */ }
    await sleep(150);
  }
  throw new Error(`server did not start: ${url}`);
}

async function startServer(port) {
  const child = spawn(process.execPath, ['server.mjs'], {
    cwd: ROOT,
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'pipe'],
    env: {
      ...process.env,
      PORT: String(port),
      MOBILE_PORT: String(port + 1),
      PLANNER_DATA_DIR: CAIRN_DATA,
      OPEN: '0',
      UOS_PYTHON: PYTHON,
      UOS_RUN_PY: RUN_PY,
      UOS_DATA_DIR: UOS_DATA,
      ...(REAL_MODEL ? {} : {
        UNIVERSITY_OS_TEST_MODE: '1',
        UNIVERSITY_OS_LEARNING_TEST_MODEL: 'auto_builder',
      }),
      ...(REAL_MODEL ? { UOS_LEARNING_MODEL_TIMEOUT: '280' } : {}),
      UOS_CAIRN_BASE_URL: `http://127.0.0.1:${port}`,
    },
  });
  child.stdout.on('data', (chunk) => serverLogs.push(String(chunk)));
  child.stderr.on('data', (chunk) => serverLogs.push(String(chunk)));
  await waitHttp(`http://127.0.0.1:${port}/api/health`);
  return { child, base: `http://127.0.0.1:${port}` };
}

async function stopServer(instance) {
  if (!instance?.child || instance.child.killed) return;
  const exited = new Promise((done) => instance.child.once('exit', done));
  instance.child.kill();
  await Promise.race([
    exited,
    sleep(5000).then(() => { throw new Error('Cairn stop timeout'); }),
  ]);
}

function invokeUosBridge(action, payload = {}) {
  const result = spawnSync(
    PYTHON,
    [
      '-X', 'utf8', RUN_PY, '--data-dir', UOS_DATA,
      'learning', 'api', '--stdin',
    ],
    {
      input: JSON.stringify({ action, payload }),
      encoding: 'utf8',
      windowsHide: true,
      timeout: 30000,
    },
  );
  if (result.status !== 0) {
    throw new Error(`UOS bridge failed: ${String(result.stdout || result.stderr || '').slice(0, 500)}`);
  }
  const body = JSON.parse(String(result.stdout || '').trim());
  if (!body.ok) throw new Error(body.error || `UOS bridge rejected ${action}`);
  return body.data;
}

function loadActualTransformerHandbook() {
  const configPath = join(ROOT, 'data', 'capabilities', '_uos.json');
  if (!existsSync(configPath)) throw new Error('live UOS integration config is missing');
  const config = JSON.parse(readFileSync(configPath, 'utf8'));
  const storePath = join(config.data_dir, 'store', 'learning_workspace.json');
  const stored = JSON.parse(readFileSync(storePath, 'utf8'));
  const store = Array.isArray(stored) ? stored[0] : stored;
  const handbook = (store.handbooks || []).find((row) => (
    /Transformer/i.test(String(row.title || ''))
    && /GPT/i.test(String(row.title || ''))
    && String(row.markdown || '').length > 50000
  ));
  if (!handbook) throw new Error('live Transformer/GPT handbook was not found');
  return handbook;
}

function seedActualTransformerHandbook() {
  invokeUosBridge('bootstrap_learning_portfolio');
  const handbook = loadActualTransformerHandbook();
  const imported = invokeUosBridge('import_learning_handbook', {
    title: handbook.title,
    markdown: handbook.markdown,
    source_sha256: handbook.metadata?.source_sha256,
    source_ref: handbook.metadata?.source_ref,
    resources: handbook.resources || [],
  });
  return imported.handbook || imported;
}

function seedG1G() {
  invokeUosBridge('bootstrap_learning_portfolio');
  const transformer = seedActualTransformerHandbook();
  const manifestPath = join(ROOT, 'data', 'learning-sources', 'toefl-2026-format', 'manifest.json');
  if (!existsSync(manifestPath)) throw new Error('TOEFL source manifest is missing');
  const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
  const pack = invokeUosBridge('bootstrap_toefl_pack', {
    sources: manifest.sources,
    target_overall: 'UNKNOWN',
    target_sections: 'UNKNOWN',
    intended_test_date: '2027-01-16/17',
    test_date_status: 'PLANNED_NOT_REGISTERED',
    registration_status: 'NOT_CONFIRMED_REGISTRATION_TASK_OPEN',
    prior_official_scores: [{
      total: 103,
      speaking: 23,
      tested_at: '2025-03',
      format: 'LEGACY_PRE_2026',
      official: true,
    }],
    prior_official_score_summary: '103（2025-03，旧 0–120 制；不能换算为当前 1–6 基线）',
    constraints: ['Current weekly study time is UNKNOWN.', 'No calendar writes.'],
  });
  const exportDir = join(SCRATCH, 'Learning Exports');
  mkdirSync(exportDir, { recursive: true });
  writeFileSync(join(CAIRN_DATA, 'paths.json'), JSON.stringify({
    learning_exports_dir: exportDir,
  }, null, 2), 'utf8');
  return { pack, transformer, exportDir };
}

function runPigeonQqFixture(cairnBase) {
  const pigeonRoot = resolve(ROOT, '..', 'pigeon');
  const stateRoot = join(SCRATCH, 'pigeon-qq-state');
  const stagingRoot = join(SCRATCH, 'pigeon-qq-staging');
  mkdirSync(stateRoot, { recursive: true });
  mkdirSync(stagingRoot, { recursive: true });
  const env = {
    ...process.env,
    PYTHONPATH: pigeonRoot,
    PIGEON_QQ_STATE_ROOT: stateRoot,
    PIGEON_QQ_STAGING_ROOT: stagingRoot,
  };
  const invoke = (args, input = '') => spawnSync(
    PYTHON,
    ['-X', 'utf8', '-m', 'pigeon.qq_official', ...args],
    {
      cwd: pigeonRoot,
      env,
      encoding: 'utf8',
      windowsHide: true,
      input,
      timeout: 45000,
    },
  );
  const start = invoke(['pair-start', '--ttl', '600']);
  const challenge = JSON.parse(start.stdout || '{}').challenge;
  const pair = invoke([
    'pair-confirm', '--openid', 'fixture-owner', '--challenge', challenge,
  ]);
  if (pair.status !== 0) return { ok: false, error: pair.stdout || pair.stderr };
  const pdfPath = join(stagingRoot, 'TOEFL-Bridge-Practice.pdf');
  writeFileSync(pdfPath, '%PDF-1.7\nTOEFL bridge practice\n', 'utf8');
  const eventPath = join(SCRATCH, 'qq-event.json');
  writeFileSync(eventPath, JSON.stringify({
    t: 'C2C_MESSAGE_CREATE',
    id: 'qq-fixture-event-1',
    content: '这份放进 TOEFL Speaking',
    author: { user_openid: 'fixture-owner' },
    attachments: [{
      id: 'qq-fixture-attachment-1',
      filename: 'TOEFL-Bridge-Practice.pdf',
      size: 34,
      local_path: pdfPath,
    }],
  }, null, 2), 'utf8');
  const firstRun = invoke([
    'mock-receive', '--event', eventPath, '--cairn', cairnBase,
  ]);
  const secondRun = invoke([
    'mock-receive', '--event', eventPath, '--cairn', cairnBase,
  ]);
  const first = JSON.parse(firstRun.stdout || '{}');
  const second = JSON.parse(secondRun.stdout || '{}');
  return {
    ok: firstRun.status === 0 && first.ok && secondRun.status === 0 && second.deduplicated,
    first,
    second,
  };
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
  for (let i = 0; i < 180; i += 1) {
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
  server = await startServer(PORT_ONE);
  if (G1F_ONLY) seedActualTransformerHandbook();
  const g1gSeed = G1G_ONLY ? seedG1G() : null;
  await fetch(`${server.base}/api/localdirs`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ key: 'course', dir: COURSE_ROOT }),
  });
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
  const waitFor = async (expression, label, timeoutMs = 120000) => {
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

  await client.call('Page.navigate', { url: server.base + '/?classic=1' });
  await waitFor('typeof switchTab === "function"', 'Cairn loaded', 30000);
  await sleep(800);
  if (await evaluate('!!document.querySelector("#ob-skipall")')) {
    await evaluate('document.querySelector("#ob-skipall").click(); true');
    await waitFor('!document.querySelector("#onboarding-gate")', 'onboarding skipped');
  }
  await evaluate('switchTab("learning-hub"); true');
  await waitFor(`!!document.querySelector('[data-lh-open-dialogue]')`, 'learning overview ready');

  if (G1G_ONLY) {
    await waitFor(
      'document.querySelectorAll("#lh-surface-overview .lp-course-card").length === 4',
      'G1-G portfolio ready',
    );
    await evaluate(`(() => {
      const card = Array.from(document.querySelectorAll('#lh-surface-overview .lp-course-card'))
        .find((item) => item.textContent.includes('ENGR1010J'));
      card.querySelector('[data-lp-action="open"]').click();
      return true;
    })()`);
    await waitFor('!!document.querySelector("#lh-surface-projects .lp-project-tabs")',
      'G1-G ENGR project');
    await evaluate(`document.querySelector('[data-lw-action="project-tab"][data-tab="plan"]').click(); true`);
    await waitFor('!!document.querySelector("#lh-surface-projects .lw-unit")', 'G1-G units');
    await evaluate(`document.querySelector('#lh-surface-projects [data-lw-action="start"]').click(); true`);
    await waitFor('!!document.querySelector("#lh-surface-projects form[data-lw-form=contextual-composer]")',
      'G1-G Study Workspace');
    const composerShape = await evaluate(`(() => ({
      composerCount: document.querySelectorAll('#lh-surface-projects form[data-lw-form=contextual-composer]').length,
      textareaCount: document.querySelectorAll('#lh-surface-projects form[data-lw-form=contextual-composer] textarea').length,
      oldTutorForm: Boolean(document.querySelector('#lh-surface-projects form[data-lw-form=tutor]')),
      oldAnswerForm: Boolean(document.querySelector('#lh-surface-projects form[data-lw-form=examiner-answer]')),
      modeOptions: Array.from(document.querySelectorAll('#lh-surface-projects form[data-lw-form=contextual-composer] select[name=mode] option')).map((item) => item.value),
    }))()`);
    ok('Study Workspace exposes one automatic contextual composer',
      composerShape.composerCount === 1
        && composerShape.textareaCount === 1
        && !composerShape.oldTutorForm
        && !composerShape.oldAnswerForm
        && composerShape.modeOptions.join(',') === 'auto,tutor,examiner,mapper',
      JSON.stringify(composerShape));
    await capture('G1G_01_unified_composer.png');

    const askTutor = async (message) => {
      await evaluate(`(() => {
        const form = document.querySelector('#lh-surface-projects form[data-lw-form=contextual-composer]');
        const textarea = form.querySelector('textarea[name=message]');
        textarea.value = ${JSON.stringify(message)};
        textarea.dispatchEvent(new Event('input', { bubbles: true }));
        form.querySelector('select[name=mode]').value = 'auto';
        form.requestSubmit();
        return true;
      })()`);
    };
    await askTutor('为什么 Scaled Dot-Product Attention 要除以 sqrt(d_k)?');
    await waitFor(`document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading')?.textContent.includes('直接回答')
      && document.querySelectorAll('#lh-surface-projects .lp-study-center .lp-response-markdown .katex').length >= 2`,
    'G1-G focused Tutor response', 30000);
    const focusedTutor = await evaluate(`(() => {
      const panel = document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading');
      return {
        role: panel.textContent.slice(0, 40),
        chars: panel.textContent.length,
        hasChinese: /[\\u4e00-\\u9fff]{5,}/.test(panel.textContent),
        hasFormula: panel.querySelectorAll('.katex').length,
        hasCheck: panel.textContent.includes('理解检查'),
        hasHandbookTitle: panel.textContent.includes('Transformer、Attention 与迷你 GPT 学习手册'),
      };
    })()`);
    ok('Tutor returns a focused Chinese technical answer, not the full Handbook',
      focusedTutor.chars < 2200
        && focusedTutor.hasChinese
        && focusedTutor.hasFormula >= 2
        && focusedTutor.hasCheck
        && !focusedTutor.hasHandbookTitle,
      JSON.stringify(focusedTutor));
    await evaluate(`document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading').scrollIntoView({block:'start'}); true`);
    await capture('G1G_02_focused_tutor.png');
    const firstTutorText = await evaluate(
      `document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading').textContent`,
    );
    await askTutor('我还是不理解，能不能不用概率论，先用直观例子解释？');
    await waitFor(`document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading')?.textContent.includes('换个直观说法')`,
      'G1-G alternate Tutor explanation', 30000);
    const secondTutorText = await evaluate(
      `document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading').textContent`,
    );
    ok('A confusion follow-up uses a genuinely different explanation strategy',
      secondTutorText !== firstTutorText
        && secondTutorText.includes('直观')
        && !secondTutorText.includes('## 直接回答'));

    await waitFor(`document.querySelector('#lh-surface-projects')?.dataset.busy !== 'true'
      && !document.querySelector('#lh-surface-projects [data-lw-action=add-to-handbook]')?.disabled`,
    'G1-G add-to-handbook ready', 30000);
    await evaluate(`document.querySelector('#lh-surface-projects [data-lw-action=add-to-handbook]').click(); true`);
    await waitFor(`fetch('/api/learning/projects/' + encodeURIComponent(window.__cairnLearningCurrentContext.projectId))
      .then((response) => response.json())
      .then((body) => body.data.handbooks.length >= 2)`, 'G1-G handbook version', 30000);
    const handbookVersions = await evaluate(`fetch('/api/learning/projects/' + encodeURIComponent(window.__cairnLearningCurrentContext.projectId))
      .then((response) => response.json())
      .then((body) => body.data.handbooks.map((row) => ({id: row.id, version: row.version, title: row.title})))`);
    ok('Adding a Tutor explanation preserves v1 and creates a new Handbook version',
      handbookVersions.some((row) => row.version === 1)
        && handbookVersions.some((row) => row.version >= 2),
      JSON.stringify(handbookVersions));
    await waitFor(`document.querySelector('#lh-surface-projects')?.dataset.busy !== 'true'`,
      'G1-G handbook operation idle', 30000);

    await evaluate(`document.querySelector('#lh-surface-projects [data-lw-action=back-project]').click(); true`);
    await waitFor('!!document.querySelector("#lh-surface-projects .lp-project-tabs")', 'G1-G back to project');
    await evaluate(`document.querySelector('[data-lw-action="project-tab"][data-tab="handbook"]').click(); true`);
    await waitFor('document.querySelectorAll("#lh-surface-projects .lp-handbook-card").length >= 2',
      'G1-G handbook tabs');
    await evaluate(`(() => {
      const cards = Array.from(document.querySelectorAll('#lh-surface-projects .lp-handbook-card'));
      cards.at(-1).click();
      return true;
    })()`);
    await waitFor(`document.querySelector('#lh-surface-projects .lp-reader .lp-markdown')?.textContent.includes('Tutor 补充')`,
      'G1-G added handbook section', 30000);
    await evaluate(`(() => {
      const node = Array.from(document.querySelectorAll('#lh-surface-projects .lp-reader .lp-markdown h2'))
        .find((item) => item.textContent.includes('Tutor 补充'));
      node?.scrollIntoView({block:'start'});
      return true;
    })()`);
    await capture('G1G_03_handbook_update.png');

    await evaluate(`document.querySelector('[data-lw-action="project-tab"][data-tab="plan"]').click(); true`);
    await waitFor('!!document.querySelector("#lh-surface-projects .lw-unit")', 'G1-G plan for Examiner');
    await evaluate(`document.querySelector('#lh-surface-projects [data-lw-action=start]').click(); true`);
    await waitFor('!!document.querySelector("#lh-surface-projects form[data-lw-form=contextual-composer]")',
      'G1-G session for Examiner');
    await evaluate(`(() => {
      const form = document.querySelector('#lh-surface-projects form[data-lw-form=contextual-composer]');
      const textarea = form.querySelector('textarea[name=message]');
      textarea.value = '请基于当前单元目标独立出一道检查题。先不要给答案。';
      textarea.dispatchEvent(new Event('input', { bubbles: true }));
      const mode = form.querySelector('select[name=mode]');
      mode.value = 'examiner';
      mode.dispatchEvent(new Event('change', { bubbles: true }));
      form.requestSubmit();
      return true;
    })()`);
    await waitFor(`document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading')?.textContent.includes('独立检查题')`,
      'G1-G Examiner question', 30000);
    await evaluate(`(() => {
      const form = document.querySelector('#lh-surface-projects form[data-lw-form=contextual-composer]');
      const textarea = form.querySelector('textarea[name=message]');
      textarea.value = '维度增大使点积方差变大，Softmax 更饱和、梯度更不稳定。修复是除以 sqrt(d_k)，并检查维度与 dtype。';
      textarea.dispatchEvent(new Event('input', { bubbles: true }));
      form.requestSubmit();
      return true;
    })()`);
    await waitFor(`document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading')?.textContent.includes('Examiner 反馈')
      && !!document.querySelector('#lh-surface-projects .lp-study-center .lp-response-markdown table')`,
    'G1-G Examiner feedback', 30000);
    const examinerProof = await evaluate(`(async () => {
      const context = window.__cairnLearningCurrentContext;
      const project = await fetch('/api/learning/projects/' + encodeURIComponent(context.projectId))
        .then((response) => response.json());
      const open = project.data.sessions.find((row) => row.status === 'OPEN');
      const session = open ? await fetch('/api/learning/sessions/' + encodeURIComponent(open.id))
        .then((response) => response.json()) : null;
      return {
        text: document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading').textContent,
        evidenceCount: session ? session.data.evidence.filter((row) => row.source === 'EXAMINER_ANSWER').length : -1,
        assessmentCount: session ? session.data.activities.filter((row) => row.activity_type === 'ASSESSMENT').length : -1,
      };
    })()`);
    ok('Unified composer preserves one answer/Evidence while Examiner renders a rubric',
      examinerProof.text.includes('知识缺口')
        && examinerProof.text.includes('下一步')
        && examinerProof.evidenceCount === 1
        && examinerProof.assessmentCount === 1,
      JSON.stringify(examinerProof));
    ok('Persisted Evidence updates the Study Workspace summary immediately',
      await evaluate(`document.querySelector('#lh-surface-projects .lp-study-context')?.textContent.includes('1 条')`));
    await evaluate(`document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading').scrollIntoView({block:'start'}); true`);
    await capture('G1G_04_examiner_feedback.png');

    await waitFor('!!document.querySelector("#lh-surface-projects .lp-adaptation")',
      'G1-G adaptive recommendation', 30000);
    const adaptation = await evaluate(`(() => ({
      text: document.querySelector('#lh-surface-projects .lp-adaptation').textContent,
      decisions: document.querySelectorAll('#lh-surface-projects [data-lw-action=adaptation-decision]').length,
    }))()`);
    ok('Adaptive next action shows evidence trigger, rationale and user approval',
      adaptation.text.includes('为什么这样建议')
        && adaptation.text.includes('预期效果')
        && adaptation.text.includes('触发证据')
        && adaptation.decisions === 2,
      JSON.stringify(adaptation));
    await evaluate(`document.querySelector('#lh-surface-projects .lp-adaptation').scrollIntoView({block:'start'}); true`);
    await capture('G1G_05_adaptive_next_action.png');
    await evaluate(`document.querySelector('#lh-surface-projects [data-lw-action=adaptation-decision][data-decision=ACCEPTED]').click(); true`);
    await waitFor(`document.querySelector('#lh-surface-projects .lp-adaptation')?.textContent.includes('ACCEPTED')`,
      'G1-G adaptive accepted', 30000);

    await evaluate(`document.querySelector('[data-lh-surface="domains"]').click(); true`);
    await waitFor('!!document.querySelector("#lh-surface-domains .lp-domain-card")', 'G1-G domains');
    await evaluate(`(() => {
      const card = Array.from(document.querySelectorAll('#lh-surface-domains .lp-domain-card'))
        .find((item) => item.textContent.includes('英语与 TOEFL'));
      card.querySelector('[data-lp-action=open]').click();
      return true;
    })()`);
    await waitFor('!!document.querySelector("#lh-surface-projects [data-lw-action=project-tab][data-tab=toefl]")',
      'G1-G TOEFL project');
    await evaluate(`document.querySelector('#lh-surface-projects [data-lw-action=project-tab][data-tab=toefl]').click(); true`);
    await waitFor(`document.querySelector('#lh-surface-projects .lp-toefl-hero')?.textContent.includes('TOEFL PREPARATION PACK')`,
      'G1-G TOEFL dashboard', 30000);
    const toeflProof = await evaluate(`(() => {
      const text = document.querySelector('#lh-surface-projects .lp-toefl-hero').parentElement.textContent;
      return {
        text,
        skills: document.querySelectorAll('#lh-surface-projects .lp-toefl-skills > div').length,
        sources: document.querySelectorAll('#lh-surface-projects .lp-source-list > div').length,
      };
    })()`);
    ok('TOEFL Pack is inside the English domain with four skills and inspected sources',
      toeflProof.skills === 4
        && toeflProof.sources >= 24
        && toeflProof.text.includes('UNKNOWN')
        && toeflProof.text.includes('2026-01-21'),
      JSON.stringify({ skills: toeflProof.skills, sources: toeflProof.sources }));
    await evaluate(`document.querySelector('#lh-surface-projects .lp-toefl-hero').scrollIntoView({block:'start'}); true`);
    await capture('G1G_06_toefl_dashboard.png');

    const materialIntake = await evaluate(`(async () => {
      const pdf = btoa('%PDF-1.7\\nTOEFL Speaking material\\n');
      const response = await fetch('/api/learning/materials/intake', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          source: 'qq_official',
          sender_ref: 'fixture-owner',
          event_id: 'fixture-event-1',
          message_id: 'fixture-message-1',
          attachment_id: 'fixture-attachment-1',
          original_filename: 'TOEFL Speaking Practice.pdf',
          accompanying_text: '这份放进 TOEFL Speaking',
          content_base64: pdf,
        }),
      }).then((item) => item.json());
      return response;
    })()`);
    ok('Cairn material intake creates a durable ref and UOS pending item',
      materialIntake.ok && materialIntake.cairn_ref && materialIntake.pending_material?.classification_state === 'PENDING',
      JSON.stringify(materialIntake));
    await evaluate(`document.querySelector('[data-lh-surface="materials"]').click(); true`);
    await waitFor(`document.querySelector('#lh-surface-materials .lp-pending-material')?.textContent.includes('TOEFL Speaking Practice')`,
      'G1-G pending material', 30000);
    await evaluate(`document.querySelector('#lh-surface-materials .lp-pending-panel').scrollIntoView({block:'start'}); true`);
    await capture('G1G_07_material_inbox.png');
    const classifyMaterial = await evaluate(`(async () => {
      const portfolio = await fetch('/api/learning/portfolio').then((response) => response.json());
      const domain = portfolio.data.domains.find((row) => row.title === '英语与 TOEFL');
      const form = document.querySelector('#lh-surface-materials form[data-lp-form=classify-material]');
      const project = form.querySelector('select[name=project_id]');
      project.value = domain.project.id;
      project.dispatchEvent(new Event('change', { bubbles: true }));
      return { projectId: domain.project.id };
    })()`);
    await waitFor(`document.querySelector('#lh-surface-materials form[data-lp-form=classify-material] select[name=unit_id]')?.options.length > 1`,
      'G1-G material units', 30000);
    await sleep(300);
    await evaluate(`(() => {
      const form = document.querySelector('#lh-surface-materials form[data-lp-form=classify-material]');
      const unit = form.querySelector('select[name=unit_id]');
      unit.value = Array.from(unit.options).find((option) => option.value)?.value || '';
      form.querySelector('select[name=toefl_skill]').value = 'speaking';
      form.requestSubmit();
      return true;
    })()`);
    await waitFor(`document.querySelector('#lh-surface-materials .lp-pending-panel')?.textContent.includes('0 条待确认')`,
      'G1-G material classified', 30000);
    await capture('G1G_08_material_classified.png');

    const publication = await evaluate(`(async () => {
      const portfolio = await fetch('/api/learning/portfolio').then((response) => response.json());
      const domain = portfolio.data.domains.find((row) => row.title === '英语与 TOEFL');
      const projectId = domain.project_id;
      const project = await fetch('/api/learning/projects/' + encodeURIComponent(projectId)).then((response) => response.json());
      const pack = project.data.preparation_packs[0];
      const response = await fetch('/api/learning/handbooks/' + encodeURIComponent(pack.handbook_id) + '/publish', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: '{}',
      }).then((item) => item.json());
      return response;
    })()`);
    ok('TOEFL Handbook publishes to a versioned external PDF and latest.pdf',
      publication.ok
        && publication.data?.pdf?.path?.endsWith('.pdf')
        && publication.data?.pdf?.latest_path?.endsWith('latest.pdf'),
      JSON.stringify(publication));
    const toeflPdfExists = existsSync(publication.data?.pdf?.path || '');
    const latestExists = existsSync(publication.data?.pdf?.latest_path || '');
    ok('Published TOEFL PDF files exist outside the application',
      toeflPdfExists && latestExists);
    if (toeflPdfExists) {
      copyFileSync(
        publication.data.pdf.path,
        join(OUTPUT, 'artifacts', 'TOEFL_PREPARATION_HANDBOOK_V1.pdf'),
      );
    }

    const transformerPublication = await evaluate(`(async () => {
      const projects = await fetch('/api/learning/home').then((response) => response.json());
      const project = projects.data.projects.find((row) => row.title.includes('ENGR1010J'));
      const detail = await fetch('/api/learning/projects/' + encodeURIComponent(project.id)).then((response) => response.json());
      const handbook = detail.data.handbooks.find((row) => row.version === 1);
      return fetch('/api/learning/handbooks/' + encodeURIComponent(handbook.id) + '/publish', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: '{}',
      }).then((item) => item.json());
    })()`);
    ok('A second existing Learning Handbook publishes successfully',
      transformerPublication.ok && existsSync(transformerPublication.data?.pdf?.path || ''),
      JSON.stringify(transformerPublication));
    if (transformerPublication.ok && existsSync(transformerPublication.data?.pdf?.path || '')) {
      copyFileSync(
        transformerPublication.data.pdf.path,
        join(OUTPUT, 'artifacts', 'TRANSFORMER_GPT_HANDBOOK_V1.pdf'),
      );
    }

    const qqBridge = runPigeonQqFixture(server.base);
    ok('Official-QQ mock event crosses Pigeon → Cairn → UOS without replay duplication',
      qqBridge.ok && qqBridge.first?.receipts?.every((row) => row.ok)
        && qqBridge.second?.deduplicated === true,
      JSON.stringify(qqBridge));

    ok('Browser emitted no runtime exceptions or CSP errors',
      runtimeErrors.length === 0 && cspErrors.length === 0,
      JSON.stringify({ runtimeErrors, cspErrors }));
    return;
  }

  if (G1F_ONLY) {
    await waitFor(
      'document.querySelectorAll("#lh-surface-overview .lp-course-card").length === 4',
      'isolated G1-F portfolio',
    );
    await evaluate(`document.querySelector('[data-lh-quick-capture]').click(); true`);
    await waitFor('!!document.querySelector(".lq-dialog textarea[name=quick_text]")',
      'G1-F Quick Capture open');
    const defaultCapture = await evaluate(`(() => {
      const dialog = document.querySelector('.lq-dialog');
      const details = dialog.querySelector('.lq-adjust');
      const select = dialog.querySelector('select[name=project_id]');
      return {
        detailsOpen: Boolean(details?.open),
        associationCollapsed: Boolean(details && !details.open),
        primaryTextareas: dialog.querySelectorAll('textarea').length,
        saveText: dialog.querySelector('[data-lq-action=save]')?.textContent.trim(),
      };
    })()`);
    ok('Quick Capture defaults to one input and one save action',
      defaultCapture.detailsOpen === false
        && defaultCapture.associationCollapsed === true
        && defaultCapture.primaryTextareas === 1
        && defaultCapture.saveText === '保存记录',
      JSON.stringify(defaultCapture));
    await evaluate(`(() => {
      const textarea = document.querySelector('.lq-dialog textarea[name=quick_text]');
      textarea.value = '今天看完了线性代数讲义 25 分钟，还不懂特征值。';
      textarea.dispatchEvent(new Event('input', { bubbles: true }));
      return true;
    })()`);
    await waitFor(`document.querySelector('.lq-preview')?.textContent.includes('待归类学习记录')
      && !document.querySelector('[data-lq-action=save]')?.disabled`, 'G1-F inbox preview', 30000);
    ok('Unmatched global capture can save immediately to the Learning Inbox',
      await evaluate(`document.querySelector('.lq-preview').textContent.includes('25 分钟')
        && document.querySelector('.lq-preview').textContent.includes('待归类学习记录')`));
    await capture('G1F_01_quick_capture_inbox.png');
    await evaluate(`document.querySelector('[data-lq-action=save]').click(); true`);
    await waitFor('document.querySelector("[data-lq-modal]").hidden', 'G1-F inbox saved', 30000);
    await evaluate(`document.querySelector('[data-lh-surface="assessment"]').click(); true`);
    await waitFor(`document.querySelector('#lh-surface-assessment .lp-inbox-panel')?.textContent.includes('线性代数讲义')`,
      'G1-F inbox visible', 30000);
    ok('Learning Inbox preserves the original unmatched note',
      await evaluate(`document.querySelector('#lh-surface-assessment .lp-inbox-panel').textContent.includes('还不懂特征值')
        && document.querySelectorAll('#lh-surface-assessment .lp-inbox-panel [data-lp-action=edit-activity]').length >= 1`));
    await capture('G1F_02_learning_inbox.png');

    await evaluate(`document.querySelector('#lh-surface-assessment .lp-inbox-panel [data-lp-action=edit-activity]').click(); true`);
    await waitFor('!!document.querySelector("#lh-surface-assessment form[data-lp-form=activity-edit]")',
      'G1-F inbox classification form');
    const classification = await evaluate(`(async () => {
      const portfolio = await fetch('/api/learning/portfolio').then((response) => response.json());
      const course = portfolio.data.courses.find((row) => row.course_code === 'ENGR1010J');
      const form = document.querySelector('#lh-surface-assessment form[data-lp-form=activity-edit]');
      const project = form.querySelector('select[name=project_id]');
      project.value = course.project.id;
      project.dispatchEvent(new Event('change', { bubbles: true }));
      return { projectId: course.project.id };
    })()`);
    await waitFor(`document.querySelector('#lh-surface-assessment form[data-lp-form=activity-edit] select[name=unit_id]')?.options.length > 1`,
      'G1-F classification units', 30000);
    await sleep(500);
    const classificationSubmitted = await evaluate(`(() => {
      const form = document.querySelector('#lh-surface-assessment form[data-lp-form=activity-edit]');
      const unit = form.querySelector('select[name=unit_id]');
      unit.value = Array.from(unit.options).find((option) => option.value)?.value || '';
      form.querySelector('button[type=submit]').click();
      return { project: form.querySelector('select[name=project_id]').value, unit: unit.value };
    })()`);
    console.log('G1F classification submit', JSON.stringify(classificationSubmitted));
    await sleep(1200);
    const classificationDebug = await evaluate(`(() => ({
      formStillPresent: Boolean(document.querySelector('#lh-surface-assessment form[data-lp-form=activity-edit]')),
      status: document.querySelector('#lh-surface-assessment [data-lp-status]')?.textContent || '',
      toast: document.querySelector('#toast-wrap')?.textContent || '',
      inboxText: document.querySelector('#lh-surface-assessment .lp-inbox-panel')?.textContent || '',
    }))()`);
    console.log('G1F classification state', JSON.stringify(classificationDebug));
    await waitFor(`document.querySelector('#lh-surface-assessment .lp-inbox-panel')?.textContent.includes('没有待归类记录')`,
      'G1-F inbox classified', 30000);
    ok('Inbox note can be classified later without rewriting its original text',
      await evaluate(`document.querySelector('#lh-surface-assessment').textContent.includes('线性代数讲义')`),
      classification.projectId);

    await evaluate(`document.querySelector('[data-lh-surface="courses"]').click(); true`);
    await waitFor('!!document.querySelector("#lh-surface-courses .lp-course-card")', 'G1-F courses');
    await evaluate(`(() => {
      const card = Array.from(document.querySelectorAll('#lh-surface-courses .lp-course-card'))
        .find((item) => item.textContent.includes('ENGR1010J'));
      card.querySelector('[data-lp-action="open"]').click();
      return true;
    })()`);
    await waitFor('!!document.querySelector("#lh-surface-projects .lp-project-tabs")', 'G1-F project');
    await evaluate(`document.querySelector('[data-lw-action="project-tab"][data-tab="plan"]').click(); true`);
    await waitFor('!!document.querySelector("#lh-surface-projects .lw-unit")', 'G1-F units');
    await evaluate(`document.querySelector('#lh-surface-projects [data-lw-action="start"]').click(); true`);
    await waitFor('!!document.querySelector("#lh-surface-projects [data-lw-session-elapsed]")',
      'G1-F timer started', 30000);
    ok('Starting a session creates a compact active timer indicator',
      await evaluate(`document.querySelector('#lh-surface-projects [data-lw-session-elapsed]').textContent.includes('计时中')`));

    await evaluate(`document.querySelector('#lh-surface-projects [data-lw-action="quick-capture"]').click(); true`);
    await waitFor('!!document.querySelector(".lq-dialog textarea[name=quick_text]")',
      'G1-F unit Quick Capture');
    await evaluate(`(() => {
      const textarea = document.querySelector('.lq-dialog textarea[name=quick_text]');
      textarea.value = '今天复习了 Attention 30 分钟，实现了 scaled dot-product，调试了 dtype，还不懂 softmax 饱和。今天学完了。';
      textarea.dispatchEvent(new Event('input', { bubbles: true }));
      return true;
    })()`);
    await waitFor(`document.querySelector('.lq-preview')?.textContent.includes('不会自动完成整个单元')
      && !document.querySelector('[data-lq-action=save]')?.disabled`, 'G1-F unit capture preview', 30000);
    ok('Explicit “今天学完了” is visible but does not complete the Unit',
      await evaluate(`document.querySelector('.lq-preview').textContent.includes('不会自动完成整个单元')`));
    await evaluate(`document.querySelector('[data-lq-action=save]').click(); true`);
    await waitFor('document.querySelector("[data-lq-modal]").hidden', 'G1-F unit capture saved', 30000);
    await waitFor(`document.querySelector('#lh-surface-projects .lp-study-path')?.textContent.includes('待复习')`,
      'G1-F capture workflow', 30000);
    const afterCaptureUnit = await evaluate(`(async () => {
      const context = window.__cairnLearningCurrentContext;
      const project = await fetch('/api/learning/projects/' + encodeURIComponent(context.projectId))
        .then((response) => response.json());
      const unit = project.data.units.find((row) => row.id === context.unitId);
      return { workflow: unit.workflow_state, mastery: unit.mastery };
    })()`);
    ok('Quick Capture updates Unit workflow without completing or mastering it',
      afterCaptureUnit.workflow === 'NEEDS_REVIEW'
        && afterCaptureUnit.mastery !== 'VERIFIED'
        && afterCaptureUnit.mastery !== 'RETAINED',
      JSON.stringify(afterCaptureUnit));

    await evaluate(`(() => {
      const form = document.querySelector('#lh-surface-projects [data-lw-form="contextual-composer"]');
      form.querySelector('textarea[name=message]').value = '请推导为什么 Scaled Dot-Product Attention 要除以 sqrt(d_k)，并解释 Softmax 饱和问题。';
      const mode = form.querySelector('select[name=mode]');
      mode.value = 'tutor';
      mode.dispatchEvent(new Event('change', { bubbles: true }));
      form.requestSubmit();
      return true;
    })()`);
    await waitFor(`document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading')?.textContent.includes('Attention')
      && document.querySelectorAll('#lh-surface-projects .lp-study-center .lp-response-markdown .katex').length >= 2`,
    'G1-F Tutor main response', 30000);
    const tutorLayout = await evaluate(`(() => {
      const center = document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading');
      const markdown = center.querySelector('.lp-response-markdown');
      const sidebar = document.querySelector('#lh-surface-projects .lp-tutor-panel');
      const color = getComputedStyle(markdown).color;
      const background = getComputedStyle(markdown).backgroundColor;
      return {
        width: markdown.getBoundingClientRect().width,
        centerContained: Boolean(center.closest('.lp-study-center')),
        duplicateInSidebar: Boolean(sidebar.querySelector('.lp-response-markdown, .lp-assistant-answer')),
        color,
        background,
      };
    })()`);
    ok('Tutor response is readable in the main column without duplicate sidebar output',
      tutorLayout.centerContained
        && !tutorLayout.duplicateInSidebar
        && tutorLayout.width > 500,
      JSON.stringify(tutorLayout));
    await evaluate(`(() => {
      const node = document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading');
      window.scrollTo(0, node.getBoundingClientRect().top + window.scrollY - 130);
      return true;
    })()`);
    await capture('G1F_03_tutor_main_reading.png');

    await evaluate(`(() => {
      const form = document.querySelector('#lh-surface-projects [data-lw-form=contextual-composer]');
      form.querySelector('textarea[name=message]').value = '请基于当前单元目标独立出一道检查题。先不要给答案。';
      const mode = form.querySelector('select[name=mode]');
      mode.value = 'examiner';
      mode.dispatchEvent(new Event('change', { bubbles: true }));
      form.requestSubmit();
      return true;
    })()`);
    await waitFor(`document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading')?.textContent.includes('独立检查题')`,
      'G1-F Examiner question', 30000);
    await evaluate(`(() => {
      const form = document.querySelector('#lh-surface-projects [data-lw-form=contextual-composer]');
      form.querySelector('textarea[name=message]').value = 'Q 与 K 的点积会随维度增长，除以 sqrt(d_k) 可以控制方差，避免 Softmax 过饱和。';
      form.requestSubmit();
      return true;
    })()`);
    await waitFor(`document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading')?.textContent.includes('Examiner 反馈')
      && !!document.querySelector('#lh-surface-projects .lp-study-center .lp-response-markdown table')`,
    'G1-F Examiner main response', 30000);
    const assessmentLayout = await evaluate(`(() => {
      const center = document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading');
      const table = center.querySelector('table');
      return {
        tableWidth: table.getBoundingClientRect().width,
        columnWidths: Array.from(table.querySelectorAll('th')).map((cell) => cell.getBoundingClientRect().width),
        nextAction: document.querySelector('#lh-surface-projects .lp-study-context')?.textContent.includes('下一步'),
        version: center.querySelector('.lp-response-version')?.textContent || '',
        headingColor: getComputedStyle(center.querySelector('.lp-response-markdown h2')).color,
      };
    })()`);
    ok('Examiner rubric table remains usable and feedback shows version/next action',
      assessmentLayout.tableWidth > 400
        && assessmentLayout.columnWidths.every((width) => width > 40)
        && assessmentLayout.nextAction
        && !['rgb(245, 246, 248)', 'rgba(0, 0, 0, 0)'].includes(assessmentLayout.headingColor)
        && /反馈版本 v1/.test(assessmentLayout.version),
      JSON.stringify(assessmentLayout));
    await evaluate(`(() => {
      const node = document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading');
      window.scrollTo(0, node.getBoundingClientRect().top + window.scrollY - 130);
      return true;
    })()`);
    await capture('G1F_04_examiner_main_reading.png');

    const assessmentEvidence = await evaluate(`(async () => {
      const context = window.__cairnLearningCurrentContext;
      const session = await fetch('/api/learning/sessions/' + encodeURIComponent(
        Array.from(document.querySelectorAll('[data-lw-session-elapsed]')).length
          ? (await fetch('/api/learning/projects/' + encodeURIComponent(context.projectId)).then((r) => r.json())).data.sessions.find((row) => row.status === 'OPEN')?.id
          : ''
      )).then((response) => response.json());
      const assessment = session.data.activities.find((row) => row.activity_type === 'ASSESSMENT');
      const examinerEvidence = session.data.evidence.filter((row) => row.source === 'EXAMINER_ANSWER');
      return {
        sessionId: session.data.id,
        activityId: assessment.id,
        operationId: assessment.source_context.assessment_operation_id,
        evidenceCount: examinerEvidence.length,
        feedbackVersions: assessment.feedback_versions.length,
      };
    })()`);
    ok('Assessment saves the original answer and exactly one Evidence record',
      assessmentEvidence.evidenceCount === 1
        && assessmentEvidence.feedbackVersions === 1
        && Boolean(assessmentEvidence.operationId),
      JSON.stringify(assessmentEvidence));

    const retryResult = await evaluate(`(async () => {
      const operationId = ${JSON.stringify(assessmentEvidence.operationId)};
      const started = await fetch('/api/learning/assessments', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: ${JSON.stringify(assessmentEvidence.sessionId)},
          answer: 'Q 与 K 的点积会随维度增长，除以 sqrt(d_k) 可以控制方差，避免 Softmax 过饱和。',
          assessment_operation_id: operationId,
        }),
      }).then((response) => response.json());
      const completed = await fetch('/api/learning/assessments/' + encodeURIComponent(started.data.id) + '/execute', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ force: true }),
      }).then((response) => response.json());
      const session = await fetch('/api/learning/sessions/' + encodeURIComponent(${JSON.stringify(assessmentEvidence.sessionId)}))
        .then((response) => response.json());
      return {
        status: completed.data.feedback_status,
        versions: completed.data.feedback_versions.length,
        evidenceCount: session.data.evidence.filter((row) => row.source === 'EXAMINER_ANSWER').length,
        activities: session.data.activities.filter((row) => row.activity_type === 'ASSESSMENT').length,
      };
    })()`);
    ok('Retry/reassessment reuses the answer and never duplicates Evidence',
      retryResult.status === 'COMPLETED'
        && retryResult.versions === 2
        && retryResult.evidenceCount === 1
        && retryResult.activities === 1,
      JSON.stringify(retryResult));

    await evaluate(`document.querySelector('#lh-surface-projects [data-lw-action="end-session-toggle"]').click(); true`);
    await waitFor('!!document.querySelector("#lh-surface-projects [data-lw-form=end-session]")',
      'G1-F end-session form');
    await evaluate(`(() => {
      const form = document.querySelector('#lh-surface-projects [data-lw-form=end-session]');
      form.querySelector('textarea[name=note]').value = '今天完成了 Attention 推导与小矩阵验证。';
      form.requestSubmit();
      return true;
    })()`);
    await waitFor('!!document.querySelector("#lh-surface-projects .lp-session-summary")',
      'G1-F session ended', 30000);
    const endedSession = await evaluate(`(async () => {
      const session = await fetch('/api/learning/sessions/' + encodeURIComponent(${JSON.stringify(assessmentEvidence.sessionId)}))
        .then((response) => response.json());
      const project = await fetch('/api/learning/projects/' + encodeURIComponent(window.__cairnLearningCurrentContext.projectId))
        .then((response) => response.json());
      const unit = project.data.units.find((row) => row.id === window.__cairnLearningCurrentContext.unitId);
      return {
        status: session.data.status,
        durationSeconds: session.data.duration_seconds,
        durationMinutes: session.data.duration_minutes,
        workflow: unit.workflow_state,
      };
    })()`);
    ok('Ending a session stores real elapsed time without completing the Unit',
      endedSession.status === 'COMPLETED'
        && endedSession.durationSeconds >= 0
        && endedSession.durationMinutes >= 0
        && endedSession.workflow !== 'COMPLETED',
      JSON.stringify(endedSession));

    await evaluate(`document.querySelector('#lh-surface-projects [data-lw-action="back-project"]').click(); true`);
    await waitFor('!!document.querySelector("#lh-surface-projects .lp-project-tabs")', 'G1-F back to project');
    await evaluate(`document.querySelector('[data-lw-action="project-tab"][data-tab="handbook"]').click(); true`);
    await waitFor(`document.querySelector('#lh-surface-projects .lp-reader .lp-markdown')?.textContent.includes('Transformer')`,
      'G1-F actual handbook reader', 30000);
    const handbookProof = await evaluate(`(() => {
      const reader = document.querySelector('#lh-surface-projects .lp-reader');
      const markdown = reader.querySelector('.lp-markdown');
      const text = markdown.textContent;
      return {
        title: reader.querySelector('h2')?.textContent || '',
        version: reader.querySelector('.lp-reader-head span:last-child')?.textContent || '',
        chinese: /[\\u4e00-\\u9fff]{2,}/.test(reader.textContent),
        formulas: markdown.querySelectorAll('.katex').length,
        tables: markdown.querySelectorAll('table').length,
        codeBlocks: markdown.querySelectorAll('pre').length,
        sourceRefs: /\\[source:\\s*cairn:course:/.test(text),
        rawDisplayDelimiters: text.includes('$$') || text.includes('\\\\['),
        width: markdown.getBoundingClientRect().width,
      };
    })()`);
    ok('Actual Transformer/GPT handbook renders Chinese, math, tables and code in the app',
      handbookProof.chinese
        && handbookProof.formulas > 0
        && handbookProof.tables > 0
        && handbookProof.codeBlocks > 0
        && handbookProof.sourceRefs
        && !handbookProof.rawDisplayDelimiters
        && handbookProof.width > 600,
      JSON.stringify(handbookProof));
    await capture('G1F_05_handbook_reader.png');
    const pdf = await client.call('Page.printToPDF', {
      printBackground: true,
      paperWidth: 8.27,
      paperHeight: 11.69,
      marginTop: 0.35,
      marginBottom: 0.35,
      marginLeft: 0.4,
      marginRight: 0.4,
      preferCSSPageSize: false,
    });
    writeFileSync(
      join(OUTPUT, 'artifacts', 'TRANSFORMER_GPT_HANDBOOK_V1.pdf'),
      Buffer.from(pdf.data, 'base64'),
    );
    ok('Real handbook PDF export completed from the actual application content',
      Buffer.from(pdf.data, 'base64').length > 100000,
      String(Buffer.from(pdf.data, 'base64').length));
    ok('Browser emitted no runtime exceptions or CSP errors',
      runtimeErrors.length === 0 && cspErrors.length === 0,
      JSON.stringify({ runtimeErrors, cspErrors }));
    return;
  }

  if (G1E_ONLY) {
    await waitFor('!!document.querySelector("#lh-surface-overview .lp-course-card")', 'isolated portfolio');
    await evaluate(`document.querySelector('[data-lh-quick-capture]').click(); true`);
    await waitFor('!!document.querySelector(".lq-dialog textarea[name=quick_text]")', 'Quick Capture open');
    await evaluate(`(() => {
      const textarea = document.querySelector('.lq-dialog textarea[name=quick_text]');
      textarea.value = '今天学习 Attention 40 分钟，理解了 QK 点积，但是 Softmax 数值稳定性还有问题。';
      textarea.dispatchEvent(new Event('input', { bubbles: true }));
      return true;
    })()`);
    await waitFor(`document.querySelector('.lq-preview')?.textContent.includes('40 分钟')
      && !document.querySelector('[data-lq-action=save]')?.disabled`, 'Quick Capture preview', 30000);
    ok('Quick Capture preview extracts duration, understanding and unresolved topic',
      await evaluate(`document.querySelector('.lq-preview').textContent.includes('QK 点积')
        && document.querySelector('.lq-preview').textContent.includes('Softmax 数值稳定性')`));
    await capture('G1E_01_quick_capture.png');
    await evaluate(`document.querySelector('[data-lq-action=save]').click(); true`);
    await waitFor('document.querySelector("[data-lq-modal]").hidden', 'Quick Capture saved', 30000);
    await evaluate(`document.querySelector('[data-lh-surface="assessment"]').click(); true`);
    await waitFor(`document.querySelector('#lh-surface-assessment')?.textContent.includes('QK 点积')`,
      'saved activity visible', 30000);
    ok('Quick Capture creates visible persisted activity and evidence',
      await evaluate(`document.querySelector('#lh-surface-assessment').textContent.includes('Attention 40')
        && document.querySelector('#lh-surface-assessment').textContent.includes('学习活动')`));
    await capture('G1E_02_saved_activity.png');
    await evaluate(`document.querySelector('#lh-surface-assessment [data-lp-action="edit-activity"]').click(); true`);
    await waitFor('!!document.querySelector("#lh-surface-assessment form[data-lp-form=activity-edit]")',
      'activity editor', 30000);
    await evaluate(`(() => {
      const form = document.querySelector('#lh-surface-assessment form[data-lp-form=activity-edit]');
      form.querySelector('input[name=proposed_next_action]').value = '先补 Softmax 数值稳定性推导，再做一次检查。';
      form.requestSubmit();
      return true;
    })()`);
    await waitFor(`document.querySelector('#lh-surface-assessment input[name=proposed_next_action]')?.value.includes('先补 Softmax 数值稳定性推导')`,
      'activity correction saved', 30000);
    ok('Captured activity can be corrected without rewriting original text',
      await evaluate(`document.querySelector('#lh-surface-assessment .lq-edit-activity').textContent.includes('今天学习 Attention 40 分钟')`));
    await sleep(1000);

    await evaluate(`document.querySelector('[data-lh-surface="courses"]').click(); true`);
    await waitFor('!!document.querySelector("#lh-surface-courses .lp-course-card")', 'courses for assessment');
    await evaluate(`(() => {
      const card = Array.from(document.querySelectorAll('#lh-surface-courses .lp-course-card'))
        .find((item) => item.textContent.includes('ENGR1010J'));
      card.querySelector('[data-lp-action="open"]').click();
      return true;
    })()`);
    await waitFor('!!document.querySelector("#lh-surface-projects .lp-project-tabs")', 'course detail for assessment');
    await evaluate(`document.querySelector('[data-lw-action="project-tab"][data-tab="plan"]').click(); true`);
    await waitFor('!!document.querySelector("#lh-surface-projects .lw-unit")', 'unit for assessment');
    await evaluate(`document.querySelector('#lh-surface-projects [data-lw-action="start"]').click(); true`);
    await waitFor('!!document.querySelector("#lh-surface-projects [data-lw-form=contextual-composer]")', 'assessment composer');
    await evaluate(`(() => {
      const form = document.querySelector('#lh-surface-projects [data-lw-form=contextual-composer]');
      form.querySelector('textarea[name=message]').value = '请解释为什么 Scaled Dot-Product Attention 要除以 sqrt(d_k)，给出公式推导。';
      const mode = form.querySelector('select[name=mode]');
      mode.value = 'tutor';
      mode.dispatchEvent(new Event('change', { bubbles: true }));
      form.requestSubmit();
      return true;
    })()`);
    await waitFor(`document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading')?.textContent.includes('Attention')
      && document.querySelectorAll('#lh-surface-projects .lp-study-center .lp-response-markdown .katex').length >= 2`,
    'Tutor LaTeX response', 30000);
    ok('Tutor response renders inline and display LaTeX in the actual workspace',
      await evaluate(`document.querySelectorAll('#lh-surface-projects .lp-study-center .lp-response-markdown .katex').length >= 2
        && !document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading').textContent.includes('$$')`));
    await evaluate(`document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading').scrollIntoView({ block: 'start' }); true`);
    await capture('G1E_05_tutor_latex.png');
    await evaluate(`(() => {
      const form = document.querySelector('#lh-surface-projects [data-lw-form=contextual-composer]');
      form.querySelector('textarea[name=message]').value = '请基于当前单元目标独立出一道检查题。先不要给答案。';
      const mode = form.querySelector('select[name=mode]');
      mode.value = 'examiner';
      mode.dispatchEvent(new Event('change', { bubbles: true }));
      form.requestSubmit();
      return true;
    })()`);
    await waitFor(`document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading')?.textContent.includes('独立检查题')`,
      'G1-E Examiner question', 30000);
    await evaluate(`(() => {
      const form = document.querySelector('#lh-surface-projects [data-lw-form=contextual-composer]');
      form.querySelector('textarea[name=message]').value = 'Q 与 K 的点积会随维度增长，除以 sqrt(d_k) 可以控制方差，避免 Softmax 过饱和。';
      form.requestSubmit();
      return true;
    })()`);
    await waitFor(`document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading')?.textContent.includes('Examiner 反馈')
      && !!document.querySelector('#lh-surface-projects .lp-study-center .lp-response-markdown .katex')`, 'Examiner feedback', 30000);
    ok('Assessment loop persists an answer and shows rendered rubric feedback',
      await evaluate(`document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading').textContent.includes('知识缺口')`));
    await evaluate(`document.querySelector('#lh-surface-projects [data-lw-action="workflow"][data-state="NEEDS_REVIEW"]').click(); true`);
    await waitFor(`document.querySelector('#lh-surface-projects .lp-study-path')?.textContent.includes('待复习')`,
      'direct workflow status', 30000);
    ok('Direct unit workflow action persists a review state without changing mastery',
      await evaluate(`document.querySelector('#lh-surface-projects .lp-study-path').textContent.includes('待复习')`));
    await sleep(2200);
    await evaluate(`document.querySelector('#lh-surface-projects .lp-study-center .lp-assistant-reading').scrollIntoView({ block: 'start' }); true`);
    await capture('G1E_04_examiner_feedback.png');
    await evaluate(`document.querySelector('[data-lh-surface="assessment"]').click(); true`);
    await waitFor('!!document.querySelector("#lh-surface-assessment .lp-page")', 'assessment after examiner');

    const renderResult = await evaluate(`(async () => {
      const debug = {
        marked: typeof globalThis.marked,
        purify: typeof globalThis.DOMPurify,
        katex: typeof globalThis.katex,
      };
      try {
      const { renderLearningMarkdown } = await import('/modules/learning-hub/learning-render.js?g1e=2');
      const fence = String.fromCharCode(96).repeat(3);
      const markdown = [
        '# 数学渲染验收',
        '',
        '注意力分数为 $QK^T/\\\\sqrt{d_k}$，之后经过 Softmax。',
        '',
        '$$Attention(Q,K,V)=softmax\\\\left(\\\\frac{QK^T}{\\\\sqrt{d_k}}\\\\right)V$$',
        '',
        '\\\\[\\\\begin{aligned}a&=b+c\\\\\\\\d&=e+f\\\\end{aligned}\\\\]',
        '',
        '\\\\(\\\\begin{bmatrix}1&2\\\\\\\\3&4\\\\end{bmatrix}\\\\)',
        '',
        '\\\\(f(x)=\\\\begin{cases}x^2,&x>0\\\\\\\\0,&x\\\\le 0\\\\end{cases}\\\\)',
        '',
        '| 项目 | 值 |',
        '| --- | --- |',
        '| 维度 | d_k |',
        '',
        fence + 'python',
        'price = "$5"',
        'latex = "\\\\\\\\frac{1}{2}"',
        fence,
        '',
        '$\\\\notARealCommand{x}$',
      ].join('\\n');
      const panel = document.createElement('section');
      panel.className = 'lp-panel';
      panel.innerHTML = '<div class="lp-markdown" id="g1e-render-proof">' + renderLearningMarkdown(markdown) + '</div>';
      const host = document.querySelector('#lh-surface-assessment .lp-page');
      host.prepend(panel);
      return {
        debug,
        katex: panel.querySelectorAll('.katex').length,
        table: panel.querySelectorAll('table').length,
        code: panel.querySelector('pre code')?.textContent || '',
        fallback: panel.querySelectorAll('.lr-math-error').length,
      };
      } catch (error) {
        return { ...debug, error: String(error && (error.stack || error.message || error)) };
      }
    })()`);
    ok('Markdown renderer handles formulas, aligned, matrix, cases, tables and code blocks',
      renderResult.katex >= 5 && renderResult.table === 1
        && renderResult.code.includes('$5') && renderResult.code.includes('\\\\frac'),
      JSON.stringify(renderResult));
    ok('Malformed formula falls back without breaking the page',
      renderResult.fallback >= 1);
    await evaluate(`document.querySelector('#g1e-render-proof').scrollIntoView({ block: 'start' }); true`);
    await capture('G1E_03_latex_renderer.png');
    const pdf = await client.call('Page.printToPDF', {
      printBackground: true,
      paperWidth: 8.27,
      paperHeight: 11.69,
      marginTop: 0.35,
      marginBottom: 0.35,
    });
    writeFileSync(join(OUTPUT, 'artifacts', 'G1E_MATH_RENDER.pdf'), Buffer.from(pdf.data, 'base64'));
    ok('Browser emitted no runtime exceptions or CSP errors',
      runtimeErrors.length === 0 && cspErrors.length === 0,
      JSON.stringify({ runtimeErrors, cspErrors }));
    return;
  }

  if (!G1B_ONLY) {
  await waitFor('document.querySelectorAll("#lh-surface-overview .lp-course-card").length === 4',
    'initial four course offerings');
  ok('Learning overview separates four FA26 courses from four long-term domains',
    await evaluate(`document.querySelectorAll('#lh-surface-overview .lp-course-card').length === 4
      && document.querySelectorAll('#lh-surface-overview .lp-domain-card').length === 4`));
  await capture('G1D_01_learning_overview.png');

  await evaluate(`document.querySelector('[data-lh-surface="courses"]').click(); true`);
  await waitFor('!!document.querySelector("#lh-surface-courses .lp-course-grid")', 'my courses ready');
  await capture('G1D_02_my_courses.png');

  await evaluate(`document.querySelector('#lh-surface-courses [data-lp-action="add-course"]').click(); true`);
  await waitFor('!!document.querySelector("#lh-surface-courses textarea[name=identity]")', 'add course form');
  await evaluate(`(() => {
    const form = document.querySelector('#lh-surface-courses form[data-lp-form=recognize]');
    form.querySelector('textarea[name=identity]').value = 'CS2000J\\nBIO2000J';
    form.querySelector('select[name=semester]').value = 'SP27';
    form.requestSubmit();
    return true;
  })()`);
  await waitFor('document.querySelectorAll("#lh-surface-courses .lp-preview-card").length === 2',
    'batch course recognition preview');
  ok('Quick-add preview shows both recognized courses without a long form',
    await evaluate(`document.querySelectorAll('#lh-surface-courses .lp-preview-card').length === 2
      && document.querySelectorAll('#lh-surface-courses .lp-add-form label').length <= 2`));
  await capture('G1D_03_add_course.png');
  await evaluate(`document.querySelector('#lh-surface-courses [data-lp-action="confirm-add"]').click(); true`);
  await waitFor(`Array.from(document.querySelectorAll('#lh-surface-courses .lp-course-card'))
    .some((card) => card.textContent.includes('CS2000J'))`, 'new course appears');
  ok('Batch course onboarding creates future-semester offerings without a long form',
    await evaluate(`document.body.textContent.includes('CS2000J')
      && document.body.textContent.includes('BIO2000J')`));

  await evaluate(`(() => {
    const card = Array.from(document.querySelectorAll('#lh-surface-courses .lp-course-card'))
      .find((item) => item.textContent.includes('ENGR1010J'));
    card.querySelector('[data-lp-action=open]').click();
    return true;
  })()`);
  await waitFor('!!document.querySelector("#lh-surface-projects .lp-project-tabs")', 'course detail ready');
  ok('Course detail exposes overview, plan, materials, handbook, assessment and history',
    await evaluate(`document.querySelectorAll('#lh-surface-projects .lp-project-tabs button').length === 6`));
  await capture('G1D_04_course_detail.png');
  await evaluate(`document.querySelector('[data-lw-action="project-tab"][data-tab="plan"]').click(); true`);
  await waitFor('!!document.querySelector("#lh-surface-projects .lw-unit")', 'course plan ready');
  await evaluate(`document.querySelector('#lh-surface-projects [data-lw-action="start"]').click(); true`);
  await waitFor('!!document.querySelector("#lh-surface-projects .lp-study-shell")', 'study workspace ready');
  ok('Study workspace keeps unit path, reading content and contextual Tutor visible together',
    await evaluate(`!!document.querySelector('#lh-surface-projects .lp-study-path')
      && !!document.querySelector('#lh-surface-projects .lp-study-center')
      && !!document.querySelector('#lh-surface-projects .lp-tutor-panel')`));
  await capture('G1D_05_study_workspace.png');
  const tutorWidthBefore = await evaluate(
    `document.querySelector('#lh-surface-projects .lp-study-center').getBoundingClientRect().width`,
  );
  await evaluate(
    `document.querySelector('#lh-surface-projects [data-lw-action="toggle-assistant"]').click(); true`,
  );
  await waitFor(
    `document.querySelector('#lh-surface-projects .lp-study-shell')?.classList.contains('assistant-minimized')
      && !!document.querySelector('#lh-surface-projects .lp-tutor-expand')`,
    'assistant minimized',
  );
  const minimizedLayout = await evaluate(`(() => ({
    centerWidth: document.querySelector('#lh-surface-projects .lp-study-center').getBoundingClientRect().width,
    panelWidth: document.querySelector('#lh-surface-projects .lp-tutor-panel').getBoundingClientRect().width,
    composerHidden: !document.querySelector('#lh-surface-projects form[data-lw-form="contextual-composer"]'),
    persisted: localStorage.getItem('cairn-learning-assistant-minimized') === '1',
    expanded: document.querySelector('#lh-surface-projects .lp-tutor-expand').getAttribute('aria-expanded'),
  }))()`);
  ok('Learning assistant minimizes into a compact rail and expands the central reading area',
    minimizedLayout.centerWidth > tutorWidthBefore + 150
      && minimizedLayout.panelWidth < 80
      && minimizedLayout.composerHidden
      && minimizedLayout.persisted
      && minimizedLayout.expanded === 'false',
    JSON.stringify({ tutorWidthBefore, ...minimizedLayout }));
  await capture('G1D_05b_study_workspace_assistant_minimized.png');
  await evaluate(
    `document.querySelector('#lh-surface-projects .lp-tutor-expand').click(); true`,
  );
  await waitFor(
    `!!document.querySelector('#lh-surface-projects form[data-lw-form="contextual-composer"]')
      && document.querySelector('#lh-surface-projects [data-lw-action="toggle-assistant"]')?.getAttribute('aria-expanded') === 'true'`,
    'assistant restored',
  );
  ok('Learning assistant restores the same composer after expanding',
    await evaluate(`localStorage.getItem('cairn-learning-assistant-minimized') === '0'
      && !!document.querySelector('#lh-surface-projects form[data-lw-form="contextual-composer"] textarea[name="message"]')`));
  await client.call('Emulation.setDeviceMetricsOverride', {
    width: 390, height: 1000, deviceScaleFactor: 1, mobile: false,
  });
  await sleep(200);
  await evaluate(
    `document.querySelector('#lh-surface-projects [data-lw-action="toggle-assistant"]').click(); true`,
  );
  await waitFor(
    `document.querySelector('#lh-surface-projects .lp-tutor-panel')?.classList.contains('minimized')`,
    'responsive assistant minimized',
  );
  const responsiveMinimized = await evaluate(`(() => {
    const panel = document.querySelector('#lh-surface-projects .lp-tutor-panel');
    const button = panel.querySelector('.lp-tutor-expand');
    return {
      viewportWidth: window.innerWidth,
      panelWidth: panel.getBoundingClientRect().width,
      panelHeight: panel.getBoundingClientRect().height,
      buttonDisplay: getComputedStyle(button).display,
    };
  })()`);
  ok('Learning assistant minimizes to a horizontal compact bar on narrow screens',
    responsiveMinimized.viewportWidth === 390
      && responsiveMinimized.panelWidth > 250
      && responsiveMinimized.panelHeight < 100
      && responsiveMinimized.buttonDisplay === 'flex',
    JSON.stringify(responsiveMinimized));
  await capture('G1D_05c_study_workspace_assistant_minimized_narrow.png');
  await client.call('Emulation.clearDeviceMetricsOverride');
  await sleep(200);
  await evaluate(`document.querySelector('#lh-surface-projects [data-lw-action="back-project"]').click(); true`);
  await waitFor('!!document.querySelector("#lh-surface-projects .lp-project-tabs")', 'project returned');
  await evaluate(`document.querySelector('[data-lw-action="project-tab"][data-tab="assessment"]').click(); true`);
  await waitFor('document.body.textContent.includes("作业与评估")', 'assessment tab ready');
  await capture('G1D_06_assessment.png');

  await evaluate(`document.querySelector('[data-lh-surface="courses"]').click(); true`);
  await waitFor(`Array.from(document.querySelectorAll('#lh-surface-courses .lp-course-card'))
    .some((card) => card.textContent.includes('CS2000J'))`, 'courses reloaded');
  await evaluate(`(() => {
    const card = Array.from(document.querySelectorAll('#lh-surface-courses .lp-course-card'))
      .find((item) => item.textContent.includes('CS2000J'));
    card.querySelector('[data-lp-action=review]').click();
    return true;
  })()`);
  await waitFor('!!document.querySelector("#lh-surface-courses .lp-review")', 'completion review ready');
  await evaluate(`document.querySelector('#lh-surface-courses [data-lp-action="archive"]').click(); true`);
  await waitFor(`!document.querySelector('#lh-surface-courses .lp-review')`, 'course archived');
  await waitFor('!!document.querySelector("#lh-surface-courses .lp-filterbar")', 'course list reloaded');
  await evaluate(`document.querySelector('#lh-surface-courses [data-lp-action="filter"][data-filter="history"]').click(); true`);
  await waitFor(`Array.from(document.querySelectorAll('#lh-surface-courses .lp-course-card'))
    .some((card) => card.textContent.includes('CS2000J'))`, 'archived course remains visible');
  ok('Course archive preserves an accessible historical offering',
    await evaluate(`document.body.textContent.includes('CS2000J')
      && document.body.textContent.includes('已归档')`));
  await capture('G1D_07_archived_courses.png');
  }

  if (G1D_ONLY) {
    ok('Browser emitted no runtime exceptions or CSP errors',
      runtimeErrors.length === 0 && cspErrors.length === 0,
      JSON.stringify({ runtimeErrors, cspErrors }));
    return;
  }

  await evaluate(`document.querySelector('[data-lh-surface="overview"]').click(); true`);
  await waitFor('!!document.querySelector("#lh-surface-overview .lp-page")', 'overview restored');
  await evaluate(`document.querySelector('[data-lh-open-dialogue]').click(); true`);
  await waitFor(`!!document.querySelector('#lh-surface-dialogue textarea[name=message]')
    && document.querySelector('#lh-surface-dialogue')?.dataset.busy !== 'true'
    && document.querySelector('#lh-surface-dialogue')?.dataset.ready === 'true'`, 'dialogue ready');

  await evaluate(`(() => {
    const form = document.querySelector('form[data-ld-form=compile]');
    form.elements.namedItem('message').value = "I want to learn Transformer and Attention so that I can prepare for implementing a basic GPT in my ENGR1010J course project.";
    form.requestSubmit();
    return true;
  })()`);
  await waitFor(`document.querySelector('.ld-interpretation')?.textContent.includes('CREATE_LEARNING_PROJECT')
    && document.querySelector('#lh-surface-dialogue')?.dataset.busy !== 'true'`, 'project intent compiled');
  ok('Systematic learning demand is routed to the project auto-builder',
    await evaluate(`document.querySelector('.ld-interpretation')?.textContent.includes('Mapper')
      && !!document.querySelector('[data-ld-action=auto-build]')`));

  await evaluate('document.querySelector("[data-ld-action=auto-build]").click(); true');
  await waitFor(`document.querySelector('.ld-proposal')?.textContent.includes('提案与手册已生成')
    && !!document.querySelector('[data-ld-action=approve-auto]')
    && document.querySelector('#lh-surface-dialogue')?.dataset.busy !== 'true'`,
  'auto-build complete', REAL_MODEL ? 600000 : 180000);
  const proposals = await (await fetch(
    `${server.base}/api/learning/auto-builder/proposals?limit=5`,
  )).json();
  const proposal = proposals.data.items[0];
  ok('Mapper generated a real persistent project proposal with adaptive rounds',
    proposal.blueprint?.rounds?.length >= 3 && proposal.stage === 'HANDBOOK_READY', proposal.stage);
  ok('Actual Cairn course-material search returned a resource reference',
    proposal.resources?.length > 0
      && proposal.resources.some((row) => String(row.source_ref).startsWith('cairn:course:')));
  const handbook = await (await fetch(
    `${server.base}/api/learning/handbooks/${encodeURIComponent(proposal.handbook_id)}`,
  )).json();
  ok('Lecture-style handbook is meaningful, versioned and source-linked',
    handbook.data?.version === 1
      && handbook.data?.markdown?.length > 800
      && handbook.data?.markdown?.includes('[source: cairn:course:'));
  await evaluate('window.scrollTo(0, document.querySelector(".ld-proposal").offsetTop - 90); true');
  await capture('01_generated_blueprint.png');
  await evaluate(`(() => {
    const node = Array.from(document.querySelectorAll('.ld-handbook'))
      .find((item) => item.querySelector('summary')?.textContent.includes('学习手册'));
    if (!node) throw new Error('handbook details missing');
    node.open = true;
    node.scrollIntoView({ block: 'start' });
    return true;
  })()`);
  await capture('02_generated_handbook.png');

  await evaluate('document.querySelector("[data-ld-action=approve-auto]").click(); true');
  await waitFor(`document.querySelector('#lh-surface-projects.active .lw-head')
    && fetch('/api/learning/auto-builder/proposals?limit=5')
      .then((response) => response.json())
      .then((body) => body.data?.items?.[0]?.status === 'APPROVED')`,
  'approved project surface', 30000);
  const proposalsAfter = await (await fetch(
    `${server.base}/api/learning/auto-builder/proposals?limit=5`,
  )).json();
  const approved = proposalsAfter.data.items[0];
  const project = await (await fetch(
    `${server.base}/api/learning/projects/${encodeURIComponent(approved.approved_project_id)}`,
  )).json();
  ok('Only approval creates the authoritative UOS project and path',
    approved.status === 'APPROVED'
      && project.data?.units?.length === proposal.blueprint.rounds.length
      && project.data?.handbooks?.length === 1);
  ok('Project units preserve blueprint ordering and prerequisites',
    project.data.units[1].prerequisite_unit_refs[0] === project.data.units[0].id);
  const linkedPortfolio = await (await fetch(
    `${server.base}/api/learning/portfolio`,
  )).json();
  const engrOffering = linkedPortfolio.data.courses.find((row) => row.course_code === 'ENGR1010J');
  const aiDomain = linkedPortfolio.data.domains.find((row) => row.title === 'AI 与 Agent');
  ok('Generated GPT project links to ENGR1010J and AI domain without a ninth top-level card',
    engrOffering.related_project_ids.includes(approved.approved_project_id)
      && aiDomain.related_project_ids.includes(approved.approved_project_id));
  await evaluate(`document.querySelector(
    '[data-lw-action="open"][data-project="${approved.approved_project_id}"]'
  )?.click(); true`);
  await waitFor('!!document.querySelector(".lp-project-tabs")', 'active project detail');
  await evaluate(`document.querySelector(
    '[data-lw-action="project-tab"][data-tab="handbook"]'
  )?.click(); true`);
  await waitFor('!!document.querySelector("#lh-surface-projects .lp-markdown")', 'active project handbook');
  await capture('03_approved_project.png');

  await stopServer(server);
  server = await startServer(PORT_TWO);
  await client.call('Page.navigate', { url: server.base + '/?classic=1' });
  await waitFor('typeof switchTab === "function"', 'restarted Cairn', 30000);
  await sleep(700);
  const reopenedProposal = await (await fetch(
    `${server.base}/api/learning/auto-builder/proposals/${encodeURIComponent(approved.id)}`,
  )).json();
  const reopenedProject = await (await fetch(
    `${server.base}/api/learning/projects/${encodeURIComponent(approved.approved_project_id)}`,
  )).json();
  ok('Approved proposal, handbook version and active project survive restart',
    reopenedProposal.data?.status === 'APPROVED'
      && reopenedProposal.data?.handbook?.version === 1
      && reopenedProject.data?.handbooks?.length === 1);
  ok('Browser emitted no runtime exceptions or CSP errors',
    runtimeErrors.length === 0 && cspErrors.length === 0,
    JSON.stringify({ runtimeErrors, cspErrors }));
}

try {
  await main();
} catch (error) {
  process.exitCode = 1;
  console.error(`g1b-auto-builder-browser: ERROR ${error?.stack || error}`);
  console.error(serverLogs.join('').slice(-6000));
} finally {
  try { socket?.close(); } catch { /* ignore */ }
  try { if (browser && !browser.killed) browser.kill(); } catch { /* ignore */ }
  try { if (server?.child && !server.child.killed) server.child.kill(); } catch { /* ignore */ }
  const task = G1G_ONLY
    ? 'POS-LC-LD-G1-G'
    : G1F_ONLY
    ? 'POS-LC-LD-G1-F'
    : G1E_ONLY
      ? 'POS-LC-LD-G1-E'
      : G1D_ONLY
        ? 'POS-LC-LD-G1-D'
        : 'POS-LC-LD-G1-B';
  writeFileSync(join(OUTPUT, 'browser-results.json'), JSON.stringify({
    task,
    generated_at: new Date().toISOString(),
    checks,
    runtime_errors: runtimeErrors,
    csp_errors: cspErrors,
    test_only_model_fixture: !REAL_MODEL,
    real_model_mode: REAL_MODEL,
    isolated_data: true,
    real_handbook_content_copied_from_live: G1F_ONLY || G1G_ONLY,
    real_agent_gateway_verified: false,
  }, null, 2), 'utf8');
}
