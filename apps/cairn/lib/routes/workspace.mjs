// /api/workspace/* — cross-domain Experience Shell API.
// C4.1: Runtime Health aggregation from real files/process heartbeats only
// (no cold Python subprocesses on the polling path).

import { accessSync, appendFileSync, constants as fsConstants, existsSync, mkdirSync, readFileSync, renameSync, statSync, writeFileSync } from 'node:fs';
import { createHash, randomUUID } from 'node:crypto';
import { dirname, join } from 'node:path';
import { scanModules } from '../modules.mjs';
import { buildResearchContext } from '../research-context-view.mjs';
import { readLearningLoopView, resolveLearningDataDir } from '../learning-loop-view.mjs';
import { runResearchAction } from './research.mjs';
import { createWorkspacePlatformRoutes } from './workspace-platform.mjs';

export const RUNTIME_HEALTH_SCHEMA = 'personal-os.runtime-health.v1';
export const RELAY_RUNTIME_SCHEMA = 'personal-os.relay-runtime.v1';
export const HEARTBEAT_FRESH_MS = 15000;
const ALLOWED_DECISIONS = new Set(['approve', 'reject', 'rollback']);

function readJson(path) {
  try {
    return JSON.parse(readFileSync(path, 'utf8'));
  } catch {
    return null;
  }
}

function mtimeMs(path) {
  try { return statSync(path).mtimeMs; } catch { return 0; }
}

export function resolveUosDataDir({ dataDir, env = process.env } = {}) {
  for (const key of ['UNIVERSITY_OS_DATA', 'UOS_DATA_DIR', 'SCHEDULE_LOOP_WRITEBACK_DIR']) {
    const value = String(env[key] || '').trim();
    if (value) return { path: value, source: `env:${key}` };
  }
  const projection = String(env.SCHEDULE_LOOP_PROJECTION_PATH || '').trim();
  if (projection) return { path: dirname(dirname(projection)), source: 'env:SCHEDULE_LOOP_PROJECTION_PATH' };
  return {
    path: join(String(dataDir || ''), '..', '..', '..', 'systems', 'university-os', 'personal'),
    source: 'default',
  };
}

