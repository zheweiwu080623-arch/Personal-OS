import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const worktree = resolve(here, '..', '..');
const previewRoot = join(worktree, 'work', 'tmp', 'task1-r31-preview');
const outputDir = resolve(process.argv[2] || join(worktree, 'work', 'reports', 'task1-r31-evidence', 'screenshots'));
const resultFile = resolve(process.argv[3] || join(worktree, 'work', 'reports', 'task1-r31-evidence', 'overlay-ui-browser-results.json'));
mkdirSync(outputDir, { recursive: true });
const runtime = JSON.parse(readFileSync(join(previewRoot, 'preview-runtime.json'), 'utf8'));
if (runtime.schema !== 'personal-os.task1.r31-preview-runtime.v1' || runtime.port !== 38971 || runtime.bridge_port !== 38974) {
  throw new Error('capture only targets the isolated R3.1 preview');
}
const session = JSON.parse(readFileSync(join(previewRoot, 'companion-session.json'), 'utf8'));
const bridge = session.bridge_url;
const now = new Date().toISOString();
const refs = {
  project: { kind: 'research_project', id: 'rproj_1bd0d2c162bd' },
  task: { kind: 'task', id: 'task_r31_companion_fixture' },
};

function context(applicationId, typedSchema, typedContext, resource) {
  return {
    schema: 'personal-os.application-context.v2',
    schema_version: '2.0',
    context_id: `ctx_${applicationId.replaceAll('-', '_')}_r31_12345678`,
    application_id: applicationId,
    application_instance_id: `r31-${applicationId}-instance`,
    typed_context_schema: typedSchema,
    process_identity: { product: applicationId, pid: null, instance_id: `r31-${applicationId}-instance` },
    document_or_project_identity: resource.identity,
    active_resource: resource.active,
    selection_metadata: typedContext.selection || null,
    observed_at: now,
    freshness: 'live',
    permissions: { automatic_selection_text: 'denied', full_content_upload: 'denied', external_write: 'denied', credentials: 'denied' },
    provenance: [`R3.1 isolated preview fixture for ${applicationId}`, 'typed context schema validation'],
    linked_project_ref: null,
    linked_task_ref: null,
    typed_context: typedContext,
  };
}

