// Render an already-generated real-model G1-B proposal without invoking a model.

import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const CAIRN_DATA = resolve(process.env.G1B_RENDER_CAIRN_DATA || '');
const UOS_DATA = resolve(process.env.G1B_RENDER_UOS_DATA || '');
const OUTPUT = resolve(process.env.G1B_RENDER_OUT || join(ROOT, '..', 'outputs'));
const CHROME = process.env.CHROME_PATH || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const PORT = Number(process.env.G1B_RENDER_PORT || 34491);
const PROFILE = join(CAIRN_DATA, `render-profile-${Date.now()}`);
if (!CAIRN_DATA || !UOS_DATA) throw new Error('G1B_RENDER_CAIRN_DATA and G1B_RENDER_UOS_DATA are required');
mkdirSync(join(OUTPUT, 'screenshots'), { recursive: true });
mkdirSync(PROFILE, { recursive: true });

const server = spawn(process.execPath, ['server.mjs'], {
  cwd: ROOT,
  windowsHide: true,
  stdio: ['ignore', 'pipe', 'pipe'],
  env: {
    ...process.env,
    PORT: String(PORT), MOBILE_PORT: String(PORT + 1),
    PLANNER_DATA_DIR: CAIRN_DATA, OPEN: '0', UOS_DATA_DIR: UOS_DATA,
    UOS_CAIRN_BASE_URL: `http://127.0.0.1:${PORT}`,
  },
});
const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
let browser = null;
let socket = null;
try {
  for (let i = 0; i < 120; i += 1) {
    try { if ((await fetch(`http://127.0.0.1:${PORT}/api/health`)).ok) break; } catch { /* start */ }
    await sleep(200);
  }
  browser = spawn(CHROME, [
    '--headless=new', '--disable-gpu', '--remote-debugging-port=0',
    '--remote-debugging-address=127.0.0.1', `--user-data-dir=${PROFILE}`,
    '--window-size=1500,1100', 'about:blank',
  ], { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
  const portFile = join(PROFILE, 'DevToolsActivePort');
  let debugPort = 0;
  for (let i = 0; i < 150; i += 1) {
    if (existsSync(portFile)) {
      try {
        debugPort = Number(readFileSync(portFile, 'utf8').split(/\r?\n/)[0]) || 0;
        if (debugPort) break;
      } catch { /* writing */ }
    }
    await sleep(100);
  }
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
    const msg = JSON.parse(String(event.data));
    if (msg.id && pending.has(msg.id)) {
      const item = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) item.reject(new Error(msg.error.message));
      else item.resolve(msg.result);
    }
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
    if (out.exceptionDetails) throw new Error(out.exceptionDetails.text || 'evaluate failed');
    return out.result?.value;
  };
  const waitFor = async (expression, timeout = 30000) => {
    const end = Date.now() + timeout;
    while (Date.now() < end) {
      try { if (await evaluate(expression)) return; } catch { /* loading */ }
      await sleep(150);
    }
    throw new Error(`timeout: ${expression}`);
  };
  await call('Page.enable');
  await call('Runtime.enable');
  await call('Page.navigate', { url: `http://127.0.0.1:${PORT}/?classic=1` });
  await waitFor('typeof switchTab === "function"');
  await sleep(700);
  if (await evaluate('!!document.querySelector("#ob-skipall")')) {
    await evaluate('document.querySelector("#ob-skipall").click(); true');
  }
  await waitFor('typeof MODULES !== "undefined" && MODULES.some((m) => m.tab === "learning-hub")');
  await evaluate('switchTab("learning-hub"); true');
  await waitFor(`!!document.querySelector('#lh-surface-dialogue .ld-root')
    && document.querySelector('#lh-surface-dialogue')?.dataset.busy !== 'true'`);
  await waitFor('!!document.querySelector("[data-ld-action=open-proposal]")');
  await evaluate('document.querySelector("[data-ld-action=open-proposal]").click(); true');
  await waitFor('!!document.querySelector(".ld-proposal")');
  await evaluate(`(() => {
    const node = document.querySelector('.ld-proposal');
    const top = node.getBoundingClientRect().top + window.scrollY - 100;
    window.scrollTo(0, Math.max(0, top));
    return true;
  })()`);
  let shot = await call('Page.captureScreenshot', { format: 'png', fromSurface: true });
  writeFileSync(join(OUTPUT, 'screenshots', '04_real_model_blueprint.png'), Buffer.from(shot.data, 'base64'));
  await evaluate(`(() => {
    const node = Array.from(document.querySelectorAll('.ld-handbook'))
      .find((item) => item.querySelector('summary')?.textContent.includes('学习手册'));
    node.open = true;
    node.scrollIntoView({ block: 'start' });
    return true;
  })()`);
  shot = await call('Page.captureScreenshot', { format: 'png', fromSurface: true });
  writeFileSync(join(OUTPUT, 'screenshots', '05_real_model_handbook.png'), Buffer.from(shot.data, 'base64'));
  console.log('g1b-render-real-demo: PASS');
} finally {
  try { socket?.close(); } catch { /* ignore */ }
  try { if (browser && !browser.killed) browser.kill(); } catch { /* ignore */ }
  try { if (!server.killed) server.kill(); } catch { /* ignore */ }
}
