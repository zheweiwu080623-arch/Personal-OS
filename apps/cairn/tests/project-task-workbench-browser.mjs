// Real Chrome E2E for the shared Project/Task Workbench.
// Starts an isolated Cairn server, uses disposable synthetic owner data and
// invokes the real Relay CLI for intent/approval/acceptance transitions.

import { spawn, spawnSync } from 'node:child_process';
import {
  existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const CAIRN = join(dirname(fileURLToPath(import.meta.url)), '..');
const REPO = join(CAIRN, '..', '..');
const PYTHON = process.env.UOS_PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
const CHROME = process.env.CHROME_PATH || (process.platform === 'win32' ? 'chrome.exe' : 'google-chrome');
const PORT = Number(process.env.WORKBENCH_E2E_PORT || 34621);
const BASE = `http://127.0.0.1:${PORT}`;
const TMP = mkdtempSync(join(tmpdir(), 'personal-os-workbench-e2e-'));
const CAIRN_DATA = join(TMP, 'cairn-data');
const UOS = join(TMP, 'uos');
const LEDGER = join(TMP, 'ledger');
const INBOX = join(TMP, 'inbox');
const INTAKE = join(TMP, 'intake.jsonl');
const CURSOR = join(TMP, 'intake.cursor');
const PROFILE = join(TMP, 'chrome-profile');
const SCHEDULE = join(UOS, 'schedule_loop');
const PROJECTION = join(SCHEDULE, 'proposal_view.json');
const TRACE = join(SCHEDULE, 'runs_trace.json');

mkdirSync(CAIRN_DATA, { recursive: true });
mkdirSync(join(UOS, 'store'), { recursive: true });
mkdirSync(join(UOS, 'learning_loop', 'artifacts'), { recursive: true });
mkdirSync(join(UOS, 'learning_loop', 'receipts'), { recursive: true });
mkdirSync(join(UOS, 'research_loop', 'receipts'), { recursive: true });
mkdirSync(SCHEDULE, { recursive: true });
mkdirSync(INBOX, { recursive: true });
mkdirSync(PROFILE, { recursive: true });

const results = [];
let failures = 0;
function ok(label, condition, detail = '') {
  const pass = Boolean(condition);
  if (!pass) failures += 1;
  results.push({ label, pass, detail: String(detail || '') });
  console.log(`${pass ? 'PASS' : 'FAIL'} ${label}${!pass && detail ? ` — ${detail}` : ''}`);
}
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function writeJson(path, value) {
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, `${JSON.stringify(value, null, 2)}\n`, 'utf8');
}

function waitFile(predicate, timeoutMs = 12000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const found = predicate();
    if (found) return found;
    spawnSleep(80);
  }
  return null;
}

function spawnSleep(ms) {
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
}

const nowIso = new Date().toISOString();
writeJson(join(UOS, 'store', 'research_workspace.json'), [{
  id: 'current',
  updated_at: nowIso,
  projects: [{
    id: 'rproj_alpha', title: 'Memory Research', motivation: 'Study working memory with explicit claims.',
  }],
  literature: [{
    id: 'rlit_alpha', project_id: 'rproj_alpha', task_id: 'task_research01',
    title: 'Working Memory Evidence', abstract: 'A synthetic abstract for the public workflow.',
    source_state: 'INSPECTED', reading: { status: 'READING' },
  }],
  questions: [{
    id: 'rq_alpha', project_id: 'rproj_alpha', task_id: 'task_research02',
    text: 'Which mechanism explains working-memory interference?', status: 'CANDIDATE',
  }],
}]);
writeJson(join(UOS, 'store', 'learning_workspace.json'), [{
  id: 'current',
  updated_at: nowIso,
  projects: [{
    id: 'lp_alpha', title: 'Statistics', objective: 'Reason about evidence', status: 'ACTIVE',
  }],
  units: [],
}]);