export function buildRuntimeHealth({
  dataDir = '',
  modulesDir = '',
  env = process.env,
  now = () => Date.now(),
  pid = typeof process !== 'undefined' ? process.pid : 0,
  startedAt = null,
} = {}) {
  const generatedAt = new Date(now()).toISOString();
  const deps = [];
  const add = (id, label, status, detail, source = 'file', latencyMs = 0) => {
    deps.push({ id, label, status, detail, source, checked_at: generatedAt, latency_ms: latencyMs });
  };

  add('cairn', 'Cairn', 'ok', `HTTP route reachable${pid ? ` · pid ${pid}` : ''}${startedAt ? ` · started ${startedAt}` : ''}`, 'http', 0);

  const uos = resolveUosDataDir({ dataDir, env });
  let uosExists = false;
  try {
    if (existsSync(uos.path)) {
      accessSync(uos.path, fsConstants.R_OK);
      uosExists = true;
    }
  } catch { uosExists = false; }
  add('uos_data', 'UOS 数据目录', uosExists ? 'ok' : 'unavailable',
    uosExists ? `configured (${uos.source}) · exists · readable` : `未配置或不可读 (${uos.source})`, uos.source);

  const projectionPath = String(env.SCHEDULE_LOOP_PROJECTION_PATH || join(uos.path, 'schedule_loop', 'proposal_view.json'));
  const scheduleDir = dirname(projectionPath);
  const heartbeatPath = String(env.SCHEDULE_LOOP_RELAY_RUNTIME_PATH || join(scheduleDir, 'relay_runtime.json'));
  const heartbeat = readJson(heartbeatPath);
  if (!heartbeat || typeof heartbeat !== 'object') {
    add('agent_relay', 'Agent Relay', 'unavailable', 'relay heartbeat missing', 'heartbeat');
  } else {
    const stamp = Date.parse(heartbeat.last_heartbeat_at || '');
    const age = Number.isFinite(stamp) ? Math.max(0, now() - stamp) : null;
    if (age == null) add('agent_relay', 'Agent Relay', 'unavailable', 'heartbeat timestamp invalid', 'heartbeat');
    else if (age <= HEARTBEAT_FRESH_MS) add('agent_relay', 'Agent Relay', 'ok', `pid ${heartbeat.pid ?? '?'} · ${heartbeat.mode || 'offline'} · ${Math.round(age / 1000)}s ago`, 'heartbeat');
    else add('agent_relay', 'Agent Relay', 'stale', `heartbeat stale ${Math.round(age / 1000)}s (pid ${heartbeat.pid ?? '?'})`, 'heartbeat');
  }

  let uosConfig = null;
  const uosConfigPath = join(String(dataDir || ''), 'capabilities', '_uos.json');
  if (existsSync(uosConfigPath)) uosConfig = readJson(uosConfigPath);
  const bridgePython = env.UOS_PYTHON || uosConfig?.python || '';
  const bridgeRunPy = env.UOS_RUN_PY || uosConfig?.run_py || '';
  // Use the same precedence as the rest of the workspace health view.  Mixing
  // UNIVERSITY_OS_DATA (relay) and UOS_DATA_DIR (bridge) here can report a
  // healthy bridge against a different directory than the visible ledger.
  const bridgeData = uos.path || uosConfig?.data_dir || '';
  const bridgeMissing = [];
  if (!bridgePython) bridgeMissing.push('python');
  if (!bridgeRunPy) bridgeMissing.push('run_py');
  else if (!existsSync(bridgeRunPy)) bridgeMissing.push('run_py_missing');
  if (!bridgeData) bridgeMissing.push('data_dir');
  else if (!existsSync(bridgeData)) bridgeMissing.push('data_dir_missing');
  add('uos_bridge', 'UOS Bridge', bridgeMissing.length ? 'unavailable' : 'ok',
    bridgeMissing.length ? `missing: ${bridgeMissing.join(', ')}` : 'configured (no cold probe in health poll)', 'env/config');

  const intake = String(env.SCHEDULE_LOOP_INTAKE_PATH || join(dataDir, 'schedule-loop', 'intake.jsonl'));
  const bridgeCandidates = [
    env.SCHEDULE_LOOP_BRIDGE_STATE,
    join(dirname(intake), 'bridge-state.json'),
    join(dataDir, 'schedule-loop', 'bridge-state.json'),
  ].filter(Boolean);
  const bridgeStatePath = bridgeCandidates.find((path) => existsSync(path)) || bridgeCandidates[0];
  const bridgeState = readJson(bridgeStatePath);
  if (!bridgeState) add('cairn_bridge', 'Cairn Bridge', 'degraded', 'bridge state missing', 'file');
  else if (bridgeState.enabled) add('cairn_bridge', 'Cairn Bridge', 'ok', `enabled · pushed ${bridgeState.pushed_count || 0}`, 'file');
  else add('cairn_bridge', 'Cairn Bridge', 'degraded', 'bridge disabled', 'file');

  const projection = readJson(projectionPath);
  if (!projection || typeof projection !== 'object') {
    add('schedule_loop_ledger', 'Schedule Loop 投影', 'unavailable', 'proposal projection missing', 'file');
  } else {
    const ageMs = now() - mtimeMs(projectionPath);
    add('schedule_loop_ledger', 'Schedule Loop 投影', 'ok', `revision ${projection.revision ?? '?'} · age ${Math.max(0, Math.round(ageMs / 1000))}s`, 'file');
  }

  const configPath = String(env.COLLAB_CONFIG_PATH || join(dataDir, 'collab-config.json'));
  const config = readJson(configPath);
  if (!config) add('collab_config', '协作配置', 'degraded', 'config missing or invalid (defaults in use)', 'file');
  else add('collab_config', '协作配置', 'ok', `backend ${config.backend || 'local'} · triggers ${config.triggers?.enabled === false ? 'off' : 'on'}`, 'file');

  const triggerState = readJson(String(env.SCHEDULE_LOOP_TRIGGER_STATE_PATH || join(scheduleDir, 'trigger_state.json')));
  if (config) {
    const ev = config.triggers?.event || {};
    const enabledCount = Object.values(ev).filter((value) => value === true).length
      + (ev.canvas_ddl === null ? 1 : 0)
      + Object.values(config.triggers?.schedule || {}).filter((rule) => rule && rule.enabled === true).length;
    add('triggers', '自驱触发器', 'ok', `configured rules ${enabledCount}${triggerState ? ' · state present' : ' · idle'}`, 'file');
  } else {
    add('triggers', '自驱触发器', 'degraded', 'config unavailable (defaults applied by runner)', 'file');
  }

  const root = modulesDir || join(String(dataDir || ''), '..', 'modules');
  let modules = [];
  try { modules = scanModules(root); } catch { modules = []; }
  const broken = modules.filter((mod) => mod.error);
  add('module_registry', '模块注册表', broken.length ? 'degraded' : (modules.length ? 'ok' : 'unavailable'),
    modules.length ? `${modules.length} modules${broken.length ? ` · broken ${broken.length}` : ''}` : 'no modules discovered', 'filesystem');

  const overall = deps.some((dep) => dep.status === 'unavailable') ? 'unavailable'
    : deps.some((dep) => dep.status !== 'ok') ? 'degraded' : 'ok';
  return { schema: RUNTIME_HEALTH_SCHEMA, generated_at: generatedAt, overall, dependencies: deps };
}

