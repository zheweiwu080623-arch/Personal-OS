// /api/workspace/* — cross-domain Experience Shell API.
// C4.1: Runtime Health aggregation from real files/process heartbeats only
// (no cold Python subprocesses on the polling path).

import { accessSync, constants as fsConstants, existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { randomUUID } from 'node:crypto';
import { dirname, join } from 'node:path';
import { scanModules } from '../modules.mjs';
import { buildResearchContext } from '../research-context-view.mjs';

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
} = {}) {
  async function handle(req, res, url) {
    const pathname = url.pathname;
    const method = req.method;
    if (pathname === '/api/workspace/health' && method === 'GET') {
      return sendJson(res, 200, {
        ok: true,
        health: buildRuntimeHealth({ dataDir, modulesDir, ...healthOptions }),
      });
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
