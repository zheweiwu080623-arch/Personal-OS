// Real Chrome end-to-end proof for the G1-A Learning Workspace.
// It uses a disposable local JSON store, never the user's personal data.

import { spawn } from 'node:child_process';
import {
  existsSync,
  mkdirSync,
  readFileSync,
  writeFileSync,
} from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const PYTHON = process.env.UNIVERSITY_OS_PYTHON || 'python';
const CHROME = process.env.CHROME_PATH
  || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const OUTPUT = process.env.LEARNING_E2E_OUT
  ? resolve(process.env.LEARNING_E2E_OUT)
  : join(ROOT, '..', 'outputs', 'POS-LC-LD-G1-A-LEARNING-WORKSPACE-MVP');
const SCRATCH = join(ROOT, '.scratch', `g1a-browser-${Date.now()}`);
const DATA = join(SCRATCH, 'data');
const PROFILE = join(SCRATCH, 'chrome-profile');
const PORT_ONE = Number(process.env.LEARNING_E2E_PORT || 38961);
const PORT_TWO = PORT_ONE + 7;

mkdirSync(join(OUTPUT, 'screenshots'), { recursive: true });
mkdirSync(DATA, { recursive: true });
mkdirSync(PROFILE, { recursive: true });

const checks = [];
const browserErrors = [];
const serverLog = [];
let server = null;
let browser = null;
let socket = null;

function ok(label, condition, detail = '') {
  const pass = Boolean(condition);
  checks.push({ label, pass, detail: String(detail || '') });
  console.log(`${pass ? 'PASS' : 'FAIL'} ${label}${!pass && detail ? ` -- ${detail}` : ''}`);
  if (!pass) process.exitCode = 1;
}

const sleep = (ms) => new Promise((resolvePromise) => {
  setTimeout(resolvePromise, ms);
});

async function waitHttp(url, timeoutMs = 20000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(url);
      if (response.ok) return;
    } catch {
      // Server is still starting.
    }
    await sleep(120);
  }
  throw new Error(`server did not start: ${url}`);
}