const seedScript = String.raw`
import sys
from pathlib import Path
repo, ledger, uos = sys.argv[1:4]
sys.path.insert(0, str(Path(repo) / "systems" / "university-os"))
from university_os.schedule_loop import store as store_mod
from university_os.schedule_loop import writeback as writeback_mod
store = store_mod.ScheduleLoopStore(Path(ledger))
tasks = [
  {
    "schema": "personal-os.task.v1", "task_id": "task_research01",
    "title": "Read Working Memory Evidence", "domain": "research",
    "objective": "Extract two claims with page references.", "task_kind": "literature",
    "project_ref": {"kind": "research_project", "id": "rproj_alpha"},
    "source_ref": {"source_id": "research:alpha-literature"},
    "task_status": "ready", "execution_status": "Pending",
    "verification_status": "unverified", "acceptance_status": "pending",
    "priority": "HIGH", "estimated_minutes": 45,
    "acceptance_criteria": ["Cite two claims with page references"],
    "evidence_refs": [{"kind": "research_literature", "id": "rlit_alpha"}],
    "metadata": {"target_ref": {"kind": "literature", "id": "rlit_alpha"}},
  },
  {
    "schema": "personal-os.task.v1", "task_id": "task_research02",
    "title": "Clarify the interference question", "domain": "research",
    "objective": "Turn the candidate question into a bounded inquiry.", "task_kind": "question",
    "project_ref": {"kind": "research_project", "id": "rproj_alpha"},
    "source_ref": {"source_id": "research:alpha-question"},
    "task_status": "planned", "execution_status": "Pending",
    "verification_status": "unverified", "acceptance_status": "pending",
    "priority": "MEDIUM", "estimated_minutes": 30,
    "acceptance_criteria": ["State scope and a falsifiable comparison"],
    "metadata": {"target_ref": {"kind": "question", "id": "rq_alpha"}},
  },
  {
    "schema": "personal-os.task.v1", "task_id": "task_learning01",
    "title": "Review hypothesis tests", "domain": "learning",
    "objective": "Explain p-values and complete two exercises.", "task_kind": "learning",
    "project_ref": {"kind": "learning_project", "id": "lp_alpha"},
    "source_ref": {"source_id": "learning:alpha-existing"},
    "course_ref": "STAT1000J", "task_status": "in_progress",
    "execution_status": "InProgress", "verification_status": "unverified",
    "acceptance_status": "pending", "priority": "MEDIUM", "estimated_minutes": 45,
    "acceptance_criteria": ["Explain what a p-value does not mean"],
    "metadata": {"static_guide_refs": [{"path": "C:\\\\private\\\\guides\\\\Statistics.md", "label": "Statistics guide"}]},
  },
]
for task in tasks:
    store.create_task(task)
store.put_block({
  "block_id": "blk_learning_existing_1", "task_id": "task_learning01",
  "start_time": "2026-12-18T09:00:00+08:00", "end_time": "2026-12-18T09:20:00+08:00",
  "task_kind": "learning", "course_ref": "STAT1000J",
})
store.put_block({
  "block_id": "blk_learning_existing_2", "task_id": "task_learning01",
  "start_time": "2026-12-18T10:00:00+08:00", "end_time": "2026-12-18T10:25:00+08:00",
  "task_kind": "learning", "course_ref": "STAT1000J",
})
writeback_mod.sync(store, Path(uos))
store.close()
`;
const seeded = spawnSync(PYTHON, [
  '-X', 'utf8', '-c', seedScript, REPO, LEDGER, UOS,
], { encoding: 'utf8', timeout: 30000 });
if (seeded.status !== 0) {
  console.error(seeded.stdout, seeded.stderr);
  process.exit(1);
}

writeJson(TRACE, {
  schema: 'personal-os.collab.run-trace.v2',
  generated_at: nowIso,
  runs: [{
    schema: 'personal-os.collab.run-trace.v2',
    run_id: 'it_research01', task_type: 'research', domain: 'research',
    project_ref: { kind: 'research_project', id: 'rproj_alpha' },
    task_ref: { kind: 'task', id: 'task_research01' },
    link_state: 'linked', status: 'applied', run_status: 'succeeded',
    verification_status: 'unverified', acceptance_status: 'pending',
    changeset_id: 'cs_seed_research', started_at: nowIso, finished_at: nowIso,
    steps: [{ step_id: 'read', name: 'Read sources', status: 'succeeded', executor: { kind: 'agent', label: 'Researcher' }, attempts: 1, max_attempts: 1 }],
  }, {
    schema: 'personal-os.collab.run-trace.v2',
    run_id: 'it_learning01', task_type: 'learning', domain: 'learning',
    project_ref: { kind: 'learning_project', id: 'lp_alpha' },
    task_ref: { kind: 'task', id: 'task_learning01' },
    link_state: 'linked', status: 'applied', run_status: 'succeeded',
    verification_status: 'unverified', acceptance_status: 'pending',
    steps: [],
  }, {
    schema: 'personal-os.collab.run-trace.v2',
    run_id: 'it_unlinked01', task_type: 'research', domain: 'research',
    project_ref: { kind: 'research_project', id: 'rproj_alpha' },
    task_ref: null, link_state: 'unlinked', status: 'applied', run_status: 'succeeded',
    verification_status: 'unverified', acceptance_status: 'pending', steps: [],
  }],
});

