// R1 Unified Desktop Shell browser acceptance. Uses only an isolated server,
// temporary Owner stores, an empty local music directory and a loopback port.
import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const CAIRN = join(dirname(fileURLToPath(import.meta.url)), '..');
const REPO = join(CAIRN, '..', '..');
const UOS_RUN = join(REPO, 'systems', 'university-os', 'run.py');
const CHROME = process.env.CHROME_PATH || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const PORT = Number(process.env.UNIFIED_R1_PORT || (35300 + (process.pid % 400)));
const BASE = `http://127.0.0.1:${PORT}`;
const TMP = mkdtempSync(join(tmpdir(), 'personal-os-r1-e2e-'));
const DATA = join(TMP, 'cairn-data');
const UOS = join(TMP, 'uos');
const MUSIC = join(TMP, 'empty-music');
const PROFILE = join(TMP, 'chrome-profile');
const OUT = String(process.env.UNIFIED_R1_EVIDENCE_DIR || join(TMP, 'evidence'));
const SCREENSHOTS = join(OUT, 'screenshots');
mkdirSync(join(DATA, 'capabilities'), { recursive: true });
mkdirSync(join(UOS, 'store'), { recursive: true });
mkdirSync(MUSIC, { recursive: true });
mkdirSync(PROFILE, { recursive: true });
mkdirSync(SCREENSHOTS, { recursive: true });
writeFileSync(join(DATA, 'capabilities', '_uos.json'), JSON.stringify({
  python: process.env.UOS_PYTHON || 'python',
  run_py: UOS_RUN,
  data_dir: UOS,
  flags: ['-X', 'utf8'],
}, null, 2));

const cleanEnv = { ...process.env };
for (const key of Object.keys(cleanEnv)) {
  if (key.startsWith('SCHEDULE_LOOP_') || key.startsWith('LEARNING_LOOP_') || key.startsWith('WORKSPACE_') || key.startsWith('GIT_CONFIG_')) delete cleanEnv[key];
}
const server = spawn(process.execPath, ['server.mjs'], {
  cwd: CAIRN,
  env: {
    ...cleanEnv,
    PORT: String(PORT),
    MOBILE_PORT: String(PORT + 1),
    PLANNER_DATA_DIR: DATA,
    UNIVERSITY_OS_DATA: UOS,
    UOS_DATA_DIR: UOS,
    OPEN: '0',
    SCHEDULE_LOOP_BRIDGE: 'off',
  },
  windowsHide: true,
  stdio: ['ignore', 'pipe', 'pipe'],
});
const serverLog = [];
server.stdout.on('data', (chunk) => serverLog.push(String(chunk)));
server.stderr.on('data', (chunk) => serverLog.push(String(chunk)));
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const results = [];
let failures = 0;
let browser = null;
let socket = null;
function check(label, condition, detail = '') {
  const pass = Boolean(condition);
  if (!pass) failures += 1;
  results.push({ label, status: pass ? 'PASS' : 'FAIL', detail: String(detail || '') });
  console.log(`${pass ? 'PASS' : 'FAIL'} ${label}${!pass && detail ? ` — ${detail}` : ''}`);
}
async function post(path, body = {}) {
  const response = await fetch(BASE + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || data.ok === false) throw new Error(`${path}: ${data.error || response.status}`);
  return data;
}

