// Course-assist route integration: background idempotency, dry-run side effects
// and status endpoints against a disposable worker.
//   node tests/course-execution-route.test.mjs

import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { createModuleRoutes, RUNS_KEY } from '../lib/routes/modules.mjs';

let failures = 0;
const ok = (label, condition, detail = '') => {
  if (condition) console.log(`  PASS ${label}`);
  else {
    failures += 1;
    console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`);
  }
};

const testBase = process.env.PLANNER_TEST_TMP || tmpdir();
mkdirSync(testBase, { recursive: true });
const root = mkdtempSync(join(testBase, 'course-route-'));
const modulesDir = join(root, 'modules');
const workerPath = join(root, 'fake-worker.mjs');
mkdirSync(join(modulesDir, 'course-assist'), { recursive: true });
writeFileSync(join(modulesDir, 'course-assist', 'module.json'), JSON.stringify({
  schema: 'module.v1', id: 'course-assist', name: '课程辅助', version: '0.1.0',
  kind: 'processor', entry: { run: 'run.js' },
  requires: { capabilities: ['course.scan', 'course.text', 'course.artifacts', 'notify.app', 'file.write'] },
}), 'utf8');
writeFileSync(join(modulesDir, 'course-assist', 'run.js'), 'export function run(){ return []; }\n', 'utf8');
writeFileSync(workerPath, `
let input = '';
process.stdin.on('data', (c) => { input += c; });
process.stdin.on('end', () => {
  const request = JSON.parse(input || '{}');
  const raw = [{ type: 'file', summary: '测试索引', target: { path: request.data_dir + '\\\\study\\\\fake.md' }, payload: { text: '# test' } }];
  process.stdout.write('__CAIRN_COURSE_RESULT__ ' + JSON.stringify({ ok: true, raw }) + '\\n');
});
`, 'utf8');

const sync = new Map();
const store = {
  getSync: (key) => sync.get(key) ?? null,
  setSync: (key, value) => sync.set(key, value),
};
const executed = [];
const routes = createModuleRoutes({
  modulesDir, store,
  dataDir: root,
  courseWorkerPath: workerPath,
  courseExecutionTimeoutMs: 2000,
  sendJson: (res, code, body) => { res.code = code; res.body = body; },
  sendError: (res, code, message) => { res.code = code; res.body = { error: message }; },
  readBody: async (req) => req.body || {},
  executors: {
    file: (action) => {
      executed.push(action.target.path);
      return { ok: true, detail: '测试写入' };
    },
  },
});
const response = () => ({ code: null, body: null });
const request = (method, body) => ({ method, body });
const url = (path) => new URL('http://127.0.0.1:3210' + path);

console.log('course-execution-route.test.mjs');

const dryResponse = response();
await routes.handleModules(request('POST', {
  dry_run: true, background: true, idempotency_key: 'dry-key',
  input: { mode: 'index' },
}), dryResponse, url('/api/modules/course-assist/run'));
ok('background POST 返回 202 和稳定 run_id',
  dryResponse.code === 202 && dryResponse.body?.execution?.run_id,
  JSON.stringify(dryResponse));
const dryId = dryResponse.body.execution.run_id;
let dryCurrent = null;
for (let i = 0; i < 100; i += 1) {
  const res = response();
  await routes.handleModules(request('GET'), res, url('/api/modules/course-assist/executions/' + dryId));
  if (res.body?.execution && !res.body.execution.active) { dryCurrent = res.body.execution; break; }
  await new Promise((resolve) => setTimeout(resolve, 10));
}
ok('演练终态为 SUCCEEDED，但没有调用 file 执行器',
  dryCurrent?.status === 'SUCCEEDED' && dryCurrent.dry_run === true && executed.length === 0,
  JSON.stringify({ dryCurrent, executed }));
ok('演练不会写入正常 module_runs_json',
  !sync.get(RUNS_KEY), String(sync.get(RUNS_KEY) || ''));

const realResponse = response();
await routes.handleModules(request('POST', {
  dry_run: false, background: true, idempotency_key: 'real-key',
  input: { mode: 'index' },
}), realResponse, url('/api/modules/course-assist/run'));
const realId = realResponse.body.execution.run_id;
let realCurrent = null;
for (let i = 0; i < 100; i += 1) {
  const res = response();
  await routes.handleModules(request('GET'), res, url('/api/modules/course-assist/executions/' + realId));
  if (res.body?.execution && !res.body.execution.active) { realCurrent = res.body.execution; break; }
  await new Promise((resolve) => setTimeout(resolve, 10));
}
ok('真实执行才调用 file 执行器并进入 SUCCEEDED',
  realCurrent?.status === 'SUCCEEDED' && executed.length === 1,
  JSON.stringify({ realCurrent, executed }));
ok('真实执行终态后才写入正常上次运行记录',
  !!sync.get(RUNS_KEY) && /course-assist/.test(sync.get(RUNS_KEY)), String(sync.get(RUNS_KEY) || ''));

const currentResponse = response();
await routes.handleModules(request('GET'), currentResponse, url('/api/modules/course-assist/executions/current'));
ok('current 端点可用于跨页面恢复',
  currentResponse.code === 200 && currentResponse.body?.execution?.run_id === realId,
  JSON.stringify(currentResponse));

console.log('');
console.log(failures === 0 ? 'course-execution-route.test: PASS' : `course-execution-route.test: FAIL (${failures})`);
process.exit(failures === 0 ? 0 : 1);