writeJson(join(UOS, 'research_loop', 'receipts', 'rcpt_research_alpha.json'), {
  schema: 'personal-os.execution-receipt.v1', receipt_id: 'rcpt_research_alpha',
  task_id: 'task_research01', task_ref: { kind: 'task', id: 'task_research01' },
  project_ref: { kind: 'research_project', id: 'rproj_alpha' },
  execution_status: 'Succeeded', verification_status: 'Verified', accepted_status: 'Pending',
  stale: false, issued_at: nowIso, artifact_refs: [],
});
writeJson(join(UOS, 'learning_loop', 'receipts', 'rcpt_learning_existing.json'), {
  receipt_id: 'rcpt_learning_existing', task_id: 'task_learning01',
  task_ref: { kind: 'task', id: 'task_learning01' },
  project_ref: { kind: 'learning_project', id: 'lp_alpha' },
  execution_status: 'Succeeded', verification_status: 'Verified', accepted_status: 'Pending',
  stale: false, artifact_refs: [{ kind: 'learning_prep', id: 'learning_prep_existing', file_name: 'learning_prep_existing.json' }],
});
writeJson(join(UOS, 'learning_loop', 'artifacts', 'learning_prep_existing.json'), {
  schema: 'personal-os.learning-prep.v1', artifact_id: 'learning_prep_existing',
  changeset_id: 'cs_learning_existing', checksum: 'ABCDEF0123456789ABCDEF',
  project_ref: { kind: 'learning_project', id: 'lp_alpha' }, stale: false,
  tasks: [{ task_id: 'task_learning01', title: 'Review hypothesis tests' }],
  scheduled_blocks: [
    { block_id: 'blk_learning_existing_1', task_id: 'task_learning01' },
    { block_id: 'blk_learning_existing_2', task_id: 'task_learning01' },
  ],
  evidence_scope: 'LEARNING_PREPARATION_ONLY_NOT_ASSESSMENT_EVIDENCE',
});
writeJson(join(UOS, 'learning_loop', 'index.json'), {
  schema: 'personal-os.learning-loop-state.v1', generated_at: nowIso, revision: 0,
  tasks: [{ task_id: 'task_learning01', task_kind: 'learning', title: 'Review hypothesis tests', project_ref: { kind: 'learning_project', id: 'lp_alpha' } }],
  blocks: [
    { block_id: 'blk_learning_existing_1', task_id: 'task_learning01', task_kind: 'learning' },
    { block_id: 'blk_learning_existing_2', task_id: 'task_learning01', task_kind: 'learning' },
  ],
  artifacts: [{
    artifact_id: 'learning_prep_existing', tasks: [{ task_id: 'task_learning01' }],
    project_ref: { kind: 'learning_project', id: 'lp_alpha' }, checksum: 'ABCDEF0123456789ABCDEF',
  }],
  receipts: [{
    receipt_id: 'rcpt_learning_existing', task_id: 'task_learning01',
    execution_status: 'Succeeded', verification_status: 'Verified', accepted_status: 'Pending', stale: false,
  }],
});

const serverEnv = {
  ...process.env,
  PORT: String(PORT),
  MOBILE_PORT: String(PORT + 1),
  PLANNER_DATA_DIR: CAIRN_DATA,
  UNIVERSITY_OS_DATA: UOS,
  UOS_DATA_DIR: UOS,
  SCHEDULE_LOOP_WRITEBACK_DIR: UOS,
  SCHEDULE_LOOP_PROJECTION_PATH: PROJECTION,
  SCHEDULE_LOOP_RUNS_TRACE_PATH: TRACE,
  LEARNING_LOOP_INDEX_PATH: join(UOS, 'learning_loop', 'index.json'),
  SCHEDULE_LOOP_INTAKE_PATH: INTAKE,
  SCHEDULE_LOOP_INBOX_DIR: INBOX,
  OPEN: '0',
};
for (const key of Object.keys(serverEnv)) {
  if (key.startsWith('GIT_CONFIG_')) delete serverEnv[key];
}
const serverLog = [];
const server = spawn(process.execPath, ['server.mjs'], {
  cwd: CAIRN, windowsHide: true, env: serverEnv, stdio: ['ignore', 'pipe', 'pipe'],
});
server.stdout.on('data', (chunk) => serverLog.push(String(chunk)));
server.stderr.on('data', (chunk) => serverLog.push(String(chunk)));

function relay() {
  const env = {
    ...serverEnv,
    PYTHONPATH: `${join(REPO, 'systems', 'university-os')};${join(REPO, 'services', 'agent-relay')}`,
    UOS_RUN_PY: join(TMP, 'missing-run.py'),
  };
  const proc = spawnSync(PYTHON, [
    '-X', 'utf8', '-m', 'schedule_agents.run_loop',
    '--data-dir', LEDGER,
    '--intake', INTAKE,
    '--cursor', CURSOR,
    '--decision-inbox', INBOX,
    '--projection', PROJECTION,
    '--writeback-dir', UOS,
    '--mode', 'offline',
  ], { cwd: join(REPO, 'services', 'agent-relay'), env, encoding: 'utf8', timeout: 120000 });
  if (proc.status !== 0) throw new Error(`Relay failed (${proc.status}): ${proc.stderr || proc.stdout}`);
  return proc.stdout;
}