export function createWorkspaceRoutes({
  sendJson,
  sendError,
  readBody = async () => ({}),
  dataDir = '',
  modulesDir = '',
  healthOptions = {},
  researchAction = runResearchAction,
} = {}) {
  const platformRoutes = createWorkspacePlatformRoutes({
    sendJson,
    sendError,
    readBody,
    dataDir,
    env: healthOptions.env || process.env,
    now: healthOptions.now || (() => Date.now()),
  });
  async function handle(req, res, url) {
    const pathname = url.pathname;
    const method = req.method;
    if (await platformRoutes.handle(req, res, url)) return;
    if (pathname === '/api/workspace/health' && method === 'GET') {
      return sendJson(res, 200, {
        ok: true,
        health: buildRuntimeHealth({ dataDir, modulesDir, ...healthOptions }),
      });
    }
    if (pathname === '/api/workspace/learning-loop' && method === 'GET') {
      const projectId = String(url.searchParams.get('project_id') || '').trim();
      if (projectId && !/^[A-Za-z0-9_-]{2,100}$/.test(projectId)) {
        return sendError(res, 400, 'invalid project_id');
      }
      return sendJson(res, 200, {
        ok: true,
        data: readLearningLoopView({
          dataDir,
          projectId,
          env: healthOptions.env || process.env,
        }),
      });
    }
    if (pathname === '/api/workspace/learning-loop/goals' && method === 'POST') {
      const body = await readBody(req);
      const goal = String(body?.goal || body?.objective || body?.text || '').trim();
      if (!goal || goal.length > 2000) {
        return sendError(res, 400, 'goal is required and must be at most 2000 characters');
      }
      const projectId = String(body?.project_id || '').trim();
      if (projectId && !/^[A-Za-z0-9_-]{2,100}$/.test(projectId)) {
        return sendError(res, 400, 'invalid project_id');
      }
      const deadline = String(body?.deadline || body?.due_at || '').trim();
      if (deadline && Number.isNaN(Date.parse(deadline))) {
        return sendError(res, 400, 'deadline must be an ISO timestamp');
      }
      const estimated = body?.estimated_minutes === undefined || body?.estimated_minutes === ''
        ? null
        : Number(body.estimated_minutes);
      if (estimated !== null && (!Number.isFinite(estimated) || estimated < 5 || estimated > 480)) {
        return sendError(res, 400, 'estimated_minutes must be between 5 and 480');
      }
      const courseRef = String(body?.course_ref || body?.course_code || '').trim().slice(0, 100);
      const title = String(body?.title || goal.split(/\r?\n/)[0] || '学习任务').trim().slice(0, 240);
      const priority = ['LOW', 'MEDIUM', 'HIGH'].includes(String(body?.priority || '').toUpperCase())
        ? String(body.priority).toUpperCase()
        : 'MEDIUM';
      const explicitKey = String(body?.idempotency_key || '').trim();
      const fingerprint = createHash('sha256').update(JSON.stringify({
        goal, projectId, courseRef, deadline, title, estimated, priority,
        ...(explicitKey ? { explicitKey } : {}),
      }), 'utf8').digest('hex').slice(0, 24);
      const idempotencyKey = `lg_${fingerprint}`;
      const env = healthOptions.env || process.env;
      const intakePath = String(env.SCHEDULE_LOOP_INTAKE_PATH || join(dataDir, 'schedule-loop', 'intake.jsonl'));
      const line = {
        schema: 'personal-os.schedule-loop.intake.v1',
        id: idempotencyKey,
        ts: new Date().toISOString(),
        source: 'cairn:manual-learning-goal',
        task_type: 'learning',
        text: goal,
        payload: {
          goal,
          title,
          project_id: projectId || undefined,
          course_ref: courseRef || undefined,
          deadline: deadline || undefined,
          estimated_minutes: estimated === null ? undefined : estimated,
          priority,
        },
      };
      try {
        mkdirSync(dirname(intakePath), { recursive: true });
        appendFileSync(intakePath, `${JSON.stringify(line)}\n`, 'utf8');
      } catch {
        return sendError(res, 503, 'learning intake is unavailable');
      }
      return sendJson(res, 200, {
        ok: true,
        data: { run_id: idempotencyKey, idempotency_key: idempotencyKey, task_type: 'learning' },
      });
    }
    const learningAccept = pathname.match(/^\/api\/workspace\/learning-loop\/receipts\/([^/]+)\/accept$/);
    if (learningAccept && method === 'POST') {
      let receiptId = '';
      try { receiptId = decodeURIComponent(learningAccept[1]); } catch { receiptId = ''; }
      if (!/^rcpt_learning_[a-f0-9]{16}$/.test(receiptId)) {
        return sendError(res, 400, 'invalid learning receipt id');
      }
      const env = healthOptions.env || process.env;
      const root = resolveLearningDataDir({ dataDir, env });
      const receiptPath = join(root, 'learning_loop', 'receipts', `${receiptId}.json`);
      let receipt = null;
      try { receipt = JSON.parse(readFileSync(receiptPath, 'utf8')); } catch { receipt = null; }
      if (!receipt || typeof receipt !== 'object') {
        return sendError(res, 404, 'learning receipt not found');
      }
      if (receipt.stale === true || receipt.execution_status !== 'Succeeded') {
        return sendError(res, 409, 'stale or failed receipt cannot be accepted');
      }
      receipt.accepted_status = 'Accepted';
      receipt.accepted_at = new Date().toISOString();
      receipt.accepted_by = 'user';
      try {
        const tmp = `${receiptPath}.tmp`;
        writeFileSync(tmp, `${JSON.stringify(receipt, null, 2)}\n`, 'utf8');
        renameSync(tmp, receiptPath);
      } catch {
        return sendError(res, 503, 'learning receipt is not writable');
      }
      return sendJson(res, 200, { ok: true, data: receipt });
    }
    if (pathname === '/api/workspace/research-context' && method === 'GET') {
      const context = buildResearchContext({
        dataDir,
        projectId: url.searchParams.get('project_id') || '',
        env: healthOptions.env || process.env,
      });
      if (!context) return sendError(res, 400, 'valid project_id is required');
      return sendJson(res, 200, { ok: true, data: context });
    }
    if (pathname === '/api/workspace/research-decisions/propose' && method === 'POST') {
      const body = await readBody(req);
      const projectId = String(body?.project_id || '').trim();
      if (!/^[A-Za-z0-9_-]{3,100}$/.test(projectId)) {
        return sendError(res, 400, 'valid project_id is required');
      }
      const boundTaskId = String(body?.task_id || '').trim();
      if (boundTaskId && !/^task_[A-Za-z0-9_]{6,96}$/.test(boundTaskId)) {
        return sendError(res, 400, 'invalid bound task_id');
      }
      const kind = String(body?.kind || 'decision').trim().toLowerCase();
      if (!['decision', 'memo'].includes(kind)) {
        return sendError(res, 400, 'kind must be decision or memo');
      }
      const runIds = [...new Set((Array.isArray(body?.evidence_run_ids) ? body.evidence_run_ids : [])
        .map((value) => String(value || '').trim()).filter(Boolean))];
      if (!runIds.length || runIds.length > 10 || runIds.some((id) => !/^rrun_[A-Za-z0-9_]+$/.test(id))) {
        return sendError(res, 400, '1-10 valid University OS run ids are required');
      }
      const reason = String(body?.reason || '').trim();
      if (!reason || reason.length > 4000) {
        return sendError(res, 400, 'a bounded human rationale is required');
      }
      let loaded;
      try {
        loaded = await researchAction(
          'get_research_project',
          { project_id: projectId },
          { dataDir },
        );
      } catch {
        loaded = { ok: false, code: 'UNAVAILABLE' };
      }
      if (!loaded?.ok) {
        return sendJson(res, 503, {
          ok: false,
          error: 'University OS research context is unavailable; no proposal was queued',
        });
      }
      const detail = loaded.data && typeof loaded.data === 'object' ? loaded.data : {};
      const projectRuns = Array.isArray(detail.runs) ? detail.runs : [];
      const selectedRuns = runIds.map((id) => projectRuns.find((run) => run?.id === id));
      if (selectedRuns.some((run) => !run)) {
        return sendJson(res, 409, {
          ok: false,
          error: 'one or more evidence runs do not belong to this Research project',
        });
      }
      const invalidRun = selectedRuns.find((run) => !['COMPLETED', 'REPRODUCED'].includes(String(run?.status || '').toUpperCase()));
      if (invalidRun) {
        return sendJson(res, 409, {
          ok: false,
          error: `run ${invalidRun.id || 'unknown'} is not completed/reproduced evidence`,
        });
      }
      const isTestOnly = (run) => (
        String(run?.fixture_mode || run?.configuration?.fixture_mode || '').toUpperCase()
          === 'TEST_ONLY_SYNTHETIC_FIXTURE'
      );
      const hasTestOnly = selectedRuns.some(isTestOnly);
      const hasReal = selectedRuns.some((run) => !isTestOnly(run));
      const evidenceScope = hasTestOnly && hasReal
        ? 'MIXED_TEST_ONLY_AND_REAL_HUMAN_REVIEW'
        : hasTestOnly
          ? 'TEST_ONLY_SYNTHETIC_FIXTURE'
          : 'REAL_RESEARCH_RUN';
      const evidenceRefs = selectedRuns.map((run) => ({
        kind: 'research_run',
        run_id: run.id,
        job_id: run.configuration?.job_id || null,
        label: String(run.label || run.configuration?.label || run.id).slice(0, 120),
        status: run.status || '',
        result_status: run.result_status || '',
        fixture_mode: isTestOnly(run) ? 'TEST_ONLY_SYNTHETIC_FIXTURE' : 'REAL_RESEARCH_RUN',
        created_at: run.created_at || '',
      }));
      const title = String(body?.title || (kind === 'memo' ? 'Research Memo' : 'Research decision')).trim().slice(0, 240)
        || (kind === 'memo' ? 'Research Memo' : 'Research decision');
      const memoType = String(body?.memo_type || 'RESEARCH_DECISION_BRIEF').trim().toUpperCase();
      if (kind === 'memo' && ![
        'RESEARCH_EXPLORATION', 'LITERATURE_REVIEW', 'EXPERIMENT_PROTOCOL',
        'EXPERIMENT_REPORT', 'RESEARCH_PROGRESS', 'RESEARCH_DECISION_BRIEF',
      ].includes(memoType)) {
        return sendError(res, 400, 'invalid memo_type');
      }
      const decision = String(body?.decision || 'ACCEPTED').trim().toUpperCase();
      if (kind === 'decision' && !['ACCEPTED', 'REJECTED', 'SUPERSEDED'].includes(decision)) {
        return sendError(res, 400, 'invalid decision outcome');
      }
      const explicitKey = String(body?.idempotency_key || '').trim();
      const fingerprint = createHash('sha256').update(JSON.stringify({
        projectId, kind, runIds, reason, title, memoType, decision, boundTaskId,
        ...(explicitKey ? { explicitKey } : {}),
      }), 'utf8').digest('hex').slice(0, 24);
      const idempotencyKey = `rd_${fingerprint}`;
      const env = healthOptions.env || process.env;
      const intakePath = String(env.SCHEDULE_LOOP_INTAKE_PATH || join(dataDir, 'schedule-loop', 'intake.jsonl'));
      const line = {
        schema: 'personal-os.schedule-loop.intake.v1',
        id: idempotencyKey,
        ts: new Date().toISOString(),
        source: 'cairn:workspace',
        task_type: 'research_decision',
        text: `${title}: ${reason}`.slice(0, 2000),
        payload: {
          kind,
          project_id: projectId,
          ...(boundTaskId ? { task_id: boundTaskId } : {}),
          evidence_run_ids: runIds,
          evidence_refs: evidenceRefs,
          evidence_scope: evidenceScope,
          reason,
          title,
          target_type: 'RESEARCH_DECISION',
          target_id: String(body?.target_id || projectId),
          decision,
          memo_type: memoType,
          decision_brief: body?.decision_brief && typeof body.decision_brief === 'object'
            ? body.decision_brief
            : { recommendation: reason },
        },
      };
      try {
        mkdirSync(dirname(intakePath), { recursive: true });
        appendFileSync(intakePath, `${JSON.stringify(line)}\n`, 'utf8');
      } catch {
        return sendError(res, 503, 'research intake is unavailable');
      }
      return sendJson(res, 200, {
        ok: true,
        data: {
          run_id: idempotencyKey,
          idempotency_key: idempotencyKey,
          task_type: 'research_decision',
          evidence_scope: evidenceScope,
        },
      });
    }
    const proposalDecision = pathname.match(/^\/api\/workspace\/proposals\/([^/]+)\/decision$/);
    if (proposalDecision && method === 'POST') {
      let changesetId = '';
      try { changesetId = decodeURIComponent(proposalDecision[1]); } catch { changesetId = ''; }
      const body = await readBody(req);
      const decision = String(body?.decision || '').trim();
      if (!ALLOWED_DECISIONS.has(decision)) {
        return sendError(res, 400, 'decision must be approve | reject | rollback');
      }
      const snapshotId = String(body?.snapshot_id || '').trim();
      if (!changesetId && decision !== 'rollback') {
        return sendError(res, 400, 'changeset_id is required');
      }
      if (decision === 'rollback' && !snapshotId) {
        return sendError(res, 400, 'snapshot_id is required');
      }
      const bodyChangeset = String(body?.changeset_id || '').trim();
      if (bodyChangeset && bodyChangeset !== changesetId) {
        return sendError(res, 400, 'changeset_id does not match proposal route');
      }
      const env = healthOptions.env || process.env;
      const inbox = String(env.SCHEDULE_LOOP_INBOX_DIR || join(dataDir, 'schedule-loop-inbox'));
      const decisionId = `decision-${Date.now()}-${randomUUID()}`;
      const payload = {
        schema: 'personal-os.schedule-loop.decision.v1',
        ts: new Date().toISOString(),
        decision,
        changeset_id: changesetId || null,
        snapshot_id: snapshotId || null,
        note: String(body?.note || '').slice(0, 500),
        edited_diff: body?.edited_diff || null,
      };
      try {
        mkdirSync(inbox, { recursive: true });
        writeFileSync(join(inbox, `${decisionId}.json`), `${JSON.stringify(payload, null, 2)}\n`, 'utf8');
      } catch {
        return sendError(res, 503, 'decision inbox unavailable');
      }
      return sendJson(res, 200, { ok: true, decision_id: decisionId, queued: true });
    }
    return sendError(res, 404, 'workspace route not found');
  }
  return { handle, buildHealth: () => buildRuntimeHealth({ dataDir, modulesDir, ...healthOptions }) };
}