async function startServer(port) {
  const child = spawn(PYTHON, [
    '-X', 'utf8', 'run.py', 'learning', 'serve',
    '--data-dir', DATA,
    '--port', String(port),
    '--no-open',
  ], {
    cwd: ROOT,
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  child.stdout.on('data', (chunk) => serverLog.push(String(chunk)));
  child.stderr.on('data', (chunk) => serverLog.push(String(chunk)));
  await waitHttp(`http://127.0.0.1:${port}/api/learning/health`);
  return { child, base: `http://127.0.0.1:${port}` };
}

async function stopServer(instance) {
  if (!instance?.child || instance.child.killed) return;
  const exited = new Promise((resolvePromise) => {
    instance.child.once('exit', resolvePromise);
  });
  instance.child.kill();
  await Promise.race([
    exited,
    sleep(5000).then(() => {
      throw new Error('Learning server did not stop within 5 seconds');
    }),
  ]);
}

async function launchBrowser() {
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
  ], {
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  const browserLog = [];
  child.stdout.on('data', (chunk) => browserLog.push(String(chunk)));
  child.stderr.on('data', (chunk) => browserLog.push(String(chunk)));
  const portFile = join(PROFILE, 'DevToolsActivePort');
  let debugPort = 0;
  for (let attempt = 0; attempt < 160; attempt += 1) {
    if (existsSync(portFile)) {
      try {
        debugPort = Number(readFileSync(portFile, 'utf8').split(/\r?\n/)[0]) || 0;
        if (debugPort) break;
      } catch {
        // Chrome may still be writing DevToolsActivePort.
      }
    }
    await sleep(100);
  }
  if (!debugPort) {
    throw new Error(`Chrome DevTools unavailable\n${browserLog.join('').slice(-3000)}`);
  }
  const targets = await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json();
  const target = targets.find((item) => item.type === 'page');
  if (!target) throw new Error('Chrome page target unavailable');
  return { child, target, browserLog };
}

function cdpClient(webSocketUrl) {
  const ws = new WebSocket(webSocketUrl);
  const pending = new Map();
  let nextId = 1;
  ws.addEventListener('message', (event) => {
    const message = JSON.parse(String(event.data));
    if (message.id && pending.has(message.id)) {
      const { resolvePromise, rejectPromise } = pending.get(message.id);
      pending.delete(message.id);
      if (message.error) rejectPromise(new Error(message.error.message));
      else resolvePromise(message.result);
      return;
    }
    if (message.method === 'Runtime.exceptionThrown') {
      browserErrors.push(message.params?.exceptionDetails?.text || 'Runtime exception');
    }
    if (message.method === 'Log.entryAdded'
        && ['error', 'warning'].includes(message.params?.entry?.level)) {
      browserErrors.push(`${message.params.entry.level}: ${message.params.entry.text}`);
    }
  });
  const opened = new Promise((resolvePromise, rejectPromise) => {
    ws.addEventListener('open', resolvePromise, { once: true });
    ws.addEventListener('error', rejectPromise, { once: true });
  });
  const call = (method, params = {}) => new Promise((resolvePromise, rejectPromise) => {
    const id = nextId;
    nextId += 1;
    pending.set(id, { resolvePromise, rejectPromise });
    ws.send(JSON.stringify({ id, method, params }));
  });
  return { ws, opened, call };
}

async function main() {
  let running = await startServer(PORT_ONE);
  server = running;
  const launched = await launchBrowser();
  browser = launched.child;
  const client = cdpClient(launched.target.webSocketDebuggerUrl);
  socket = client.ws;
  await client.opened;
  await client.call('Page.enable');
  await client.call('Runtime.enable');
  await client.call('Log.enable');

  const evaluate = async (expression) => {
    const result = await client.call('Runtime.evaluate', {
      expression,
      awaitPromise: true,
      returnByValue: true,
      userGesture: true,
    });
    if (result.exceptionDetails) {
      throw new Error(result.exceptionDetails.text || 'browser evaluation failed');
    }
    return result.result?.value;
  };
  const waitFor = async (expression, label, timeoutMs = 15000) => {
    const deadline = Date.now() + timeoutMs;
    let lastValue;
    while (Date.now() < deadline) {
      try {
        lastValue = await evaluate(expression);
        if (lastValue) return lastValue;
      } catch (error) {
        lastValue = String(error);
      }
      await sleep(120);
    }
    throw new Error(`wait timeout: ${label}; last=${String(lastValue)}`);
  };
  const fillForm = async (selector, values) => {
    const encodedSelector = JSON.stringify(selector);
    const encodedValues = JSON.stringify(values);
    await evaluate(`(() => {
      const form = document.querySelector(${encodedSelector});
      if (!form) throw new Error('form not found: ' + ${encodedSelector});
      const values = ${encodedValues};
      for (const [name, value] of Object.entries(values)) {
        const field = form.elements.namedItem(name);
        if (!field) throw new Error('field not found: ' + name);
        field.value = value;
        field.dispatchEvent(new Event('input', { bubbles: true }));
        field.dispatchEvent(new Event('change', { bubbles: true }));
      }
      return true;
    })()`);
  };
  const capture = async (filename) => {
    await evaluate('window.scrollTo(0, 0); true');
    await sleep(120);
    const shot = await client.call('Page.captureScreenshot', {
      format: 'png',
      fromSurface: true,
      captureBeyondViewport: false,
    });
    writeFileSync(join(OUTPUT, 'screenshots', filename), Buffer.from(shot.data, 'base64'));
  };

  await client.call('Page.navigate', { url: `${running.base}/` });
  await waitFor(
    '!!document.querySelector("#app") && !!document.querySelector("[data-action=toggle-create-project]")',
    'Learning Home loaded',
  );
  ok('Learning Home opens from the real local application', true);

  await evaluate(
    'document.querySelector("[data-action=toggle-create-project]").click(); true',
  );
  await waitFor(
    '!document.querySelector("#create-project-panel").classList.contains("hidden")',
    'create-project form opens',
  );
  await fillForm('form[data-form=create-project]', {
    title: 'Transformer 注意力机制 · 真实学习切片',
    objective: '能够从 Q、K、V 与缩放点积逐步解释注意力分数。',
    motivation: '为后续阅读论文和复现实验建立可检验的理解。',
    resource_refs: 'Attention Is All You Need\n本地课堂笔记引用',
    status: 'ACTIVE',
  });
  await evaluate('document.querySelector("form[data-form=create-project]").requestSubmit(); true');
  await waitFor(
    'location.hash.startsWith("#project/") && document.querySelector(".project-header h1")?.textContent.includes("Transformer")',
    'project created and opened',
  );
  const projectId = await evaluate('decodeURIComponent(location.hash.split("/")[1])');
  ok('Project creation persists through the real HTTP API', Boolean(projectId), projectId);

  await fillForm('form[data-form=add-unit]', {
    title: '第一单元 · 分解 Q、K、V',
    objective: '说明 Query、Key、Value 各自承担的计算角色。',
    materials: 'Attention Is All You Need · Section 3.2\n课堂推导草稿',
    practice: '不用公式，先用自己的话解释三个矩阵。',
    success_criteria: '写出包含 Q/K/V 角色和一次点积过程的解释。',
  });
  await evaluate('document.querySelector("form[data-form=add-unit]").requestSubmit(); true');
  await waitFor(
    'document.querySelectorAll("article.unit-card").length === 1',
    'first unit added',
  );

  await evaluate('document.querySelector("[data-action=toggle-add-unit]").click(); true');
  await waitFor(
    'document.querySelector("#add-unit-panel").open === true',
    'second-unit form opens',
  );
  await fillForm('form[data-form=add-unit]', {
    title: '第二单元 · 解释缩放点积',
    objective: '解释为什么注意力分数需要缩放。',
    materials: '论文中的 scaled dot-product attention 小节',
    practice: '写出缩放前后的数值稳定性和梯度影响。',
    success_criteria: '解释中同时包含方差、softmax 与梯度。',
  });
  await evaluate(`(() => {
    const form = document.querySelector('form[data-form=add-unit]');
    const checkbox = form.querySelector('input[name=prerequisite]');
    if (!checkbox) throw new Error('prerequisite checkbox missing');
    checkbox.checked = true;
    form.requestSubmit();
    return true;
  })()`);
  await waitFor(
    'document.querySelectorAll("article.unit-card").length === 2',
    'second unit with prerequisite added',
  );
  const unitIds = await evaluate(`Array.from(
    document.querySelectorAll('article.unit-card button[data-action=start-unit][data-unit-id]')
  ).map((button) => button.dataset.unitId)`);
  const [unitOne, unitTwo] = unitIds;
  ok('Two units and a prerequisite relationship are visible',
    Boolean(unitOne) && Boolean(unitTwo)
      && await evaluate('document.body.textContent.includes("前置：")'));

  await evaluate(`document.querySelector(
    'button[data-action="toggle-unit-editor"][data-unit-id="${unitOne}"]'
  ).click(); true`);
  await fillForm(`form[data-form=edit-unit][data-unit-id="${unitOne}"]`, {
    objective: '编辑后：能够从 token 表示一路解释到注意力权重。',
  });
  await evaluate(`document.querySelector(
    'form[data-form="edit-unit"][data-unit-id="${unitOne}"]'
  ).requestSubmit(); true`);
  await waitFor(
    'document.body.textContent.includes("编辑后：能够从 token 表示一路解释到注意力权重") && document.documentElement.dataset.requestInFlight !== "true"',
    'unit edit persists',
  );
  ok('Unit edit button performs a real update', true);

  await evaluate(`document.querySelector(
    'button[data-action="move-unit"][data-unit-id="${unitTwo}"][data-direction="up"]'
  ).click(); true`);
  await waitFor(
    `document.querySelectorAll('article.unit-card h3')[0]?.textContent.includes('第二单元')
      && document.documentElement.dataset.requestInFlight !== 'true'`,
    'unit reorder persists',
  );
  ok('Path reorder button performs and persists a real update', true);
  await capture('01_project_detail.png');

  await evaluate(`document.querySelector(
    'article.unit-card button[data-action="start-unit"][data-unit-id="${unitOne}"]'
  ).click(); true`);
  await waitFor(
    'location.hash.startsWith("#study/") && !!document.querySelector("form[data-form=save-evidence]")',
    'study session starts',
  );
  await fillForm('form[data-form=save-evidence]', {
    answer: 'Query 表示当前 token 要寻找什么，Key 表示其他 token 可被匹配的特征，Value 是被加权汇总的信息。缩放点积降低分数方差，避免 softmax 进入饱和区。',
    notes: '还想补做一次数值例子：比较除以 sqrt(d_k) 前后的 softmax。',
  });
  await evaluate(`(() => {
    const input = document.querySelector('input[name=self_assessment][value=UNDERSTOOD]');
    input.checked = true;
    return true;
  })()`);
  await capture('02_study_workspace.png');
  ok('Study Workspace exposes objective, materials, practice and criteria',
    await evaluate(`document.body.textContent.includes('课程资料引用')
      && document.body.textContent.includes('本单元练习')
      && document.body.textContent.includes('完成证据标准')`));

  await evaluate(`(() => {
    const form = document.querySelector('form[data-form="save-evidence"]');
    form.requestSubmit();
    form.requestSubmit();
    return true;
  })()`);
  await waitFor(
    'document.body.textContent.includes("本次学习已经留下记录")',
    'evidence saved and session completed',
  );
  const liveProject = await (await fetch(
    `${running.base}/api/learning/projects/${encodeURIComponent(projectId)}`,
  )).json();
  ok('Double submit creates exactly one Evidence',
    liveProject.data.evidence.length === 1,
    String(liveProject.data.evidence.length));
  ok('Raw answer is preserved and mastery stays at UNDERSTOOD',
    liveProject.data.evidence[0].raw_answer.includes('Query 表示当前 token')
      && liveProject.data.evidence[0].mastery_effect === 'UNDERSTOOD');

  await evaluate('document.querySelector("#home-button").click(); true');
  await waitFor(
    'location.hash === "#home" && document.body.textContent.includes("Transformer 注意力机制")',
    'return to Learning Home',
  );
  ok('Learning Home shows actual evidence progress',
    await evaluate('document.body.textContent.includes("1 / 2")'));
  await capture('03_learning_home.png');

  const themeBefore = await evaluate('document.documentElement.dataset.theme');
  await evaluate('document.querySelector("#theme-toggle").click(); true');
  const themeAfter = await evaluate('document.documentElement.dataset.theme');
  ok('Theme toggle changes a persistent UI token',
    themeBefore !== themeAfter
      && await evaluate('localStorage.getItem("uos-learning-theme") === document.documentElement.dataset.theme'));
  await evaluate('document.querySelector("#theme-toggle").click(); true');

  await stopServer(running);
  running = await startServer(PORT_TWO);
  server = running;
  await client.call('Page.navigate', {
    url: `${running.base}/#project/${encodeURIComponent(projectId)}`,
  });
  await waitFor(
    '!!document.querySelector(".project-header") && document.body.textContent.includes("Transformer 注意力机制")',
    'project reopened after server restart',
  );
  const reopenedProject = await (await fetch(
    `${running.base}/api/learning/projects/${encodeURIComponent(projectId)}`,
  )).json();
  ok('Project, two units, session and Evidence survive a server restart',
    reopenedProject.data.units.length === 2
      && reopenedProject.data.sessions.length === 1
      && reopenedProject.data.evidence.length === 1
      && reopenedProject.data.progress.percent === 50);
  ok('Reopened project visibly contains the saved Evidence',
    await evaluate('document.body.textContent.includes("Query 表示当前 token")'));

  await evaluate(`document.querySelector(
    'button[data-action="project-status"][data-status="PAUSED"]'
  ).click(); true`);
  await waitFor(
    'document.querySelector(".project-header .pill.PAUSED")?.textContent.includes("PAUSED")',
    'project pauses',
  );
  await evaluate(`document.querySelector(
    'button[data-action="project-status"][data-status="ACTIVE"]'
  ).click(); true`);
  await waitFor(
    'document.querySelector(".project-header .pill.ACTIVE")?.textContent.includes("ACTIVE")',
    'project resumes',
  );
  ok('Pause and resume controls persist through supported transitions', true);

  ok('Browser emitted no unhandled exceptions or CSP errors',
    browserErrors.length === 0,
    JSON.stringify(browserErrors));
}

try {
  await main();
} catch (error) {
  process.exitCode = 1;
  console.error(`learning-workspace-browser: ERROR ${error?.stack || error}`);
  console.error(serverLog.join('').slice(-5000));
} finally {
  try { socket?.close(); } catch { /* ignore */ }
  try { if (browser && !browser.killed) browser.kill(); } catch { /* ignore */ }
  try { if (server?.child && !server.child.killed) server.child.kill(); } catch { /* ignore */ }
  writeFileSync(
    join(OUTPUT, 'browser-e2e-results.json'),
    JSON.stringify({
      task: 'POS-LC-LD-G1-A',
      generated_at: new Date().toISOString(),
      checks,
      browser_errors: browserErrors,
      server_log: serverLog.join(''),
      data_dir_isolated: true,
    }, null, 2),
    'utf8',
  );
}
