// routes/collab-config.mjs —— 协作配置中心（配置在 Cairn 里直接读写）。
//
//   GET  /api/collab-config  → 当前配置（合并默认值）
//   POST /api/collab-config  → 白名单校验后原子写 data/collab-config.json
//
// 纪律：
//   1) 落盘到 <数据目录>/collab-config.json（data/ 已被 .gitignore 排除）；
//   2) 只接受白名单字段，未知键一律丢弃；API Key 只引用槽位名，不存明文；
//   3) Agent Relay 侧按 mtime 热读取，无需重启服务。

import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { execFile } from 'node:child_process';

const CONFIG_SCHEMA = 'personal-os.collab-config.v1';
const ALLOWED_BACKENDS = ['local', 'agno', 'langgraph'];
const ALLOWED_ROLES = ['ingest', 'planner', 'critic', 'researcher'];
const HHMM_RE = /^([01]\d|2[0-3]):[0-5]\d$/;
const TZ_RE = /^[+-](?:0\d|1\d|2[0-3]):[0-5]\d$/;

const DEFAULT_CONFIG = {
  schema: CONFIG_SCHEMA,
  backend: 'local',
  roles: { ingest: 'deepseek', planner: 'deepseek', critic: 'deepseek', researcher: 'deepseek' },
  handlers: { schedule: true, research: true, learning: true },
  policy: { auto_apply_risk: 'LOW', buffer_minutes: 180 },
  role_prompts: { ingest: '', planner: '', critic: '', researcher: '' },
  key_slots: { deepseek: 'SCHEDULE_LOOP_LLM_CMD' },
  triggers: {
    enabled: true,
    event: {
      canvas_ddl: null, research_topic_created: false, literature_imported: false,
      learning_canvas_change: false, learning_material_changed: false,
    },
    schedule: {
      schedule_patrol: { enabled: false, times: ['08:00', '20:00'], horizon_hours: 48 },
      literature_triage: { enabled: false, interval_hours: 24, batch_limit: 10 },
    },
    limits: { max_proposals_per_day: 10, max_runs_per_tick: 5 },
    timezone: '+08:00',
  },
  providers: {
    deepseek: { type: 'deepseek' },
    openai: { type: 'openai-compatible', enabled: false },
    gemini: { type: 'openai-compatible', enabled: false },
    claude: { type: 'openai-compatible', enabled: false },
  },
};

function boolOr(value, fallback) {
  return typeof value === 'boolean' ? value : fallback;
}

function intClamp(value, fallback, min, max) {
  const number = Number(value);
  if (!Number.isFinite(number)) return fallback;
  return Math.max(min, Math.min(max, Math.floor(number)));
}

function sanitizeTriggers(raw) {
  const base = JSON.parse(JSON.stringify(DEFAULT_CONFIG.triggers));
  if (!raw || typeof raw !== 'object') return base;
  base.enabled = boolOr(raw.enabled, base.enabled);
  const event = raw.event && typeof raw.event === 'object' ? raw.event : {};
  if ('canvas_ddl' in event && (event.canvas_ddl === null || typeof event.canvas_ddl === 'boolean')) {
    base.event.canvas_ddl = event.canvas_ddl;
  }
  base.event.research_topic_created = boolOr(event.research_topic_created, base.event.research_topic_created);
  base.event.literature_imported = boolOr(event.literature_imported, base.event.literature_imported);
  base.event.learning_canvas_change = boolOr(event.learning_canvas_change, base.event.learning_canvas_change);
  base.event.learning_material_changed = boolOr(event.learning_material_changed, base.event.learning_material_changed);
  const schedule = raw.schedule && typeof raw.schedule === 'object' ? raw.schedule : {};
  const patrol = schedule.schedule_patrol && typeof schedule.schedule_patrol === 'object' ? schedule.schedule_patrol : {};
  base.schedule.schedule_patrol.enabled = boolOr(patrol.enabled, base.schedule.schedule_patrol.enabled);
  if (Array.isArray(patrol.times)) {
    const times = [];
    for (const item of patrol.times) {
      const text = String(item).trim();
      if (HHMM_RE.test(text) && !times.includes(text)) times.push(text);
      if (times.length >= 4) break;
    }
    if (times.length) base.schedule.schedule_patrol.times = times;
  }
  if ('horizon_hours' in patrol) base.schedule.schedule_patrol.horizon_hours = intClamp(patrol.horizon_hours, 48, 6, 168);
  const triage = schedule.literature_triage && typeof schedule.literature_triage === 'object' ? schedule.literature_triage : {};
  base.schedule.literature_triage.enabled = boolOr(triage.enabled, base.schedule.literature_triage.enabled);
  if ('interval_hours' in triage) base.schedule.literature_triage.interval_hours = intClamp(triage.interval_hours, 24, 1, 168);
  if ('batch_limit' in triage) base.schedule.literature_triage.batch_limit = intClamp(triage.batch_limit, 10, 1, 20);
  const limits = raw.limits && typeof raw.limits === 'object' ? raw.limits : {};
  if ('max_proposals_per_day' in limits) base.limits.max_proposals_per_day = intClamp(limits.max_proposals_per_day, 10, 0, 50);
  if ('max_runs_per_tick' in limits) base.limits.max_runs_per_tick = intClamp(limits.max_runs_per_tick, 5, 1, 5);
  if (typeof raw.timezone === 'string' && TZ_RE.test(raw.timezone.trim())) base.timezone = raw.timezone.trim();
  return base;
}

