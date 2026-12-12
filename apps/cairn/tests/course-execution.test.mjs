// Day 2 backend reliability tests for course-assist execution.
//   node tests/course-execution.test.mjs

import { setTimeout as sleep } from 'node:timers/promises';

import {
  COURSE_EXECUTIONS_KEY,
  coursePayloadSha256,
  createCourseExecutionManager,
} from '../lib/course-execution.mjs';

let failures = 0;
const ok = (label, condition, detail = '') => {
  if (condition) console.log(`  PASS ${label}`);
  else {
    failures += 1;
    console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`);
  }
};

function makeStore(initial = {}) {
  const map = new Map(Object.entries(initial));
  return {
    getSync: (key, fallback = null) => (map.has(key) ? map.get(key) : fallback),
    setSync: (key, value) => { map.set(key, value); },
    map,
  };
}

async function waitFor(fn, timeoutMs = 1500) {
  const deadline = Date.now() + timeoutMs;
  let last = null;
  while (Date.now() < deadline) {
    last = fn();
    if (last) return last;
    await sleep(10);
  }
  return last;
}

console.log('course-execution.test.mjs');

{
  const store = makeStore();
  const releases = [];
  const workerCalls = [];
  const rawActions = [{ type: 'file', summary: '索引', target: { path: 'C:\\data\\study\\index.md' } }];
  const manager = createCourseExecutionManager({
    store,
    timeoutMs: 1000,
    runWorker: async (payload, options) => {
      workerCalls.push(payload);
      options.onProgress('SCAN');
      return new Promise((resolve) => releases.push(() => resolve(rawActions)));
    },
    executeRaw: async (raw, options) => ({
      ok: true, dry_run: options.dryRun, at: new Date().toISOString(), ms: 12,
      actions: raw.map((a) => ({ ...a, status: options.dryRun ? 'planned' : 'done' })),
      summary: options.dryRun ? '演练：1 条动作' : '完成：1 条动作',
    }),
  });

  const first = await manager.start({
    idempotencyKey: 'click-1', input: { mode: 'index' }, dryRun: true, background: true,
    module: { id: 'course-assist', name: '课程辅助' },
  });
  ok('后台请求立即返回 ACCEPTED/RUNNING 与 run_id',
    first.httpStatus === 202 && first.execution?.run_id && ['ACCEPTED', 'RUNNING'].includes(first.execution.status),
    JSON.stringify(first));

  const same = await manager.start({
    idempotencyKey: 'click-1', input: { mode: 'index' }, dryRun: true, background: true,
  });
  ok('同 key + 同 payload 返回原执行，不启动第二次',
    same.execution.run_id === first.execution.run_id && workerCalls.length === 1,
    JSON.stringify({ same, calls: workerCalls.length }));

  const conflict = await manager.start({
    idempotencyKey: 'click-1', input: { mode: 'weekly' }, dryRun: true, background: true,
  });
  ok('同 key + 不同 payload 返回 409',
    conflict.httpStatus === 409 && conflict.conflict?.code === 'IDEMPOTENCY_PAYLOAD_MISMATCH',
    JSON.stringify(conflict));

  const duplicateClick = await manager.start({
    idempotencyKey: 'click-2', input: { mode: 'index' }, dryRun: true, background: true,
  });
  ok('不同 key + 相同 payload 在活动期仍只保留一个执行',
    duplicateClick.execution.run_id === first.execution.run_id && workerCalls.length === 1,
    JSON.stringify({ duplicateClick, calls: workerCalls.length }));

  releases.shift()();
  const terminal = await waitFor(() => {
    const current = manager.get(first.execution.run_id);
    return current && !current.active ? current : null;
  });
  ok('演练成功结束且没有进入真实执行状态',
    terminal?.status === 'SUCCEEDED' && terminal.dry_run === true && terminal.result?.dry_run === true,
    JSON.stringify(terminal));

  const next = await manager.start({
    idempotencyKey: 'click-3', input: { mode: 'index' }, dryRun: true, background: true,
  });
  ok('终态后换新 key 才能开始新的真实用户操作',
    next.execution.run_id !== first.execution.run_id && workerCalls.length === 2,
    JSON.stringify({ next, calls: workerCalls.length }));
}

{
  const store = makeStore();
  const manager = createCourseExecutionManager({
    store,
    timeoutMs: 35,
    runWorker: async () => new Promise(() => {}), // deliberately never settles
    executeRaw: async () => ({ ok: true, actions: [], summary: '' }),
  });
  const started = await manager.start({
    idempotencyKey: 'timeout-1', input: {}, dryRun: true, background: true,
  });
  const terminal = await waitFor(() => {
    const current = manager.get(started.execution.run_id);
    return current && !current.active ? current : null;
  }, 1000);
  ok('超时会产生显式 TIMED_OUT 终态',
    terminal?.status === 'TIMED_OUT' && terminal.error?.code === 'TIMEOUT',
    JSON.stringify(terminal));
}

{
  const dry = { input: { mode: 'index' }, dryRun: true };
  const hash = coursePayloadSha256(dry);
  const oldRecord = {
    schema: 'course_execution.v1',
    run_id: 'run-before-restart',
    idempotency_key: 'restart-key',
    payload_sha256: hash,
    dry_run: true,
    status: 'RUNNING',
    stage: 'SCAN',
    accepted_at: '2026-11-18T00:00:00.000Z',
    started_at: '2026-11-18T00:00:01.000Z',
    updated_at: '2026-11-18T00:00:02.000Z',
    finished_at: null,
    owner_pid: 999999,
    owner_boot_id: 'old-process',
  };
  const store = makeStore({
    [COURSE_EXECUTIONS_KEY]: JSON.stringify({ schema: 'course_execution.v1', records: [oldRecord] }),
  });
  let workerCalls = 0;
  const manager = createCourseExecutionManager({
    store,
    runWorker: async () => { workerCalls += 1; return []; },
    executeRaw: async () => ({ ok: true, actions: [], summary: '' }),
  });
  const recovered = manager.get('run-before-restart');
  ok('服务重启后的活动记录恢复为 INTERRUPTED',
    recovered?.status === 'INTERRUPTED' && recovered.error?.code === 'RESTARTED',
    JSON.stringify(recovered));
  ok('恢复过程绝不自动重跑旧执行', workerCalls === 0, String(workerCalls));
}

console.log('');
console.log(failures === 0 ? 'course-execution.test: PASS' : `course-execution.test: FAIL (${failures})`);
process.exit(failures === 0 ? 0 : 1);