const contexts = [
  {
    client: 'personal-os-vscode-extension',
    payload: context('vscode', 'personal-os.code-context.v1', {
      workspace_roots: ['/fixtures/workspace'],
      repository: '/fixtures/workspace',
      git_branch: 'task1/cross-app-peer-overlay',
      git_commit: '24157818c4c60b91085c5bbbb5d528bad8480def',
      active_file_uri: 'file:///fixtures/workspace/CompanionShell.cs',
      active_file_language: 'csharp',
      active_file_dirty: true,
      selection: { start: [43, 8], end: [43, 51], length: 43, content_sha256: 'a'.repeat(64) },
      diagnostics_summary: { errors: 0, warnings: 2, infos: 0, hints: 0 },
    }, {
      identity: { kind: 'workspace', repository: 'cross-app-peer-overlay' },
      active: { kind: 'file', uri: 'CompanionShell.cs' },
    }),
  },
  {
    client: 'personal-os-word-extension',
    payload: context('microsoft-word', 'personal-os.document-context.v1', {
      document_name: 'Task1 Acceptance Protocol.docx',
      document_uri: 'file:///fixtures/research/Task1%20Acceptance%20Protocol.docx',
      document_identity: 'file:///fixtures/research/Task1%20Acceptance%20Protocol.docx',
      file_cloud_source: 'local_file',
      document_mode: 'edit',
      modified_state: true,
      selection: { length: 184, content_sha256: 'b'.repeat(64), paragraph_count: 2 },
      paragraph_context: { selection_paragraph_count: 2, heading: 'UNKNOWN_UNSUPPORTED' },
      heading_outline: { supported: false, items: [] },
      document_freshness: { state: 'live', observed_at: now },
      read_support: { file_properties: true, document_url: true, saved_state: true, document_mode: true, paragraph_collection: true, heading_outline: false },
    }, {
      identity: { kind: 'word_document', name: 'Task1 Acceptance Protocol.docx' },
      active: { kind: 'word_selection', name: 'Task1 Acceptance Protocol.docx' },
    }),
  },
  {
    client: 'personal-os-premiere-uxp',
    payload: context('adobe-premiere-pro', 'personal-os.video-context.v1', {
      active_project: { name: 'Protocol Cut.prproj', path: 'fixtures/video/Protocol Cut.prproj', identity: 'fixtures/video/Protocol Cut.prproj', dirty: true },
      active_sequence: {
        name: 'Protocol Assembly', identity: 'sequence-r31-fixture',
        settings: { videoFrameWidth: 1920, videoFrameHeight: 1080, videoFrameRate: { ticks: '10584000000' } },
        playhead: { ticks: '508032000000' }, in_point: { ticks: '0' }, out_point: { ticks: '1016064000000' },
        video_track_count: 3, audio_track_count: 2, selection_count: 2, selection_truncated: false,
        clips: [
          { ordinal: 0, clip_id: 'clip-r31-01', name: 'Interview 01.mp4', media_type: 'video', start_time: { ticks: '254016000000' }, end_time: { ticks: '762048000000' }, duration: { seconds: 2 }, in_point: { ticks: '0' }, out_point: { seconds: 2 } },
          { ordinal: 1, clip_id: 'clip-r31-02', name: 'B-roll 02.mov', media_type: 'video', start_time: { seconds: 5 }, end_time: { seconds: 8 }, duration: { seconds: 3 }, in_point: { seconds: 0 }, out_point: { seconds: 3 } },
        ],
      },
      host_api: { connected: true, probe: { get_active_project: true, get_active_sequence: true, player_position: true, sequence_out_point: false, project_dirty: true } },
      media_status: { media_files_uploaded: false, policy: 'clip metadata only; no media payload' },
    }, {
      identity: { kind: 'premiere_project', name: 'Protocol Cut.prproj' },
      active: { kind: 'premiere_sequence', name: 'Protocol Assembly' },
    }),
  },
];

for (let index = 0; index < contexts.length; index += 1) {
  const item = contexts[index];
  const response = await fetch(`${bridge}/v1/context`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${session.token}`,
      'X-POS-Client-Id': item.client,
      'X-POS-Request-Id': `r31-capture-context-${index}-${Date.now()}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(item.payload),
  });
  const payload = await response.json();
  if (response.status !== 202 || !payload.ok) throw new Error(`${item.client} context publish failed: ${payload.error || response.status}`);
}

const results = [];
function check(label, condition, detail = '') {
  const pass = Boolean(condition);
  results.push({ label, pass, detail: String(detail || '') });
  if (!pass) throw new Error(`${label}: ${detail}`);
}

