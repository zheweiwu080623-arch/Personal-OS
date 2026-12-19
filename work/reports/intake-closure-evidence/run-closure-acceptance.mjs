// Isolated acceptance harness for Personal OS information intake.
// Synthetic data only. Does not import or write any production data directory.
import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import {
  existsSync, mkdirSync, readFileSync, writeFileSync,
} from 'node:fs';
import { createServer } from 'node:http';
import { dirname, join, resolve } from 'node:path';

const CAIRN = 'D:/Personal OS establishment/work/fix-worktrees/intake-integrity-ui-reachability/apps/cairn';
const REPO = resolve(CAIRN, '..', '..');
const WORKSPACE = 'D:/Personal OS establishment';
const PYTHON = 'C:/Users/75424/scoop/apps/python/3.14.7/python.exe';
const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const RUN_ROOT = join(WORKSPACE, 'work', 'audit-runs', 'intake-closure-20261219-r9');
const CAIRN_DATA = join(RUN_ROOT, 'cairn-data');
const UOS = join(RUN_ROOT, 'uos');
const INTAKE = join(RUN_ROOT, 'schedule-loop', 'intake.jsonl');
const INBOX = join(RUN_ROOT, 'inbox');
const HOME = join(RUN_ROOT, 'isolated-home');
const PROFILE = join(RUN_ROOT, 'chrome-profile');
const SCREEN_DIR = join(REPO, 'work', 'reports', 'intake-closure-evidence');
const PORT = 35410;
const BASE = `http://127.0.0.1:${PORT}`;

for (const path of [
  CAIRN_DATA, UOS, dirname(INTAKE), INBOX, HOME, PROFILE,
  join(HOME, 'AppData', 'Roaming'), join(HOME, 'AppData', 'Local'),
  join(RUN_ROOT, 'empty-codex-home'), SCREEN_DIR,
]) mkdirSync(path, { recursive: true });

const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
const sha256 = (value) => createHash('sha256').update(value).digest('hex').toUpperCase();
const results = [];
const observed = {};
let failed = 0;

function check(id, label, condition, detail = '', kind = 'acceptance') {
  const pass = Boolean(condition);
  if (!pass) failed += 1;
  results.push({ id, label, kind, pass, detail: detail == null ? '' : detail });
  console.log(`${pass ? 'PASS' : 'FAIL'} ${id} ${label}${detail ? ` :: ${detail}` : ''}`);
}

function systemEnv() {
  const keep = [
    'PATH', 'SYSTEMROOT', 'SYSTEMDRIVE', 'WINDIR', 'COMSPEC', 'PATHEXT',
    'TEMP', 'TMP', 'OS', 'PROCESSOR_ARCHITECTURE', 'NUMBER_OF_PROCESSORS',
    'PROGRAMFILES', 'PROGRAMFILES(X86)', 'PROGRAMDATA', 'PUBLIC',
  ];
  const env = {};
  for (const key of keep) if (process.env[key] !== undefined) env[key] = process.env[key];
  return {
    ...env,
    HOME,
    USERPROFILE: HOME,
    APPDATA: join(HOME, 'AppData', 'Roaming'),
    LOCALAPPDATA: join(HOME, 'AppData', 'Local'),
    HOMEDRIVE: HOME.slice(0, 2),
    HOMEPATH: HOME.slice(2),
    CODEX_HOME: join(RUN_ROOT, 'empty-codex-home'),
    PYTHONUTF8: '1',
    NODE_NO_WARNINGS: '1',
  };
}

function serverEnvironment(dataRoot) {
  return {
    ...systemEnv(),
    PORT: String(PORT),
    MOBILE_PORT: String(PORT + 1),
    PLANNER_DATA_DIR: dataRoot.cairnData,
    UOS_PYTHON: PYTHON,
    UOS_RUN_PY: join(REPO, 'systems', 'university-os', 'run.py'),
    UOS_DATA_DIR: dataRoot.uos,
    UNIVERSITY_OS_DATA: dataRoot.uos,
    SCHEDULE_LOOP_WRITEBACK_DIR: dataRoot.uos,
    SCHEDULE_LOOP_PROJECTION_PATH: join(dataRoot.uos, 'schedule_loop', 'proposal_view.json'),
    SCHEDULE_LOOP_INTAKE_PATH: dataRoot.intake,
    SCHEDULE_LOOP_INBOX_DIR: dataRoot.inbox,
    SCHEDULE_LOOP_BRIDGE_STATE: join(dirname(dataRoot.intake), 'bridge-state.json'),
    SCHEDULE_LOOP_TRIGGER_STATE_PATH: join(dataRoot.uos, 'schedule_loop', 'trigger_state.json'),
    CAIRN_SHARE_DIR: join(dataRoot.cairnData, 'share'),
    COLLAB_CONFIG_PATH: join(dataRoot.cairnData, 'collab-config.json'),
    OPEN: '0',
  };
}

const mainEnv = serverEnvironment({
  cairnData: CAIRN_DATA, uos: UOS, intake: INTAKE, inbox: INBOX,
});
observed.environment = {
  clean_process: true,
  retained_keys: ['PATH', 'SYSTEMROOT', 'TEMP/TMP', 'PROGRAMFILES*'],
  removed_model_and_user_keys: true,
  temp_root: RUN_ROOT,
  port: PORT,
};

function spawnCairn(env) {
  const child = spawn(process.execPath, ['server.mjs'], {
    cwd: CAIRN, env, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'],
  });
  child.log = [];
  child.stdout.on('data', (chunk) => child.log.push(String(chunk)));
  child.stderr.on('data', (chunk) => child.log.push(String(chunk)));
  return child;
}

async function stopChild(child) {
  if (!child || child.exitCode !== null) return;
  child.kill();
  await Promise.race([
    new Promise((done) => child.once('exit', done)),
    sleep(5000),
  ]);
}

async function waitHealth(base, child) {
  for (let i = 0; i < 240; i += 1) {
    try {
      const response = await fetch(`${base}/api/health`);
      if (response.ok) return await response.json();
    } catch { /* startup */ }
    await sleep(100);
  }
  throw new Error(`server did not start: ${child.log.join('').slice(-3000)}`);
}

