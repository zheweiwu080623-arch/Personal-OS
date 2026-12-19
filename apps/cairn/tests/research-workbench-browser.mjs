// Real-browser acceptance for the Research Workbench P0 slice and full-height domain rail.
// Starts an isolated Cairn server and Chrome profile; never touches port 3210 or production data.

import { spawn } from 'node:child_process';
import {
  existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const REPO_ROOT = resolve(ROOT, '..', '..');
const CHROME = process.env.CHROME_PATH || (process.platform === 'win32'
  ? 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe'
  : 'google-chrome');
const PORT = Number(process.env.RESEARCH_WORKBENCH_TEST_PORT || 34652);
const BASE = `http://127.0.0.1:${PORT}`;
const TMP = mkdtempSync(join(tmpdir(), 'cairn-research-workbench-browser-'));
const DATA = join(TMP, 'data');
const PROFILE = join(TMP, 'profile');
const OUT = process.env.RESEARCH_WORKBENCH_OUT
  || join(REPO_ROOT, 'work', 'evidence', 'research-workbench-20261219');

mkdirSync(DATA, { recursive: true });
mkdirSync(PROFILE, { recursive: true });
mkdirSync(OUT, { recursive: true });

const sleep = (ms) => new Promise((resolvePromise) => setTimeout(resolvePromise, ms));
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
for (const key of Object.keys(env)) {
  if (key.startsWith('GIT_CONFIG_')) delete env[key];
}

const server = spawn(process.execPath, ['server.mjs'], {
  cwd: ROOT,
  env,
  windowsHide: true,
  stdio: ['ignore', 'pipe', 'pipe'],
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
      if ((await fetch(`${BASE}/api/health`)).ok) {
        ready = true;
        break;
      }
    } catch {
      // Server is still starting.
    }
    await sleep(100);
  }
  if (!ready) throw new Error(`server unavailable: ${serverLog.join('').slice(-2000)}`);
  if (!existsSync(CHROME)) throw new Error(`Chrome not found: ${CHROME}`);

  browser = spawn(CHROME, [
    '--headless=new',
    '--disable-gpu',
    '--no-first-run',
    '--no-default-browser-check',
    '--disable-background-networking',
    '--remote-debugging-address=127.0.0.1',
    '--remote-debugging-port=0',
    `--user-data-dir=${PROFILE}`,
    '--window-size=1440,1000',
    'about:blank',
  ], { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });

  let debugPort = 0;
  const portFile = join(PROFILE, 'DevToolsActivePort');
  for (let i = 0; i < 200; i += 1) {
    if (existsSync(portFile)) {
      const value = Number(readFileSync(portFile, 'utf8').split(/\r?\n/)[0]);
      if (value) {
        debugPort = value;
        break;
      }
    }
    await sleep(100);
  }
  if (!debugPort) throw new Error('Chrome DevTools port unavailable');

  const targets = await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json();
  const page = targets.find((target) => target.type === 'page');
  socket = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((resolvePromise, reject) => {
    socket.addEventListener('open', resolvePromise, { once: true });
    socket.addEventListener('error', reject, { once: true });
  });

  let nextId = 1;
  const pending = new Map();
  const exceptions = [];
  const consoleErrors = [];
  const badResponses = [];
  const workbenchResponses = [];
  const requestUrls = new Map();
  const failedCriticalRequests = [];

  socket.addEventListener('message', (event) => {
    const message = JSON.parse(String(event.data));
    if (message.id && pending.has(message.id)) {
      const item = pending.get(message.id);
      pending.delete(message.id);
      if (message.error) item.reject(new Error(message.error.message));
      else item.resolve(message.result);
      return;
    }
    if (message.method === 'Runtime.exceptionThrown') {
      exceptions.push(
        message.params?.exceptionDetails?.exception?.description
        || message.params?.exceptionDetails?.text
        || 'runtime exception',
      );
    }
    if (message.method === 'Runtime.consoleAPICalled' && message.params?.type === 'error') {
      consoleErrors.push((message.params.args || []).map((arg) => arg.value || arg.description || '').join(' '));
    }
    if (message.method === 'Network.requestWillBeSent') {
      requestUrls.set(message.params.requestId, message.params.request?.url || '');
    }
    if (message.method === 'Network.responseReceived') {
      const response = message.params.response;
      if (response.url?.includes('/modules/research-workbench/')
        || /\/api\/modules(?:\?|$)/.test(response.url || '')) {
        workbenchResponses.push({ status: response.status, url: response.url });
      }
      if (response.url?.startsWith(BASE) && response.status >= 400 && !response.url.includes('/favicon')) {
        badResponses.push({ status: response.status, url: response.url });
      }
    }
    if (message.method === 'Network.loadingFailed') {
      const url = requestUrls.get(message.params.requestId) || '';
      const critical = ['Document', 'Script', 'Stylesheet'].includes(message.params.type);
      if (critical && url.startsWith(BASE) && message.params.errorText !== 'net::ERR_ABORTED') {
        failedCriticalRequests.push({ type: message.params.type, url, error: message.params.errorText });
      }
    }
  });

  const call = (method, params = {}) => new Promise((resolvePromise, reject) => {
    const id = nextId++;
    pending.set(id, { resolve: resolvePromise, reject });
    socket.send(JSON.stringify({ id, method, params }));
  });
  const evaluate = async (expression) => {
    const result = await call('Runtime.evaluate', {
      expression,
      awaitPromise: true,
      returnByValue: true,
      userGesture: true,
    });
    if (result.exceptionDetails) {
      throw new Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text);
    }
    return result.result?.value;
  };
  const waitFor = async (expression, timeout = 20000) => {
    const deadline = Date.now() + timeout;
    let last;
    while (Date.now() < deadline) {
      try {
        last = await evaluate(expression);
        if (last) return last;
      } catch (error) {
        last = String(error);
      }
      await sleep(100);
    }
    throw new Error(`wait timeout: ${expression}; last=${String(last)}`);
  };
  const screenshot = async (name) => {
    await evaluate('window.scrollTo(0, 0); true');
    await sleep(80);
    const shot = await call('Page.captureScreenshot', { format: 'png', fromSurface: true });
    writeFileSync(join(OUT, name), Buffer.from(shot.data, 'base64'));
  };
  const setViewport = async (width, height) => {
    await call('Emulation.setDeviceMetricsOverride', {
      width,
      height,
      deviceScaleFactor: 1,
      mobile: false,
    });
    await sleep(160);
  };
  const clickSelector = async (selector) => {
    const clicked = await evaluate(`(() => {
      const node = document.querySelector(${JSON.stringify(selector)});
      if (!node) return false;
      node.click();
      return true;
    })()`);
    if (!clicked) throw new Error(`selector not found: ${selector}`);
  };
  const changeSelect = async (selector, value) => {
    const changed = await evaluate(`(() => {
      const node = document.querySelector(${JSON.stringify(selector)});
      if (!node) return false;
      node.value = ${JSON.stringify(value)};
      node.dispatchEvent(new Event('change', { bubbles: true }));
      return true;
    })()`);
    if (!changed) throw new Error(`select not found: ${selector}`);
  };
  const waitResearchRoute = async (route, pageSelector = '') => {
    await waitFor(`(() => {
      const shell = document.querySelector('#view-research-workbench.active .rw-shell');
      if (!shell || shell.dataset.route !== ${JSON.stringify(route)}) return false;
      return ${pageSelector ? `!!document.querySelector(${JSON.stringify(pageSelector)})` : 'true'};
    })()`);
  };

  await call('Page.enable');
  await call('Runtime.enable');
  await call('Network.enable');
  await setViewport(1440, 1000);
  await call('Page.navigate', { url: `${BASE}/?classic=1` });
  await waitFor('document.body?.dataset?.appReady === "1" && typeof switchTab === "function"', 30000);
  if (await evaluate('!!document.querySelector("#ob-skipall")')) {
    await clickSelector('#ob-skipall');
    await waitFor('!document.querySelector("#onboarding-gate")');
  }

  const initialRail = await evaluate(`(() => {
    const rail = document.querySelector('#domain-rail');
    const rect = rail.getBoundingClientRect();
    const style = getComputedStyle(rail);
    const labels = [...rail.querySelectorAll('button b')].map((node) => ({
      text: node.textContent.trim(),
      width: node.clientWidth,
      scrollWidth: node.scrollWidth,
      clipped: node.scrollWidth > node.clientWidth + 1,
    }));
    const main = document.querySelector('#main').getBoundingClientRect();
    return {
      rect: { left: rect.left, top: rect.top, right: rect.right, bottom: rect.bottom, width: rect.width, height: rect.height },
      innerWidth,
      innerHeight,
      position: style.position,
      flexDirection: style.flexDirection,
      overflowY: style.overflowY,
      scrollHeight: rail.scrollHeight,
      clientHeight: rail.clientHeight,
      labels,
      mainLeft: main.left,
      docWidth: document.documentElement.scrollWidth,
    };
  })()`);
  ok('desktop domain rail is a full-height vertical sidebar rather than a compact floating dock',
    initialRail.position === 'fixed'
      && initialRail.flexDirection === 'column'
      && Math.abs(initialRail.rect.top) <= 1
      && Math.abs(initialRail.rect.bottom - initialRail.innerHeight) <= 1
      && Math.abs(initialRail.rect.height - initialRail.innerHeight) <= 1
      && initialRail.rect.width === 148
      && initialRail.rect.left === 0
      && initialRail.scrollHeight <= initialRail.clientHeight + 1,
    JSON.stringify(initialRail));
  ok('sidebar labels fit and the main shell reserves the full sidebar width without page overflow',
    initialRail.labels.length === 7
      && initialRail.labels.every((label) => !label.clipped && label.width > 0)
      && initialRail.mainLeft >= initialRail.rect.right
      && initialRail.docWidth <= initialRail.innerWidth + 1,
    JSON.stringify({ labels: initialRail.labels, mainLeft: initialRail.mainLeft, docWidth: initialRail.docWidth }));

  await clickSelector('#domain-rail [data-domain-tab="research-hub"]');
  await waitFor('!!document.querySelector("#view-research-workbench.active .rw-shell")');
  await waitResearchRoute('control-room', '.rw-page[data-page="control-room"]');

  const controlRoom = await evaluate(`(() => {
    const shell = document.querySelector('#view-research-workbench .rw-shell');
    const rect = shell.getBoundingClientRect();
    const quick = [...shell.querySelectorAll('.rw-quick-actions button')];
    const html = shell.innerHTML;
    const probe = document.createElement('style');
    probe.textContent = '.rw-shell::before{display:none!important}';
    document.head.appendChild(probe);
    const contentScrollWidth = shell.scrollWidth;
    probe.remove();
    return {
      hash: location.hash,
      bodyTheme: document.body.dataset.theme,
      accent: getComputedStyle(shell).getPropertyValue('--rw-accent').trim(),
      pageHead: getComputedStyle(document.querySelector('#page-head')).display,
      railActive: document.querySelector('#domain-rail [data-domain-tab="research-hub"]').classList.contains('active'),
      experiments: [...shell.querySelectorAll('.rw-experiment-card')].map((node) => node.dataset.experimentId),
      nodes: [...shell.querySelectorAll('.rw-node-card')].map((node) => node.dataset.nodeId),
      providers: [...shell.querySelectorAll('.rw-provider-mini')].map((node) => node.dataset.providerId),
      activity: shell.querySelectorAll('.rw-activity-row').length,
      findingRail: shell.querySelectorAll('.rw-rail .rw-finding-card').length,
      banner: shell.querySelector('.rw-demo-banner')?.innerText || '',
      quickDisabled: quick.length === 3 && quick.every((button) => button.disabled),
      pauseDisabled: shell.querySelector('.rw-experiment-card button[disabled]')?.disabled === true,
      secretLike: /sk-[A-Za-z0-9]{12,}/.test(html),
      rect: { left: rect.left, right: rect.right, width: rect.width },
      shellScrollWidth: shell.scrollWidth,
      contentScrollWidth,
      shellClientWidth: shell.clientWidth,
      overflowX: getComputedStyle(shell).overflowX,
      docWidth: document.documentElement.scrollWidth,
      innerWidth,
    };
  })()`);
  ok('Research rail entry opens the module-backed Control Room and keeps the existing shell ready',
    controlRoom.hash === '#research-workbench/control-room'
      && controlRoom.pageHead === 'none'
      && controlRoom.railActive
      && controlRoom.bodyTheme === 'p5'
      && controlRoom.accent.toLowerCase() === '#e60012',
    JSON.stringify(controlRoom));
  const readableType = await evaluate(`(() => {
    const describe = (selector) => {
      const node = document.querySelector(selector);
      const style = getComputedStyle(node);
      const rect = node.getBoundingClientRect();
      return {
        selector,
        text: node.textContent.trim(),
        family: style.fontFamily,
        style: style.fontStyle,
        weight: Number(style.fontWeight),
        transform: style.transform,
        width: rect.width,
        height: rect.height,
      };
    };
    return [
      describe('.rw-program-row h1'),
      describe('.rw-page-head h2'),
    ];
  })()`);
  ok('Research display headings use normal readable UI typography without the theme display-font skew',
    readableType.every((item) => item.family.includes('Segoe UI')
      && item.style === 'normal'
      && item.weight >= 700
      && item.transform === 'none'
      && item.width > 120
      && item.height >= 20),
    JSON.stringify(readableType));
  ok('Control Room shows all three experiments, two Workers, four Providers, activity and findings from the demo snapshot',
    JSON.stringify(controlRoom.experiments) === JSON.stringify(['memory', 'decision', 'multi-agent'])
      && JSON.stringify(controlRoom.nodes) === JSON.stringify(['node-a', 'node-b'])
      && JSON.stringify(controlRoom.providers) === JSON.stringify(['deepseek', 'openai', 'claude', 'gemini'])
      && controlRoom.activity === 7
      && controlRoom.findingRail === 3
      && controlRoom.banner.includes('DEMO SNAPSHOT')
      && controlRoom.banner.includes('Control Plane not connected')
      && !controlRoom.secretLike,
    JSON.stringify(controlRoom));
  ok('mutation controls are explicitly disabled and the Research shell has no horizontal overflow',
    controlRoom.quickDisabled
      && controlRoom.pauseDisabled
      && controlRoom.overflowX === 'hidden'
      && controlRoom.contentScrollWidth <= controlRoom.shellClientWidth + 1
      && controlRoom.docWidth <= controlRoom.innerWidth + 1,
    JSON.stringify(controlRoom));
  await screenshot('01-control-room-p5-full-sidebar.png');

  const p5Counts = controlRoom;
  await clickSelector('.rw-theme-switch [data-rw-theme="p3r"]');
  await waitFor('document.body.dataset.theme === "p3r"');
  await sleep(1150);
  const p3r = await evaluate(`(() => {
    const shell = document.querySelector('#view-research-workbench .rw-shell');
    return {
      theme: document.body.dataset.theme,
      accent: getComputedStyle(shell).getPropertyValue('--rw-accent').trim(),
      pressed: document.querySelector('.rw-theme-switch [data-rw-theme="p3r"]')?.getAttribute('aria-pressed'),
      experiments: shell.querySelectorAll('.rw-experiment-card').length,
      nodes: shell.querySelectorAll('.rw-node-card').length,
      providers: shell.querySelectorAll('.rw-provider-mini').length,
      programFont: getComputedStyle(shell.querySelector('.rw-program-row h1')).fontFamily,
      programStyle: getComputedStyle(shell.querySelector('.rw-program-row h1')).fontStyle,
      programTransform: getComputedStyle(shell.querySelector('.rw-program-row h1')).transform,
    };
  })()`);
  ok('P3R theme switch keeps the same DOM semantics and changes only the shared theme tokens',
    p3r.theme === 'p3r'
      && p3r.accent.toLowerCase() === '#2e6bff'
      && p3r.pressed === 'true'
      && p3r.experiments === p5Counts.experiments.length
      && p3r.nodes === p5Counts.nodes.length
      && p3r.providers === p5Counts.providers.length
      && p3r.programFont.includes('Segoe UI')
      && p3r.programStyle === 'normal'
      && p3r.programTransform === 'none',
    JSON.stringify(p3r));
  await screenshot('02-control-room-p3r-full-sidebar.png');
  await clickSelector('.rw-theme-switch [data-rw-theme="p5"]');
  await waitFor('document.body.dataset.theme === "p5"');
  await sleep(1150);

  await clickSelector('.rw-nav [data-rw-route="experiments"]');
  await waitResearchRoute('experiments', '.rw-page[data-page="experiments"]');
  ok('Experiments navigation is a real hash route with three project/experiment entries',
    await evaluate(`location.hash === '#research-workbench/experiments'
      && document.querySelectorAll('.rw-page[data-page="experiments"] .rw-experiment-card').length === 3`));

  await clickSelector('[data-experiment-id="memory"] [data-rw-open-experiment="memory"][data-rw-open-tab="live"]');
  await waitResearchRoute(
    'experiment',
    '.rw-page[data-experiment="memory"][data-tab="live"] [data-live-monitor="memory"]',
  );
  const memoryText = await evaluate('document.querySelector("[data-live-monitor=memory]").innerText');
  ok('Agent Memory monitor exposes lifecycle, inspector, scope and retrieval evidence',
    ['MEMORY LIFECYCLE', 'MEMORY INSPECTOR', 'SCOPE GUARD', 'CONTEXT BUDGET', 'RETRIEVED MEMORIES', 'M-071']
      .every((label) => memoryText.toUpperCase().includes(label)),
    memoryText.slice(0, 800));
  await screenshot('03-memory-live-monitor.png');

  await clickSelector('.rw-nav [data-rw-route="experiments"]');
  await waitResearchRoute('experiments', '.rw-page[data-page="experiments"]');
  await clickSelector('[data-experiment-id="decision"] [data-rw-open-experiment="decision"][data-rw-open-tab="live"]');
  await waitResearchRoute(
    'experiment',
    '.rw-page[data-experiment="decision"][data-tab="live"] [data-live-monitor="decision"]',
  );
  const decisionText = await evaluate('document.querySelector("[data-live-monitor=decision]").innerText');
  ok('Decision monitor separates rule, AI and arbitration traces with an explicit human boundary',
    ['RULE TRACE', 'AI TRACE', 'ARBITRATION TRACE', 'NEED_INFO', 'HUMAN']
      .every((label) => decisionText.toUpperCase().includes(label)),
    decisionText.slice(0, 800));
  await screenshot('04-decision-live-monitor.png');

  await clickSelector('.rw-nav [data-rw-route="experiments"]');
  await waitResearchRoute('experiments', '.rw-page[data-page="experiments"]');
  await clickSelector('[data-experiment-id="multi-agent"] [data-rw-open-experiment="multi-agent"][data-rw-open-tab="live"]');
  await waitResearchRoute(
    'experiment',
    '.rw-page[data-experiment="multi-agent"][data-tab="live"] [data-live-monitor="multi-agent"]',
  );
  const multiAgentText = await evaluate('document.querySelector("[data-live-monitor=multi-agent]").innerText');
  ok('Multi-Agent monitor joins topology, swimlanes, handoffs, shared state and resources',
    ['WORKFLOW GRAPH', 'AGENT SWIMLANE', 'COMMUNICATION & HANDOFF', 'SHARED STATE DIFF', 'RESOURCE OVERLAY']
      .every((label) => multiAgentText.toUpperCase().includes(label)),
    multiAgentText.slice(0, 800));
  await screenshot('05-multi-agent-live-monitor.png');

  await clickSelector('.rw-nav [data-rw-route="experiments"]');
  await waitResearchRoute('experiments', '.rw-page[data-page="experiments"]');
  await clickSelector('[data-experiment-id="memory"] [data-rw-open-experiment="memory"][data-rw-open-tab="overview"]');
  await waitResearchRoute('experiment', '.rw-page[data-experiment="memory"][data-tab="overview"]');
  const tabResults = [];
  for (const tab of ['design', 'live', 'runs', 'compare', 'findings', 'artifacts', 'overview']) {
    await clickSelector(`[data-rw-exp-tab="${tab}"]`);
    await waitFor(`(() => {
      const page = document.querySelector('.rw-page[data-page="experiment"][data-experiment="memory"]');
      return page?.dataset.tab === ${JSON.stringify(tab)}
        && new URLSearchParams(location.hash.split('?')[1] || '').get('tab') === ${JSON.stringify(tab)};
    })()`);
    tabResults.push(await evaluate(`(() => {
      const page = document.querySelector('.rw-page[data-page="experiment"][data-experiment="memory"]');
      return {
        tab: page?.dataset.tab,
        content: page?.querySelector('.rw-tab-content')?.innerText.trim().length || 0,
        selected: page?.querySelectorAll('[role="tab"][aria-selected="true"]').length || 0,
      };
    })()`));
  }
  ok('all seven Experiment tabs are routable, populated and keep one selected tab',
    tabResults.length === 7 && tabResults.every((item) => item.content > 20 && item.selected === 1),
    JSON.stringify(tabResults));

  await clickSelector('.rw-nav [data-rw-route="runs"]');
  await waitResearchRoute('runs', '.rw-page[data-page="runs"]');
  const runInitial = await evaluate(`document.querySelectorAll('[data-page="runs"] tr[data-run-row]').length`);
  await changeSelect('[data-rw-run-filter="status"]', 'active');
  await waitFor('location.hash.includes("status=active") && document.querySelector("[data-rw-run-filter=status]")?.value === "active"');
  const activeRuns = await evaluate(`document.querySelectorAll('[data-page="runs"] tr[data-run-row]').length`);
  ok('Runs status filter is interactive, persisted in the route and narrows the real demo rows',
    runInitial === 12 && activeRuns === 2 && activeRuns < runInitial,
    JSON.stringify({ runInitial, activeRuns }));

  await changeSelect('[data-rw-run-filter="status"]', 'all');
  await waitFor('!location.hash.includes("status=active")');
  await changeSelect('[data-rw-run-filter="experiment"]', 'memory');
  await waitFor('location.hash.includes("experiment=memory") && document.querySelector("[data-rw-run-filter=experiment]")?.value === "memory"');
  const memoryRuns = await evaluate(`document.querySelectorAll('[data-page="runs"] tr[data-run-row]').length`);
  ok('Runs can be filtered by Experiment without changing their owner links', memoryRuns === 4, String(memoryRuns));
  await changeSelect('[data-rw-run-filter="experiment"]', 'all');
  await waitFor('!location.hash.includes("experiment=memory")');

  await clickSelector('[data-rw-clear-compare]');
  await waitFor('document.querySelectorAll(".rw-compare-card").length === 0 && document.querySelector(".rw-compare-panel")?.innerText.includes("Select at least two")');
  for (const id of ['run-014', 'run-022', 'run-015']) {
    await clickSelector(`[data-rw-compare-run="${id}"]`);
    await waitFor(`document.querySelector('[data-rw-compare-run="${id}"]')?.checked === true`);
  }
  const compareState = await evaluate(`(() => ({
    cards: document.querySelectorAll('.rw-compare-card').length,
    checked: document.querySelectorAll('[data-rw-compare-run]:checked').length,
    maxGuard: [...document.querySelectorAll('[data-rw-compare-run]')].some((node) => !node.checked && node.disabled),
  }))()`);
  ok('Compare selection is capped at three runs and redraws side-by-side evidence cards',
    compareState.cards === 3 && compareState.checked === 3 && compareState.maxGuard,
    JSON.stringify(compareState));

  await clickSelector('[data-run-row="run-014"] [data-rw-open-run]');
  await waitFor('!!document.querySelector("[data-drawer=run] [data-run-id=run-014]")');
  const runDrawer = await evaluate(`({
    hash: location.hash,
    text: document.querySelector('[data-drawer=run]').innerText,
  })`);
  ok('Run detail opens as a route-addressable drawer with trace, evaluator and reproducible config snapshot',
    runDrawer.hash.includes('run=run-014')
      && ['TIMELINE / TRACE TREE', 'REPRODUCIBLE CONFIG SNAPSHOT', 'OUTPUT & EVALUATOR']
        .every((label) => runDrawer.text.toUpperCase().includes(label)),
    runDrawer.text.slice(0, 900));

  await evaluate('window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" })); true');
  await waitFor('!document.querySelector("[data-drawer=run]") && !location.hash.includes("run=")');
  await clickSelector('[data-run-row="run-022"] [data-rw-open-run]');
  await waitFor('!!document.querySelector("[data-drawer=run] [data-run-id=run-022]")');
  await call('Page.reload', { ignoreCache: true });
  await waitFor('document.body?.dataset?.appReady === "1"');
  if (await evaluate('!!document.querySelector("#ob-skipall")')) {
    await clickSelector('#ob-skipall');
    await waitFor('!document.querySelector("#onboarding-gate")');
  }
  await waitFor('!!document.querySelector("#view-research-workbench.active [data-drawer=run] [data-run-id=run-022]")', 30000);
  ok('reloading a Research drawer URL restores the Workbench, selected Run and Research rail state',
    await evaluate(`location.hash.includes('run=run-022')
      && document.querySelector('#domain-rail [data-domain-tab="research-hub"]').classList.contains('active')`));
  await clickSelector('[data-drawer=run] [data-rw-close-drawer]');
  await waitFor('!document.querySelector("[data-drawer=run]") && !location.hash.includes("run=")');

  await evaluate(`(() => {
    const input = document.querySelector('[data-rw-search]');
    input.value = 'M-007';
    input.dispatchEvent(new Event('input', { bubbles: true }));
    return true;
  })()`);
  await waitFor('document.querySelector(".rw-search-results")?.classList.contains("is-open")');
  const searchResult = await evaluate(`(() => {
    const result = [...document.querySelectorAll('.rw-search-results button')]
      .find((node) => node.textContent.includes('M-007') && node.textContent.includes('Finding'));
    if (!result) return { found: false, text: document.querySelector('.rw-search-results')?.innerText || '' };
    result.click();
    return { found: true };
  })()`);
  await waitFor('!!document.querySelector("[data-drawer=finding] [data-finding-id=M-007]")');
  const findingDrawer = await evaluate('document.querySelector("[data-drawer=finding]").innerText');
  ok('global search finds a Finding and opens evidence with scope, limitations and linked Runs',
    searchResult.found
      && await evaluate('location.hash') === '#research-workbench/findings?finding=M-007'
      && ['APPLICABLE SCOPE', 'LIMITATIONS', 'NEXT CHECK', 'RUN-014']
        .every((label) => findingDrawer.toUpperCase().includes(label)),
    JSON.stringify({ searchResult, finding: findingDrawer.slice(0, 900) }));
  await screenshot('06-finding-evidence-drawer.png');
  await evaluate('window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" })); true');
  await waitFor('!document.querySelector("[data-drawer=finding]")');

  await clickSelector('.rw-nav [data-rw-route="findings"]');
  await waitResearchRoute('findings', '.rw-page[data-page="findings"]');
  const findingCount = await evaluate(`document.querySelectorAll('.rw-page[data-page="findings"] .rw-finding-card').length`);
  const findingStates = await evaluate(`(() => {
    const page = document.querySelector('.rw-page[data-page="findings"]');
    return {
      hypotheses: page.querySelectorAll('.rw-finding-card .rw-badge[data-state="hypothesis"]').length,
      zeroEvidence: [...page.querySelectorAll('.rw-finding-card')]
        .some((node) => node.innerText.includes('0 evidence ref')),
    };
  })()`);
  ok('Findings page separates hypotheses from supported claims and keeps evidence counts visible',
    findingCount === 6
      && findingStates.hypotheses === 2
      && findingStates.zeroEvidence,
    JSON.stringify({ findingCount, findingStates }));

  await clickSelector('.rw-nav [data-rw-route="resources"]');
  await waitResearchRoute('resources', '.rw-page[data-page="resources"]');
  const resources = await evaluate(`(() => {
    const page = document.querySelector('.rw-page[data-page="resources"]');
    return {
      nodes: page.querySelectorAll('.rw-node-card').length,
      providers: page.querySelectorAll('.rw-provider-table tbody tr').length,
      telemetry: page.innerText.includes('Hardware telemetry not reported'),
      secrets: /sk-[A-Za-z0-9]{12,}/.test(page.innerHTML),
      text: page.innerText,
    };
  })()`);
  ok('Resources keeps Worker, GPU and Provider facts separate and marks unreported telemetry honestly',
    resources.nodes === 2
      && resources.providers === 4
      && resources.telemetry
      && !resources.secrets,
    JSON.stringify({ ...resources, text: resources.text.slice(0, 600) }));
  await screenshot('07-resources-demo-telemetry.png');

  const remainingRoutes = [
    ['workflow', '.rw-workflow-panel', 'P1 EDITOR NOT CONNECTED'],
    ['datasets', '.rw-dataset-card', 'Frozen inputs'],
    ['settings', '.rw-theme-cards', 'READ-ONLY DEMO'],
  ];
  const routeFacts = [];
  for (const [route, selector, expected] of remainingRoutes) {
    await clickSelector(`.rw-nav [data-rw-route="${route}"]`);
    await waitResearchRoute(route, `.rw-page[data-page="${route}"]`);
    routeFacts.push(await evaluate(`(() => {
      const page = document.querySelector('.rw-page[data-page="${route}"]');
      return {
        route: "${route}",
        marker: !!page.querySelector(${JSON.stringify(selector)}),
        text: page.innerText.includes(${JSON.stringify(expected)}),
        disabled: page.querySelectorAll('button:disabled').length,
      };
    })()`));
  }
  ok('Workflow, Datasets and Settings routes are real, truthful read-only views with unavailable writes disabled',
    routeFacts.every((item) => item.marker && item.text && item.disabled >= 1),
    JSON.stringify(routeFacts));

  await clickSelector('.rw-nav [data-rw-route="control-room"]');
  await waitResearchRoute('control-room', '.rw-page[data-page="control-room"]');
  const beforeDisabledClick = await evaluate('({ hash: location.hash, toast: document.querySelector(".rw-toast")?.className || "" })');
  await evaluate(`(() => {
    const button = [...document.querySelectorAll('.rw-quick-actions button')].find((node) => node.textContent.includes('Run preflight'));
    button?.click();
    return true;
  })()`);
  await sleep(180);
  const afterDisabledClick = await evaluate('({ hash: location.hash, toast: document.querySelector(".rw-toast")?.className || "" })');
  ok('disabled mutation controls never emit a fake success or change route state',
    beforeDisabledClick.hash === afterDisabledClick.hash
      && beforeDisabledClick.toast === afterDisabledClick.toast
      && !afterDisabledClick.toast.includes('is-visible'),
    JSON.stringify({ beforeDisabledClick, afterDisabledClick }));

  await setViewport(1024, 768);
  const compactDesktopRail = await evaluate(`(() => {
    const rail = document.querySelector('#domain-rail');
    const rect = rail.getBoundingClientRect();
    return {
      top: rect.top,
      bottom: rect.bottom,
      width: rect.width,
      height: rect.height,
      innerHeight,
      direction: getComputedStyle(rail).flexDirection,
      docWidth: document.documentElement.scrollWidth,
      innerWidth,
    };
  })()`);
  ok('the sidebar remains full-height on a smaller desktop viewport and the page still avoids horizontal overflow',
    compactDesktopRail.top === 0
      && Math.abs(compactDesktopRail.bottom - compactDesktopRail.innerHeight) <= 1
      && compactDesktopRail.height === compactDesktopRail.innerHeight
      && compactDesktopRail.width === 148
      && compactDesktopRail.direction === 'column'
      && compactDesktopRail.docWidth <= compactDesktopRail.innerWidth + 1,
    JSON.stringify(compactDesktopRail));
  await setViewport(1440, 1000);

  ok('no uncaught browser exception occurred during the Research Workbench flow',
    exceptions.length === 0,
    exceptions.join(' | '));
  ok('no console error was emitted during the Research Workbench flow',
    consoleErrors.length === 0,
    consoleErrors.join(' | '));
  const isKnownOptionalClassicProbe = ({ url }) => (
    url.includes('/api/capabilities/invoke') || /\/api\/wallpapers\/[^/]+\/(?:preview|video)$/.test(url)
  );
  const unexpectedBadResponses = badResponses.filter((response) => !isKnownOptionalClassicProbe(response));
  const workbenchResponseFailures = workbenchResponses.filter((response) => response.status < 200 || response.status >= 400);
  ok('Research Workbench module discovery, scripts, styles and required assets loaded without HTTP or critical loading failures',
    workbenchResponses.length >= 4
      && workbenchResponseFailures.length === 0
      && unexpectedBadResponses.length === 0
      && failedCriticalRequests.length === 0,
    JSON.stringify({
      workbenchResponses,
      workbenchResponseFailures,
      unexpectedBadResponses,
      failedCriticalRequests,
      knownOptionalClassicProbeCount: badResponses.length - unexpectedBadResponses.length,
    }));
} catch (error) {
  ok('browser harness completed without exception', false, error?.stack || String(error));
} finally {
  try {
    socket?.close();
  } catch {
    // Already closed.
  }
  try {
    browser?.kill();
  } catch {
    // Already stopped.
  }
  try {
    server.kill();
  } catch {
    // Already stopped.
  }
  try {
    rmSync(TMP, { recursive: true, force: true });
  } catch {
    // Windows may briefly retain a Chrome profile handle.
  }
}

console.log(JSON.stringify({
  total: results.length,
  passed: results.length - failures,
  failed: failures,
  screenshots: OUT,
  results,
}));
process.exitCode = failures ? 1 : 0;