function sanitize(raw) {
  const merged = JSON.parse(JSON.stringify(DEFAULT_CONFIG));
  if (!raw || typeof raw !== 'object') return merged;
  if (ALLOWED_BACKENDS.includes(String(raw.backend))) merged.backend = String(raw.backend);
  for (const role of ALLOWED_ROLES) {
    if (raw.roles && typeof raw.roles[role] === 'string') merged.roles[role] = raw.roles[role];
    if (raw.role_prompts && typeof raw.role_prompts[role] === 'string') {
      merged.role_prompts[role] = String(raw.role_prompts[role]).slice(0, 8000);
    }
  }
  if (raw.handlers && typeof raw.handlers === 'object') {
    for (const [key, value] of Object.entries(raw.handlers)) {
      if (typeof value === 'boolean') merged.handlers[key] = value;
    }
  }
  if (raw.policy && typeof raw.policy === 'object') {
    if (['LOW', 'MEDIUM', 'HIGH'].includes(String(raw.policy.auto_apply_risk))) {
      merged.policy.auto_apply_risk = String(raw.policy.auto_apply_risk);
    }
    const minutes = Number(raw.policy.buffer_minutes);
    if (Number.isFinite(minutes) && minutes >= 0) merged.policy.buffer_minutes = Math.floor(minutes);
  }
  if (raw.triggers !== undefined) merged.triggers = sanitizeTriggers(raw.triggers);
  return merged;
}

export function createCollabConfigRoutes({ sendJson, sendError, readBody, dataDir }) {
  function configPath() {
    return process.env.COLLAB_CONFIG_PATH || join(dataDir, 'collab-config.json');
  }

  function readConfig() {
    try {
      return sanitize(JSON.parse(readFileSync(configPath(), 'utf8')));
    } catch {
      return JSON.parse(JSON.stringify(DEFAULT_CONFIG));
    }
  }

  async function writeConfig(req, res) {
    const body = await readBody(req);
    const next = sanitize(body);
    const path = configPath();
    mkdirSync(join(path, '..'), { recursive: true });
    const tmp = `${path}.tmp`;
    writeFileSync(tmp, `${JSON.stringify(next, null, 2)}\n`, 'utf8');
    renameSync(tmp, path);
    return sendJson(res, 200, { ok: true, config: next });
  }

  function testConfig(res) {
    const script = resolveTestScript();
    const py = process.env.SCHEDULE_LOOP_PYTHON || 'python';
    execFile(py, ['-X', 'utf8', script, configPath()], { timeout: 90000, windowsHide: true }, (error, stdout) => {
      if (error) {
        return sendJson(res, 200, { ok: false, error: String((error && error.message) || error).slice(0, 240) });
      }
      try {
        return sendJson(res, 200, JSON.parse(String(stdout || '{}')));
      } catch {
        return sendJson(res, 200, { ok: false, error: 'invalid probe output' });
      }
    });
    return undefined;
  }

  function resolveTestScript() {
    const candidates = [];
    if (process.env.COLLAB_CONFIG_TEST_SCRIPT) candidates.push(process.env.COLLAB_CONFIG_TEST_SCRIPT);
    if (process.env.SCHEDULE_LOOP_INTAKE_PATH) {
      candidates.push(join(dirname(process.env.SCHEDULE_LOOP_INTAKE_PATH), '..', '..', '..', '..', 'scripts', 'test-collab-config.py'));
    }
    if (process.env.SCHEDULE_LOOP_PROJECTION_PATH) {
      candidates.push(join(dirname(process.env.SCHEDULE_LOOP_PROJECTION_PATH), '..', '..', '..', '..', 'scripts', 'test-collab-config.py'));
    }
    candidates.push(join(dirname(configPath()), '..', '..', '..', 'scripts', 'test-collab-config.py'));
    candidates.push(join(dataDir, '..', '..', '..', 'scripts', 'test-collab-config.py'));
    for (const candidate of candidates) {
      if (existsSync(candidate)) return candidate;
    }
    return candidates[0];
  }

  return {
    handle(req, res, url) {
      if (url.pathname === '/api/collab-config' && req.method === 'GET') {
        return sendJson(res, 200, { ok: true, config: readConfig() });
      }
      if (url.pathname === '/api/collab-config' && req.method === 'POST') {
        return writeConfig(req, res);
      }
      if (url.pathname === '/api/collab-config/test' && req.method === 'POST') {
        return testConfig(res);
      }
      return sendError(res, 404, 'collab-config route not found');
    },
  };
}
