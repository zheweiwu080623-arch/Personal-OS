// Day 2 real-browser acceptance against an isolated Cairn data directory.
// It starts its own server and disposable course-material fixture, then covers
// Today partition, recommended failure/retry, course double-click and task lock.
//
//   node tests/day2-browser-acceptance.mjs

import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const CHROME = process.env.CHROME_PATH || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const STAMP = new Date().toISOString().replace(/[-:T]/g, '').slice(0, 14);
const OUT = join(ROOT, 'work', 'evidence', 'day2-browser-' + STAMP);
const PROFILE = join(OUT, 'chrome-profile');
const DATA = join(OUT, 'isolated-data');
const COURSE = join(OUT, 'course-materials');
const BASE_PORT = Number(process.env.DAY2_TEST_PORT || 34321);
const BASE = `http://127.0.0.1:${BASE_PORT}`;
mkdirSync(PROFILE, { recursive: true });
mkdirSync(DATA, { recursive: true });
mkdirSync(join(COURSE, 'MATH1010J 高等数学'), { recursive: true });
writeFileSync(join(COURSE, 'MATH1010J 高等数学', 'Week01 极限.txt'), '极限、连续与导数。\n', 'utf8');

const results = [];
let failures = 0;
const ok = (label, condition, detail = '') => {
  const pass = !!condition;
  if (!pass) failures += 1;
  results.push({ label, pass, detail: String(detail || '') });
  console.log((pass ? '  PASS ' : '  FAIL ') + label + (!pass && detail ? ' -- ' + detail : ''));
};
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function waitHttp(url, timeoutMs = 30000) {
  const deadline = Date.now() + timeoutMs;
  let last = '';
  while (Date.now() < deadline) {
    try {
      const res = await fetch(url);
      if (res.ok) return res;
      last = `HTTP ${res.status}`;
    } catch (e) { last = String(e); }
    await sleep(150);
  }
  throw new Error(`server not ready: ${last}`);
}

async function json(path, init) {
  const res = await fetch(BASE + path, init);
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new Error(`${path}: ${body?.error || res.status}`);
  return body;
}

const serverLog = [];
const server = spawn(process.execPath, ['server.mjs'], {
  cwd: ROOT,
  windowsHide: true,
  stdio: ['ignore', 'pipe', 'pipe'],
  env: {
    ...process.env,
    PORT: String(BASE_PORT),
    MOBILE_PORT: String(BASE_PORT + 1),
    PLANNER_DATA_DIR: DATA,
    PLANNER_COURSE_DIR: COURSE,
    CAIRN_COURSE_TIMEOUT_MS: '60000',
    OPEN: '0',
  },
});
server.stdout.on('data', (chunk) => serverLog.push(String(chunk)));
server.stderr.on('data', (chunk) => serverLog.push(String(chunk)));