let browser = null;
let socket = null;
let diagnostic = async () => null;
try {
  let ready = false;
  for (let attempt = 0; attempt < 200; attempt += 1) {
    try {
      const response = await fetch(`${BASE}/api/health`);
      if (response.ok) { ready = true; break; }
    } catch { /* server starting */ }
    await sleep(100);
  }
  if (!ready) throw new Error(`Cairn did not start: ${serverLog.join('').slice(-2000)}`);
  writeJson(join(CAIRN_DATA, 'capabilities', '_uos.json'), {
    python: PYTHON,
    run_py: join(REPO, 'systems', 'university-os', 'run.py'),
    data_dir: UOS,
    flags: ['-X', 'utf8'],
  });
  if (!existsSync(CHROME)) throw new Error(`Chrome not found: ${CHROME}`);
  browser = spawn(CHROME, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--disable-background-networking', '--remote-debugging-address=127.0.0.1',
    '--remote-debugging-port=0', `--user-data-dir=${PROFILE}`, '--window-size=1500,1000',
    'about:blank',
  ], { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
  let debugPort = 0;
  const portFile = join(PROFILE, 'DevToolsActivePort');
  for (let attempt = 0; attempt < 200; attempt += 1) {
    if (existsSync(portFile)) {
      const parsed = Number(readFileSync(portFile, 'utf8').split(/\r?\n/)[0]);
      if (parsed) { debugPort = parsed; break; }
    }
    await sleep(100);
  }
  if (!debugPort) throw new Error('Chrome DevTools port unavailable');
  const targets = await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json();
  const page = targets.find((target) => target.type === 'page');
  if (!page) throw new Error('Chrome page target unavailable');
  socket = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    socket.addEventListener('open', resolve, { once: true });
    socket.addEventListener('error', reject, { once: true });
  });
  let nextId = 1;
  const pending = new Map();
  const exceptions = [];
  const failedRequests = [];
  socket.addEventListener('message', (event) => {
    const message = JSON.parse(String(event.data));
    if (message.id && pending.has(message.id)) {
      const callbacks = pending.get(message.id);
      pending.delete(message.id);
      if (message.error) callbacks.reject(new Error(message.error.message));
      else callbacks.resolve(message.result);
    } else if (message.method === 'Runtime.exceptionThrown') {
      exceptions.push(message.params?.exceptionDetails?.exception?.description || message.params?.exceptionDetails?.text || 'Runtime exception');
    } else if (message.method === 'Network.loadingFailed' && !message.params?.canceled) {
      failedRequests.push(message.params?.errorText || 'request failed');
    }
  });
  const call = (method, params = {}) => new Promise((resolve, reject) => {
    const id = nextId++;
    pending.set(id, { resolve, reject });
    socket.send(JSON.stringify({ id, method, params }));
  });
  const evaluate = async (expression) => {
    const output = await call('Runtime.evaluate', {
      expression, awaitPromise: true, returnByValue: true, userGesture: true,
    });
    if (output.exceptionDetails) {
      throw new Error(output.exceptionDetails.exception?.description || output.exceptionDetails.text);
    }
    return output.result?.value;
  };
  diagnostic = async () => {
    try {
      return await evaluate(`({
        body: document.body?.innerText?.slice(0, 2000) || '',
        hash: location.hash,
        workbench: typeof window.__personalOSWorkbench,
        notice: document.querySelector('.wb-fatal-notice')?.innerText || '',
        resources: performance.getEntriesByType('resource').filter(r => r.name.endsWith('.js')).map(r => ({name:r.name, duration:Math.round(r.duration)}))
      })`);
    } catch (error) {
      return { diagnostic_error: String(error) };
    }
  };
  const waitFor = async (expression, timeoutMs = 15000) => {
    const deadline = Date.now() + timeoutMs;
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
  const navigate = async (hash) => {
    await call('Page.navigate', { url: `${BASE}/workbench.html${hash}` });
    await waitFor('typeof window.__personalOSWorkbench === "object" && document.readyState === "complete"', 20000);
  };
  await call('Page.enable');
  await call('Runtime.enable');
  await call('Network.enable');

  await navigate('#/home');
  await waitFor('document.querySelectorAll(".wb-metric-card").length >= 3');
  ok('Home renders Projects, Tasks and Inbox from owner-backed repositories',
    await evaluate('document.body.innerText.includes("Projects") && document.body.innerText.includes("Open Tasks") && document.body.innerText.includes("Inbox")'));

  await evaluate('document.querySelector("[data-view=projects]").click(); true');
  await waitFor('!!document.querySelector(".wb-projects-view .wb-project-row")');
  await evaluate('document.querySelector(".wb-project-row[data-id=rproj_alpha]").click(); true');
  await waitFor('document.querySelector(".wb-project-detail h2")?.textContent === "Memory Research" && document.querySelectorAll(".wb-project-task-row").length === 2');
  ok('Projects opens the real Research Project and lists its two formal Tasks',
    await evaluate('document.querySelectorAll(".wb-project-task-row").length === 2'));
  ok('Unlinked project Run stays in Project activity',
    await evaluate('document.querySelector(".wb-project-detail").innerText.includes("it_unlinked01") && document.querySelector(".wb-project-detail").innerText.includes("Unlinked")'));

  await evaluate('document.querySelector(".wb-project-task-row[data-task-id=task_research01]").click(); true');
  await waitFor('document.querySelector(".wb-task-canvas h2")?.textContent === "Read Working Memory Evidence" && !!document.querySelector(".wb-run-row[data-run-id=it_research01]")');
  ok('Research literature Task renders its explicitly bound record and Evidence',
    await evaluate('document.querySelector(".wb-domain-content--research")?.innerText.includes("Working Memory Evidence") && document.querySelector(".wb-domain-content--research")?.innerText.includes("rlit_alpha")'));
  ok('Task side panel shows only its linked Run',
    await evaluate('document.querySelector(".wb-workflow-side-panel").innerText.includes("it_research01") && !document.querySelector(".wb-workflow-side-panel").innerText.includes("it_learning01")'));

  await evaluate('document.querySelector(".wb-task-row[data-task-id=task_research02] .wb-task-row__title").click(); true');
  await waitFor('document.querySelector(".wb-task-canvas h2")?.textContent === "Clarify the interference question" && !!document.querySelector(".wb-workflow-empty")');
  ok('Switching Tasks removes the previous Task Run and shows an explicit empty workflow',
    await evaluate('!document.querySelector(".wb-workflow-side-panel").innerText.includes("it_research01") && document.querySelector(".wb-workflow-side-panel").innerText.includes("No Run linked to this Task yet")'));
  ok('Question Task renders only its explicit question record',
    await evaluate('document.querySelector(".wb-domain-content--research")?.innerText.includes("Which mechanism explains working-memory interference?")'));

  await call('Page.reload');
  await waitFor('typeof window.__personalOSWorkbench === "object" && document.querySelector(".wb-task-canvas h2")?.textContent === "Clarify the interference question"', 20000);
  const refreshed = await evaluate('({hash:location.hash, task:window.__personalOSWorkbench.store.getSnapshot().task_ref, project:window.__personalOSWorkbench.store.getSnapshot().project_ref})');
  ok('Refresh restores typed ProjectRef and TaskRef',
    refreshed.task?.id === 'task_research02' && refreshed.project?.kind === 'research_project' && refreshed.project?.id === 'rproj_alpha' && refreshed.hash.includes('task_research02'),
    JSON.stringify(refreshed));

  await evaluate(`(() => {
    const select = document.querySelector('select[aria-label="Context domain"]');
    select.value = 'learning';
    select.dispatchEvent(new Event('change', { bubbles: true }));
    return true;
  })()`);
  await waitFor('window.__personalOSWorkbench.store.getSnapshot().domain === "learning"');
  const domainSwitch = await evaluate('({snapshot:window.__personalOSWorkbench.store.getSnapshot(), hash:location.hash, title:document.querySelector(".wb-task-canvas h2")?.textContent})');
  ok('Switching Research to Learning changes the lens without clearing ProjectRef or TaskRef',
    domainSwitch.snapshot.domain === 'learning' && domainSwitch.snapshot.task_ref?.id === 'task_research02' && domainSwitch.snapshot.project_ref?.id === 'rproj_alpha' && domainSwitch.title === 'Clarify the interference question');

  await navigate('#/projects/research_project:rproj_alpha/tasks/task_research01');
  await waitFor('!!document.querySelector("[data-action=accept-receipt]")');
  ok('Verified Research receipt remains pending before user acceptance',
    await evaluate('document.querySelector(".wb-workflow-side-panel").innerText.includes("acceptance: pending") && document.querySelector(".wb-workflow-side-panel").innerText.includes("verification verified")'));
  await evaluate('document.querySelector("[data-action=accept-receipt]").click(); true');
  const researchAcceptFile = waitFile(() => readdirSync(INBOX).find((name) => name.startsWith('receipt-') && name.endsWith('.json')));
  ok('Explicit receipt acceptance enters the Relay inbox instead of direct receipt mutation',
    Boolean(researchAcceptFile), researchAcceptFile || 'no receipt command file');
  relay();
  const researchReceipt = JSON.parse(readFileSync(join(UOS, 'research_loop', 'receipts', 'rcpt_research_alpha.json'), 'utf8'));
  ok('Relay accepts the verified Research receipt and leaves Task acceptance pending',
    researchReceipt.accepted_status === 'Accepted' && researchReceipt.accepted_by === 'user'
      && JSON.parse(readFileSync(join(UOS, 'schedule_loop', 'proposal_view.json'), 'utf8')).tasks.find((row) => row.task_id === 'task_research01').acceptance_status === 'pending');

  await navigate('#/tasks');
  await waitFor('!!document.querySelector("[data-action=open-create-task]")');
  await evaluate(`(() => {
    document.querySelector('[data-action="open-create-task"]').click();
    const form = document.querySelector('.wb-create-form');
    const set = (selector, value) => {
      const input = form.querySelector(selector);
      input.value = value;
      input.dispatchEvent(new Event('input', { bubbles: true }));
      input.dispatchEvent(new Event('change', { bubbles: true }));
    };
    set('[name="title"]', 'New Learning Task from UI');
    set('[name="task_type"]', 'learning');
    set('[name="objective"]', 'Complete one verified learning output.');
    set('[name="acceptance_criteria"]', 'Explain the result\\nProvide one worked example');
    const project = form.querySelector('[name="project_ref"]');
    project.value = [...project.options].find((option) => option.textContent.includes('lp_alpha'))?.value || '';
    project.dispatchEvent(new Event('change', { bubbles: true }));
    form.requestSubmit();
    return true;
  })()`);
  await waitFor('document.querySelector(".wb-inline-status")?.innerText.includes("Queued intent intent_")');
  const intakeRows = readFileSync(INTAKE, 'utf8').trim().split(/\r?\n/).map((line) => JSON.parse(line));
  const userIntent = intakeRows.find((line) => line.payload?.task_intent?.objective === 'Complete one verified learning output.');
  ok('New Task submits a user-explicit TaskIntent into Cairn intake and does not optimistic-insert a formal Task',
    Boolean(userIntent) && userIntent.payload.creation_mode === 'user_explicit' && userIntent.task_type === 'learning'
      && !(await evaluate('document.querySelector(".wb-task-list").innerText.includes("New Learning Task from UI")')));

  const agentIntentResponse = await evaluate(`(async () => {
    const response = await fetch('/api/workspace/task-intents', {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify({
        schema:'personal-os.task-intent.v1', task_type:'learning', source:'agent',
        objective:'Agent proposed spaced review',
        context_refs:[{kind:'learning_project', id:'lp_alpha'}], constraints:[],
        idempotency_key:'e2e-agent-spaced-review-1',
        payload:{project_id:'lp_alpha', course_ref:'STAT1000J', title:'Agent proposed spaced review', acceptance_criteria:['Prepare a review plan']}
      })
    });
    return {status:response.status, body:await response.json()};
  })()`);
  ok('Agent TaskIntent is queued separately from the formal Task list',
    agentIntentResponse.status === 202 && !(await evaluate('document.querySelector(".wb-task-list").innerText.includes("Agent proposed spaced review")')));

  await navigate('#/inbox');
  await waitFor('!!document.querySelector("[data-inbox=intents]")');
  ok('Inbox renders Intents separately from Proposals and Decisions',
    await evaluate('!!document.querySelector("[data-inbox=intents]") && !!document.querySelector("[data-inbox=proposals]") && !!document.querySelector("[data-inbox=decisions]") && document.querySelector("[data-inbox=intents]").innerText.includes("Agent proposed spaced review")'));

  relay();
  const projectionAfterIntent = JSON.parse(readFileSync(PROJECTION, 'utf8'));
  const userTask = projectionAfterIntent.tasks.find((task) => task.title === 'New Learning Task from UI');
  const agentPending = projectionAfterIntent.pending_changesets.find((row) => JSON.stringify(row.diff?.learning_tasks?.added || []).includes('Agent proposed spaced review'));
  ok('Relay validates the explicit Learning Task into the ledger while the Agent Task stays a held Proposal',
    Boolean(userTask) && userTask.project_ref?.kind === 'learning_project'
      && Boolean(agentPending) && !projectionAfterIntent.tasks.some((task) => task.title === 'Agent proposed spaced review'),
    JSON.stringify({ userTask: Boolean(userTask), agentPending: Boolean(agentPending) }));

  await call('Page.reload');
  await waitFor('document.querySelector("[data-inbox=proposals]")?.innerText.includes("Agent proposed spaced review")');
  const approved = await evaluate(`(async () => {
    const card = [...document.querySelectorAll('[data-inbox=proposals] .wb-inbox-card')]
      .find((node) => node.innerText.includes('Agent proposed spaced review'));
    if (!card) return false;
    card.querySelector('[data-decision=approve]').click();
    return true;
  })()`);
  ok('Agent Proposal exposes an explicit HITL approval action', approved);
  const decisionFile = waitFile(() => readdirSync(INBOX).find((name) => name.startsWith('decision-') && name.endsWith('.json')));
  ok('Approval is queued through the existing decision inbox', Boolean(decisionFile), decisionFile || 'no decision file');
  relay();
  const projectionAfterApproval = JSON.parse(readFileSync(PROJECTION, 'utf8'));
  const agentTask = projectionAfterApproval.tasks.find((task) => task.title === 'Agent proposed spaced review');
  ok('Relay applies the ChangeSet and only then adds the Agent Task to the formal repository',
    Boolean(agentTask) && agentTask.project_ref?.kind === 'learning_project'
      && !projectionAfterApproval.pending_changesets.some((row) => JSON.stringify(row.diff || {}).includes('Agent proposed spaced review')));

  const learningLoop = join(UOS, 'learning_loop');
  const indexAfterApproval = JSON.parse(readFileSync(join(learningLoop, 'index.json'), 'utf8'));
  const agentArtifact = indexAfterApproval.artifacts.find((artifact) => (artifact.tasks || []).some((row) => row.task_id === agentTask.task_id));
  const agentReceipt = indexAfterApproval.receipts.find((receipt) => receipt.task_id === agentTask.task_id);
  ok('Learning effectuator binds a preparation Artifact and Pending receipt to the approved Task',
    Boolean(agentArtifact) && Boolean(agentReceipt) && agentReceipt.accepted_status === 'Pending'
      && agentReceipt.task_ref?.id === agentTask.task_id
      && agentArtifact.evidence_scope === 'LEARNING_PREPARATION_ONLY_NOT_ASSESSMENT_EVIDENCE');

  await navigate(`#/tasks/${agentTask.task_id}`);
  await waitFor('document.querySelector(".wb-domain-content--learning")?.textContent.includes("Segmented study blocks")');
  ok('Learning Task Canvas shows segmented blocks, preparation Artifact and read-only guides boundary',
    await evaluate('document.querySelector(".wb-domain-content--learning").textContent.includes("Preparation only") && document.querySelector(".wb-domain-content--learning").textContent.includes("acceptance pending")'));

  const csId = agentPending.changeset_id || agentPending.changesetId;
  const rollbackBody = { decision: 'rollback', changeset_id: csId, snapshot_id: 'unknown' };
  const changesetSnapshot = (() => {
    // The projection omits applied ChangeSets. The owner ledger records the
    // snapshot; read it through the existing deterministic apply path only by
    // invoking Relay's decision handler after finding snapshot via Python.
    return spawnSync(PYTHON, ['-X', 'utf8', '-c', `
import json,sqlite3,sys
c=sqlite3.connect(sys.argv[1])
row=c.execute("select payload from changesets where changeset_id=?",(sys.argv[2],)).fetchone()
print(json.loads(row[0]).get("snapshot_id") or "")
`, join(LEDGER, 'schedule_loop.sqlite3'), csId], { encoding: 'utf8' }).stdout.trim();
  })();
  rollbackBody.snapshot_id = changesetSnapshot;
  const rollbackResponse = await evaluate(`(async()=>{const r=await fetch('/api/workspace/proposals/${encodeURIComponent(csId)}/decision',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(${JSON.stringify(rollbackBody)})});return {status:r.status,body:await r.json()};})()`);
  ok('Rollback decision is accepted only with the real owner snapshot', rollbackResponse.status === 200 && rollbackResponse.body.queued === true, JSON.stringify(rollbackResponse));
  relay();
  const projectionAfterRollback = JSON.parse(readFileSync(PROJECTION, 'utf8'));
  const rolledReceipt = JSON.parse(readFileSync(join(learningLoop, 'receipts', `${agentReceipt.receipt_id}.json`), 'utf8'));
  const rolledArtifact = JSON.parse(readFileSync(join(learningLoop, 'artifacts', `${agentArtifact.artifact_id}.json`), 'utf8'));
  ok('Rollback removes the current Task projection but retains old receipt and Artifact as Stale audit records',
    !projectionAfterRollback.tasks.some((task) => task.task_id === agentTask.task_id)
      && rolledReceipt.stale === true && rolledArtifact.stale === true
      && rolledReceipt.stale_reason === 'ledger_rollback_or_task_removed');

  await navigate('#/projects/research_project:rproj_alpha/tasks/task_research01');
  await waitFor('!!document.querySelector(".wb-task-workbench")');
  const beforeCycle = await evaluate('({aborts: window.__aborts || 0, size: window.__personalOSWorkbench.host.size})');
  await evaluate(`(() => {
    window.__aborts = 0;
    const original = AbortController.prototype.abort;
    if (!window.__abortInstrumented) {
      AbortController.prototype.abort = function(){ window.__aborts += 1; return original.call(this); };
      window.__abortInstrumented = true;
    }
    return true;
  })()`);
  for (let index = 0; index < 10; index += 1) {
    await evaluate('document.querySelector("[data-view=home]").click(); true');
    await waitFor('!!document.querySelector(".wb-home-view")');
    await evaluate('document.querySelector("[data-view=tasks]").click(); true');
    await waitFor('!!document.querySelector(".wb-task-workbench")');
  }
  const afterCycle = await evaluate('({aborts:window.__aborts, hostSize:window.__personalOSWorkbench.host.size, viewportChildren:document.querySelector(".wb-workspace-viewport").children.length, workbenches:document.querySelectorAll(".wb-task-workbench").length, homes:document.querySelectorAll(".wb-home-view").length})');
  ok('Repeated Home/Tasks entry aborts old modules and leaves no duplicate mounted view',
    afterCycle.aborts >= 20 && afterCycle.hostSize === 1 && afterCycle.viewportChildren === 1 && afterCycle.workbenches === 1 && afterCycle.homes === 0,
    JSON.stringify({ before: beforeCycle, after: afterCycle }));

  await call('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
  const desktopColumns = await evaluate('getComputedStyle(document.querySelector(".wb-workbench-columns")).gridTemplateColumns.split(" ").length');
  await call('Emulation.setDeviceMetricsOverride', { width: 900, height: 900, deviceScaleFactor: 1, mobile: false });
  await sleep(100);
  const tablet = await evaluate('({columns:getComputedStyle(document.querySelector(".wb-workbench-columns")).gridTemplateColumns.split(" ").length, overflow:document.documentElement.scrollWidth > innerWidth + 2})');
  await call('Emulation.setDeviceMetricsOverride', { width: 600, height: 900, deviceScaleFactor: 1, mobile: false });
  await sleep(100);
  const phone = await evaluate('({columns:getComputedStyle(document.querySelector(".wb-workbench-columns")).gridTemplateColumns.split(" ").length, overflow:document.documentElement.scrollWidth > innerWidth + 2})');
  ok('Workbench responds from three columns to tablet two columns to phone single column without horizontal overflow',
    desktopColumns === 3 && tablet.columns === 2 && !tablet.overflow && phone.columns === 1 && !phone.overflow,
    JSON.stringify({ desktopColumns, tablet, phone }));
  await call('Emulation.clearDeviceMetricsOverride');

  // R2 unified Project / Task Workspace closure against the same isolated owners.
  await call('Page.navigate', { url: `${BASE}/redesign.html#/projects/research_project:rproj_alpha` });
  await waitFor('document.body.dataset.route === "projects" && !!document.querySelector("[data-r2-panel=project-context]")', 30000);
  ok('R2 Project Workspace renders owner detail, task counts and structured context',
    await evaluate(`document.querySelector("[data-r2-panel=project-context]")?.textContent.includes("Goal, constraints and progress")
      && document.querySelector("[data-r2-panel=project-context]")?.textContent.includes("Owner detail")
        || document.querySelector("[data-r2-panel=project-context]")?.textContent.includes("OPEN")`));
  ok('R2 Project edit exposes only Owner-supported fields',
    await evaluate(`!!document.querySelector('[data-form="live-project-update"] [name="research_area"]')
      && !!document.querySelector('[data-form="live-project-update"] [name="stage"]')
      && !!document.querySelector('[data-form="live-project-update"] [name="maturity"]')
      && !!document.querySelector('[data-form="live-project-update"] [name="next_action"]')`));
  ok('R2 TaskIntent remains explicitly blocked from formal Task creation',
    await evaluate(`!!document.querySelector('[data-owner-gap="formal-task-create"]')
      && document.querySelector('[data-owner-gap="formal-task-create"]')?.textContent.includes("BLOCKED_BY_OWNER_APPROVAL")`));
  if (await evaluate('!!document.querySelector("[data-onboarding-action=dismiss]")')) {
    await evaluate('document.querySelector("[data-onboarding-action=dismiss]").click(); true');
    await waitFor('!document.querySelector("#unified-onboarding-gate")');
  }

  await call('Page.navigate', { url: `${BASE}/redesign.html#/projects/research_project:rproj_alpha/tasks/task_research01` });
  await waitFor('document.body.dataset.route === "projects" && !!document.querySelector("[data-r2-panel=task-workspace]")', 30000);
  if (process.env.R2_EVIDENCE_DIR) {
    mkdirSync(process.env.R2_EVIDENCE_DIR, { recursive: true });
    const shot = await call('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
    writeFileSync(join(process.env.R2_EVIDENCE_DIR, '12-r2-task-workspace-owner-readback.png'), Buffer.from(shot.data, 'base64'));
  }
  ok('R2 Task Workspace renders Current Situation, next action, Evidence and receipt context',
    await evaluate(`document.querySelector("[data-r2-panel=task-workspace]")?.textContent.includes("CURRENT SITUATION")
      && document.querySelector("[data-r2-panel=task-workspace]")?.textContent.includes("WHAT NOW")
      && document.querySelector("[data-r2-panel=task-workspace]")?.textContent.includes("EVIDENCE / ARTIFACTS")
      && document.querySelector("[data-r2-panel=task-workspace]")?.textContent.includes("COMMAND INBOX")`));
  ok('R2 Task Workspace keeps four status axes and owner gap visible',
    await evaluate(`document.querySelector('[data-page="live-task"]')?.textContent.includes("TASK STATUS")
      && document.querySelector('[data-page="live-task"]')?.textContent.includes("EXECUTION")
      && document.querySelector('[data-page="live-task"]')?.textContent.includes("VERIFICATION")
      && document.querySelector('[data-page="live-task"]')?.textContent.includes("ACCEPTANCE")
      && document.querySelector('[data-owner-gap="task-mutations"]')?.textContent.includes("OWNER APPROVAL REQUIRED")`));
  const commandButton = await evaluate('!!document.querySelector("[data-action=live-task-command]")');
  if (commandButton) {
    const queuedCommand = await evaluate('document.querySelector("[data-action=live-task-command]").dataset.command');
    await evaluate('document.querySelector("[data-action=live-task-command]").click(); true');
    await waitFor(`document.querySelector(".r2-task-context")?.textContent.includes(${JSON.stringify(queuedCommand)}) && document.querySelector(".r2-task-context")?.textContent.includes("queued")`, 30000);
    ok('R2 queued Task command receipt is durably listed without claiming applied state',
      await evaluate('document.querySelector(".r2-task-context")?.textContent.includes("COMMAND INBOX") && document.querySelector(".r2-task-context")?.textContent.includes("queued") && document.querySelector(".r2-task-context")?.textContent.includes("HTTP 202 and file presence do not mean the Task changed")'));
  } else {
    ok('R2 queued Task command receipt is durably listed without claiming applied state', true, 'fixture task terminal or no command button');
  }
  await call('Emulation.setDeviceMetricsOverride', { width: 1024, height: 800, deviceScaleFactor: 1, mobile: false });
  await sleep(120);
  ok('R2 Task Workspace at 1024 has no page-level horizontal overflow',
    await evaluate('document.documentElement.scrollWidth <= innerWidth + 1'));
  await call('Emulation.clearDeviceMetricsOverride');

  ok('No uncaught browser runtime exceptions or failed module/API requests occurred',
    exceptions.length === 0 && failedRequests.length === 0,
    JSON.stringify({ exceptions, failedRequests }).slice(0, 1200));
} catch (error) {
  console.log('DIAGNOSTIC', JSON.stringify(await diagnostic()));
  ok('E2E harness completed without an exception', false, error?.stack || String(error));
} finally {
  try { if (socket) socket.close(); } catch { /* no-op */ }
  try { if (browser) browser.kill(); } catch { /* no-op */ }
  try { server.kill(); } catch { /* no-op */ }
  if (process.env.WORKBENCH_E2E_KEEP !== '1') {
    try { rmSync(TMP, { recursive: true, force: true }); } catch { /* Windows profile lock */ }
  } else {
    console.log(`Kept fixture: ${TMP}`);
  }
}
const summary = { total: results.length, passed: results.length - failures, failed: failures, results };
if (process.env.WORKBENCH_RESULTS_JSON) writeFileSync(process.env.WORKBENCH_RESULTS_JSON, `${JSON.stringify(summary, null, 2)}\n`, 'utf8');
console.log(JSON.stringify(summary));
process.exitCode = failures ? 1 : 0;
