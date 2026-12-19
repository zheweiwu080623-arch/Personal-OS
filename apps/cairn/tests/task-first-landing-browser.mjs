// Real-browser smoke for the six task-first primary landing pages.
// Keeps Home, Today, Calendar and Notifications on their existing renderers.

import { spawn } from 'node:child_process';
import {
  existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const CHROME = process.env.CHROME_PATH || (process.platform === 'win32' ? 'chrome.exe' : 'google-chrome');
const PORT = Number(process.env.TASK_FIRST_TEST_PORT || 34631);
const BASE = `http://127.0.0.1:${PORT}`;
const TMP = mkdtempSync(join(tmpdir(), 'cairn-task-first-browser-'));
const DATA = join(TMP, 'data');
const PROFILE = join(TMP, 'profile');
const OUT = process.env.TASK_FIRST_OUT || join(ROOT, 'work', 'evidence', 'task-first-landing');
mkdirSync(DATA, { recursive: true });
mkdirSync(PROFILE, { recursive: true });
mkdirSync(OUT, { recursive: true });

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const results = [];
let failures = 0;
function ok(label, condition, detail = '') {
  const pass = Boolean(condition);
  if (!pass) failures += 1;
  results.push({ label, pass, detail: String(detail || '') });
  console.log(`${pass ? 'PASS' : 'FAIL'} ${label}${!pass && detail ? ` — ${detail}` : ''}`);
}

const env = {
  ...process.env,
  PORT: String(PORT),
  MOBILE_PORT: String(PORT + 1),
  PLANNER_DATA_DIR: DATA,
  UNIVERSITY_OS_DATA: join(TMP, 'uos'),
  UOS_DATA_DIR: join(TMP, 'uos'),
  SCHEDULE_LOOP_WRITEBACK_DIR: join(TMP, 'uos'),
  SCHEDULE_LOOP_PROJECTION_PATH: join(TMP, 'uos', 'schedule_loop', 'proposal_view.json'),
  SCHEDULE_LOOP_RUNS_TRACE_PATH: join(TMP, 'uos', 'schedule_loop', 'runs_trace.json'),
  OPEN: '0',
};
for (const key of Object.keys(env)) if (key.startsWith('GIT_CONFIG_')) delete env[key];

const WORKSPACE_SCHEDULE = join(TMP, 'uos', 'schedule_loop');
mkdirSync(WORKSPACE_SCHEDULE, { recursive: true });
writeFileSync(join(WORKSPACE_SCHEDULE, 'proposal_view.json'), JSON.stringify({
  schema: 'personal-os.schedule-loop.view.v1',
  revision: 7,
  tasks: [{
    task_id: 'task_codeformal01',
    title: 'Fix login integration and verify the worktree',
    objective: 'Make the recorded workflow task visible in the Code work surface.',
    domain: 'engineering',
    task_kind: 'code',
    project_ref: { kind: 'engineering_project', id: 'eproject_auth' },
    source_ref: { source_id: 'workflow:formal-code' },
    task_status: 'in_progress',
    verification_status: 'unverified',
    acceptance_status: 'pending',
    priority: 'HIGH',
    acceptance_criteria: ['Focused tests pass and the patch is reviewable'],
    artifact_refs: [],
    evidence_refs: [],
    source: 'agent-relay.code-workflow',
  }],
  blocks: [],
  pending_changesets: [],
  recent_events: [],
}, null, 2));
writeFileSync(join(WORKSPACE_SCHEDULE, 'runs_trace.json'), JSON.stringify({
  schema: 'personal-os.collab.run-trace.v2',
  generated_at: '2026-12-16T13:00:00Z',
  runs: [{
    schema: 'personal-os.collab.run-trace.v2',
    run_id: 'it_formal_code01',
    task_type: 'code',
    domain: 'code',
    project_ref: { kind: 'engineering_project', id: 'eproject_auth' },
    task_ref: { kind: 'task', id: 'task_codeformal01' },
    link_state: 'linked',
    status: 'running',
    run_status: 'running',
    verification_status: 'unverified',
    acceptance_status: 'pending',
    started_at: '2026-12-16T13:00:00Z',
    steps: [{
      step_id: 'plan', name: 'Plan the patch', status: 'succeeded',
      executor: { kind: 'agent', id: 'planner', label: 'Planner agent' },
      duration_ms: 1250, attempts: 1, max_attempts: 1,
    }, {
      step_id: 'fix', name: 'Fix login integration', status: 'running',
      executor: { kind: 'agent', id: 'fix-agent', label: 'Fix agent' },
      duration_ms: 2300, attempts: 1, max_attempts: 2,
    }],
  }],
}, null, 2));

const server = spawn(process.execPath, ['server.mjs'], {
  cwd: ROOT, env, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'],
});
const serverLog = [];
server.stdout.on('data', (chunk) => serverLog.push(String(chunk)));
server.stderr.on('data', (chunk) => serverLog.push(String(chunk)));

let browser = null;
let socket = null;
try {
  let ready = false;
  for (let i = 0; i < 240; i += 1) {
    try {
      if ((await fetch(`${BASE}/api/health`)).ok) { ready = true; break; }
    } catch { /* starting */ }
    await sleep(100);
  }
  if (!ready) throw new Error(`server unavailable: ${serverLog.join('').slice(-2000)}`);

  const now = Date.now();
  const day = (offset) => new Date(now + offset * 86400000).toISOString();
  const tasks = [
    { title: '[科研] 定 RQ 一页纸：工具 / 数据源选择或记忆路由', tags: '科研,记忆', priority: 1, status: 'doing', due_at: day(-1), notes: 'Literature review · RQ3' },
    { title: '[英语] 完成 TOEFL 完整定位模考，记录四科弱项', tags: '英语,TOEFL', priority: 1, status: 'todo', due_at: day(1) },
    { title: '[系统] 修复 email 连接器超时并验证健康状态', tags: '系统,connector', priority: 2, status: 'todo', due_at: day(0) },
    { title: '[视频] 剪出 Personal OS 路演的 90 秒粗剪', tags: '视频,PR', priority: 1, status: 'doing', due_at: day(1) },
    { title: '[代码] 修复登录接口失败测试并提交可审阅补丁', tags: '代码,VSCode', priority: 2, status: 'doing', due_at: day(2) },
    { title: '[文档] 完成研究备忘录的证据段', tags: '文档,Word', priority: 2, status: 'todo', due_at: day(3) },
    { title: '[视频] 已完成的镜头整理', tags: '视频,PR', priority: 3, status: 'done', due_at: day(-2) },
  ];
  for (const task of tasks) {
    const response = await fetch(`${BASE}/api/tasks`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(task),
    });
    if (!response.ok) throw new Error(`create task failed: ${response.status}`);
  }
  if (!existsSync(CHROME) && !CHROME.includes('chrome')) throw new Error(`Chrome not found: ${CHROME}`);
  browser = spawn(CHROME, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--disable-background-networking', '--remote-debugging-address=127.0.0.1',
    '--remote-debugging-port=0', `--user-data-dir=${PROFILE}`, '--window-size=1560,1040',
    'about:blank',
  ], { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
  let debugPort = 0;
  const portFile = join(PROFILE, 'DevToolsActivePort');
  for (let i = 0; i < 200; i += 1) {
    if (existsSync(portFile)) {
      const value = Number(readFileSync(portFile, 'utf8').split(/\r?\n/)[0]);
      if (value) { debugPort = value; break; }
    }
    await sleep(100);
  }
  if (!debugPort) throw new Error('Chrome DevTools port unavailable');
  const targets = await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json();
  const page = targets.find((target) => target.type === 'page');
  socket = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    socket.addEventListener('open', resolve, { once: true });
    socket.addEventListener('error', reject, { once: true });
  });
  let nextId = 1;
  const pending = new Map();
  const exceptions = [];
  socket.addEventListener('message', (event) => {
    const message = JSON.parse(String(event.data));
    if (message.id && pending.has(message.id)) {
      const item = pending.get(message.id);
      pending.delete(message.id);
      if (message.error) item.reject(new Error(message.error.message));
      else item.resolve(message.result);
    } else if (message.method === 'Runtime.exceptionThrown') {
      exceptions.push(message.params?.exceptionDetails?.exception?.description || message.params?.exceptionDetails?.text || 'runtime exception');
    }
  });
  const call = (method, params = {}) => new Promise((resolve, reject) => {
    const id = nextId++;
    pending.set(id, { resolve, reject });
    socket.send(JSON.stringify({ id, method, params }));
  });
  const evaluate = async (expression) => {
    const result = await call('Runtime.evaluate', {
      expression, awaitPromise: true, returnByValue: true, userGesture: true,
    });
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text);
    return result.result?.value;
  };
  const waitFor = async (expression, timeout = 15000) => {
    const deadline = Date.now() + timeout;
    let last;
    while (Date.now() < deadline) {
      try {
        last = await evaluate(expression);
        if (last) return last;
      } catch (error) { last = String(error); }
      await sleep(100);
    }
    throw new Error(`wait timeout: ${expression}; last=${String(last)}`);
  };
  const screenshot = async (name) => {
    const shot = await call('Page.captureScreenshot', { format: 'png', fromSurface: true });
    writeFileSync(join(OUT, name), Buffer.from(shot.data, 'base64'));
  };
  await call('Page.enable');
  await call('Runtime.enable');
  await call('Page.navigate', { url: BASE + '/?classic=1' });
  await waitFor('document.body?.dataset?.appReady === "1" && typeof switchTab === "function"', 25000);
  if (await evaluate('!!document.querySelector("#ob-skipall")')) {
    await evaluate('document.querySelector("#ob-skipall").click(); true');
    await waitFor('!document.querySelector("#onboarding-gate")');
  }

  ok('default Home renderer is unchanged and shows no task-first landing',
    await evaluate('document.querySelector("#view-hub").classList.contains("active") && !document.querySelector("#view-hub .tfl-shell")'));
  await evaluate('switchTab("today"); true');
  await waitFor('document.querySelector("#view-today").classList.contains("active")');
  ok('Today renderer is unchanged', await evaluate('!document.querySelector("#view-today .tfl-shell") && document.querySelector("#page-head").style.display !== "none"'));
  await evaluate('switchTab("calendar"); true');
  await waitFor('document.querySelector("#view-calendar").classList.contains("active")');
  ok('Calendar renderer is unchanged', await evaluate('!document.querySelector("#view-calendar .tfl-shell") && document.querySelector("#page-head").style.display !== "none"'));
  await screenshot('preserved-calendar.png');
  await evaluate('switchTab("notifications"); true');
  await waitFor('document.querySelector("#view-notifications").classList.contains("active")');
  ok('Notifications renderer is unchanged', await evaluate('!document.querySelector("#view-notifications .tfl-shell")'));
  await evaluate('switchTab("hub"); true');

  const domains = [
    ['research-hub', 'research', '[科研] 定 RQ 一页纸', '[英语] 完成 TOEFL'],
    ['learning-hub', 'learning', '[英语] 完成 TOEFL', '[科研] 定 RQ'],
    ['video-hub', 'video', '[视频] 剪出 Personal OS', '[代码] 修复登录'],
    ['code-hub', 'code', '[代码] 修复登录', '[文档] 完成研究'],
    ['doc-hub', 'doc', '[文档] 完成研究', '[视频] 剪出'],
    ['collab-hub', 'workflows', '[系统] 修复 email', '[英语] 完成 TOEFL'],
  ];
  for (const [tab, domain, wanted, unwanted] of domains) {
    await evaluate(`switchTab(${JSON.stringify(tab)}); true`);
    await waitFor(`!!document.querySelector('#view-${tab} .tfl-shell[data-domain="${domain}"]')`);
    await waitFor(`!document.querySelector('#view-${tab} .tfl-count')?.textContent.includes('正在读取')`);
    const state = await evaluate(`(() => {
      const view = document.querySelector('#view-${tab}');
      const rows = [...view.querySelectorAll('.tfl-task-row')];
      const first = rows[0]?.getBoundingClientRect();
      const footer = view.querySelector('.tfl-after-tasks')?.getBoundingClientRect();
      return {
        text: view.innerText,
        rowCount: rows.length,
        firstHeight: first?.height || 0,
        rowsBeforeFooter: !!first && !!footer && first.top < footer.top,
        active: document.querySelector('#domain-rail [data-domain-tab="${tab}"]')?.classList.contains('active'),
        headHidden: document.querySelector('#page-head').style.display === 'none',
        legacyMounted: !!document.querySelector('#module-${tab}'),
        display: getComputedStyle(view).display,
        rowGrid: rows[0] ? getComputedStyle(rows[0]).display : '',
      };
    })()`);
    ok(`${domain}: primary entry is task-first and replaces only the old module landing`,
      state.display !== 'none' && state.active && state.headHidden && !state.legacyMounted
        && state.rowCount >= 1 && state.firstHeight >= 90 && state.rowsBeforeFooter && state.rowGrid === 'grid'
        && state.text.includes(wanted) && !state.text.includes(unwanted),
      JSON.stringify(state).slice(0, 700));
    await screenshot(`actual-${domain}.png`);
  }

  await evaluate('switchTab("video-hub"); true');
  await waitFor('!!document.querySelector("#view-video-hub .tfl-shell")');
  await waitFor('!document.querySelector("#view-video-hub .tfl-count")?.textContent.includes("正在读取")');
  const completedBefore = await evaluate('document.querySelector("#view-video-hub").innerText.includes("已完成的镜头整理")');
  await evaluate('document.querySelector("#view-video-hub .tfl-completed-toggle").click(); true');
  const completedAfter = await evaluate('document.querySelector("#view-video-hub").innerText.includes("已完成的镜头整理")');
  ok('completed tasks stay out of the initial work list and can be shown explicitly',
    completedBefore === false && completedAfter === true, JSON.stringify({ completedBefore, completedAfter }));
  await evaluate(`(() => {
    const input = document.querySelector('#view-video-hub .tfl-search input');
    input.value = '不存在的任务';
    input.dispatchEvent(new Event('input', { bubbles: true }));
    return true;
  })()`);
  ok('task search filters the landing list and exposes a truthful empty state',
    await evaluate('document.querySelectorAll("#view-video-hub .tfl-task-row").length === 0 && !document.querySelector("#view-video-hub .tfl-empty").hidden'));
  await evaluate(`(() => {
    const input = document.querySelector('#view-video-hub .tfl-search input');
    input.value = '';
    input.dispatchEvent(new Event('input', { bubbles: true }));
    return true;
  })()`);
  await evaluate('document.querySelector("#view-video-hub .tfl-task-row").click(); true');
  await waitFor('!!document.querySelector("#view-video-hub .tfd-shell[data-task-kind=operational][data-domain=video]")');
  const operationalDetail = await evaluate(`(() => {
    const view = document.querySelector('#view-video-hub');
    return {
      modalHidden: document.querySelector('#modal-backdrop').classList.contains('hidden'),
      title: view.querySelector('.tfd-title-wrap h2')?.textContent || '',
      hasVideoSurface: !!view.querySelector('.tfd-video-surface'),
      hasEmptyWorkflow: view.querySelector('.tfd-workflow-panel')?.innerText.includes('尚未建立 Agent Workflow'),
      emptyCopy: view.querySelector('.tfd-workflow-panel')?.innerText || '',
    };
  })()`);
  ok('operational task row enters its task work surface and never opens the metadata editor',
    operationalDetail.modalHidden && operationalDetail.title.includes('剪出 Personal OS')
      && operationalDetail.hasVideoSurface && operationalDetail.hasEmptyWorkflow
      && operationalDetail.emptyCopy.includes('不推断流程阶段') && operationalDetail.emptyCopy.includes('固定循环'),
    JSON.stringify(operationalDetail));
  await screenshot('actual-task-video-operational.png');
  await evaluate(`(() => {
    const area = document.querySelector('#view-video-hub .tfd-work-notes');
    area.value = '开场先给结果\\n\\n- [ ] 补齐 Workspace 图镜头\\n- [x] 确认 90 秒节奏';
    document.querySelector('#view-video-hub .tfd-primary-action').click();
    return true;
  })()`);
  await waitFor('document.querySelector("#view-video-hub .tfd-action-message")?.textContent.includes("工作笔记已保存")');
  const savedVideo = await evaluate(`(async () => {
    const state = await (await fetch('/api/state')).json();
    const task = state.tasks.find((row) => row.title.includes('剪出 Personal OS'));
    return {
      notes: task?.notes || '',
      paper: document.querySelector('#view-video-hub .tfd-video-surface')?.innerText || '',
      modalHidden: document.querySelector('#modal-backdrop').classList.contains('hidden'),
    };
  })()`);
  ok('working notes save to the real operational task and remain inside the task surface',
    savedVideo.modalHidden && savedVideo.notes.includes('补齐 Workspace 图镜头')
      && savedVideo.paper.includes('补齐 Workspace 图镜头'));
  await evaluate(`([...document.querySelectorAll('#view-video-hub .tfd-secondary-action')].find((button) => button.textContent === '标记完成')).click(); true`);
  await waitFor('document.querySelector("#view-video-hub .tfd-status-row")?.innerText.includes("已完成")');
  ok('Task status can be advanced from inside the work surface without opening edit',
    await evaluate('document.querySelector("#modal-backdrop").classList.contains("hidden") && document.querySelector("#view-video-hub .tfd-status-row").innerText.includes("已完成")'));
  await evaluate('document.querySelector("#view-video-hub .tfd-back").click(); true');
  await waitFor('!!document.querySelector("#view-video-hub .tfl-shell") && !document.querySelector("#view-video-hub .tfl-task-row")?.innerText.includes("剪出 Personal OS")');
  ok('Back returns to the same domain task list and hides the newly completed task', true);
  await evaluate('document.querySelector("#view-video-hub .tfl-new-task").click(); true');
  await waitFor('!document.querySelector("#modal-backdrop").classList.contains("hidden")');
  ok('New Task reuses the existing task editor', await evaluate('document.querySelector("#f-title")?.value === ""'));
  await evaluate('document.querySelector("#modal-close").click(); true');

  await evaluate('switchTab("code-hub"); true');
  await waitFor('!document.querySelector("#view-code-hub .tfl-count")?.textContent.includes("正在读取")');
  await evaluate('document.querySelector("#view-code-hub .tfl-task-row[data-task-kind=workspace]").click(); true');
  await waitFor('!!document.querySelector("#view-code-hub .tfd-shell[data-task-kind=workspace] .tfd-graph-node")');
  const formalDetail = await evaluate(`(() => {
    const view = document.querySelector('#view-code-hub');
    const panel = view.querySelector('.tfd-workflow-panel');
    return {
      modalHidden: document.querySelector('#modal-backdrop').classList.contains('hidden'),
      graphNodes: view.querySelectorAll('.tfd-graph-node').length,
      overall: panel.querySelector('h2')?.textContent || '',
      detail: panel.querySelector('.tfd-stage-detail')?.textContent || '',
      formal: !!view.querySelector('.tfd-formal-workspace'),
      status: view.querySelector('.tfd-status-row')?.innerText || '',
    };
  })()`);
  ok('formal Workflow Task opens the real workspace and draws a graph from recorded Run steps',
    formalDetail.modalHidden && formalDetail.formal && formalDetail.graphNodes === 2
      && formalDetail.overall === 'Fix login integration' && formalDetail.detail.includes('Fix agent')
      && formalDetail.detail.includes('running') && formalDetail.status.includes('in_progress'),
    JSON.stringify(formalDetail));
  await screenshot('actual-task-code-workflow.png');
  await evaluate('document.querySelectorAll("#view-code-hub .tfd-graph-node")[0].dispatchEvent(new MouseEvent("click", { bubbles: true })); true');
  await waitFor('document.querySelector("#view-code-hub .tfd-step-detail strong")?.textContent === "Plan the patch"');
  ok('selecting a Workflow graph node reveals that recorded executor and step state', true);
  await evaluate('document.querySelector("#view-code-hub .tfd-back").click(); true');
  await waitFor('!!document.querySelector("#view-code-hub .tfl-shell")');

  ok('no uncaught browser exception occurred in the task-first landings', exceptions.length === 0, exceptions.join(' | '));
} catch (error) {
  ok('browser harness completed without exception', false, error?.stack || String(error));
} finally {
  try { socket?.close(); } catch { /* no-op */ }
  try { browser?.kill(); } catch { /* no-op */ }
  try { server.kill(); } catch { /* no-op */ }
  try { rmSync(TMP, { recursive: true, force: true }); } catch { /* Windows profile lock */ }
}
console.log(JSON.stringify({ total: results.length, passed: results.length - failures, failed: failures, results }));
process.exitCode = failures ? 1 : 0;
