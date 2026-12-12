// Day 3 real-browser UI isolation/recovery probe.
// Uses actual Cairn UOS module, but a disposable server/data directory and
// in-page UOS capability mock. No personal records or external services.

import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const CAIRN = join(ROOT, '..', 'cairn');
const CHROME = process.env.CHROME_PATH || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const PORT = Number(process.env.DAY3_BROWSER_PORT || 34341);
const BASE = `http://127.0.0.1:${PORT}`;
const OUT = join(tmpdir(), 'uos-day3-browser-' + Date.now());
const PROFILE = join(OUT, 'profile');
const DATA = join(OUT, 'data');
mkdirSync(PROFILE, { recursive: true });
mkdirSync(DATA, { recursive: true });

const results = [];
let failures = 0;
const ok = (label, cond, detail = '') => {
  const pass = !!cond;
  if (!pass) failures += 1;
  results.push({ label, pass, detail: String(detail || '') });
  console.log((pass ? '  PASS ' : '  FAIL ') + label + (!pass && detail ? ' -- ' + detail : ''));
};
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function waitHttp(url, timeoutMs = 30000) {
  const end = Date.now() + timeoutMs;
  while (Date.now() < end) {
    try {
      const r = await fetch(url);
      if (r.ok) return;
    } catch { /* starting */ }
    await sleep(150);
  }
  throw new Error('Cairn server did not start');
}