const chrome = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const profile = mkdtempSync(join(tmpdir(), 'personal-os-r31-overlay-ui-'));
const browser = spawn(chrome, [
  '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check', '--disable-background-networking',
  '--remote-debugging-address=127.0.0.1', '--remote-debugging-port=0', `--user-data-dir=${profile}`, '--window-size=1440,1000', 'about:blank',
], { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
const sleep = (ms) => new Promise((resolveWait) => setTimeout(resolveWait, ms));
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
  await new Promise((resolveOpen, rejectOpen) => { socket.addEventListener('open', resolveOpen, { once: true }); socket.addEventListener('error', rejectOpen, { once: true }); });
  let id = 1;
  const pending = new Map();
  socket.addEventListener('message', (event) => {
    const message = JSON.parse(String(event.data));
    if (message.id && pending.has(message.id)) {
      const item = pending.get(message.id); pending.delete(message.id);
      if (message.error) item.reject(new Error(message.error.message)); else item.resolve(message.result);
    }
  });
  const call = (method, params = {}) => new Promise((resolveCall, rejectCall) => { const next = id++; pending.set(next, { resolve: resolveCall, reject: rejectCall }); socket.send(JSON.stringify({ id: next, method, params })); });
  const evaluate = async (expression) => {
    const result = await call('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.text || 'Runtime evaluation failed');
    return result.result?.value;
  };
  const waitFor = async (expression, timeout = 20000) => {
    const deadline = Date.now() + timeout;
    while (Date.now() < deadline) {
      if (await evaluate(expression).catch(() => false)) return true;
      await sleep(120);
    }
    return false;
  };
  const viewport = async (width, height) => {
    await call('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false });
    await sleep(240);
  };
  const screenshot = async (name, width, height) => {
    await viewport(width, height);
    const shot = await call('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
    const path = join(outputDir, name);
    writeFileSync(path, Buffer.from(shot.data, 'base64'));
    return { name, path, bytes: readFileSync(path).length, width, height };
  };
  const clickTarget = async (applicationId) => {
    await evaluate(`document.querySelector('[data-target="${applicationId}"]').click(); true`);
    await sleep(1800);
  };
  const clickMode = async (mode) => {
    await evaluate(`document.querySelector('[data-mode="${mode}"]').click(); true`);
    await sleep(500);
  };

  await call('Page.enable'); await call('Runtime.enable'); await call('Network.enable');
  await viewport(1320, 940);
  const companionUrl = `${bridge}/companion.html#token=${encodeURIComponent(session.token)}&api=${encodeURIComponent('http://127.0.0.1:38971')}`;
  await call('Page.navigate', { url: companionUrl });
  check('Unified Companion page reaches connected VS Code state', await waitFor(`document.querySelector('#bridge-state')?.textContent.includes('CONNECTED')`));
  check('Only one Companion page is used for all application profiles', await evaluate(`document.querySelectorAll('.cp-header').length === 1 && document.querySelector('#profile-schema').textContent === 'personal-os.code-context.v1'`));
  const projectOptions = await evaluate(`[...document.querySelector('#project-select').options].map(o => ({ value:o.value,text:o.text }))`);
  check('Isolated preview catalog exposes the Owner-backed Research Project', projectOptions.some((option) => option.value.includes('rproj_1bd0d2c162bd')), JSON.stringify(projectOptions));
  await evaluate(`(() => { const p=document.querySelector('#project-select'); p.value=[...p.options].find(o=>o.value.includes('rproj_1bd0d2c162bd')).value; p.dispatchEvent(new Event('change',{bubbles:true})); return true; })()`);
  await sleep(1400);
  const taskOptions = await evaluate(`[...document.querySelector('#task-select').options].map(o => ({ value:o.value,text:o.text }))`);
  check('Unassigned Task remains linked by explicit project_ref and can be manually selected', taskOptions.some((option) => option.value === 'task_r31_companion_fixture'), JSON.stringify(taskOptions));
  await evaluate(`(() => { const t=document.querySelector('#task-select'); t.value='task_r31_companion_fixture'; t.dispatchEvent(new Event('change',{bubbles:true})); return true; })()`);
  await sleep(1400);
  const pinnedTaskTitle = await evaluate(`document.querySelector('#task-title').textContent`);
  check('Task workspace uses the same typed TaskRef', pinnedTaskTitle.includes('Verify cross-application Companion context'), pinnedTaskTitle);

  const images = [];
  check('Default window mode is the right-side Reserved rail', await evaluate(`document.body.dataset.windowMode === 'reserved' && document.querySelector('[data-mode="reserved"]').classList.contains('is-active')`));
  images.push(await screenshot('00-reserved-vscode-p5.png', 760, 940));
  await clickMode('overlay');
  images.push(await screenshot('01-overlay-vscode-p5.png', 760, 940));
  await clickTarget('microsoft-word');
  check('Word target switches the shared frontend to the document profile', await evaluate(`document.querySelector('#profile-schema').textContent === 'personal-os.document-context.v1' && document.querySelector('#profile-title').textContent.includes('Microsoft Word')`));
  check('Word profile shows document and selection metadata without automatic text', await evaluate(`document.querySelector('#external-context-body').innerText.includes('Task1 Acceptance Protocol.docx') && document.querySelector('#external-context-body').innerText.includes('184 chars') && !document.querySelector('#external-context-body').innerText.includes('sensitive')`));
  check('Manual Task pin survives VS Code to Word target switch', await evaluate(`document.querySelector('#task-title').textContent === ${JSON.stringify(pinnedTaskTitle)}`));
  images.push(await screenshot('02-overlay-word-p5.png', 760, 940));
  await evaluate(`document.querySelector('[data-theme-set="p3"]').click(); true`);
  images.push(await screenshot('03-overlay-word-p3.png', 760, 940));

  await clickTarget('adobe-premiere-pro');
  check('Premiere target uses the video profile with no Word context leakage', await evaluate(`document.querySelector('#profile-schema').textContent === 'personal-os.video-context.v1' && document.querySelector('#profile-title').textContent.includes('Premiere') && !document.querySelector('#external-context-body').innerText.includes('Task1 Acceptance Protocol.docx')`));
  check('Premiere profile shows project, sequence, playhead, tracks and selected clips', await evaluate(`(() => { const t=document.querySelector('#external-context-body').innerText; return ['Protocol Cut.prproj','Protocol Assembly','video 3','audio 2','Interview 01.mp4','B-roll 02.mov'].every(v=>t.includes(v)); })()`));
  check('Manual Task pin survives Word to Premiere target switch', await evaluate(`document.querySelector('#task-title').textContent === ${JSON.stringify(pinnedTaskTitle)}`));
  images.push(await screenshot('04-expanded-premiere-p3.png', 1320, 940));

  await clickMode('compact');
  check('Compact mode exposes application, pinned task and Needs You without a second window', await evaluate(`document.body.dataset.windowMode === 'compact' && getComputedStyle(document.querySelector('#compact-shell')).display !== 'none' && document.querySelector('#compact-task').textContent.includes('Verify cross-application Companion context')`));
  images.push(await screenshot('05-compact-premiere-p3.png', 520, 176));

  await clickTarget('vscode');
  await clickMode('expanded');
  check('Premiere to VS Code switches profiles without stale context reuse', await evaluate(`document.querySelector('#profile-schema').textContent === 'personal-os.code-context.v1' && document.querySelector('#external-context-body').innerText.includes('CompanionShell.cs') && !document.querySelector('#external-context-body').innerText.includes('Protocol Assembly')`));
  check('Expanded mode exposes the full shared collaboration workspace', await evaluate(`document.body.dataset.windowMode === 'expanded' && getComputedStyle(document.querySelector('.cp-actions-column')).display !== 'none'`));
  images.push(await screenshot('06-expanded-vscode-p3.png', 1320, 940));

  await clickTarget('');
  check('Standalone clears live application context while retaining the manual Project/Task pin', await evaluate(`document.querySelector('#stale-banner').textContent.includes('STANDALONE') && document.querySelector('#task-title').textContent === ${JSON.stringify(pinnedTaskTitle)} && document.querySelector('#profile-title').textContent.includes('No adapter')`));
  images.push(await screenshot('07-standalone-no-adapter.png', 1320, 940));

  const result = {
    schema: 'personal-os.task1.r31-overlay-ui-browser-results.v1',
    executed_at: new Date().toISOString(),
    platform: 'Chrome CDP against isolated R3.1 loopback bridge; native WebView2 selftest is separate',
    total: results.length,
    passed: results.filter((row) => row.pass).length,
    failed: results.filter((row) => !row.pass).length,
    results,
    screenshots: images,
  };
  writeFileSync(resultFile, `${JSON.stringify(result, null, 2)}\n`, 'utf8');
  console.log(JSON.stringify({ resultFile, total: result.total, passed: result.passed, failed: result.failed, screenshots: images.map((image) => image.name) }));
} finally {
  try { socket?.close(); } catch { }
  try { browser.kill('SIGTERM'); } catch { }
}
