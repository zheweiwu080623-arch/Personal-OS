// Capture the live simplified Learning UI without mutating Learning state.

import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

const BASE = process.env.G1D_LIVE_BASE || 'http://127.0.0.1:3210';
const OUTPUT = resolve(process.env.G1D_LIVE_OUT || 'outputs/POS-LC-LD-G1-D-COURSE-LIFECYCLE-UI-2026-11-20');
const CHROME = process.env.CHROME_PATH || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const PROFILE = join(tmpdir(), `cairn-g1d-live-${Date.now()}`);
mkdirSync(join(OUTPUT, 'screenshots'), { recursive: true });
mkdirSync(PROFILE, { recursive: true });

const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
let browser = null;
let socket = null;

try {
  const health = await fetch(`${BASE}/api/health`);
  if (!health.ok) throw new Error('Cairn is not healthy');
  browser = spawn(CHROME, [
    '--headless=new', '--disable-gpu', '--disable-background-networking',
    '--no-first-run', '--no-default-browser-check',
    '--remote-debugging-port=0', '--remote-debugging-address=127.0.0.1',
    `--user-data-dir=${PROFILE}`, '--window-size=1500,1100', 'about:blank',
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
  if (!debugPort) throw new Error('Chrome debug port unavailable');
  const targets = await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json();
  const target = targets.find((item) => item.type === 'page');
  socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((done, fail) => {
    socket.addEventListener('open', done, { once: true });
    socket.addEventListener('error', fail, { once: true });
  });

  let nextId = 1;
  const pending = new Map();
  socket.addEventListener('message', (event) => {
    const message = JSON.parse(String(event.data));
    if (!message.id || !pending.has(message.id)) return;
    const item = pending.get(message.id);
    pending.delete(message.id);
    if (message.error) item.reject(new Error(message.error.message));
    else item.resolve(message.result);
  });
  const call = (method, params = {}) => new Promise((done, fail) => {
    const id = nextId++;
    pending.set(id, { resolve: done, reject: fail });
    socket.send(JSON.stringify({ id, method, params }));
  });
  const evaluate = async (expression) => {
    const out = await call('Runtime.evaluate', {
      expression, awaitPromise: true, returnByValue: true, userGesture: true,
    });
    if (out.exceptionDetails) throw new Error(out.exceptionDetails.text || 'evaluation failed');
    return out.result?.value;
  };
  const waitFor = async (expression, label, timeout = 30000) => {
    const deadline = Date.now() + timeout;
    while (Date.now() < deadline) {
      try {
        if (await evaluate(expression)) return;
      } catch { /* loading */ }
      await sleep(150);
    }
    throw new Error(`timeout waiting for ${label}`);
  };
  const capture = async (name) => {
    await sleep(900);
    const shot = await call('Page.captureScreenshot', {
      format: 'png', fromSurface: true, captureBeyondViewport: false,
    });
    writeFileSync(join(OUTPUT, 'screenshots', name), Buffer.from(shot.data, 'base64'));
  };

  await call('Page.enable');
  await call('Runtime.enable');
  await call('Page.navigate', { url: `${BASE}/?classic=1` });
  await waitFor('typeof switchTab === "function"', 'Cairn');
  await sleep(700);
  if (await evaluate('!!document.querySelector("#ob-skipall")')) {
    await evaluate('document.querySelector("#ob-skipall").click(); true');
    await waitFor('!document.querySelector("#onboarding-gate")', 'onboarding skipped');
  }
  await waitFor('document.body.dataset.appReady === "1"', 'application boot');
  await evaluate('switchTab("learning-hub"); true');
  await waitFor('!!document.querySelector("#lh-surface-overview .lp-course-card")', 'Learning overview');
  await sleep(900);
  await capture('LIVE_01_learning_overview.png');

  await evaluate(`document.querySelector('[data-lh-quick-capture]').click(); true`);
  await waitFor('!!document.querySelector(".lq-dialog textarea[name=quick_text]")', 'Quick Capture');
  await evaluate(`(() => {
    const textarea = document.querySelector('.lq-dialog textarea[name=quick_text]');
    textarea.value = '今天学习 Attention 40 分钟，理解了 QK 点积，但是 Softmax 数值稳定性还有问题。';
    textarea.dispatchEvent(new Event('input', { bubbles: true }));
    return true;
  })()`);
  await waitFor(`document.querySelector('.lq-preview')?.textContent.includes('40 分钟')`, 'Quick Capture preview');
  await capture('LIVE_10_quick_capture.png');
  await evaluate(`document.querySelector('.lq-dialog [data-lq-action="close"]').click(); true`);

  await evaluate(`document.querySelector('[data-lh-surface="courses"]').click(); true`);
  await waitFor('!!document.querySelector("#lh-surface-courses .lp-course-grid")', 'My Courses');
  await capture('LIVE_02_my_courses.png');

  await evaluate(`document.querySelector('#lh-surface-courses [data-lp-action="add-course"]').click(); true`);
  await waitFor('!!document.querySelector("#lh-surface-courses textarea[name=identity]")', 'Add Course');
  await capture('LIVE_03_add_course.png');

  await evaluate(`(() => {
    const card = Array.from(document.querySelectorAll('#lh-surface-courses .lp-course-card'))
      .find((item) => item.textContent.includes('ENGR1010J'));
    card.querySelector('[data-lp-action=open]').click();
    return true;
  })()`);
  await waitFor('!!document.querySelector("#lh-surface-projects.active .lp-project-tabs")', 'Course detail');
  await capture('LIVE_04_course_detail.png');
  await evaluate(`document.querySelector('[data-lw-action="project-tab"][data-tab="plan"]').click(); true`);
  await waitFor('!!document.querySelector("#lh-surface-projects.active .lw-unit")', 'Course plan');
  await capture('LIVE_08_course_plan.png');

  await evaluate(`document.querySelector('[data-lh-surface="domains"]').click(); true`);
  await waitFor('!!document.querySelector("#lh-surface-domains .lp-domain-card")', 'Long-term domains');
  await capture('LIVE_05_long_term_learning.png');

  await evaluate(`document.querySelector('[data-lh-surface="handbooks"]').click(); true`);
  await waitFor('!!document.querySelector("#lh-surface-handbooks .lp-page")', 'Handbook library');
  await capture('LIVE_06_handbooks.png');
  if (await evaluate('!!document.querySelector("#lh-surface-handbooks .lp-handbook-card")')) {
    await evaluate(`document.querySelector('#lh-surface-handbooks .lp-handbook-card').click(); true`);
    await waitFor('!!document.querySelector("#lh-surface-handbooks .lp-markdown .katex")', 'Rendered handbook');
    await evaluate(`document.querySelector('#lh-surface-handbooks .lp-markdown .katex').scrollIntoView({ block: 'center' }); true`);
    await capture('LIVE_09_handbook_reader.png');
  }

  await evaluate(`document.querySelector('[data-lh-surface="assessment"]').click(); true`);
  await waitFor('!!document.querySelector("#lh-surface-assessment .lp-assessment-banner")', 'Assessment');
  await capture('LIVE_07_assessment.png');
} finally {
  try { socket?.close(); } catch { /* closed */ }
  try { browser?.kill(); } catch { /* exited */ }
}
