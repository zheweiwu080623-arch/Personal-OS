// Real-browser acceptance for Cairn's unified Learning area.
// Uses isolated Cairn + University OS data directories.

import { spawn } from 'node:child_process';
import {
  existsSync, mkdirSync, readFileSync, writeFileSync,
} from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const PYTHON = process.env.UNIVERSITY_OS_PYTHON || 'python';
const RUN_PY = process.env.UNIVERSITY_OS_RUN_PY
  || resolve(ROOT, '..', 'university-os', 'run.py');
const CHROME = process.env.CHROME_PATH
  || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const OUTPUT = process.env.LEARNING_FUSION_OUT
  ? resolve(process.env.LEARNING_FUSION_OUT)
  : resolve(ROOT, '..', 'outputs', 'POS-CAIRN-LEARNING-FUSION-2026-11-19');
const SCRATCH = join(ROOT, '.scratch', `learning-fusion-${Date.now()}`);
const CAIRN_DATA = join(SCRATCH, 'cairn-data');
const UOS_DATA = join(SCRATCH, 'uos-data');
const PROFILE = join(SCRATCH, 'chrome-profile');
const PORT_ONE = Number(process.env.LEARNING_FUSION_PORT || 34371);
const PORT_TWO = PORT_ONE + 11;

mkdirSync(join(OUTPUT, 'screenshots'), { recursive: true });
mkdirSync(join(CAIRN_DATA, 'capabilities'), { recursive: true });
mkdirSync(UOS_DATA, { recursive: true });
mkdirSync(PROFILE, { recursive: true });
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
  throw new Error(`Cairn did not start: ${url}`);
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
    sleep(5000).then(() => { throw new Error('Cairn did not stop in 5s'); }),
  ]);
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
  const chromeLog = [];
  child.stdout.on('data', (chunk) => chromeLog.push(String(chunk)));
  child.stderr.on('data', (chunk) => chromeLog.push(String(chunk)));
  const portFile = join(PROFILE, 'DevToolsActivePort');
  let debugPort = 0;
  for (let i = 0; i < 180; i += 1) {
    if (existsSync(portFile)) {
      try {
        debugPort = Number(readFileSync(portFile, 'utf8').split(/\r?\n/)[0]) || 0;
        if (debugPort) break;
      } catch { /* Chrome is writing */ }
    }
    await sleep(100);
  }
  if (!debugPort) throw new Error(`Chrome DevTools unavailable\n${chromeLog.join('').slice(-2000)}`);
  const targets = await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json();
  const target = targets.find((item) => item.type === 'page');
  return { child, target };
}

function cdpClient(url) {
  const ws = new WebSocket(url);
  const pending = new Map();
  let id = 1;
  ws.addEventListener('message', (event) => {
    const msg = JSON.parse(String(event.data));
    if (msg.id && pending.has(msg.id)) {
      const item = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) item.reject(new Error(msg.error.message));
      else item.resolve(msg.result);
      return;
    }
    if (msg.method === 'Runtime.exceptionThrown') {
      runtimeErrors.push(msg.params?.exceptionDetails?.text || 'Runtime exception');
    }
    if (msg.method === 'Log.entryAdded'
        && ['error', 'warning'].includes(msg.params?.entry?.level)) {
      const text = String(msg.params.entry.text || '');
      if (/Content Security Policy|Refused to/i.test(text)) cspErrors.push(text);
    }
  });
  const opened = new Promise((done, fail) => {
    ws.addEventListener('open', done, { once: true });
    ws.addEventListener('error', fail, { once: true });
  });
  const call = (method, params = {}) => new Promise((done, fail) => {
    const callId = id;
    id += 1;
    pending.set(callId, { resolve: done, reject: fail });
    ws.send(JSON.stringify({ id: callId, method, params }));
  });
  return { ws, opened, call };
}

