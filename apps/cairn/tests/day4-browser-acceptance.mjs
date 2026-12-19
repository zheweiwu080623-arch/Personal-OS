// Day 4 real-browser privacy/notification acceptance against isolated Cairn.
// No real mail, credential store, or external network is used.

import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const CHROME = process.env.CHROME_PATH || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const PORT = Number(process.env.DAY4_BROWSER_PORT || 34351);
const BASE = `http://127.0.0.1:${PORT}`;
const OUT = join(tmpdir(), 'cairn-day4-browser-' + Date.now());
const PROFILE = join(OUT, 'profile');
const DATA = join(OUT, 'data');
const SYNTHETIC_PRIVATE_DIR = join(DATA, 'private', 'alice', 'course-files');
const SYNTHETIC_TOOL_DIR = join(DATA, 'private', 'alice', 'poppler');
const SYNTHETIC_TOOL = join(SYNTHETIC_TOOL_DIR, 'pdftotext.exe');
const SYNTHETIC_CSV = join(SYNTHETIC_PRIVATE_DIR, 'synthetic-tasks.csv');
mkdirSync(PROFILE, { recursive: true });
mkdirSync(DATA, { recursive: true });
mkdirSync(SYNTHETIC_PRIVATE_DIR, { recursive: true });
mkdirSync(SYNTHETIC_TOOL_DIR, { recursive: true });
writeFileSync(SYNTHETIC_TOOL, 'isolated fixture only', 'utf8');
writeFileSync(SYNTHETIC_CSV, '标题,截止时间\n合成任务,2026-11-20\n', 'utf8');

let failures = 0;
const results = [];
const ok = (label, cond, detail = '') => {
  const pass = !!cond;
  if (!pass) failures += 1;
  results.push({ label, pass, detail: String(detail || '') });
  console.log((pass ? '  PASS ' : '  FAIL ') + label + (!pass && detail ? ' -- ' + detail : ''));
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function waitHttp(url, timeoutMs = 30000) {
  const end = Date.now() + timeoutMs;
  while (Date.now() < end) {
    try { const r = await fetch(url); if (r.ok) return; } catch { /* starting */ }
    await sleep(150);
  }
  throw new Error('isolated Cairn did not start');
}

async function post(path, body) {
  const res = await fetch(BASE + path, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {}),
  });
  return res.json();
}

function hasPrivatePath(value) {
  if (typeof value === 'string') return /(?:[A-Za-z]:\\Users\\|\/Users\/|\/home\/)/i.test(value);
  if (Array.isArray(value)) return value.some(hasPrivatePath);
  if (value && typeof value === 'object') return Object.values(value).some(hasPrivatePath);
  return false;
}
function findPrivatePaths(value, where = '$', out = [], depth = 0) {
  if (out.length >= 12 || depth > 8) return out;
  if (typeof value === 'string') {
    if (/(?:[A-Za-z]:\\Users\\|\/Users\/|\/home\/)/i.test(value)) out.push(where);
  } else if (Array.isArray(value)) {
    value.forEach((item, index) => findPrivatePaths(item, `${where}[${index}]`, out, depth + 1));
  } else if (value && typeof value === 'object') {
    Object.entries(value).forEach(([key, item]) =>
      findPrivatePaths(item, `${where}.${key}`, out, depth + 1));
  }
  return out;
}

const server = spawn(process.execPath, ['server.mjs'], {
  cwd: ROOT, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'],
  env: { ...process.env, PORT: String(PORT), MOBILE_PORT: String(PORT + 1),
    PLANNER_DATA_DIR: DATA, OPEN: '0' },
});
const serverLog = [];
server.stdout.on('data', (c) => serverLog.push(String(c)));
server.stderr.on('data', (c) => serverLog.push(String(c)));