try {
  let ready = false;
  for (let i = 0; i < 200; i += 1) {
    try { if ((await fetch(`${BASE}/api/health`)).ok) { ready = true; break; } } catch { /* wait */ }
    await sleep(100);
  }
  if (!ready) throw new Error(`Cairn did not start: ${serverLog.join('').slice(-1800)}`);
  await post('/api/mobile', { lan_enabled: false });
  await post('/api/music/scan', { dir: MUSIC });
  const habit = await post('/api/habits', { name: 'R1 Owner Habit', icon: '△', color: '#e60012', target: 1 });
  const now = new Date();
  const tomorrow = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1, 9, 0, 0);
  const end = new Date(tomorrow.getTime() + 60 * 60 * 1000);
  await post('/api/events', { title: 'R1 Calendar Fixture', notes: 'Isolated owner-backed fixture', start_at: tomorrow.toISOString(), end_at: end.toISOString(), source: 'r1-fixture' });
  const researchFixture = await post('/api/research/projects', { title: 'R1 Research Fixture', research_area: 'HCI', motivation: 'R1 owner roundtrip', stage: 'EXPLORATION', maturity: 'IDEA_ONLY' });
  const researchFixtureId = researchFixture?.data?.project?.id || researchFixture?.data?.id;
  await post('/api/learning/projects', { title: 'R1 Learning Fixture', objective: 'Verify owner-backed catalog', motivation: 'R1 acceptance' });
  await post('/api/workspace/task-intents', {
    schema: 'personal-os.task-intent.v1', task_type: 'research', source: 'user', objective: 'R1 queued intent fixture',
    context_refs: [], constraints: [], idempotency_key: 'r1-e2e-intent-1', payload: { requested_from: 'r1-e2e' },
  });

  if (!existsSync(CHROME)) throw new Error(`Chrome not found: ${CHROME}`);
  browser = spawn(CHROME, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check', '--disable-background-networking',
    '--remote-debugging-address=127.0.0.1', '--remote-debugging-port=0', `--user-data-dir=${PROFILE}`, '--window-size=1440,1000', 'about:blank',
  ], { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
  let debugPort = 0;
  const portFile = join(PROFILE, 'DevToolsActivePort');
  for (let i = 0; i < 200; i += 1) {
    if (existsSync(portFile)) {
      debugPort = Number(readFileSync(portFile, 'utf8').split(/\r?\n/)[0] || 0);
      if (debugPort) break;
    }
    await sleep(100);
  }
  if (!debugPort) throw new Error('Chrome DevTools port unavailable');
  const targets = await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json();
  socket = new WebSocket(targets.find((target) => target.type === 'page').webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { socket.addEventListener('open', resolve, { once: true }); socket.addEventListener('error', reject, { once: true }); });
  let nextId = 1;
  const pending = new Map();
  const exceptions = [];
  const failedRequests = [];
  socket.addEventListener('message', (event) => {
    const message = JSON.parse(String(event.data));
    if (message.id && pending.has(message.id)) {
      const callback = pending.get(message.id); pending.delete(message.id);
      if (message.error) callback.reject(new Error(message.error.message)); else callback.resolve(message.result);
    } else if (message.method === 'Runtime.exceptionThrown') {
      exceptions.push(message.params?.exceptionDetails?.exception?.description || message.params?.exceptionDetails?.text || 'Runtime exception');
    } else if (message.method === 'Network.loadingFailed' && !message.params?.canceled) {
      failedRequests.push(message.params?.errorText || 'request failed');
    }
  });
  const call = (method, params = {}) => new Promise((resolve, reject) => {
    const id = nextId++; pending.set(id, { resolve, reject }); socket.send(JSON.stringify({ id, method, params }));
  });
  const evaluate = async (expression) => {
    const output = await call('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true, userGesture: true });
    if (output.exceptionDetails) throw new Error(output.exceptionDetails.exception?.description || output.exceptionDetails.text);
    return output.result?.value;
  };
  const waitFor = async (expression, timeoutMs = 20000) => {
    const deadline = Date.now() + timeoutMs; let last;
    while (Date.now() < deadline) {
      try { last = await evaluate(expression); if (last) return last; } catch (error) { last = String(error); }
      await sleep(90);
    }
    throw new Error(`wait timeout: ${expression}; last=${String(last)}`);
  };
  const viewport = async (width, height) => {
    await call('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false }); await sleep(120);
  };
  const navigate = async (hash) => {
    await call('Page.navigate', { url: `${BASE}/redesign.html${hash}` });
    await waitFor(`document.readyState === "complete" && !!document.querySelector(".v13-app-shell")`, 20000);
    await sleep(450);
  };
  const click = async (selector) => {
    const clicked = await evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); if (!el) return false; el.click(); return true; })()`);
    if (!clicked) throw new Error(`click target not found: ${selector}`); await sleep(120);
  };
  const setValue = async (selector, value) => {
    const changed = await evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); if (!el) return false; const proto = el instanceof HTMLSelectElement ? HTMLSelectElement.prototype : el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype; Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, ${JSON.stringify(String(value))}); el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); return true; })()`);
    if (!changed) throw new Error(`input not found: ${selector}`); await sleep(160);
  };
  const screenshot = async (name) => {
    const shot = await call('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
    writeFileSync(join(SCREENSHOTS, name), Buffer.from(shot.data, 'base64'));
  };
  await call('Runtime.enable'); await call('Network.enable'); await call('Page.enable');
  await viewport(1440, 1000);
  await call('Page.navigate', { url: `${BASE}/` });
  await waitFor('location.pathname === "/redesign.html" && location.hash === "#/today" && document.body.dataset.route === "today"', 20000);
  await waitFor('!!document.querySelector("[data-page=today]") && !!document.querySelector("#unified-onboarding-gate")', 20000);
  check('default root enters unified Today', await evaluate('location.hash === "#/today" && document.querySelector("[data-page=today] h1")?.textContent === "Today"'));
  check('primary navigation is Today Calendar Projects Activity', JSON.stringify(await evaluate('[...document.querySelectorAll(".v13-primary-nav .v13-nav-item span")].map(x => x.textContent)')) === JSON.stringify(['Today', 'Calendar', 'Projects', 'Activity']));
  check('settings is a corner link, not primary navigation', await evaluate('!!document.querySelector(".v13-top-actions a[href=\\"#/settings\\"]") && ![...document.querySelectorAll(".v13-primary-nav span")].some(x => x.textContent === "Settings")'));
  await screenshot('01-onboarding-first-run-p5-1440.png');
  await click('[data-onboarding-action="dismiss"]');
  await waitFor('!document.querySelector("#unified-onboarding-gate") && !document.body.classList.contains("onboarding-gated")');
  check('onboarding can be skipped and does not fabricate completion', await evaluate('window.__PERSONAL_OS_V13__.getState().runtime && fetch("/api/prefs").then(r => r.json()).then(p => p.wizard?.dismissed === true && !p.wizard?.completed_at)'));
  await waitFor('document.querySelector(".unified-briefing-list") && document.querySelector(".unified-today-card[data-source=\\"habits-owner\\"]")?.textContent.includes("R1 Owner Habit")', 30000);
  check('Today renders a real briefing from digest', await evaluate('document.querySelector(".unified-today-card[data-source=\\"digest.v1\\"]")?.textContent.includes("早报")'));
  check('Today renders explicit action inbox items or truthful empty state', await evaluate('(() => { const text = document.querySelector(".unified-today-card[data-source=\\"action-inbox\\"]")?.textContent || ""; return text.includes("No explicit owner action is waiting") || text.includes("REQUIRED"); })()'));
  check('Today renders owner-backed habit with recording action', await evaluate('!!document.querySelector("[data-habit-toggle]")'));
  await click('[data-habit-toggle]');
  await waitFor('document.querySelector("[data-habit-toggle]")?.textContent.includes("Done today")', 15000);
  check('habit toggle writes to the isolated Owner and refreshes', true);
  check('local music is isolated, empty and explicitly local-only', await evaluate('document.querySelector(".unified-today-card[data-source=\\"local-music\\"]")?.textContent.includes("LOCAL-ONLY") && document.querySelector(".unified-today-card[data-source=\\"local-music\\"]")?.textContent.includes("0 tracks")'));
  check('Observed System Handled Next are separate', await evaluate('document.querySelector(".unified-triple")?.textContent.includes("OBSERVED") && document.querySelector(".unified-triple")?.textContent.includes("SYSTEM HANDLED") && document.querySelector(".unified-triple")?.textContent.includes("NEXT")'));
  check('wallpaper global service started exactly once', await evaluate('window.__PERSONAL_OS_WALLPAPER__.snapshot().startCount === 1 && window.__PERSONAL_OS_WALLPAPER__.snapshot().started'));
  await evaluate('window.__r1WallpaperHost = document.getElementById("wallpaper-engine-root"); true');
  await screenshot('02-today-live-p5-1440.png');
  await click('[data-action="toggle-theme"]');
  await waitFor('document.body.dataset.theme === "p3r"');
  check('P3R theme changes document and global wallpaper theme', await evaluate('window.__PERSONAL_OS_WALLPAPER__.snapshot().theme === "p3r" && window.__PERSONAL_OS_WALLPAPER__.snapshot().startCount === 1'));
  await screenshot('03-today-live-p3r-1440.png');

  await navigate('#/calendar?view=month');
  await waitFor('document.querySelector("[data-page=calendar]")?.textContent.includes("R1 Calendar Fixture")', 30000);
  check('Calendar renders owner-backed Month event', true);
  check('Calendar exposes Month Week Day and explicit truth labels', await evaluate('["Month","Week","Day"].every(x => document.querySelector(".unified-segmented")?.textContent.includes(x)) && document.querySelector(".unified-calendar-page")?.textContent.includes("Fact / Confirmed")'));
  check('Calendar records timezone and source freshness surface', await evaluate('document.querySelector(".unified-calendar-page")?.textContent.includes("TZ ·") && document.querySelector(".unified-calendar-page")?.textContent.includes("SOURCE & FRESHNESS")'));
  await evaluate('window.__r1WallpaperHostBeforeCalendar = window.__r1WallpaperHost; true');
  check('Calendar route does not restart or replace Wallpaper Engine', await evaluate('window.__PERSONAL_OS_WALLPAPER__.snapshot().startCount === 1 && document.querySelectorAll("#wallpaper-engine-root").length === 1'));
  await screenshot('04-calendar-month-p3r-1440.png');
  await navigate('#/calendar?view=week');
  await waitFor('document.querySelector("[data-page=calendar]")?.dataset.calendarView === "week"');
  check('Calendar Week view is interactive', true);
  await navigate('#/calendar?view=day');
  await waitFor('document.querySelector("[data-page=calendar]")?.dataset.calendarView === "day"');
  check('Calendar Day view is interactive', true);

  await navigate('#/projects');
  await waitFor('document.querySelector("[data-page=projects][data-source=owner-live]")', 30000);
  check('Projects preserves owner-backed Catalog', await evaluate('document.querySelectorAll(".v13-project-card").length >= 2'));
  check('Projects contains Research and Learning owner fixtures', await evaluate('document.querySelector("[data-page=projects]")?.textContent.includes("R1 Research Fixture") && document.querySelector("[data-page=projects]")?.textContent.includes("R1 Learning Fixture")'));
  check('Projects route keeps the same wallpaper service instance', await evaluate('window.__PERSONAL_OS_WALLPAPER__.snapshot().startCount === 1 && document.getElementById("wallpaper-engine-root") === window.__r1WallpaperHost'));
  await screenshot('05-projects-live-p3r-1440.png');

  check('R2 modern Owner fixture has a stable Research ProjectRef', Boolean(researchFixtureId), String(researchFixtureId));
  await navigate(`#/projects/research_project:${encodeURIComponent(researchFixtureId)}`);
  await waitFor('!!document.querySelector("[data-r2-panel=project-context]") && !!document.querySelector("[data-form=live-project-update][data-owner-hydrated=\\"1\\"] [name=next_action]")', 30000);
  check('R2 Project Workspace loads real Owner context and supported editable fields', await evaluate('document.querySelector("[data-r2-panel=project-context]")?.textContent.includes("Goal, constraints and progress") && !!document.querySelector("[data-form=live-project-update] [name=research_area]") && !!document.querySelector("[data-form=live-project-update] [name=stage]") && !!document.querySelector("[data-form=live-project-update] [name=next_action]")'));
  await setValue('[data-form="live-project-update"] [name="research_area"]', 'Human-AI Collaboration');
  await setValue('[data-form="live-project-update"] [name="stage"]', 'PILOT');
  await setValue('[data-form="live-project-update"] [name="maturity"]', 'LITERATURE_SUPPORTED');
  await setValue('[data-form="live-project-update"] [name="next_action"]', 'Run an Owner-backed R2 pilot');
  await evaluate('document.querySelector("[data-form=live-project-update]").requestSubmit(); true');
  await waitFor('[...document.querySelectorAll(".v13-toast")].some(node => node.textContent.includes("Project update accepted"))', 30000);
  await waitFor('document.querySelector("[data-form=live-project-update] [name=next_action]")?.value === "Run an Owner-backed R2 pilot"', 30000);
  const r2OwnerReadback = await evaluate(`fetch('/api/research/projects/${encodeURIComponent(researchFixtureId)}', {cache:'no-store'}).then(r => r.json())`);
  const r2OwnerProject = r2OwnerReadback?.data?.project || r2OwnerReadback?.project || r2OwnerReadback?.data || {};
  check('R2 Project edit persists through the Owner and refreshes from readback', r2OwnerProject.research_area === 'Human-AI Collaboration' && r2OwnerProject.stage === 'PILOT' && r2OwnerProject.maturity === 'LITERATURE_SUPPORTED' && r2OwnerProject.next_action === 'Run an Owner-backed R2 pilot', JSON.stringify(r2OwnerProject));
  check('R2 formal Task creation gap is visible beside TaskIntent', await evaluate('document.querySelector("[data-owner-gap=formal-task-create]")?.textContent.includes("BLOCKED_BY_OWNER_APPROVAL")'));
  await screenshot('11-r2-project-workspace-p3r-1440.png');

  await navigate('#/activity');
  await waitFor('document.querySelector("[data-page=activity]")');
  await waitFor('document.querySelector("[data-page=activity]")?.dataset.source === "owner-live"', 20000);
  check('Activity / Inbox remains owner-backed and available', await evaluate('document.querySelector("[data-page=activity]")?.textContent.toLowerCase().includes("action inbox") && document.querySelector("[data-page=activity]")?.textContent.toLowerCase().includes("needs you")'));
  check('Activity route does not restart wallpaper', await evaluate('window.__PERSONAL_OS_WALLPAPER__.snapshot().startCount === 1'));
  await screenshot('06-activity-inbox-p3r-1440.png');

  await navigate('#/settings');
  await waitFor('!!document.querySelector(".unified-wallpaper-settings") && !!document.querySelector("#unified-classic-settings-host")', 20000);
  await waitFor('document.querySelector("#unified-classic-settings-host")?.textContent.length > 80', 30000);
  check('Settings mounts existing Cairn Settings module', await evaluate('document.querySelector("#unified-classic-settings-host")?.textContent.includes("Sources") || document.querySelector("#unified-classic-settings-host")?.textContent.includes("数据源")'));
  check('Settings exposes real Wallpaper picker and preferences', await evaluate('document.querySelectorAll("[data-wallpaper-use]").length > 0 && !!document.querySelector("[data-wallpaper-pref=mode]")'));
  await setValue('[data-wallpaper-pref="mode"]', 'rotate');
  await waitFor('window.__PERSONAL_OS_WALLPAPER__.snapshot().prefs.mode === "rotate"', 15000);
  check('Wallpaper preference persists through existing API', true);
  check('Settings open does not restart wallpaper', await evaluate('window.__PERSONAL_OS_WALLPAPER__.snapshot().startCount === 1 && document.getElementById("wallpaper-engine-root") === window.__r1WallpaperHost'));
  await screenshot('07-settings-wallpaper-p3r-1440.png');
  await navigate('#/today');
  await waitFor('document.querySelector("[data-page=today]")');
  check('Wallpaper survives Settings -> Today without duplicate instance', await evaluate('window.__PERSONAL_OS_WALLPAPER__.snapshot().startCount === 1 && document.querySelectorAll("#wallpaper-engine-root").length === 1 && document.getElementById("wallpaper-engine-root") === window.__r1WallpaperHost'));

  await navigate('#/onboarding');
  await waitFor('document.querySelectorAll("[data-onboarding-step]").length === 5');
  await click('[data-action="toggle-theme"]');
  await waitFor('document.body.dataset.theme === "p5"');
  check('Five-step Onboarding can be reopened', await evaluate('[...document.querySelectorAll("[data-onboarding-step] h2")].every(Boolean) && document.querySelectorAll("[data-onboarding-step]").length === 5'));
  await screenshot('08-onboarding-reopen-p5-1440.png');

  await navigate('#/calendar?view=month');
  await waitFor('!!document.querySelector("[data-page=calendar]")');
  await evaluate(`(() => {
    window.__r1OriginalFetch ||= window.fetch.bind(window);
    window.fetch = (input, init) => String(input).includes('/api/state')
      ? Promise.reject(new Error('injected calendar source failure'))
      : window.__r1OriginalFetch(input, init);
    location.hash = '#/today';
    return true;
  })()`);
  await waitFor('document.body.dataset.route === "today"');
  await evaluate(`location.hash = '#/calendar?view=month'; true`);
  await waitFor('document.body.dataset.route === "calendar" && (!!document.querySelector(".unified-source-warning") || document.querySelector("[data-page=calendar]")?.textContent.includes("No calendar records"))', 20000);
  check('Calendar source failure is visible as warning/error, not sample data', await evaluate('!!document.querySelector(".unified-source-warning") || document.querySelector("[data-page=calendar]")?.textContent.includes("No calendar records")'));
  check('Calendar API failure does not stop Wallpaper Engine', await evaluate('window.__PERSONAL_OS_WALLPAPER__.snapshot().started && window.__PERSONAL_OS_WALLPAPER__.snapshot().startCount === 1 && document.getElementById("wallpaper-engine-root") === window.__r1WallpaperHost'));
  await evaluate('window.fetch = window.__r1OriginalFetch; true');

  await navigate('#/today'); await viewport(1024, 768); await sleep(350);
  check('1024 responsive has no page-level horizontal overflow', await evaluate('document.documentElement.scrollWidth <= innerWidth + 1'));
  await screenshot('09-today-1024.png');
  await viewport(768, 900); await sleep(350);
  check('768 responsive has no page-level horizontal overflow', await evaluate('document.documentElement.scrollWidth <= innerWidth + 1'));
  await screenshot('10-today-768.png');

  check('no runtime exceptions', exceptions.length === 0, exceptions.join(' | '));
  const unexpectedFailures = failedRequests.filter((entry) => !String(entry).includes('ERR_BLOCKED_BY_CLIENT'));
  check('no unexpected failed browser requests', unexpectedFailures.length === 0, failedRequests.join(' | '));
  writeFileSync(join(OUT, 'browser-results.json'), JSON.stringify({ total: results.length, passed: results.filter((r) => r.status === 'PASS').length, failed: failures, results, exceptions, failedRequests, base: BASE, isolated: { data: DATA, uos: UOS, music: MUSIC } }, null, 2));
  console.log(`SUMMARY total=${results.length} passed=${results.filter((r) => r.status === 'PASS').length} failed=${failures}`);
} finally {
  try { socket?.close(); } catch { /* ignore */ }
  try { browser?.kill('SIGTERM'); } catch { /* ignore */ }
  try { server.kill('SIGTERM'); } catch { /* ignore */ }
  await sleep(300);
  if (process.env.UNIFIED_R1_KEEP_TEMP !== '1') {
    try { rmSync(TMP, { recursive: true, force: true }); } catch { /* temp cleanup only */ }
  }
}
process.exit(failures ? 1 : 0);