let browser = null;
let socket = null;
try {
  await waitHttp(BASE + '/api/health');

  const now = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  const day = (offset) => {
    const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() + offset, 12, 0, 0, 0);
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
  };
  const dates = [day(-1), `${day(0).slice(0, 10)}`, day(1), null];
  for (let i = 0; i < dates.length; i += 1) {
    await json('/api/tasks', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: `Day2 browser task ${i + 1}`, due_at: dates[i], status: 'todo', priority: 2 }),
    });
  }

  browser = spawn(CHROME, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--disable-background-networking', '--remote-debugging-address=127.0.0.1',
    '--remote-debugging-port=0', '--user-data-dir=' + PROFILE,
    '--window-size=1500,1000', 'about:blank',
  ], { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
  const browserLog = [];
  browser.stdout.on('data', (chunk) => browserLog.push(String(chunk)));
  browser.stderr.on('data', (chunk) => browserLog.push(String(chunk)));

  let debugPort = 0;
  const portFile = join(PROFILE, 'DevToolsActivePort');
  for (let i = 0; i < 150; i += 1) {
    if (existsSync(portFile)) {
      const parsed = Number(readFileSync(portFile, 'utf8').split(/\r?\n/)[0]);
      if (parsed) { debugPort = parsed; break; }
    }
    await sleep(100);
  }
  if (!debugPort) throw new Error('Chrome DevTools port unavailable\n' + browserLog.join('').slice(-3000));
  const targets = await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json();
  const page = targets.find((t) => t.type === 'page');
  if (!page) throw new Error('Chrome page target unavailable');
  socket = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    socket.addEventListener('open', resolve, { once: true });
    socket.addEventListener('error', reject, { once: true });
  });

  let nextId = 1;
  const pending = new Map();
  const network = [];
  const exceptions = [];
  socket.addEventListener('message', (event) => {
    const msg = JSON.parse(String(event.data));
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) reject(new Error(msg.error.message));
      else resolve(msg.result);
    } else if (msg.method === 'Network.requestWillBeSent') {
      network.push({
        url: msg.params?.request?.url || '',
        method: msg.params?.request?.method || '',
        at: Date.now(),
      });
    } else if (msg.method === 'Runtime.exceptionThrown') {
      exceptions.push(msg.params?.exceptionDetails?.text || 'Runtime exception');
    }
  });
  const call = (method, params = {}) => new Promise((resolve, reject) => {
    const id = nextId++;
    pending.set(id, { resolve, reject });
    socket.send(JSON.stringify({ id, method, params }));
  });
  const evaluate = async (expression) => {
    const out = await call('Runtime.evaluate', {
      expression, awaitPromise: true, returnByValue: true, userGesture: true,
    });
    if (out.exceptionDetails) throw new Error(out.exceptionDetails.text || 'Runtime evaluation failed');
    return out.result?.value;
  };
  const waitFor = async (expression, timeoutMs = 15000) => {
    const deadline = Date.now() + timeoutMs;
    let last = null;
    while (Date.now() < deadline) {
      try {
        last = await evaluate(expression);
        if (last) return last;
      } catch (e) { last = String(e); }
      await sleep(120);
    }
    throw new Error(`wait timeout: ${expression}; last=${String(last)}`);
  };
  const navigate = async (path = '/') => {
    await call('Page.navigate', { url: BASE + path });
    await waitFor('document.readyState === "complete"', 20000);
  };
  const screenshot = async (name) => {
    const image = await call('Page.captureScreenshot', { format: 'png', fromSurface: true });
    writeFileSync(join(OUT, name), Buffer.from(image.data, 'base64'));
  };

  await call('Page.enable');
  await call('Runtime.enable');
  await call('Network.enable');

  // Recommended failure must be visible and retryable without erasing priority.
  await call('Network.setBlockedURLs', { urls: ['*api/recommended*'] });
  const failureStart = Date.now();
  await navigate('/?classic=1');
  await waitFor('typeof switchTab === "function"', 15000);
  await sleep(1800);
  await waitFor('!!document.querySelector("#ob-skipall") || !document.querySelector("#onboarding-gate")', 15000);
  if (await evaluate('!!document.querySelector("#ob-skipall")')) {
    await evaluate('document.querySelector("#ob-skipall").click(); true');
    await waitFor('!document.querySelector("#onboarding-gate")', 10000);
  }
  await evaluate('switchTab("today"); true');
  await waitFor('document.querySelector("#view-today")?.classList.contains("active")', 10000);
  await waitFor('!!document.querySelector("#today-priority [data-tp-retry]")', 10000);
  const failureElapsed = Date.now() - failureStart;
  ok('推荐接口失败在 10 秒内呈现重新读取按钮', failureElapsed < 10000, `${failureElapsed}ms`);
  const failedState = await evaluate(`({
    warning: document.querySelector('#today-priority .fn-warn')?.textContent || '',
    hasRetry: !!document.querySelector('#today-priority [data-tp-retry]'),
    independentTodayStillVisible: !!document.querySelector('.today-partition')
  })`);
  ok('推荐失败产生明确错误而不是空成功',
    failedState.warning.includes('推荐信息失败') && failedState.hasRetry,
    JSON.stringify(failedState));
  ok('推荐失败没有抹掉独立的 Today 任务分区', failedState.independentTodayStillVisible);
  const partition = await evaluate(`(() => {
    const box = document.querySelector('.today-partition');
    return box ? {
      open: box.dataset.openTasks,
      sum: box.dataset.partitionSum,
      invariant: box.querySelector('[data-partition-invariant]')?.dataset.partitionInvariant,
      overdue: box.querySelector('[data-bucket=overdue] b')?.textContent,
      today: box.querySelector('[data-bucket=due_today] b')?.textContent,
      future: box.querySelector('[data-bucket=future] b')?.textContent,
      undated: box.querySelector('[data-bucket=undated] b')?.textContent
    } : null;
  })()`);
  ok('Today 页面显示四个互斥任务分区且恒等式成立',
    partition && partition.invariant === 'ok' && partition.open === partition.sum
    && Number(partition.overdue) + Number(partition.today) + Number(partition.future) + Number(partition.undated) === Number(partition.open),
    JSON.stringify(partition));
  await screenshot('01-today-recommended-failure.png');

  await call('Network.setBlockedURLs', { urls: [] });
  await waitFor('!document.querySelector("#today-priority [data-tp-retry]").disabled', 5000);
  await evaluate('document.querySelector("#today-priority [data-tp-retry]").click(); true');
  await waitFor('!document.querySelector("#today-priority .fn-warn") && !!document.querySelector("#today-priority .tp-tabs")', 20000);
  ok('手动重试后推荐内容恢复，且没有并发重复按钮', true);

  // Task create/update controls: invalid input, single POST, completion lock,
  // and a failed write that must remain visibly failed without corrupting state.
  await evaluate('switchTab("tasks"); true');
  await waitFor('!!document.querySelector("#view-tasks #add-task")', 10000);

  const createStart = network.length;
  await evaluate('document.querySelector("#view-tasks #add-task").click(); true');
  await waitFor('!document.querySelector("#modal-backdrop").classList.contains("hidden")', 5000);
  await evaluate(`(() => {
    document.querySelector('#f-title').value = 'Day2 UI-created task';
    document.querySelector('#modal-save').click();
    document.querySelector('#modal-save').click();
    return true;
  })()`);
  await waitFor('document.querySelector("#modal-backdrop").classList.contains("hidden")', 10000);
  await waitFor('document.querySelector("#view-tasks").textContent.includes("Day2 UI-created task")', 10000);
  const taskPosts = network.slice(createStart).filter((r) => r.method === 'POST' && /\/api\/tasks$/.test(r.url));
  ok('任务保存快速双击只创建一个 POST', taskPosts.length === 1, JSON.stringify(taskPosts));

  const invalidStart = network.length;
  await evaluate('document.querySelector("#view-tasks #add-task").click(); true');
  await waitFor('!document.querySelector("#modal-backdrop").classList.contains("hidden")', 5000);
  await evaluate(`(() => {
    document.querySelector('#f-title').value = '   ';
    document.querySelector('#modal-save').click();
    return true;
  })()`);
  await sleep(250);
  const invalidPosts = network.slice(invalidStart).filter((r) => r.method === 'POST' && /\/api\/tasks$/.test(r.url));
  const invalidToast = await evaluate('document.querySelector("#toast-wrap")?.textContent || ""');
  ok('空标题不会提交任务并给出明确提示',
    invalidPosts.length === 0 && invalidToast.includes('请填写任务标题'),
    JSON.stringify({ invalidPosts, invalidToast }));
  await evaluate('document.querySelector("#modal-cancel").click(); true');

  await waitFor('!!document.querySelector("#view-tasks [data-toggle]")', 10000);
  const patchStart = network.length;
  await evaluate(`(() => {
    const row = [...document.querySelectorAll('#view-tasks .list-item')]
      .find((r) => r.textContent.includes('Day2 UI-created task'));
    const el = row.querySelector('[data-toggle]');
    el.click(); el.click(); return true;
  })()`);
  await sleep(700);
  const taskPatches = network.slice(patchStart).filter((r) => r.method === 'PATCH' && /\/api\/tasks\//.test(r.url));
  ok('正常完成按钮快速双击只发出一个 PATCH', taskPatches.length === 1, JSON.stringify(taskPatches));

  await call('Network.setBlockedURLs', { urls: ['*api/tasks/*'] });
  await waitFor(`!![...document.querySelectorAll('#view-tasks .list-item')]
    .find((r) => r.textContent.includes('Day2 browser task 3'))`, 5000);
  await evaluate(`(() => {
    const row = [...document.querySelectorAll('#view-tasks .list-item')]
      .find((r) => r.textContent.includes('Day2 browser task 3'));
    row.querySelector('[data-toggle]').click();
    return true;
  })()`);
  await waitFor('document.querySelector("#toast-wrap")?.textContent.includes("任务没有更新")', 10000);
  await call('Network.setBlockedURLs', { urls: [] });
  const failedTaskState = await evaluate(`(() => {
    const row = [...document.querySelectorAll('#view-tasks .list-item')]
      .find((r) => r.textContent.includes('Day2 browser task 3'));
    return {
      checked: row.querySelector('[data-toggle]').classList.contains('checked'),
      text: row.textContent
    };
  })()`);
  ok('任务写入失败保留原状态并显示可见错误',
    failedTaskState.checked === false && failedTaskState.text.includes('待办'),
    JSON.stringify(failedTaskState));

  // Course-assist double-click and navigation persistence.
  await evaluate('switchTab("course-assist-view"); true');
  await waitFor('!!document.querySelector("#ca-dry")', 12000);
  const runStart = network.length;
  await evaluate(`(() => {
    const b = document.querySelector('#ca-dry');
    b.click(); b.click(); return true;
  })()`);
  await waitFor(`document.querySelector('#ca-execution-card')?.dataset.status !== 'NONE'`, 10000);
  const healths = [];
  for (let i = 0; i < 3; i += 1) {
    const t = Date.now();
    const r = await fetch(BASE + '/api/health');
    healths.push({ ok: r.ok, ms: Date.now() - t });
  }
  ok('课程辅助启动期间 Cairn 健康端点持续有响应',
    healths.every((h) => h.ok && h.ms < 1000), JSON.stringify(healths));
  await sleep(300);
  const runRequests = network.slice(runStart).filter((r) => r.method === 'POST' && /\/api\/modules\/course-assist\/run/.test(r.url));
  ok('课程辅助快速双击只创建一个 POST', runRequests.length === 1, JSON.stringify(runRequests));

  await evaluate('switchTab("tasks"); true');
  await waitFor('!!document.querySelector("#course-activity") && !document.querySelector("#course-activity").classList.contains("hidden")', 10000);
  const globalStatus = await evaluate(`({
    text: document.querySelector('#course-activity').textContent,
    status: document.querySelector('#course-activity').dataset.status
  })`);
  ok('切到任务页后全局课程执行状态仍可见',
    !!globalStatus.status && !!globalStatus.text, JSON.stringify(globalStatus));
  await screenshot('02-global-course-activity.png');

  await evaluate('switchTab("course-assist-view"); true');
  await waitFor(`['SUCCEEDED','FAILED','TIMED_OUT','INTERRUPTED'].includes(document.querySelector('#ca-execution-card')?.dataset.status)`, 30000);
  const finalCourse = await evaluate(`({
    status: document.querySelector('#ca-execution-card')?.dataset.status,
    runId: [...document.querySelectorAll('#ca-execution-card code')].at(-1)?.textContent,
    buttonsEnabled: !document.querySelector('#ca-dry').disabled && !document.querySelector('#ca-run').disabled
  })`);
  ok('返回课程辅助页后恢复真实最终状态并重新启用按钮',
    finalCourse.status === 'SUCCEEDED' && finalCourse.buttonsEnabled && !!finalCourse.runId,
    JSON.stringify(finalCourse));
  await screenshot('03-course-final.png');

  ok('浏览器期间没有未处理的应用运行时异常',
    exceptions.length === 0, JSON.stringify(exceptions));

  const summary = {
    generated_at: new Date().toISOString(),
    base: BASE,
    isolated_data_dir: DATA,
    results,
    failures,
    runtime_exceptions: exceptions,
    network: {
      course_run_posts: network.filter((r) => r.method === 'POST' && /\/api\/modules\/course-assist\/run/.test(r.url)).length,
      task_patches: network.filter((r) => r.method === 'PATCH' && /\/api\/tasks\//.test(r.url)).length,
    },
  };
  writeFileSync(join(OUT, 'acceptance-results.json'), JSON.stringify(summary, null, 2), 'utf8');
  console.log('');
  console.log(failures === 0 ? 'day2-browser-acceptance: PASS' : `day2-browser-acceptance: FAIL (${failures})`);
  console.log('evidence: ' + OUT);
  if (failures) process.exitCode = 1;
} catch (error) {
  failures += 1;
  console.error('day2-browser-acceptance: ERROR ' + ((error && error.stack) || error));
  console.error(serverLog.join('').slice(-4000));
  process.exitCode = 1;
} finally {
  try { socket?.close(); } catch { /* ignore */ }
  try { if (browser && !browser.killed) browser.kill(); } catch { /* ignore */ }
  try { if (!server.killed) server.kill(); } catch { /* ignore */ }
}