async function main() {
  server = await startServer(PORT_ONE);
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
  const waitFor = async (expression, label, timeoutMs = 20000) => {
    const deadline = Date.now() + timeoutMs;
    let last;
    while (Date.now() < deadline) {
      try {
        last = await evaluate(expression);
        if (last) return last;
      } catch (error) { last = String(error); }
      await sleep(140);
    }
    throw new Error(`wait timeout: ${label}; last=${String(last)}`);
  };
  const fill = async (selector, values) => evaluate(`(() => {
    const form = document.querySelector(${JSON.stringify(selector)});
    if (!form) throw new Error('form missing');
    const values = ${JSON.stringify(values)};
    for (const [name, value] of Object.entries(values)) {
      const field = form.elements.namedItem(name);
      if (!field) throw new Error('field missing: ' + name);
      field.value = value;
      field.dispatchEvent(new Event('input', { bubbles: true }));
      field.dispatchEvent(new Event('change', { bubbles: true }));
    }
    return true;
  })()`);
  const capture = async (filename) => {
    await evaluate('window.scrollTo(0,0); true');
    await evaluate(`(() => {
      const toast = document.querySelector('#toast-wrap');
      if (toast) toast.innerHTML = '';
      const live = document.querySelector('#live-banner');
      if (live) { live.className = ''; live.textContent = ''; }
      return true;
    })()`);
    await sleep(120);
    const shot = await client.call('Page.captureScreenshot', {
      format: 'png', fromSurface: true, captureBeyondViewport: false,
    });
    writeFileSync(join(OUTPUT, 'screenshots', filename), Buffer.from(shot.data, 'base64'));
  };

  await client.call('Page.navigate', { url: server.base + '/?classic=1' });
  await waitFor('typeof switchTab === "function"', 'Cairn app loaded');
  await sleep(900);
  if (await evaluate('!!document.querySelector("#ob-skipall")')) {
    await evaluate('document.querySelector("#ob-skipall").click(); true');
    await waitFor('!document.querySelector("#onboarding-gate")', 'onboarding skipped');
  }
  await waitFor('typeof MODULES !== "undefined" && MODULES.some((m) => m.tab === "learning-hub")',
    'unified Learning navigation registered');
  ok('Cairn navigation has one Learning entry and no standalone Course Assistance entry',
    await evaluate('MODULES.some((m) => m.tab === "learning-hub") && !MODULES.some((m) => m.tab === "course-assist-view")'));

  await evaluate('switchTab("learning-hub"); true');
  await waitFor('!!document.querySelector("#lh-surface-dialogue .ld-root")', 'Learning surface mounted');
  ok('Unified Learning area exposes Dialogue, Projects, Map and Course surfaces',
    await evaluate(`document.body.textContent.includes('学习对话')
      && document.body.textContent.includes('学习项目')
      && document.body.textContent.includes('学习地图')
      && document.body.textContent.includes('课程与巩固')`));
  ok('Internal formulaic prompt is not rendered in the UI',
    await evaluate(`!document.body.textContent.includes('POS-CAIRN-LEARNING-MERGE')
      && !document.body.textContent.includes('内部执行提示词')`));

  await evaluate('document.querySelector("[data-lh-surface=projects]").click(); true');
  await waitFor('!!document.querySelector("#lh-surface-projects .lw-head")', 'Project surface');
  await evaluate('document.querySelector("[data-lw-action=new]").click(); true');
  await waitFor('!document.querySelector(".lw-create").classList.contains("hidden")', 'project form opens');
  await fill('form[data-lw-form=create]', {
    title: 'Cairn 学习融合验收',
    objective: '从 Cairn 完成真实学习记录并重启后继续。',
    motivation: '验证学习区与课程辅助融合后的真实产品链。',
    resource_refs: 'Attention Is All You Need\n课程材料引用',
    status: 'ACTIVE',
  });
  await evaluate('document.querySelector("form[data-lw-form=create]").requestSubmit(); true');
  await waitFor('document.querySelector(".lw-head h2")?.textContent.includes("Cairn 学习融合验收")',
    'project opened inside Cairn');
  const homePayload = await (await fetch(`${server.base}/api/learning/home`)).json();
  const projectId = homePayload.data?.projects?.find(
    (project) => project.title === 'Cairn 学习融合验收',
  )?.id || '';
  ok('Project is created through Cairn → University OS bridge', Boolean(projectId), projectId);

  await evaluate('document.querySelector("[data-lw-action=toggle-add]").click(); true');
  await waitFor('document.querySelector("#lw-add-unit").open === true', 'first unit form opens');
  await fill('form[data-lw-form=add-unit]', {
    title: '第一单元 · 注意力直觉',
    objective: '用自己的话解释 Q、K、V。',
    materials: 'Attention Is All You Need',
    practice: '写一段无公式解释。',
    success_criteria: '回答同时包含三个角色的作用。',
  });
  await evaluate('document.querySelector("form[data-lw-form=add-unit]").requestSubmit(); true');
  await waitFor('document.querySelectorAll("article.lw-unit").length === 1 && document.documentElement.dataset.requestInFlight !== "true"',
    'first unit saved');

  await evaluate('document.querySelector("[data-lw-action=toggle-add]").click(); true');
  await waitFor('document.querySelector("#lw-add-unit").open === true', 'second unit form opens');
  await fill('form[data-lw-form=add-unit]', {
    title: '第二单元 · 缩放点积',
    objective: '解释缩放的作用。',
    materials: '论文 scaled dot-product 小节',
    practice: '解释方差与 softmax 饱和。',
    success_criteria: '说明缩放与数值稳定的关系。',
  });
  await evaluate(`(() => {
    const form = document.querySelector('form[data-lw-form=add-unit]');
    form.querySelector('input[name=prerequisite]').checked = true;
    form.requestSubmit();
    return true;
  })()`);
  await waitFor('document.querySelectorAll("article.lw-unit").length === 2', 'second unit saved');
  const unitIds = await evaluate(`Array.from(document.querySelectorAll(
    'article.lw-unit button[data-lw-action=start]'
  )).map((button) => button.dataset.unit)`);
  ok('Two units and prerequisite are visible in the unified Learning page',
    unitIds.length === 2 && await evaluate('document.body.textContent.includes("前置：")'));

  await evaluate(`document.querySelector(
    'article.lw-unit button[data-lw-action=start][data-unit="${unitIds[0]}"]'
  ).click(); true`);
  await waitFor('!!document.querySelector("form[data-lw-form=evidence]")', 'study session opens');
  await fill('form[data-lw-form=evidence]', {
    answer: 'Query 决定要找什么，Key 决定可匹配的特征，Value 是汇总的信息。',
    notes: '下次补一个缩放前后的数值例子。',
  });
  await evaluate(`document.querySelector(
    'form[data-lw-form=evidence] input[value=UNDERSTOOD]'
  ).checked = true; true`);
  await capture('02_study_session.png');
  await evaluate(`(() => {
    const form = document.querySelector('form[data-lw-form=evidence]');
    form.requestSubmit();
    form.requestSubmit();
    return true;
  })()`);
  await waitFor('document.body.textContent.includes("本次会话已完成")', 'evidence saved');
  const liveProject = await (await fetch(
    `${server.base}/api/learning/projects/${encodeURIComponent(projectId)}`,
  )).json();
  ok('Double submit creates exactly one Evidence through the Cairn bridge',
    liveProject.data?.evidence?.length === 1);
  ok('Raw answer is retained and mastery remains UNDERSTOOD',
    liveProject.data?.evidence?.[0]?.raw_answer.includes('Query 决定要找什么')
      && liveProject.data?.evidence?.[0]?.mastery_effect === 'UNDERSTOOD');
  await evaluate('document.querySelector("[data-lw-action=back-project]").click(); true');
  await waitFor(`document.querySelector('.lw-head h2')?.textContent.includes('Cairn 学习融合验收')
    && document.querySelectorAll('article.lw-unit').length === 2
    && document.querySelectorAll('.lw-evidence').length >= 1`, 'project evidence visible');
  await capture('01_learning_projects.png');

  await evaluate('document.querySelector("[data-lh-surface=dialogue]").click(); true');
  await waitFor(`!!document.querySelector('#lh-surface-dialogue textarea[name=message]')
    && document.querySelector('#lh-surface-dialogue')?.dataset.busy !== 'true'`,
    'dialogue surface');
  await fill('form[data-ld-form=compile]', {
    message: '为什么 Attention 要除以 sqrt(d_k)?',
  });
  await evaluate(`(() => {
    const form = document.querySelector('form[data-ld-form=compile]');
    const project = form.elements.namedItem('project_id');
    project.value = ${JSON.stringify(projectId)};
    project.dispatchEvent(new Event('change', { bubbles: true }));
    const unit = form.elements.namedItem('unit_id');
    unit.value = ${JSON.stringify(unitIds[0])};
    form.requestSubmit();
    return true;
  })()`);
  await waitFor(`!!document.querySelector('.ld-interpretation')
    && document.querySelector('#lh-surface-dialogue')?.dataset.busy !== 'true'`,
  'compiled task visible');
  ok('Natural-language request is compiled to Tutor with real Learning context',
    await evaluate(`document.querySelector('.ld-interpretation')?.textContent.includes('Tutor')
      && document.querySelector('.ld-interpretation')?.textContent.includes('EXPLAIN_CONCEPT')
      && document.querySelector('.ld-interpretation')?.textContent.includes('uos:learning-project:')`));
  await evaluate(`(() => {
    const form = document.querySelector('form[data-ld-form=correct]');
    form.elements.namedItem('task_type').value = 'DERIVE_MATHEMATICS';
    form.elements.namedItem('target_topic').value = 'Attention 缩放推导';
    form.elements.namedItem('requested_depth').value = 'deep';
    form.requestSubmit();
    return true;
  })()`);
  await waitFor(`document.querySelector('.ld-interpretation h3')?.textContent.includes('DERIVE_MATHEMATICS')`,
    'task correction recompiles');
  ok('User correction updates the structured task and preserves the internal prompt visibility rule',
    await evaluate(`document.querySelector('.ld-interpretation')?.textContent.includes('deep')
      && !document.body.textContent.includes('内部执行提示词')`));
  await capture('04_learning_dialogue.png');

  await evaluate('document.querySelector("[data-lh-surface=map]").click(); true');
  await waitFor('document.querySelector("#lh-surface-map")?.classList.contains("active")', 'map surface');
  ok('Original Learning Area map remains available inside the unified page',
    await evaluate(`document.body.textContent.includes('知识树')
      && document.body.textContent.includes('学习路线')
      && document.body.textContent.includes('资料地图')`));

  await evaluate('document.querySelector("[data-lh-surface=course]").click(); true');
  await waitFor('!!document.querySelector("#ca-dry") && document.body.textContent.includes("课程资料与巩固")',
    'course assistance surface');
  ok('All Course Assistance controls remain inside the Learning area',
    await evaluate(`!!document.querySelector('#ca-run')
      && !!document.querySelector('#ca-week-run')
      && !!document.querySelector('#ca-search')
      && !!document.querySelector('#ca-latex-go')
      && document.body.textContent.includes('六项能力')`));
  ok('Course Assistance settings control is available on the unified page',
    await evaluate('!!document.querySelector("#lh-course-settings")'));
  await evaluate('document.querySelector("#lh-course-settings").click(); true');
  await waitFor(`document.querySelector('#fn-drawer')?.classList.contains('open')
    && document.querySelector('#fn-drawer-body')?.textContent.includes('课程资料放在哪')`,
  'course settings drawer opens');
  ok('Course directory and naming settings work through the unified page gear',
    await evaluate(`document.querySelector('#fn-drawer-body')?.textContent.includes('课程资料放在哪')
      && document.querySelector('#fn-drawer-body')?.textContent.includes('命名')`));
  await evaluate('document.querySelector("#fn-drawer-close").click(); true');
  await capture('03_course_assistance.png');

  await evaluate('switchTab("course-assist-view"); true');
  await waitFor('document.querySelector("[data-lh-surface=course]")?.classList.contains("active")',
    'legacy Course Assistance link redirects into unified page');
  ok('Legacy course-assist entry redirects into the unified Learning area', true);
  ok('No old standalone Course Assistance page was mounted',
    await evaluate('!document.querySelector("#view-course-assist-view")'));

  await stopServer(server);
  server = await startServer(PORT_TWO);
  await client.call('Page.navigate', { url: server.base + '/?classic=1' });
  await waitFor('typeof switchTab === "function"', 'restarted Cairn app');
  await sleep(800);
  await evaluate('switchTab("learning-hub"); true');
  await waitFor('!!document.querySelector("#lh-surface-dialogue .ld-root")', 'restarted Learning');
  const reopened = await (await fetch(
    `${server.base}/api/learning/projects/${encodeURIComponent(projectId)}`,
  )).json();
  ok('Project, two units, one session and Evidence survive Cairn restart',
    reopened.data?.units?.length === 2
      && reopened.data?.sessions?.length === 1
      && reopened.data?.evidence?.length === 1
      && reopened.data?.progress?.percent === 50);
  const interactions = await (await fetch(
    `${server.base}/api/learning/compiler/interactions?limit=5`,
  )).json();
  ok('Compiled task trace survives Cairn restart with original and corrected specification',
    interactions.data?.items?.[0]?.task_spec?.task_type === 'DERIVE_MATHEMATICS'
      && interactions.data?.items?.[0]?.original_user_message.includes('sqrt(d_k)'));
  ok('Cairn browser emitted no unhandled exceptions or CSP errors',
    runtimeErrors.length === 0 && cspErrors.length === 0,
    JSON.stringify({ runtimeErrors, cspErrors }));
}

try {
  await main();
} catch (error) {
  process.exitCode = 1;
  console.error(`learning-fusion-browser: ERROR ${error?.stack || error}`);
  console.error(serverLogs.join('').slice(-6000));
} finally {
  try { socket?.close(); } catch { /* ignore */ }
  try { if (browser && !browser.killed) browser.kill(); } catch { /* ignore */ }
  try { if (server?.child && !server.child.killed) server.child.kill(); } catch { /* ignore */ }
  writeFileSync(join(OUTPUT, 'browser-results.json'), JSON.stringify({
    task: 'POS-CAIRN-LEARNING-MERGE-P1-R1',
    generated_at: new Date().toISOString(),
    checks,
    runtime_errors: runtimeErrors,
    csp_errors: cspErrors,
    isolated_data: true,
  }, null, 2), 'utf8');
}
