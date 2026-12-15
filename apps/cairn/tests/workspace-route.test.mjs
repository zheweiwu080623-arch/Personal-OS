import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';

import {
  HEARTBEAT_FRESH_MS,
  buildRuntimeHealth,
  createWorkspaceRoutes,
  resolveUosDataDir,
} from '../lib/routes/workspace.mjs';

const NOW = Date.parse('2026-12-16T02:00:00+08:00');

function fixture() {
  const root = mkdtempSync(join(tmpdir(), 'cairn-workspace-route-'));
  const dataDir = join(root, 'cairn-data');
  const uosDir = join(root, 'uos-data');
  const modulesDir = join(root, 'modules');
  const scheduleDir = join(uosDir, 'schedule_loop');
  mkdirSync(join(dataDir, 'capabilities'), { recursive: true });
  mkdirSync(join(dataDir, 'schedule-loop'), { recursive: true });
  mkdirSync(scheduleDir, { recursive: true });
  mkdirSync(join(modulesDir, 'demo'), { recursive: true });
  writeFileSync(join(modulesDir, 'demo', 'module.json'), JSON.stringify({
    schema: 'module.v1', id: 'demo', name: 'Demo', version: '0.1.0',
    kind: 'view', entry: { view: 'view.js' },
  }));
  writeFileSync(join(modulesDir, 'demo', 'view.js'), 'export function mount() {}\n');
  writeFileSync(join(scheduleDir, 'proposal_view.json'), JSON.stringify({ revision: 4, tasks: [] }));
  writeFileSync(join(scheduleDir, 'relay_runtime.json'), JSON.stringify({
    schema: 'personal-os.relay-runtime.v1',
    pid: 1234,
    mode: 'offline',
    last_heartbeat_at: new Date(NOW - 3000).toISOString(),
    ledger_revision: 4,
  }));
  writeFileSync(join(scheduleDir, 'trigger_state.json'), JSON.stringify({ version: 1 }));
  writeFileSync(join(dataDir, 'schedule-loop', 'bridge-state.json'), JSON.stringify({
    enabled: true, pushed_count: 3,
  }));
  writeFileSync(join(dataDir, 'collab-config.json'), JSON.stringify({
    backend: 'local', triggers: { enabled: true, event: { canvas_ddl: null } },
  }));
  const runPy = join(root, 'run.py');
  writeFileSync(runPy, '# test bridge target\n');
  const env = {
    UOS_DATA_DIR: uosDir,
    UOS_PYTHON: 'python',
    UOS_RUN_PY: runPy,
    SCHEDULE_LOOP_PROJECTION_PATH: join(scheduleDir, 'proposal_view.json'),
    SCHEDULE_LOOP_INTAKE_PATH: join(dataDir, 'schedule-loop', 'intake.jsonl'),
  };
  return { root, dataDir, uosDir, modulesDir, scheduleDir, env };
}

test('resolveUosDataDir follows the explicit runtime precedence', () => {
  assert.equal(resolveUosDataDir({ dataDir: 'C:/cairn/data', env: {
    UNIVERSITY_OS_DATA: 'C:/uos-a', UOS_DATA_DIR: 'C:/uos-b',
  } }).source, 'env:UNIVERSITY_OS_DATA');
  assert.equal(resolveUosDataDir({ dataDir: 'C:/cairn/data', env: {
    UOS_DATA_DIR: 'C:/uos-b', SCHEDULE_LOOP_WRITEBACK_DIR: 'C:/uos-c',
  } }).source, 'env:UOS_DATA_DIR');
  assert.equal(resolveUosDataDir({ dataDir: 'C:/cairn/data', env: {
    SCHEDULE_LOOP_WRITEBACK_DIR: 'C:/uos-c',
  } }).path.replaceAll('\\', '/'), 'C:/uos-c');
});

test('runtime health aggregates fresh file-only dependencies without leaking paths', () => {
  const f = fixture();
  try {
    const health = buildRuntimeHealth({
      dataDir: f.dataDir,
      modulesDir: f.modulesDir,
      env: f.env,
      now: () => NOW,
      pid: 999,
      startedAt: '2026-12-16T01:55:00+08:00',
    });
    assert.equal(health.schema, 'personal-os.runtime-health.v1');
    assert.equal(health.overall, 'ok');
    const ids = health.dependencies.map((item) => item.id);
    assert.deepEqual(ids, [
      'cairn', 'uos_data', 'agent_relay', 'uos_bridge', 'cairn_bridge',
      'schedule_loop_ledger', 'collab_config', 'triggers', 'module_registry',
    ]);
    assert.equal(health.dependencies.find((item) => item.id === 'agent_relay').status, 'ok');
    assert.equal(health.dependencies.find((item) => item.id === 'module_registry').status, 'ok');
    assert.equal(health.dependencies.find((item) => item.id === 'cairn_bridge').status, 'ok');
    assert.equal(JSON.stringify(health).includes(f.root.replaceAll('\\', '/')), false);
    assert.equal(JSON.stringify(health).includes(f.root), false);
  } finally {
    rmSync(f.root, { recursive: true, force: true });
  }
});

test('runtime health makes missing and stale dependencies explicit', () => {
  const f = fixture();
  try {
    const old = NOW + HEARTBEAT_FRESH_MS + 1000;
    const health = buildRuntimeHealth({
      dataDir: f.dataDir,
      modulesDir: join(f.root, 'missing-modules'),
      env: {
        ...f.env,
        UNIVERSITY_OS_DATA: join(f.root, 'missing-uos'),
      },
      now: () => old,
    });
    assert.equal(health.overall, 'unavailable');
    const byId = Object.fromEntries(health.dependencies.map((item) => [item.id, item]));
    assert.equal(byId.uos_data.status, 'unavailable');
    assert.equal(byId.uos_bridge.status, 'unavailable');
    assert.equal(byId.module_registry.status, 'unavailable');
    assert.equal(byId.agent_relay.status, 'stale');
  } finally {
    rmSync(f.root, { recursive: true, force: true });
  }
});

test('workspace health route returns the frozen runtime-health envelope', async () => {
  const f = fixture();
  try {
    const responses = [];
    const routes = createWorkspaceRoutes({
      sendJson: (_res, status, body) => { responses.push({ status, body }); return body; },
      sendError: (_res, status, message) => { responses.push({ status, message }); },
      dataDir: f.dataDir,
      modulesDir: f.modulesDir,
      healthOptions: { env: f.env, now: () => NOW, pid: 999 },
    });
    const body = await routes.handle(
      { method: 'GET' },
      {},
      { pathname: '/api/workspace/health', searchParams: new URLSearchParams() },
    );
    assert.equal(responses.length, 1);
    assert.equal(responses[0].status, 200);
    assert.equal(body.ok, true);
    assert.equal(body.health.schema, 'personal-os.runtime-health.v1');
    assert.equal(body.health.overall, 'ok');
  } finally {
    rmSync(f.root, { recursive: true, force: true });
  }
});

