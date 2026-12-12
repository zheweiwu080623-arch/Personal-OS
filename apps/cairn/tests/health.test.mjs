import { buildHealthSnapshot } from '../lib/health.mjs';

let failures = 0;
const ok = (label, cond, detail = '') => {
  if (cond) console.log(`  PASS ${label}`);
  else { failures += 1; console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`); }
};

console.log('health.test.mjs');
const base = {
  app: 'codex-planner', pid: 1, port: 3210, node: 'v24', platform: 'win32',
  startedAt: Date.parse('2026-11-03T00:00:00Z'), logPath: 'data/server.log',
  pubDir: 'C:\\missing-public', now: Date.parse('2026-11-03T01:00:00Z'),
  watch: { enabled: true, interval_hours: 3, last_run: null, last_error: null },
  autostart: { supported: true, enabled: true },
};
const healthyStore = {
  listTasks: () => [1, 2], listNotifications: () => [1], listPending: () => [],
};
const healthy = buildHealthSnapshot({ ...base, store: healthyStore });
ok('只报告实际检查过的核心与数据库', healthy.ok && healthy.checks.core === 'ok'
  && healthy.checks.database === 'ok');
ok('计数来自真实 store 读取', healthy.counts.tasks === 2 && healthy.counts.notifications === 1);
ok('未检查服务不伪装成 ok', healthy.checks.autostart === 'ok'
  && healthy.checks.canvas_watch === 'ok');

const broken = buildHealthSnapshot({
  ...base,
  watch: { ...base.watch, last_error: 'fetch failed' },
  autostart: { supported: false, enabled: false },
  store: {
    listTasks: () => { throw new Error('db unavailable'); },
    listNotifications: () => [], listPending: () => [],
  },
});
ok('数据库读取失败 → 顶层 ok=false', broken.ok === false && broken.checks.database === 'error');
ok('Canvas 上次失败 → warn，自启不支持 → unknown',
  broken.checks.canvas_watch === 'warn' && broken.checks.autostart === 'unknown');
ok('错误原因被保留', String(broken.database_error).includes('db unavailable'));

console.log('');
console.log(failures === 0 ? 'health.test: PASS' : `health.test: FAIL (${failures})`);
process.exit(failures === 0 ? 0 : 1);