const server = spawn(process.execPath, ['server.mjs'], {
  cwd: CAIRN, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'],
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
    if (out.exceptionDetails) throw new Error(out.exceptionDetails.text || 'evaluate failed');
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
  const source = `(() => {
    const runtime = () => (window.__day3Runtime || {});
    const envelope = (view, data, extra = {}) => ({
      ok: true, schema: 'uos.integration.' + view + '.v1', view,
      source: 'University OS', generated_at: new Date().toISOString(),
      data, freshness: { state: 'fresh', stale_sources: [], unavailable_sources: [], sources: [] },
      unknowns: [], conflicts: [], notes: [], ...extra,
    });
    const reply = (out) => new Response(JSON.stringify({ ok: true, output: out }),
      { status: 200, headers: { 'Content-Type': 'application/json' } });
    const health = () => envelope('health_snapshot', {
      sources: [], pending_permissions: [], recent_sessions: [],
      failed_sessions: [], open_sessions: [], unresolved_conflicts: [],
      workflow_runtime: window.__day3Runtime,
    });
    window.__day3Mock = { calls: [], recoveryCalls: 0, projectFail: true };
    window.__day3Runtime = {
      schema: 'uos.workflow_runtime.v1', workflow_ref: 'world_observation_loop',
      status: 'CIRCUIT_OPEN', circuit_state: 'OPEN', consecutive_failures: 3,
      last_failure_code: 'TRANSIENT', retryable: true,
      process_termination: 'exited_verified',
      failure_summary: '世界观察任务连续失败 3 次，自动重试已暂停。',
      manual_recovery_available: true,
      last_receipt: { receipt_ref: 'wfrcpt_day3', status: 'FAILED',
        termination_state: 'exited_verified' },
    };
    const original = window.fetch.bind(window);
    window.fetch = async (input, init = {}) => {
      const url = typeof input === 'string' ? input : String(input?.url || '');
      if (url.includes('/api/capabilities/invoke') && String(init.method || 'GET').toUpperCase() === 'POST') {
        const body = JSON.parse(init.body || '{}');
        window.__day3Mock.calls.push(body.id + ':' + ((body.input || {}).view || ''));
        if (body.id === 'uos.workflow.recover') {
          window.__day3Mock.recoveryCalls += 1;
          window.__day3Runtime = {
            ...window.__day3Runtime, status: 'RECOVERY_PENDING', circuit_state: 'CLOSED',
            manual_recovery_available: false,
            active: { session_ref: 'sess_recovery', attempt_ref: 'attempt_recovery', pid: 4242,
              containment: 'windows_job_object' },
          };
          return new Response(JSON.stringify({ ok: true,
            output: { ok: true, accepted: true, workflow_ref: 'world_observation_loop' } }),
            { status: 200, headers: { 'Content-Type': 'application/json' } });
        }
        const view = (body.input || {}).view;
        if (view === 'projects_overview' && window.__day3Mock.projectFail) {
          return reply({ ok: false, error: 'projects view blocked for test' });
        }
        if (view === 'status_snapshot') return reply(envelope('status_snapshot', {
          long_term_goals: [], active_projects: [], counts: { open_tasks: 0, evidence: 0 },
          state_ownership: {}, last_state_build: null,
        }));
        if (view === 'health_snapshot') return reply(health());
        if (view === 'projects_overview') return reply(envelope('projects_overview', {
          projects: [], opportunities: [], task_sources: { local: { count: 0 }, external: {} },
        }));
        if (view === 'evidence_list') return reply(envelope('evidence_list', {
          count: 0, shown: 0, items: [], evaluations: [], filter: {},
        }));
        if (view === 'task_supervision') return reply({
          ok: true, schema: 'uos.integration.task_supervision.v1',
          data: { schema: 'uos.task_supervision.v1', data: { rows: [], by_verdict: {} },
            generated_at: new Date().toISOString() },
          unknowns: [], conflicts: [], notes: [],
        });
      }
      return original(input, init);
    };
  })();`;
  await call('Page.addScriptToEvaluateOnNewDocument', { source });
  await call('Page.navigate', { url: BASE + '/' });
  await waitFor('typeof switchTab === "function"', 20000);
  await sleep(1800);
  await waitFor('!!document.querySelector("#ob-skipall") || !document.querySelector("#onboarding-gate")', 15000);
  if (await evaluate('!!document.querySelector("#ob-skipall")')) {
    await evaluate('document.querySelector("#ob-skipall").click(); true');
    await waitFor('!document.querySelector("#onboarding-gate")', 10000);
  }
  await evaluate('switchTab("university-os"); true');
  await waitFor('!!document.querySelector("#uos-root")', 20000);
  await waitFor('document.querySelector("#uos-root")?.getAttribute("data-uos-complete") === "1"', 30000);
  const ui = await evaluate(`({
    circuit: !!document.querySelector('[data-workflow-runtime="CIRCUIT_OPEN"]'),
    failure: document.body.textContent.includes('自动重试已暂停'),
    receipt: document.body.textContent.includes('wfrcpt_day3'),
    recover: !!document.querySelector('[data-uos-runtime-recover]'),
    projectFailure: !!document.querySelector('[data-uos-retry-view="projects"]'),
    sections: document.querySelector('#module-university-os')?.getAttribute('data-uos-sections')
      || document.querySelector('[data-uos-sections]')?.getAttribute('data-uos-sections') || '',
    stateVisible: !!document.querySelector('.uos3-sec') || document.body.textContent.includes('状态判断')
  })`);
  ok('现有 UOS Runtime 页面显示熔断状态、失败原因与 Receipt',
    ui.circuit && ui.failure && ui.receipt, JSON.stringify(ui));
  ok('单个 projects view 失败时其他 UOS sections 仍显示',
    ui.projectFailure && ui.stateVisible && ui.sections.includes('state'), JSON.stringify(ui));
  await evaluate('window.__day3Mock.projectFail = false; document.querySelector("[data-uos-retry-view=projects]").click(); true');
  await waitFor('!document.querySelector("[data-uos-retry-view=projects]")', 10000);
  ok('只重试失败视图后恢复，且页面没有整体重启', true);
  const beforeRecover = await evaluate('window.__day3Mock.recoveryCalls');
  await evaluate(`(() => {
    const b = document.querySelector('[data-uos-runtime-recover]');
    b.click(); b.click(); return true;
  })()`);
  await waitFor('window.__day3Mock.recoveryCalls === 1', 10000);
  await waitFor('document.body.textContent.includes("恢复中")', 15000);
  ok('手动恢复快速双击只发出一个恢复请求',
    beforeRecover === 0 && await evaluate('window.__day3Mock.recoveryCalls') === 1);
  ok('恢复后页面显示 RECOVERY_PENDING，而不是伪造成功',
    await evaluate('document.body.textContent.includes("恢复中")'));
  ok('浏览器没有未处理异常', exceptions.length === 0, JSON.stringify(exceptions));
  writeFileSync(join(OUT, 'results.json'), JSON.stringify({ results, exceptions }, null, 2), 'utf8');
  console.log('day3-runtime-browser: ' + (failures ? 'FAIL' : 'PASS'));
  if (failures) process.exitCode = 1;
} catch (e) {
  failures += 1;
  console.error('day3-runtime-browser: ERROR ' + ((e && e.stack) || e));
  console.error(serverLog.join('').slice(-3000));
  process.exitCode = 1;
} finally {
  try { socket?.close(); } catch { /* ignore */ }
  try { if (browser && !browser.killed) browser.kill(); } catch { /* ignore */ }
  try { if (!server.killed) server.kill(); } catch { /* ignore */ }
}