async function api(method, path, body, base = BASE) {
  const response = await fetch(`${base}${path}`, {
    method,
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  let json = null;
  try { json = JSON.parse(text); } catch { /* raw response */ }
  return { status: response.status, body: json, text };
}

function fileJson(path) {
  return JSON.parse(readFileSync(path, 'utf8'));
}

function hashOwnerFiles() {
  const paths = [
    join(UOS, 'store', 'learning_workspace.json'),
    join(UOS, 'store', 'research_workspace.json'),
  ];
  return Object.fromEntries(paths.filter(existsSync).map((path) => [
    path.slice(RUN_ROOT.length + 1), sha256(readFileSync(path)),
  ]));
}

// Synthetic local ICS feed. Its UID stays stable while title/time change.
const future = (days, hour) => {
  const value = new Date(Date.now() + days * 86400000);
  value.setUTCHours(hour, 0, 0, 0);
  return `${value.getUTCFullYear()}${String(value.getUTCMonth() + 1).padStart(2, '0')}${String(value.getUTCDate()).padStart(2, '0')}T${String(hour).padStart(2, '0')}0000Z`;
};
let icsTitle = 'AUDIT Synthetic Calendar Lecture';
let icsStart = future(2, 9);
let icsEnd = future(2, 11);
const icsFeed = createServer((req, res) => {
  res.writeHead(200, { 'Content-Type': 'text/calendar; charset=utf-8' });
  res.end([
    'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Synthetic Audit//EN',
    'X-WR-CALNAME:AUDIT Synthetic Feed', 'BEGIN:VEVENT',
    'UID:audit-ics-001@example.invalid', `DTSTART:${icsStart}`, `DTEND:${icsEnd}`,
    `SUMMARY:${icsTitle}`,
    'DESCRIPTION:AUDIT-SYNTHETIC calendar input only',
    'END:VEVENT', 'END:VCALENDAR', '',
  ].join('\r\n'));
});
await new Promise((done) => icsFeed.listen(0, '127.0.0.1', done));
const feedPort = icsFeed.address().port;
const feedUrl = `http://127.0.0.1:${feedPort}/audit.ics`;

let server = spawnCairn(mainEnv);
let chrome = null;
let socket = null;
let call = null;
let evaluate = null;
let waitFor = null;
let navigate = null;
let screenshot = null;
const browserExceptions = [];
const failedRequests = [];

try {
  observed.initial_health = await waitHealth(BASE, server);
  const learningHealth = await api('GET', '/api/learning/health');
  const researchHealth = await api('GET', '/api/research/health');
  check('ENV-01', 'isolated Cairn and both UOS bridges start without production env', learningHealth.body?.configured === true && researchHealth.body?.configured === true, JSON.stringify({ learning: learningHealth.body, research: researchHealth.body }));

  // T01: general incoming information, durable notification projection, dedupe.
  const dropText = 'AUDIT-SYNTHETIC general incoming note; do not route to another owner.';
  const dropBody = {
    title: 'AUDIT Incoming General Note', body: dropText, ref: 'audit-local-001',
    kind: 'note', reason: 'synthetic acceptance', push: false,
  };
  const drop1 = await api('POST', '/api/local-drop', dropBody);
  const drop2 = await api('POST', '/api/local-drop', dropBody);
  const dropRead = await api('GET', `/api/notifications/${encodeURIComponent(drop1.body?.notification_id || 'missing')}`);
  const stateAfterDrop = await api('GET', '/api/state');
  const dropRows = (stateAfterDrop.body?.notifications || []).filter((row) => row.external_id === drop1.body?.external_id);
  observed.generalIncoming = {
    trace_id: 'AUDIT-T01',
    input: { title: dropBody.title, text_sha256: sha256(dropText), ref: dropBody.ref },
    write: { status: drop1.status, id: drop1.body?.notification_id, external_id: drop1.body?.external_id },
    duplicate: { status: drop2.status, skipped: drop2.body?.skipped, duplicate: drop2.body?.duplicate },
    readback: { source: dropRead.body?.source, message_contains_input: String(dropRead.body?.message || '').includes(dropText) },
    owner_count: dropRows.length,
  };
  check('T01-01', 'general incoming note is accepted and independently readable', drop1.status === 200 && drop1.body?.ok === true && dropRead.status === 200 && String(dropRead.body?.message || '').includes(dropText));
  check('T01-02', 'same ref is idempotent', drop2.body?.skipped === 'duplicate' && dropRows.length === 1, `owner_count=${dropRows.length}`);
  check('T01-03', 'source and external reference survive read-back', dropRead.body?.source === 'mail-bridge' && Boolean(dropRead.body?.external_id), JSON.stringify({ source: dropRead.body?.source, external_id: dropRead.body?.external_id }));

  const emptyDrop = await api('POST', '/api/local-drop', { title: 'AUDIT empty', body: '' });
  check('T01-04', 'failed local intake is explicit and does not report success', emptyDrop.status === 200 && emptyDrop.body?.ok === false && Boolean(emptyDrop.body?.error), JSON.stringify(emptyDrop.body));

  const longPrefix = 'AUDIT-BOUNDED-'.repeat(1500); // 21,000 chars
  const longSentinel = 'AUDIT-SENTINEL-THAT-MUST-NOT-BE-SILENTLY-CLAIMED';
  const longDrop = await api('POST', '/api/local-drop', {
    title: 'AUDIT Bounded Note', body: `${longPrefix}${longSentinel}`, ref: 'audit-local-long', push: false,
  });
  const longRead = await api('GET', `/api/notifications/${encodeURIComponent(longDrop.body?.notification_id || 'missing')}`);
  const longMessage = String(longRead.body?.message || '');
  observed.generalIncoming.boundedInput = {
    input_chars: longPrefix.length + longSentinel.length,
    stored_contains_sentinel: longMessage.includes(longSentinel),
    truncation_disclosed: longMessage.includes('已截断'),
  };
  check('T01-05', 'bounded local intake discloses truncation', longMessage.includes('已截断'), `stored_contains_sentinel=${longMessage.includes(longSentinel)}`);

  // T02: Learning project and unit creation through the public bridge.
  const learningProject = await api('POST', '/api/learning/projects', {
    title: 'AUDX101 Synthetic Acceptance Course',
    objective: 'Verify vector norms and a deterministic trace from note to owner state.',
    motivation: 'AUDIT-SYNTHETIC only',
    resource_refs: [],
    status: 'ACTIVE',
  });
  const p1 = learningProject.body?.data;
  const learningOther = await api('POST', '/api/learning/projects', {
    title: 'BPROJ Separate Synthetic Practice',
    objective: 'A separate scope used for leakage checks.',
    motivation: 'AUDIT-SYNTHETIC only', resource_refs: [], status: 'ACTIVE',
  });
  const p2 = learningOther.body?.data;
  const unit = await api('POST', `/api/learning/projects/${encodeURIComponent(p1?.id || 'missing')}/units`, {
    title: 'AUDX101 Vector Unit', objective: 'Reason about vector norms and orthogonality',
    materials: ['AUDX101 synthetic handout'], practice: 'Work one synthetic example',
    success_criteria: ['Explain the norm'], prerequisite_unit_refs: [],
  });
  observed.learningProject = {
    trace_id: 'AUDIT-T02-L', project_id: p1?.id, other_project_id: p2?.id,
    unit_id: unit.body?.data?.id, create_statuses: [learningProject.status, learningOther.status, unit.status],
  };
  check('T02-01', 'Learning project and unit are written through the owner bridge', learningProject.status === 200 && p1?.id && p2?.id && unit.status === 200 && unit.body?.data?.id, JSON.stringify({ p1: p1?.id, unit: unit.body?.data?.id }));

  // T02: quick capture uses deterministic local matching; preview must not persist.
  const captureText = '学习了 AUDX101 vectors 25 分钟，理解了向量范数，但是还需要复习正交性';
  const preview = await api('POST', '/api/learning/activities/preview', {
    original_text: captureText, surface: 'audit-acceptance',
  });
  const draft = preview.body?.data || {};
  const activitiesBeforeSave = await api('GET', '/api/learning/activities?limit=100');
  const persistedByPreview = (activitiesBeforeSave.body?.data?.items || []).some((row) => row.original_text === captureText);
  observed.learningCapture = {
    trace_id: 'AUDIT-T03',
    input_sha256: sha256(captureText),
    preview: {
      status: preview.status, classification_state: draft.classification_state,
      project_id: draft.project_id, unit_id: draft.unit_id,
      activity_type: draft.activity_type, duration_minutes: draft.duration_minutes,
      understood_topics: draft.understood_topics, unresolved_topics: draft.unresolved_topics,
      candidates: draft.candidates,
    },
    persisted_by_preview: persistedByPreview,
  };
  check('T03-01', 'deterministic preview matches the explicit project/unit without writing', preview.status === 200 && draft.project_id === p1?.id && draft.unit_id === unit.body?.data?.id && draft.classification_state === 'CLASSIFIED' && persistedByPreview === false, JSON.stringify(observed.learningCapture.preview));
  check('T03-02', 'preview preserves the original text and extracts only stated fields', draft.original_text === captureText && draft.duration_minutes === 25 && (draft.unresolved_topics || []).includes('正交性'));

  const savePayload = {
    ...draft, surface: 'audit-acceptance', original_text: captureText,
  };
  const save1 = await api('POST', '/api/learning/activities', savePayload);
  const saved1 = save1.body?.data;
  const save2 = await api('POST', '/api/learning/activities', savePayload);
  const saved2 = save2.body?.data;
  const activitiesAfter = await api('GET', '/api/learning/activities?limit=100');
  const savedRows = (activitiesAfter.body?.data?.items || []).filter((row) => row.original_text === captureText);
  observed.learningCapture.save = {
    first: { status: save1.status, activity_id: saved1?.id, session_id: saved1?.session_id, evidence_id: saved1?.evidence_id, classification_state: saved1?.classification_state },
    repeat: { status: save2.status, activity_id: saved2?.id },
    owner_rows_for_same_payload: savedRows.length,
  };
  check('T03-03', 'confirmed Learning activity persists in UOS and is independently readable', save1.status === 200 && saved1?.id && savedRows.some((row) => row.id === saved1.id), JSON.stringify({ id: saved1?.id, read_count: savedRows.length }));
  check('T03-04', 'repeated identical confirmed capture is idempotent', saved1?.id && saved2?.id === saved1.id && savedRows.length === 1, `ids=${saved1?.id},${saved2?.id}; rows=${savedRows.length}`);

  const ambiguousText = '紫藤盆景周二浇水备忘';
  const ambiguousSave = await api('POST', '/api/learning/activities', {
    original_text: ambiguousText, surface: 'audit-acceptance',
  });
  const ambiguous = ambiguousSave.body?.data;
  const portfolio = await api('GET', '/api/learning/portfolio');
  observed.ambiguousLearning = {
    trace_id: 'AUDIT-T04', activity_id: ambiguous?.id,
    classification_state: ambiguous?.classification_state, project_id: ambiguous?.project_id,
    inbox_contains_id: (portfolio.body?.data?.inbox_activities || []).some((row) => row.id === ambiguous?.id),
  };
  check('T04-01', 'ambiguous capture is retained as INBOX for later review', ambiguousSave.status === 200 && ambiguous?.classification_state === 'INBOX' && !ambiguous?.project_id && observed.ambiguousLearning.inbox_contains_id, JSON.stringify(observed.ambiguousLearning));

  // T05: durable raw Learning material with hash, dedupe, owner classification.
  const rawMaterial = Buffer.from('AUDIT-SYNTHETIC lecture note\nVector norms and orthogonality.\n', 'utf8');
  const materialPayload = {
    source: 'qq_official', sender_ref: 'audit-sender-001',
    event_id: 'audit-event-001', message_id: 'audit-message-001',
    attachment_id: 'audit-attachment-001',
    original_filename: 'AUDX101_lecture_audit.md',
    accompanying_text: 'AUDIT-SYNTHETIC accompanying message for the lecture',
    source_conversation: 'audit-conversation-001',
    transport_receipt_ref: 'audit-receipt-001',
    classification_reason: 'AUDIT pending user classification',
    suggested_classification: { project_id: p1?.id },
    content_base64: rawMaterial.toString('base64'),
  };
  const mat1 = await api('POST', '/api/learning/materials/intake', materialPayload);
  const mat2 = await api('POST', '/api/learning/materials/intake', materialPayload);
  const materialId = mat1.body?.pending_material?.id;
  const materialRef = mat1.body?.cairn_ref;
  const materialIdFromRef = String(materialRef || '').split(':').pop();
  const rawDir = join(CAIRN_DATA, 'learning-materials', materialIdFromRef);
  const manifest = existsSync(join(rawDir, 'manifest.json')) ? fileJson(join(rawDir, 'manifest.json')) : null;
  const storedRaw = existsSync(join(rawDir, materialPayload.original_filename))
    ? readFileSync(join(rawDir, materialPayload.original_filename)) : Buffer.alloc(0);
  const pendingList = await api('GET', '/api/learning/materials?state=PENDING&limit=100');
  const pendingRows = (pendingList.body?.data?.items || []).filter((row) => row.id === materialId);
  observed.learningMaterial = {
    trace_id: 'AUDIT-T05', cairn_ref: materialRef, uos_id: materialId,
    input_sha256: sha256(rawMaterial), first_status: mat1.status, first_dedup: mat1.body?.deduplicated,
    repeat_status: mat2.status, repeat_dedup: mat2.body?.deduplicated,
    raw: {
      exists: existsSync(join(rawDir, materialPayload.original_filename)),
      sha_matches: sha256(storedRaw) === sha256(rawMaterial),
      manifest_sha: manifest?.content_sha256,
      source: manifest?.source, sender_ref: manifest?.sender_ref,
      message_id: manifest?.message_id, attachment_id: manifest?.attachment_id,
      accompanying_text_preserved: manifest?.accompanying_text === materialPayload.accompanying_text,
    },
    uos: {
      pending_count: pendingRows.length,
      classification_state: pendingRows[0]?.classification_state,
      sha: pendingRows[0]?.content_sha256,
      accompanying_text: pendingRows[0]?.accompanying_text,
      suggested_project_id: pendingRows[0]?.suggested_classification?.project_id,
    },
  };
  check('T05-01', 'material intake durably stores original bytes plus source identity', observed.learningMaterial.raw.exists && observed.learningMaterial.raw.sha_matches && manifest?.content_sha256 === sha256(rawMaterial) && manifest?.source === 'qq_official' && manifest?.sender_ref === 'audit-sender-001' && manifest?.transport_receipt_ref === 'audit-receipt-001', JSON.stringify(observed.learningMaterial.raw));
  check('T05-02', 'material stays PENDING in the UOS inbox until explicit classification', pendingRows.length === 1 && pendingRows[0]?.classification_state === 'PENDING' && pendingRows[0]?.project_id === '', JSON.stringify(observed.learningMaterial.uos));
  check('T05-03', 'repeated material delivery deduplicates by stable Cairn reference', mat2.status === 200 && mat2.body?.deduplicated === true && mat2.body?.cairn_ref === materialRef && pendingRows.length === 1, `ref=${materialRef}`);
  check('T05-04', 'UOS pending record carries filename, media type, size, hash and source', pendingRows[0]?.original_filename === materialPayload.original_filename && pendingRows[0]?.content_sha256 === sha256(rawMaterial) && pendingRows[0]?.size_bytes === rawMaterial.length && pendingRows[0]?.source === 'qq_official');
  check('T05-05', 'accompanying provenance is not falsely claimed as present in UOS when only Cairn retained it', observed.learningMaterial.uos.accompanying_text === materialPayload.accompanying_text, `cairn=${manifest?.accompanying_text?.length || 0}; uos=${observed.learningMaterial.uos.accompanying_text?.length || 0}`);

  const classify1 = await api('POST', `/api/learning/materials/${encodeURIComponent(materialId)}/classify`, {
    project_id: p1?.id, unit_id: unit.body?.data?.id, reason: 'AUDIT explicit first classification',
  });
  const projectAfterClassify = await api('GET', `/api/learning/projects/${encodeURIComponent(p1?.id)}`);
  const classifyOther = await api('POST', `/api/learning/materials/${encodeURIComponent(materialId)}/classify`, {
    project_id: p2?.id, reason: 'AUDIT explicit reclassification to test prior project isolation',
  });
  const p1AfterMove = await api('GET', `/api/learning/projects/${encodeURIComponent(p1?.id)}`);
  const p2AfterMove = await api('GET', `/api/learning/projects/${encodeURIComponent(p2?.id)}`);
  const p1Refs = p1AfterMove.body?.data?.resource_refs || [];
  const p2Refs = p2AfterMove.body?.data?.resource_refs || [];
  observed.learningMaterial.classification = {
    first: { status: classify1.status, state: classify1.body?.data?.classification_state, project_id: classify1.body?.data?.project_id },
    first_project_has_ref_after_classify: (projectAfterClassify.body?.data?.resource_refs || []).includes(materialRef),
    move_to_other: { status: classifyOther.status, project_id: classifyOther.body?.data?.project_id },
    stale_ref_in_prior_project: p1Refs.includes(materialRef),
    ref_in_new_project: p2Refs.includes(materialRef),
    prior_project_external_materials: (p1AfterMove.body?.data?.external_materials || []).map((row) => row.id),
  };
  check('T05-06', 'explicit classification writes the chosen project/unit', classify1.status === 200 && classify1.body?.data?.classification_state === 'ACCEPTED' && classify1.body?.data?.project_id === p1?.id && observed.learningMaterial.classification.first_project_has_ref_after_classify);
  check('T05-07', 'reclassification removes the material reference from the prior project', classifyOther.status === 200 && classifyOther.body?.data?.project_id === p2?.id && !p1Refs.includes(materialRef) && p2Refs.includes(materialRef), JSON.stringify({ prior_has_ref: p1Refs.includes(materialRef), new_has_ref: p2Refs.includes(materialRef) }));

  // T02/T06: Research project, literature, notes and finding.
  const rp1 = await api('POST', '/api/research/projects', {
    title: 'RAUDX Synthetic Memory Research', research_area: 'Synthetic cognitive systems',
    tags: ['audit'], motivation: 'AUDIT-SYNTHETIC only', stage: 'EXPLORATION',
    maturity: 'IDEA_ONLY', next_action: 'Review the synthetic paper',
  });
  const rp2 = await api('POST', '/api/research/projects', {
    title: 'RSEP Other Research Scope', research_area: 'Separate synthetic scope',
    tags: ['audit'], motivation: 'AUDIT-SYNTHETIC isolation control',
  });
  const researchId = rp1.body?.data?.id;
  const researchOtherId = rp2.body?.data?.id;
  const paperPayload = {
    project_id: researchId, title: 'AUDIT Synthetic Memory Paper',
    authors: ['Synthetic Author A', 'Synthetic Author B'],
    year: 2026, publication_date: '2026-01-01', publication_status: 'PREPRINT',
    doi: '10.5555/audit.synthetic.001', arxiv_id: 'AUDIT.2026.001',
    arxiv_version: 'v1', url: 'https://example.invalid/audit-paper',
    cairn_ref: 'audit:research:source:001', pdf_ref: 'audit:research:pdf:001',
    source_state: 'METADATA_RETRIEVED',
    abstract: 'AUDIT-SYNTHETIC abstract: memory retrieval depends on cue specificity.',
    license_or_access: 'SYNTHETIC-ONLY',
  };
  const lit1 = await api('POST', '/api/research/literature', paperPayload);
  const litId = lit1.body?.data?.id;
  const lit2 = await api('POST', '/api/research/literature', {
    ...paperPayload, title: 'AUDIT Synthetic Memory Paper Updated Metadata',
    source_state: 'INSPECTED',
  });
  const notes = await api('POST', `/api/research/literature/${encodeURIComponent(litId)}/notes`, {
    notes: {
      problem: 'AUDIT synthetic problem', main_contribution: 'AUDIT synthetic contribution',
      method: 'AUDIT synthetic method',
      main_findings: 'AUDIT finding: cue specificity changes retrieval.',
      limitations: ['Synthetic fixture only'],
      page_section_refs: [{ location: 'p. 7, Results', note: 'AUDIT-SYNTHETIC cited finding' }],
    },
  });
  const claim = await api('POST', '/api/research/claims', {
    project_id: researchId, text: 'AUDIT claim: cue specificity changes retrieval.',
    supporting_literature_refs: [litId], supporting_page_refs: ['p. 7, Results'],
    evidence_quality: 'LOW', confidence: 'LOW', uncertainty: 'Synthetic fixture only',
    synthesis_origin: 'USER',
  });
  const researchRead = await api('GET', `/api/research/projects/${encodeURIComponent(researchId)}`);
  const researchOtherRead = await api('GET', `/api/research/projects/${encodeURIComponent(researchOtherId)}`);
  const homeResearch = await api('GET', '/api/research/home');
  observed.research = {
    trace_id: 'AUDIT-T06', project_id: researchId, other_project_id: researchOtherId,
    literature_id: litId, claim_id: claim.body?.data?.id,
    project_statuses: [rp1.status, rp2.status], add_statuses: [lit1.status, lit2.status],
    repeated_metadata_result_same_id: lit2.body?.data?.id === litId,
    detail_literature_count: (researchRead.body?.data?.literature || []).length,
    detail_claim_count: (researchRead.body?.data?.claims || []).length,
    other_scope_has_paper: (researchOtherRead.body?.data?.literature || []).some((row) => row.id === litId),
  };
  check('T06-01', 'Research project and literature are written through the UOS-owned API', rp1.status === 200 && rp2.status === 200 && lit1.status === 200 && litId && researchRead.body?.data?.literature?.some((row) => row.id === litId), JSON.stringify({ project: researchId, paper: litId }));
  check('T06-02', 'repeated DOI metadata updates one literature identity', lit2.status === 200 && lit2.body?.data?.id === litId && (researchRead.body?.data?.literature || []).filter((row) => row.id === litId).length === 1, `ids=${litId},${lit2.body?.data?.id}`);
  check('T06-03', 'literature provenance and abstract survive owner read-back', researchRead.body?.data?.literature?.find((row) => row.id === litId)?.cairn_ref === paperPayload.cairn_ref && researchRead.body?.data?.literature?.find((row) => row.id === litId)?.doi === paperPayload.doi && researchRead.body?.data?.literature?.find((row) => row.id === litId)?.abstract === paperPayload.abstract);
  check('T06-04', 'page-referenced notes and a linked Research Claim are retained', notes.status === 200 && notes.body?.data?.source_state === 'NOTES_CREATED' && ['NOTES_CREATED', 'INSPECTED'].includes(researchRead.body?.data?.literature?.find((row) => row.id === litId)?.source_state) && (researchRead.body?.data?.claims || []).some((row) => row.id === claim.body?.data?.id && (row.supporting_literature_refs || []).includes(litId)), `notes=${notes.status}, claim=${claim.status}`);
  check('T06-05', 'Research literature does not leak into another project', !observed.research.other_scope_has_paper && homeResearch.status === 200);

  // T07: native task path and typed intent path are distinct.
  const futureDue = new Date(Date.now() + 4 * 86400000).toISOString();
  const nativeTask = await api('POST', '/api/tasks', {
    title: 'AUDIT Native Cairn Task', notes: 'AUDIT-SYNTHETIC direct task write',
    due_at: futureDue, priority: 2, status: 'todo', tags: 'audit', source: 'audit',
  });
  const nativeTaskRead = await api('GET', `/api/tasks/${encodeURIComponent(nativeTask.body?.id || 'missing')}`);
  const intentPayload = {
    schema: 'personal-os.task-intent.v1', task_type: 'learning', source: 'user',
    objective: 'AUDIT Intent: review the synthetic vector note',
    context_refs: [{ kind: 'learning_project', id: p1?.id, label: p1?.title }],
    constraints: ['synthetic audit only'],
    idempotency_key: 'audit-intent-20261219-001',
    payload: { title: 'AUDIT queued next action' },
  };
  const intent1 = await api('POST', '/api/workspace/task-intents', intentPayload);
  const intent2 = await api('POST', '/api/workspace/task-intents', intentPayload);
  const inbox = await api('GET', '/api/workspace/inbox');
  const formalTasks = await api('GET', '/api/workspace/tasks?limit=200');
  const intentId = intent1.body?.data?.intent_id;
  const intakeLines = existsSync(INTAKE)
    ? readFileSync(INTAKE, 'utf8').split(/\r?\n/).filter(Boolean).map((line) => JSON.parse(line)) : [];
  observed.tasks = {
    trace_id: 'AUDIT-T07', native_task_id: nativeTask.body?.id,
    native_readback: nativeTaskRead.body?.title,
    intent: {
      id: intentId, first: { status: intent1.status, state: intent1.body?.data?.status },
      repeat: { status: intent2.status, state: intent2.body?.data?.status },
      intake_line_count: intakeLines.filter((row) => row.id === intentId).length,
      inbox_contains: (inbox.body?.data?.intents || []).some((row) => row.intent_id === intentId),
      formal_task_contains_objective: (formalTasks.body?.data?.items || []).some((row) => row.objective === intentPayload.objective),
    },
  };
  check('T07-01', 'native task API persists and reads the current simple Cairn task', nativeTask.status === 201 && nativeTask.body?.id && nativeTaskRead.status === 200 && nativeTaskRead.body?.title === 'AUDIT Native Cairn Task');
  check('T07-02', 'typed task intent is idempotent, queued on disk, and visible as an inbox intent', intent1.status === 202 && intent1.body?.data?.status === 'queued' && intent2.status === 200 && intentId && observed.tasks.intent.intake_line_count === 1 && observed.tasks.intent.inbox_contains, JSON.stringify(observed.tasks.intent));
  check('T07-03', 'queued intent is not falsely presented as a formal Owner Task', observed.tasks.intent.formal_task_contains_objective === false);

  // T08: ICS connector normalization, stable external id, event projection behavior.
  const config = { url: feedUrl, label: 'AUDIT', days_ahead: '30', days_back: '7', max_results: '20' };
  const imp1 = await api('POST', '/api/connectors/ical/import', { config });
  const connectorRead1 = await api('GET', '/api/connectors/ical');
  const push1 = await api('POST', '/api/connectors/ical/push', {});
  const stateAfterEvent1 = await api('GET', '/api/state');
  const eventTitle1 = 'AUDIT: AUDIT Synthetic Calendar Lecture';
  const eventRows1 = (stateAfterEvent1.body?.events || []).filter((row) => row.title === eventTitle1);
  observed.schedule = {
    trace_id: 'AUDIT-T08', input_uid: 'audit-ics-001@example.invalid',
    first: { import_status: imp1.status, inserted: imp1.body?.inserted, connector_external_id: connectorRead1.body?.data?.[0]?.external_id, push_status: push1.status, pushed: push1.body?.pushed, event_ids: eventRows1.map((row) => row.id) },
  };
  check('T08-01', 'synthetic ICS is normalized with stable external_id and source', imp1.status === 200 && imp1.body?.inserted === 1 && connectorRead1.body?.data?.[0]?.external_id === 'audit-ics-001@example.invalid', JSON.stringify(observed.schedule.first));
  check('T08-02', 'first calendar push creates the visible native event projection', push1.status === 200 && eventRows1.length === 1, `event_rows=${eventRows1.length}`);

  icsTitle = 'AUDIT Synthetic Calendar Lecture Rescheduled';
  icsStart = future(3, 11);
  icsEnd = future(3, 13);
  const imp2 = await api('POST', '/api/connectors/ical/import', { config });
  const connectorRead2 = await api('GET', '/api/connectors/ical');
  const push2 = await api('POST', '/api/connectors/ical/push', {});
  const imp3 = await api('POST', '/api/connectors/ical/import', { config });
  const push3 = await api('POST', '/api/connectors/ical/push', {});
  const stateAfterEvent2 = await api('GET', '/api/state');
  const eventTitle2 = 'AUDIT: AUDIT Synthetic Calendar Lecture Rescheduled';
  const rowsTitle1 = (stateAfterEvent2.body?.events || []).filter((row) => row.title === eventTitle1);
  const rowsTitle2 = (stateAfterEvent2.body?.events || []).filter((row) => row.title === eventTitle2);
  observed.schedule.update = {
    connector_still_one: (connectorRead2.body?.data || []).length,
    same_external_id: connectorRead2.body?.data?.[0]?.external_id === 'audit-ics-001@example.invalid',
    updated_title: connectorRead2.body?.data?.[0]?.title,
    pushes: [push2.body?.pushed, push3.body?.pushed],
    old_event_rows: rowsTitle1.length, new_event_rows: rowsTitle2.length,
  };
  check('T08-03', 'same external_id updates the connector shadow record rather than adding one', imp2.body?.inserted === 1 && observed.schedule.update.connector_still_one === 1 && observed.schedule.update.same_external_id === true && imp3.body?.inserted === 1);
  check('T08-04', 'same external_id updates the original calendar event instead of creating a duplicate', rowsTitle1.length === 0 && rowsTitle2.length === 1, JSON.stringify(observed.schedule.update));
  check('T08-05', 'repeated unchanged connector push does not create a third event', push3.body?.pushed === 0 && rowsTitle2.length === 1, JSON.stringify({ pushed: push3.body?.pushed, rows: rowsTitle2.length }));

  let sourceHashesBeforeRestart = hashOwnerFiles();

  // Start real headless Chrome and inspect actual rendered UI.
  if (!existsSync(CHROME)) throw new Error(`Chrome missing: ${CHROME}`);
  chrome = spawn(CHROME, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--disable-background-networking', '--disable-component-update', '--disable-extensions',
    '--remote-debugging-address=127.0.0.1', '--remote-debugging-port=0',
    `--user-data-dir=${PROFILE}`, '--window-size=1440,1000', 'about:blank',
  ], { env: mainEnv, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
  let debugPort = 0;
  for (let i = 0; i < 240; i += 1) {
    const portFile = join(PROFILE, 'DevToolsActivePort');
    if (existsSync(portFile)) {
      debugPort = Number(readFileSync(portFile, 'utf8').split(/\r?\n/)[0]);
      if (debugPort) break;
    }
    await sleep(100);
  }
  if (!debugPort) throw new Error('Chrome DevTools port unavailable');
  const targets = await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json();
  const pageTarget = targets.find((row) => row.type === 'page');
  socket = new WebSocket(pageTarget.webSocketDebuggerUrl);
  await new Promise((done, fail) => {
    socket.addEventListener('open', done, { once: true });
    socket.addEventListener('error', fail, { once: true });
  });
  let nextId = 1;
  const pending = new Map();
  socket.addEventListener('message', (event) => {
    const message = JSON.parse(String(event.data));
    if (message.id && pending.has(message.id)) {
      const item = pending.get(message.id);
      pending.delete(message.id);
      if (message.error) item.reject(new Error(message.error.message));
      else item.resolve(message.result);
    } else if (message.method === 'Runtime.exceptionThrown') {
      browserExceptions.push(message.params?.exceptionDetails?.exception?.description || message.params?.exceptionDetails?.text || 'exception');
    } else if (message.method === 'Network.loadingFailed' && !message.params?.canceled) {
      failedRequests.push(message.params?.errorText || 'request failed');
    }
  });
  call = (method, params = {}) => new Promise((resolveCall, rejectCall) => {
    const id = nextId++;
    pending.set(id, { resolve: resolveCall, reject: rejectCall });
    socket.send(JSON.stringify({ id, method, params }));
  });
  evaluate = async (expression) => {
    const output = await call('Runtime.evaluate', {
      expression, awaitPromise: true, returnByValue: true, userGesture: true,
    });
    if (output.exceptionDetails) throw new Error(output.exceptionDetails.exception?.description || output.exceptionDetails.text);
    return output.result?.value;
  };
  waitFor = async (expression, timeoutMs = 20000) => {
    const deadline = Date.now() + timeoutMs;
    let last;
    while (Date.now() < deadline) {
      try {
        last = await evaluate(expression);
        if (last) return last;
      } catch (error) { last = String(error); }
      await sleep(100);
    }
    throw new Error(`wait timeout: ${expression}; last=${last}`);
  };
  navigate = async (url, readyExpression) => {
    await call('Page.navigate', { url });
    await waitFor(readyExpression, 25000);
  };
  screenshot = async (name) => {
    const shot = await call('Page.captureScreenshot', { format: 'png', fromSurface: true });
    writeFileSync(join(SCREEN_DIR, name), Buffer.from(shot.data, 'base64'));
  };
  await call('Page.enable');
  await call('Runtime.enable');
  await call('Network.enable');
  await call('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false });

  // Notifications: local-drop UI projection.
  await navigate(`${BASE}/?classic=1&tab=notifications`, 'document.body.dataset.appReady === "1" && !!document.querySelector("#view-notifications.active")');
  await sleep(500);
  const notificationUi = await evaluate('({text:document.querySelector("#view-notifications")?.innerText||"", count:document.querySelectorAll("#view-notifications .notif, #view-notifications .notification, #view-notifications [data-id]").length})');
  observed.ui = {
    notifications: { url: `${BASE}/?classic=1&tab=notifications`, contains_title: notificationUi.text.includes('AUDIT Incoming General Note'), text_excerpt: notificationUi.text.slice(0, 700) },
  };
  check('UI-01', 'general incoming note is visible in the real notifications UI', observed.ui.notifications.contains_title, observed.ui.notifications.text_excerpt);
  await screenshot('01-notifications-local-drop.png');

  // Project Catalog must show both real owner-native project records.
  await navigate(`${BASE}/workbench.html#/projects`, 'typeof window.__personalOSWorkbench === "object" && document.querySelectorAll(".wb-project-row").length >= 2');
  const catalogUi = await evaluate('({hash:location.hash,text:document.querySelector(".wb-projects-view")?.innerText||"",rows:[...document.querySelectorAll(".wb-project-row")].map(x=>({kind:x.dataset.kind,id:x.dataset.id,text:x.innerText}))})');
  const catalogHasLearning = catalogUi.rows.some((row) => row.kind === 'learning_project' && row.id === p1?.id && row.text.includes('AUDX101'));
  const catalogHasResearch = catalogUi.rows.some((row) => row.kind === 'research_project' && row.id === researchId && row.text.includes('RAUDX'));
  observed.ui.projectCatalog = { hash: catalogUi.hash, rows: catalogUi.rows, learning_visible: catalogHasLearning, research_visible: catalogHasResearch };
  check('UI-02', 'Project Catalog visibly projects the UOS Learning and Research project identities', catalogHasLearning && catalogHasResearch, JSON.stringify(catalogUi.rows.map((row) => ({ kind: row.kind, id: row.id }))));
  await screenshot('02-project-catalog.png');

  // Inbox shows the queued intent but not as a Task.
  await navigate(`${BASE}/workbench.html#/inbox`, 'typeof window.__personalOSWorkbench === "object" && !!document.querySelector(".wb-inbox-view") && document.querySelectorAll(".wb-inbox-card").length > 0');
  const inboxUi = await evaluate('({hash:location.hash,text:document.querySelector(".wb-inbox-view")?.innerText||"",cards:[...document.querySelectorAll(".wb-inbox-card")].map(x=>x.innerText)})');
  observed.ui.inbox = { hash: inboxUi.hash, intent_visible: inboxUi.cards.some((text) => text.includes(intentId) || text.includes('AUDIT Intent')), excerpt: inboxUi.text.slice(0, 1000) };
  check('UI-03', 'queued task intent is visibly projected in Inbox as an intent', observed.ui.inbox.intent_visible, observed.ui.inbox.excerpt);
  await screenshot('03-inbox-intent.png');

  // Native task is still visible in the classic task view.
  await navigate(`${BASE}/?classic=1&tab=tasks`, 'document.body.dataset.appReady === "1" && !!document.querySelector("#view-tasks.active")');
  await sleep(500);
  const tasksUi = await evaluate('({text:document.querySelector("#view-tasks")?.innerText||""})');
  observed.ui.nativeTask = { contains_title: tasksUi.text.includes('AUDIT Native Cairn Task'), excerpt: tasksUi.text.slice(0, 900) };
  check('UI-04', 'native Cairn task is visible in the current classic task UI', observed.ui.nativeTask.contains_title, observed.ui.nativeTask.excerpt);
  await screenshot('04-classic-native-task.png');

  // Calendar shows both old and new events: direct visual evidence of the duplicate update.
  await navigate(`${BASE}/?classic=1&tab=calendar`, 'document.body.dataset.appReady === "1" && !!document.querySelector("#view-calendar.active .sched-top")');
  await sleep(800);
  const calendarUi = await evaluate('({text:document.querySelector("#view-calendar")?.innerText||"", oldCount:(document.querySelector("#view-calendar")?.innerText||"").split("AUDIT: AUDIT Synthetic Calendar Lecture").length-1})');
  observed.ui.calendar = {
    projected_event_title_occurrences: calendarUi.oldCount,
    updated_title_visible: calendarUi.text.includes('AUDIT Synthetic Calendar Lecture Rescheduled'),
    excerpt: calendarUi.text.slice(0, 1400),
  };
  check('UI-05', 'calendar UI visibly projects exactly one updated connector event', observed.ui.calendar.projected_event_title_occurrences === 1 && observed.ui.calendar.updated_title_visible, observed.ui.calendar.excerpt);
  await screenshot('05-calendar-updated-single.png');

  // Task-first Learning landing remains the default. Its normal button opens the
  // complete owner-backed Learning workspace without rolling back Task-first.
  await navigate(`${BASE}/?classic=1&tab=learning-hub`, 'document.body.dataset.appReady === "1" && !!document.querySelector("#view-learning-hub.active") && (!!document.querySelector(".wp-shell") || !!document.querySelector(".wp-init"))');
  await sleep(500);
  const learningLandingUi = await evaluate('({text:document.querySelector("#view-learning-hub")?.innerText||"", kind:document.querySelector("#view-learning-hub")?.dataset.learningMode||"", fullButton:!!document.querySelector("#view-learning-hub .wp-full-workspace")})');
  observed.ui.learningLanding = {
    learning_mode: learningLandingUi.kind,
    full_workspace_button: learningLandingUi.fullButton,
    excerpt: learningLandingUi.text.slice(0, 1200),
  };
  await evaluate('document.querySelector("#view-learning-hub .wp-full-workspace").click(); true');
  await waitFor('!!document.querySelector("#view-learning-hub .lw-learning-shell") && !!document.querySelector("#lh-surface-winter .wp-shell")');
  await sleep(250);
  await evaluate('document.querySelector("[data-lh-surface=materials]").click(); true');
  try {
    await waitFor('!!document.querySelector("#view-learning-hub #lh-surface-materials .lp-page") && document.querySelector("#lh-surface-materials").innerText.includes("AUDX101_lecture_audit.md")', 20000);
  } catch (error) {
    observed.ui.learningDebug = await evaluate('({url:location.href, shell:document.querySelector("#view-learning-hub")?.innerText?.slice(0,5000)||"", host:document.querySelector("#lh-surface-materials")?.innerHTML?.slice(0,2000)||"", active:document.querySelector("[data-lh-surface].active")?.dataset?.lhSurface||""})');
    throw error;
  }
  const learningMaterialsUi = await evaluate('({text:document.querySelector("#lh-surface-materials")?.innerText||"", url:location.href})');
  await evaluate('document.querySelector("[data-lh-surface=assessment]").click(); true');
  await waitFor('!!document.querySelector("#view-learning-hub #lh-surface-assessment .lp-page") && document.querySelector("#lh-surface-assessment").innerText.includes("紫藤盆景周二浇水备忘")', 60000);
  const learningAssessmentUi = await evaluate('({text:document.querySelector("#lh-surface-assessment")?.innerText||"", url:location.href})');
  observed.ui.learningWorkspace = {
    default_landing_kept_task_first: learningLandingUi.kind === 'winter-preparation' && learningLandingUi.fullButton,
    url: learningAssessmentUi.url,
    material_filename_visible: learningMaterialsUi.text.includes(materialPayload.original_filename),
    activity_summary_visible: learningAssessmentUi.text.includes(captureText),
    ambiguous_inbox_summary_visible: learningAssessmentUi.text.includes(ambiguousText),
    inbox_label_visible: learningAssessmentUi.text.includes('待归类学习记录'),
    evidence_label_visible: learningAssessmentUi.text.includes('最近 Evidence'),
    materials_excerpt: learningMaterialsUi.text.slice(0, 1400),
    assessment_excerpt: learningAssessmentUi.text.slice(0, 1400),
  };
  check('UI-06', 'normal Learning entry button reaches full Learning workspace with material, activity and ambiguous Inbox', observed.ui.learningWorkspace.default_landing_kept_task_first && observed.ui.learningWorkspace.material_filename_visible && observed.ui.learningWorkspace.activity_summary_visible && observed.ui.learningWorkspace.ambiguous_inbox_summary_visible && observed.ui.learningWorkspace.inbox_label_visible, JSON.stringify(observed.ui.learningWorkspace));
  await screenshot('06-learning-materials-reachable.png');
  await screenshot('06b-learning-assessment-inbox.png');

  // Task-first Research landing remains available and links to the full
  // owner-backed Research workspace.
  await navigate(`${BASE}/?classic=1&tab=research-hub`, 'document.body.dataset.appReady === "1" && !!document.querySelector("#view-research-hub.active") && !!document.querySelector(".tfl-shell")');
  await sleep(500);
  const researchLandingUi = await evaluate('({text:document.querySelector("#view-research-hub")?.innerText||"", fullButton:!!document.querySelector("#view-research-hub .tfl-full-workspace")})');
  await evaluate('document.querySelector("#view-research-hub .tfl-full-workspace").click(); true');
  await waitFor('!!document.querySelector("#view-research-hub .rs-stage")');
  await sleep(300);
  await evaluate('document.querySelector("#view-research-hub [data-rs-nav=literature]").click(); true');
  await waitFor('!!document.querySelector("#view-research-hub [data-rs-nav=literature].active") && (document.querySelector("#view-research-hub .rs-stage")?.innerText.includes("AUDIT Synthetic Memory Paper Updated Metadata") || document.querySelector("#view-research-hub .rs-stage")?.innerText.includes("AUDIT Synthetic Memory Paper"))');
  const researchLiteratureUi = await evaluate('({text:document.querySelector("#view-research-hub .rs-stage")?.innerText||"", url:location.href})');
  await waitFor('document.querySelector("#view-research-hub .rs-stage")?.innerText.includes("AUDIT claim: cue specificity changes retrieval.")');
  const researchClaimsUi = await evaluate('({text:document.querySelector("#view-research-hub .rs-stage")?.innerText||"", url:location.href})');
  observed.ui.researchWorkspace = {
    task_first_landing_kept: researchLandingUi.fullButton && researchLandingUi.text.includes('RESEARCH TASKS'),
    url: researchClaimsUi.url,
    paper_title_visible: researchLiteratureUi.text.includes('AUDIT Synthetic Memory Paper'),
    finding_visible: researchClaimsUi.text.includes('cue specificity changes retrieval'),
    claims_visible: researchClaimsUi.text.includes('AUDIT claim: cue specificity changes retrieval.'),
    literature_desk_visible: researchLiteratureUi.url.includes('view=literature')
      && researchLiteratureUi.text.includes('文献记录')
      && researchLiteratureUi.text.includes('AUDIT Synthetic Memory Paper'),
    literature_excerpt: researchLiteratureUi.text.slice(0, 1400),
    claims_excerpt: researchClaimsUi.text.slice(0, 1600),
  };
  check('UI-07', 'normal Research entry button reaches literature and Claim projections', observed.ui.researchWorkspace.task_first_landing_kept && observed.ui.researchWorkspace.paper_title_visible && observed.ui.researchWorkspace.finding_visible && observed.ui.researchWorkspace.literature_desk_visible, JSON.stringify(observed.ui.researchWorkspace));
  await screenshot('07-research-literature-reachable.png');
  await screenshot('07b-research-claims-reachable.png');

  // Cross-check that Session/Evidence are represented in the owner-backed UI,
  // not merely as raw activity text.
  observed.ui.projectDetail = {
    learning_material_filename_visible: observed.ui.learningWorkspace.material_filename_visible,
    learning_activity_text_visible: observed.ui.learningWorkspace.activity_summary_visible,
    learning_evidence_surface_visible: observed.ui.learningWorkspace.evidence_label_visible,
    research_paper_title_visible: observed.ui.researchWorkspace.paper_title_visible,
    research_claim_visible: observed.ui.researchWorkspace.claims_visible,
    ui_locations: ['full Learning workspace: materials + assessment', 'full Research workspace: literature desk + Claim–Evidence Matrix'],
  };
  check('UI-08', 'full owner workspaces show material, Activity/Evidence and literature/Claim records', observed.ui.projectDetail.learning_material_filename_visible && observed.ui.projectDetail.learning_activity_text_visible && observed.ui.projectDetail.learning_evidence_surface_visible && observed.ui.projectDetail.research_paper_title_visible && observed.ui.projectDetail.research_claim_visible, JSON.stringify(observed.ui.projectDetail));
  await screenshot('08-owner-record-trace.png');

  check('UI-09', 'browser run produced no uncaught exceptions or failed resource requests', browserExceptions.length === 0 && failedRequests.length === 0, JSON.stringify({ exceptions: browserExceptions, failedRequests }).slice(0, 1800));

  // Restart the real server on the same isolated dirs; verify persistence and integrity.
  sourceHashesBeforeRestart = hashOwnerFiles();
  await stopChild(server);
  server = spawnCairn(mainEnv);
  observed.restart = { health: await waitHealth(BASE, server) };
  const afterRestart = {
    notification: await api('GET', `/api/notifications/${encodeURIComponent(drop1.body?.notification_id || 'missing')}`),
    learning: await api('GET', `/api/learning/projects/${encodeURIComponent(p1?.id || 'missing')}`),
    activities: await api('GET', '/api/learning/activities?limit=100'),
    material: await api('GET', '/api/learning/materials?state=PENDING,CORRUPT'),
    materialsAll: await api('GET', '/api/learning/materials?limit=100'),
    research: await api('GET', `/api/research/projects/${encodeURIComponent(researchId || 'missing')}`),
    task: await api('GET', `/api/tasks/${encodeURIComponent(nativeTask.body?.id || 'missing')}`),
    inbox: await api('GET', '/api/workspace/inbox'),
    state: await api('GET', '/api/state'),
  };
  const postHashes = hashOwnerFiles();
  observed.restart.persisted = {
    notification: afterRestart.notification.status === 200,
    learning_project: afterRestart.learning.body?.data?.id === p1?.id,
    saved_activity: (afterRestart.activities.body?.data?.items || []).some((row) => row.id === saved1?.id),
    inbox_activity: (afterRestart.activities.body?.data?.items || []).some((row) => row.id === ambiguous?.id && row.classification_state === 'INBOX'),
    material: (afterRestart.materialsAll.body?.data?.items || []).some((row) => row.id === materialId),
    literature: (afterRestart.research.body?.data?.literature || []).some((row) => row.id === litId),
    claim: (afterRestart.research.body?.data?.claims || []).some((row) => row.id === claim.body?.data?.id),
    native_task: afterRestart.task.status === 200 && afterRestart.task.body?.id === nativeTask.body?.id,
    queued_intent: (afterRestart.inbox.body?.data?.intents || []).some((row) => row.intent_id === intentId),
    calendar_events: (afterRestart.state.body?.events || []).some((row) => row.title === eventTitle2),
    owner_file_hashes_stable: JSON.stringify(sourceHashesBeforeRestart) === JSON.stringify(postHashes),
  };
  check('R-01', 'all tested Owner records survive an abrupt server stop and restart', Object.values(observed.restart.persisted).every(Boolean), JSON.stringify(observed.restart.persisted));
  const reloadCalendar = await api('GET', '/api/state');
  check('R-02', 'no tested owner file was duplicated or rewritten by restart', JSON.stringify(sourceHashesBeforeRestart) === JSON.stringify(postHashes), JSON.stringify({ before: sourceHashesBeforeRestart, after: postHashes }));
  check('R-03', 'post-restart API remains available', reloadCalendar.status === 200 && afterRestart.inbox.status === 200);

  // T09: a failed cross-owner write must disclose partial success and retain the Cairn raw copy.
  await stopChild(server);
  const failureRoot = join(RUN_ROOT, 'failure-path');
  const failureCairn = join(failureRoot, 'cairn-data');
  const blockedUos = join(failureRoot, 'uos-is-a-file');
  const failureIntake = join(failureRoot, 'schedule-loop', 'intake.jsonl');
  const failureInbox = join(failureRoot, 'inbox');
  mkdirSync(failureCairn, { recursive: true });
  mkdirSync(failureInbox, { recursive: true });
  writeFileSync(blockedUos, 'AUDIT-SYNTHETIC path deliberately not a directory\n', 'utf8');
  const FAIL_PORT = PORT + 10;
  const failureEnv = {
    ...serverEnvironment({ cairnData: failureCairn, uos: blockedUos, intake: failureIntake, inbox: failureInbox }),
    PORT: String(FAIL_PORT), MOBILE_PORT: String(FAIL_PORT + 1),
  };
  const failureServer = spawnCairn(failureEnv);
  try {
    observed.failurePath = { health: await waitHealth(`http://127.0.0.1:${FAIL_PORT}`, failureServer) };
    const failedMaterial = await api('POST', '/api/learning/materials/intake', {
      ...materialPayload, original_filename: 'AUDX999_failure_probe.md',
      event_id: 'audit-failure-event-001', attachment_id: 'audit-failure-attachment-001',
      content_base64: Buffer.from('AUDIT-SYNTHETIC failed cross-owner material\n').toString('base64'),
    }, `http://127.0.0.1:${FAIL_PORT}`);
    const failedRef = failedMaterial.body?.cairn_ref;
    const failedId = String(failedRef || '').split(':').pop();
    const failedRaw = existsSync(join(failureCairn, 'learning-materials', failedId, 'manifest.json'));
    observed.failurePath.material = {
      http_status: failedMaterial.status, body: failedMaterial.body,
      cairn_raw_preserved: failedRaw,
    };
    check('T09-01', 'failed UOS link reports failure instead of success', failedMaterial.status === 502 && failedMaterial.body?.ok === false && failedMaterial.body?.code === 'UOS_LINK_FAILED' && failedMaterial.body?.retryable === true, JSON.stringify(failedMaterial.body));
    check('T09-02', 'partial cross-owner material remains retryable and its raw Cairn copy is retained', failedRaw && Boolean(failedRef), `ref=${failedRef}`);
  } finally {
    await stopChild(failureServer);
  }
} catch (error) {
  check('HARNESS', 'acceptance harness completed without an exception', false, error?.stack || String(error));
} finally {
  try { socket?.close(); } catch { /* no-op */ }
  try { await stopChild(chrome); } catch { /* no-op */ }
  try { await stopChild(server); } catch { /* no-op */ }
  try { icsFeed.close(); } catch { /* no-op */ }
}

observed.summary = {
  checks: results.length,
  passed: results.length - failed,
  failed,
  finished_at: new Date().toISOString(),
  source_snapshot_head: '2c7a22152057a9e650c73af56da20c810dfc5fb1',
  branch: 'fix/intake-integrity-ui-reachability',
  synthetic_only: true,
  real_model_calls: 0,
};
writeFileSync(join(SCREEN_DIR, 'run-result.json'), `${JSON.stringify({ observed, results }, null, 2)}\n`, 'utf8');
console.log(JSON.stringify(observed.summary));
process.exitCode = failed ? 2 : 0;