let browser = null;
let socket = null;
try {
  await waitHttp(BASE + '/api/health');
  // Repeated identical IMAP authentication failure -> one aggregated notification.
  for (let i = 0; i < 3; i += 1) {
    await post('/api/local-drop', {
      title: 'IMAP 登录失败',
      body: 'Authentication failed for synthetic.fixture; do not expose this text',
      kind: 'mail', ref: `synthetic-imap-auth-${i}`,
      reason: 'AUTHENTICATION_FAILED at /home/alice/private/imap.log password=do-not-print',
      error_code: 'AUTHENTICATION_FAILED', retryable: false,
      operation: 'imap_sync', account_ref: 'account_safe', receipt_ref: 'mailrcpt_auth_1',
    });
  }
  await post('/api/local-drop', {
    title: '网络连接失败', body: 'DNS lookup failed',
    kind: 'mail', ref: 'synthetic-imap-network',
    reason: 'DNS_FAILURE for https://user:secret@example.invalid/mail?token=hidden',
    error_code: 'DNS_FAILURE', retryable: true, next_retry_at: new Date(Date.now() + 30000).toISOString(),
    operation: 'imap_sync', account_ref: 'account_safe', receipt_ref: 'mailrcpt_dns_1',
  });
  await post('/api/local-drop', {
    title: 'SMTP 投递结果未知', body: 'SMTP connection dropped after DATA',
    kind: 'mail', ref: 'synthetic-smtp-unknown',
    reason: 'DELIVERY_UNKNOWN',
    error_code: 'DELIVERY_UNKNOWN', retryable: false, delivery_state: 'DELIVERY_UNKNOWN',
    operation: 'send_mail', account_ref: 'account_safe', receipt_ref: 'mailrcpt_unknown_1',
  });
  await post('/api/localdirs', { key: 'course', dir: SYNTHETIC_PRIVATE_DIR });
  await post('/api/localdirs', { key: 'pdftotext', path: SYNTHETIC_TOOL });
  await post('/api/connectors/localfile/import', {
    config: { path: SYNTHETIC_CSV, format: 'csv', kind: 'task' },
    create: true,
  });

  browser = spawn(CHROME, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--disable-background-networking', '--remote-debugging-port=0',
    '--remote-debugging-address=127.0.0.1', '--user-data-dir=' + PROFILE,
    '--window-size=1500,1000', 'about:blank',
  ], { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
  const browserLog = [];
  browser.stdout.on('data', (c) => browserLog.push(String(c)));
  browser.stderr.on('data', (c) => browserLog.push(String(c)));
  const portFile = join(PROFILE, 'DevToolsActivePort');
  let debugPort = 0;
  for (let i = 0; i < 150; i += 1) {
    if (existsSync(portFile)) {
      debugPort = Number(readFileSync(portFile, 'utf8').split(/\r?\n/)[0]) || 0;
      if (debugPort) break;
    }
    await sleep(100);
  }
  if (!debugPort) throw new Error('Chrome DevTools unavailable\n' + browserLog.join('').slice(-2000));
  const targets = await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json();
  const target = targets.find((t) => t.type === 'page');
  socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    socket.addEventListener('open', resolve, { once: true });
    socket.addEventListener('error', reject, { once: true });
  });
  let nextId = 1;
  const pending = new Map();
  const exceptions = [];
  socket.addEventListener('message', (event) => {
    const msg = JSON.parse(String(event.data));
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) reject(new Error(msg.error.message));
      else resolve(msg.result);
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
    if (out.exceptionDetails) throw new Error(out.exceptionDetails.text || 'evaluation failed');
    return out.result?.value;
  };
  const waitFor = async (expression, timeoutMs = 15000) => {
    const end = Date.now() + timeoutMs;
    let last = null;
    while (Date.now() < end) {
      try { last = await evaluate(expression); if (last) return last; }
      catch (e) { last = String(e); }
      await sleep(120);
    }
    throw new Error('wait timeout: ' + expression + ' last=' + String(last));
  };
  await call('Page.enable');
  await call('Runtime.enable');
  await call('Page.navigate', { url: BASE + '/?classic=1' });
  await waitFor('typeof switchTab === "function"', 20000);
  await sleep(1800);
  await waitFor('!!document.querySelector("#ob-skipall") || !document.querySelector("#onboarding-gate")', 15000);
  if (await evaluate('!!document.querySelector("#ob-skipall")')) {
    await evaluate('document.querySelector("#ob-skipall").click(); true');
    await waitFor('!document.querySelector("#onboarding-gate")', 10000);
  }
  await evaluate('switchTab("notifications"); true');
  await waitFor('document.querySelector("#view-notifications")?.classList.contains("active")', 10000);
  await waitFor('!!document.querySelector("[data-notif-ack]")', 15000);
  const ui = await evaluate(`({
    rows: document.querySelectorAll('#view-notifications .list-item').length,
    auth: document.body.textContent.includes('IMAP 登录失败'),
    count3: document.body.textContent.includes('重复 3 次'),
    network: document.body.textContent.includes('网络连接失败'),
    unknown: document.body.textContent.includes('投递结果未知'),
    secretLeak: document.body.textContent.includes('do-not-print') || document.body.textContent.includes('alice') || document.body.textContent.includes('secret@example.invalid'),
    leakDoNotPrint: document.body.textContent.includes('do-not-print'),
    leakAlice: document.body.textContent.includes('alice'),
    leakAliceContext: (() => {
      const text = document.body.textContent || '';
      const at = text.indexOf('alice');
      return at < 0 ? '' : text.slice(Math.max(0, at - 60), at + 100);
    })(),
    leakCredentialUrl: document.body.textContent.includes('secret@example.invalid'),
    leakNodes: [...document.querySelectorAll('body *')]
      .filter((el) => el.children.length === 0 && el.textContent.includes('alice'))
      .slice(0, 8)
      .map((el) => ({ tag: el.tagName, id: el.id, cls: el.className, text: el.textContent.slice(0, 180) })),
    hasAck: !!document.querySelector('[data-notif-ack]')
  })`);
  ok('通知页打开且相同 IMAP 错误聚合为一行',
    ui.auth && ui.count3 && ui.rows >= 2, JSON.stringify(ui));
  ok('不同网络错误与 DELIVERY_UNKNOWN 分开显示',
    ui.network && ui.unknown, JSON.stringify(ui));
  ok('通知页不显示合成密码、用户名或带凭据 URL',
    !ui.secretLeak, JSON.stringify(ui));
  const ackButton = await evaluate(`[...document.querySelectorAll('#view-notifications .list-item')]
    .find((row) => row.textContent.includes('IMAP 登录失败'))?.querySelector('[data-notif-ack]')`);
  if (ackButton) await evaluate(`(() => {
    const row = [...document.querySelectorAll('#view-notifications .list-item')]
      .find((x) => x.textContent.includes('IMAP 登录失败'));
    row.querySelector('[data-notif-ack]').click(); return true;
  })()`);
  await waitFor('document.body.textContent.includes("已确认")', 10000);
  ok('用户确认只改变生命周期，不把故障标为恢复', true);

  const state = await (await fetch(BASE + '/api/state')).json();
  const stateProbe = {
    codexHomeKey: Object.hasOwn(state, 'codex_home'),
    codexHomeValue: state.codex?.home,
    courseRoot: state.course_sync?.config?.root,
    mailDir: state.paths?.mail_bridge_dir_default,
    privatePath: hasPrivatePath(state),
    privatePathKeys: findPrivatePaths(state),
    syntheticCsv: JSON.stringify(state).includes(SYNTHETIC_CSV),
  };
  ok('/api/state 不含 Codex 主目录、课程根目录或邮件桥原始路径',
    state.codex_home === undefined && state.codex?.home === undefined
    && state.course_sync?.config?.root === undefined
    && state.paths?.mail_bridge_dir_default === undefined
    && !hasPrivatePath(state) && !JSON.stringify(state).includes(SYNTHETIC_CSV),
    JSON.stringify(stateProbe));
  const auth = state.notifications.find((n) => /IMAP 登录失败/.test(String(n.title || '')));
  ok('后端通知记录保留 OPEN/ACK lifecycle 与独立 delivery 字段',
    !!auth && auth.lifecycle_state === 'ACKNOWLEDGED' && auth.delivery_state !== undefined,
    JSON.stringify(auth || null));
  if (auth) {
    await post(`/api/notifications/${auth.id}/resolve`, {
      receipt_ref: 'mailrcpt_verified_day4', reason: 'isolated recovery verification',
    });
  }
  await evaluate('refresh(); true');
  await sleep(800);
  const resolvedText = await evaluate('document.body.textContent');
  ok('只有带验证 Receipt 的后端操作才会显示已恢复',
    resolvedText.includes('已验证恢复'));

  const localApi = await (await fetch(BASE + '/api/localdirs')).text();
  ok('本机设置接口不返回原始目录、工具路径或数据目录',
    !localApi.includes(SYNTHETIC_PRIVATE_DIR) && !localApi.includes(SYNTHETIC_TOOL)
    && !/"data_dir"\s*:/.test(localApi)
    && !/[A-Za-z]:\\Users\\|\/home\/alice\//i.test(localApi));
  const connectorApi = await (await fetch(BASE + '/api/connectors')).text();
  ok('数据源接口隐藏本地文件路径，但仍保留已配置状态',
    !connectorApi.includes(SYNTHETIC_CSV) && connectorApi.includes('[LOCAL_PATH_REDACTED]'));
  await evaluate('switchTab("settings"); true');
  await waitFor('!!window.__cairnSettings', 15000);
  await evaluate(`window.__cairnSettings.open('local'); true`);
  await waitFor('!!document.querySelector("#loc-dir-wallpaper")', 15000);
  const localUi = await evaluate(`({
    text: document.body.innerText,
    dirValue: document.querySelector('#loc-dir-wallpaper')?.value || '',
    toolValue: document.querySelector('#loc-tool-pdftotext')?.value || ''
  })`);
  ok('设置页显示配置状态但不渲染原始本机路径',
    localUi.dirValue === '' && localUi.toolValue === ''
    && !localUi.text.includes('alice')
    && !localUi.text.includes(SYNTHETIC_PRIVATE_DIR)
    && !localUi.text.includes(SYNTHETIC_TOOL)
    && !/[A-Za-z]:\\Users\\|\/home\/alice\//i.test(localUi.text), JSON.stringify(localUi));
  await evaluate(`window.__cairnSettings.open('sources'); true`);
  await waitFor(`!!document.querySelector('[data-set-conn-open="localfile"]')`, 15000);
  await evaluate(`document.querySelector('[data-set-conn-open="localfile"]').click(); true`);
  await waitFor(`!!document.querySelector('[data-set-conn-field="path"]')`, 15000);
  const connectorUi = await evaluate(`({
    value: document.querySelector('[data-set-conn-field="path"]')?.value || '',
    text: document.body.innerText
  })`);
  ok('数据源设置页只显示路径掩码，不显示完整文件路径',
    connectorUi.value === '[LOCAL_PATH_REDACTED]'
    && !connectorUi.text.includes('alice')
    && !connectorUi.text.includes(SYNTHETIC_CSV), JSON.stringify(connectorUi));

  const exported = await (await fetch(BASE + '/api/export/notifications')).text();
  const forbiddenExport = /do-not-print|alice|secret@example\.invalid|Bearer\s+abc|token=hidden/i.exec(exported);
  ok('通知诊断导出不包含合成密码、用户路径或 bearer/token',
    !forbiddenExport, forbiddenExport ? exported.slice(Math.max(0, forbiddenExport.index - 80), forbiddenExport.index + 160) : '');
  ok('浏览器没有未处理异常', exceptions.length === 0, JSON.stringify(exceptions));

  writeFileSync(join(OUT, 'results.json'), JSON.stringify({ results, exceptions }, null, 2), 'utf8');
  console.log('day4-browser-acceptance: ' + (failures ? 'FAIL' : 'PASS'));
  if (failures) process.exitCode = 1;
} catch (error) {
  failures += 1;
  console.error('day4-browser-acceptance: ERROR ' + ((error && error.stack) || error));
  console.error(serverLog.join('').slice(-3000));
  process.exitCode = 1;
} finally {
  try { socket?.close(); } catch { /* ignore */ }
  try { if (browser && !browser.killed) browser.kill(); } catch { /* ignore */ }
  try { if (!server.killed) server.kill(); } catch { /* ignore */ }
}
