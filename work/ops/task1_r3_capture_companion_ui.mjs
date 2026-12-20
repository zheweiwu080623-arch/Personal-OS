import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const url = process.argv[2];
const output = process.argv[3];
if (!url || !output) throw new Error('usage: capture_companion_ui.mjs <url> <output.png>');
const chrome = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const profile = mkdtempSync(join(tmpdir(), 'personal-os-r3-companion-ui-'));
const browser = spawn(chrome, [
  '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check', '--disable-background-networking',
  '--remote-debugging-address=127.0.0.1', '--remote-debugging-port=0', `--user-data-dir=${profile}`, '--window-size=1440,1000', 'about:blank',
], { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
let socket;
try {
  let port = 0;
  const portFile = join(profile, 'DevToolsActivePort');
  for (let index = 0; index < 150; index += 1) {
    if (existsSync(portFile)) { port = Number(readFileSync(portFile, 'utf8').split(/\r?\n/)[0]); if (port) break; }
    await sleep(100);
  }
  if (!port) throw new Error('Chrome DevTools port unavailable');
  const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  socket = new WebSocket(targets.find((target) => target.type === 'page').webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { socket.addEventListener('open', resolve, { once: true }); socket.addEventListener('error', reject, { once: true }); });
  let id = 1;
  const pending = new Map();
  socket.addEventListener('message', (event) => {
    const message = JSON.parse(String(event.data));
    if (message.id && pending.has(message.id)) {
      const item = pending.get(message.id); pending.delete(message.id);
      if (message.error) item.reject(new Error(message.error.message)); else item.resolve(message.result);
    }
  });
  const call = (method, params = {}) => new Promise((resolve, reject) => { const next = id++; pending.set(next, { resolve, reject }); socket.send(JSON.stringify({ id: next, method, params })); });
  const evaluate = async (expression) => {
    const result = await call('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.text || 'Runtime evaluation failed');
    return result.result?.value;
  };
  await call('Page.enable'); await call('Runtime.enable'); await call('Network.enable');
  await call('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false });
  await call('Page.navigate', { url });
  let summary = null;
  for (let index = 0; index < 180; index += 1) {
    summary = await evaluate(`({
      ready: document.readyState === 'complete',
      bridge: document.querySelector('#bridge-state')?.textContent || '',
      external: document.querySelector('#context-strip')?.innerText || '',
      task: document.querySelector('#task-title')?.textContent || '',
      text: document.body.innerText.slice(0, 5000)
    })`).catch(() => null);
    if (summary?.bridge.includes('CONNECTED')) break;
    await sleep(100);
  }
  const projectCount = await evaluate(`document.querySelector('#project-select')?.options.length || 0`);
  for (let index = 1; index < projectCount; index += 1) {
    await evaluate(`(() => {
      const project = document.querySelector('#project-select');
      project.value = project.options[${index}].value;
      project.dispatchEvent(new Event('change', { bubbles: true }));
      return true;
    })()`);
    await sleep(1200);
    if (await evaluate(`(document.querySelector('#task-select')?.options.length || 0) > 1`)) break;
  }
  await evaluate(`(() => {
    const task = document.querySelector('#task-select');
    if (task && task.options.length > 1) {
      task.value = task.options[1].value;
      task.dispatchEvent(new Event('change', { bubbles: true }));
    }
    return true;
  })()`);
  await sleep(1200);
  summary = await evaluate(`({
    ready: document.readyState === 'complete',
    bridge: document.querySelector('#bridge-state')?.textContent || '',
    external: document.querySelector('#context-strip')?.innerText || '',
    task: document.querySelector('#task-title')?.textContent || '',
    text: document.body.innerText.slice(0, 5000)
  })`);
  const shot = await call('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
  writeFileSync(output, Buffer.from(shot.data, 'base64'));
  console.log(JSON.stringify({ output, bytes: readFileSync(output).length, bridge: summary?.bridge, external: summary?.external?.slice(0, 500), task: summary?.task }));
} finally {
  try { socket?.close(); } catch {}
  try { browser.kill('SIGTERM'); } catch {}
}
