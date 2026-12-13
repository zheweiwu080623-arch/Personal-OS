// uos-adapter.test.mjs —— Cairn × University OS 适配器的测试（Phase 10A §七）
//
//   node tests/uos-adapter.test.mjs        （由 tests/run-portable.mjs 调用）
//
// 这里**不要求** University OS 真的在跑：默认只验证"安全边界 + 降级行为"；
// 只有环境里配了 UOS_PYTHON / UOS_RUN_PY 时，才额外做一次真实联调（否则打印 SKIP）。
//
// 覆盖规格 §七 里的：3（OS 未运行时降级）· 6（来源与时间保留）· 7（前端不能读任意文件）
// · 8（不能调任意写入工具）· 9（敏感数据不进 UI）+ 适配器自己的三条纪律。

import { mkdtempSync, readFileSync, writeFileSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { scanModules } from '../lib/modules.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, '..');
const CAP = join(ROOT, 'data', 'capabilities', 'uos.read.mjs');

let failures = 0;
const ok = (label, cond, detail = '') => {
  if (cond) console.log(`  PASS ${label}`);
  else {
    failures += 1;
    console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`);
  }
};
const skip = (label, why) => console.log(`  SKIP ${label} -- ${why}`);

console.log('uos-adapter.test.mjs');

// ---------- 0. 适配器装上了吗 ----------
ok('适配器文件存在（data/capabilities/uos.read.mjs）', existsSync(CAP), CAP);
if (!existsSync(CAP)) {
  console.log(`\n未通过：${failures}`);
  process.exit(1);
}
const adapter = await import(`file://${CAP.replace(/\\/g, '/')}`);

// ---------- 1. 两个模块能被 Cairn 的模块系统识别 ----------
const modules = scanModules(join(ROOT, 'modules'));
for (const id of ['uos-today', 'university-os']) {
  const found = modules.find((m) => m.id === id);
  ok(`模块 ${id} 被识别且没有 error`, !!found && !found.error, found ? found.error : '没找到');
}
const today = modules.find((m) => m.id === 'uos-today');
ok('uos-today 是挂在今日页的 gadget', !!today && today.kind === 'gadget' && today.mount_into === 'today');
const page = modules.find((m) => m.id === 'university-os');
ok('university-os 是独立页面（view）', !!page && page.kind === 'view' && !!page.entry.view);
ok('uos-today 仍不写数据；university-os 只声明显式工作流恢复写权限',
  !!today && Array.isArray(today.data?.writes) && today.data.writes.length === 0
  && !!page && JSON.stringify(page.data?.writes) === JSON.stringify(['workflow_recovery_request'])
  && page.permissions.includes('workflow:recover'));

// ---------- 2. 白名单：未知视图被拒 ----------
ok('允许的视图是 9 个', adapter.VIEWS.length === 9, String(adapter.VIEWS.length));
ok('注意力输入视图在白名单内', adapter.isView('attention_inputs'));
ok('协作日程投影视图在白名单内', adapter.isView('schedule_loop'));
ok('isView 拒绝未登记的名字', adapter.isView('drop_tables') === false);
{
  let threw = false;
  try { adapter.buildArgv('npm_install', {}, { runPy: 'R' }); } catch { threw = true; }
  ok('buildArgv 对未知视图直接抛错（不 spawn）', threw);
}

// ---------- 3. argv 固定形状 + 无 shell ----------
{
  const argv = adapter.buildArgv('evidence_list', { limit: 3 }, { runPy: '/x/run.py', dataDir: '/d' });
  ok('argv 是数组且第一段是解释器参数', Array.isArray(argv) && argv[0] === '-X' && argv[1] === 'utf8');
  ok('argv 里 run.py 与子命令位置正确',
    argv[2] === '/x/run.py' && argv[3] === '--data-dir' && argv[4] === '/d' && argv[5] === 'integration'
    && argv[6] === 'evidence_list' && argv[7] === '--json', JSON.stringify(argv));
  ok('limit 作为独立参数传（不拼字符串）', argv.includes('--limit') && argv[argv.indexOf('--limit') + 1] === '3');
  const src = readFileSync(CAP, 'utf8');
  ok('源码里没有 shell:true', !/shell\s*:\s*true/.test(src));
  ok('源码里没有字符串拼接命令行（exec/execSync）', !/\bexecSync\b/.test(src) && !/\bexec\(/.test(src));
}

// ---------- 4. 前端不能指定路径 / 额外参数 ----------
{
  let threw = false;
  try { adapter.buildArgv('health_snapshot', { path: '/etc/passwd' }, { runPy: 'R' }); } catch { threw = true; }
  ok('多出来的参数（例如 path）被拒', threw);
  let threw2 = false;
  try { adapter.buildArgv('evidence_detail', { id: '../../secret.txt' }, { runPy: 'R' }); } catch { threw2 = true; }
  ok('id 形状不对被拒（防目录穿越）', threw2);
  let threw3 = false;
  try { adapter.buildArgv('evidence_list', { limit: 100000 }, { runPy: 'R' }); } catch { threw3 = true; }
  ok('limit 超上限被拒', threw3);
}

// ---------- 5. 只读：适配器不碰任何写子命令 ----------
{
  const src = readFileSync(CAP, 'utf8');
  for (const forbidden of ['sync run', 'perm approve', 'task add', 'task done', 'purge', 'propose ']) {
    ok(`源码里不出现写命令「${forbidden}」`, !src.includes(forbidden));
  }
}

// ---------- 6. 降级：run_py 不存在 / 超时 / 坏 schema ----------
// 用 node 当"假解释器"（flags:[]），这样这些边界不需要本机装 Python 也能验。
const TMP = process.env.PLANNER_TEST_TMP || mkdtempSync(join(tmpdir(), 'uos-adapter-'));
const FAKE = { python: process.execPath, flags: [], data_dir: '', timeout_ms: 3000 };

{
  const r = await adapter.query({ view: 'today_summary' }, {
    env: {},
    config: { ...FAKE, run_py: join(TMP, 'nope-does-not-exist.js') },
  });
  ok('OS 不可用 → ok:false 且 os_available:false', r.ok === false && r.os_available === false, JSON.stringify(r).slice(0, 200));
  ok('OS 不可用时仍然带上来源与时间（UI 才能说清）',
    r.source === 'University OS' && !!r.fetched_at);
  ok('错误信息是人话（不是空的）', typeof r.error === 'string' && r.error.length > 5);
}
{
  // 慢脚本：验证超时真的会杀掉
  const slow = join(TMP, 'slow_ok.js');
  writeFileSync(slow, 'setTimeout(() => { console.log("{}"); process.exit(0); }, 5000);\n');
  const t0 = Date.now();
  const r = await adapter.query({ view: 'today_summary' }, {
    env: {}, config: { ...FAKE, run_py: slow, timeout_ms: 400 },
  });
  ok('超时被拦下且不拖死', r.ok === false && /没有回应/.test(r.error) && (Date.now() - t0) < 4000,
    `${r.error} | ${Date.now() - t0}ms`);
}
{
  // 坏 schema：返回的 schema 不对 → 判 invalid，而不是当成好数据
  const liar = join(TMP, 'liar.js');
  writeFileSync(liar, 'console.log(JSON.stringify({ schema: "something.else.v1", data: {} }));\n');
  const r = await adapter.query({ view: 'evidence_list' }, {
    env: {}, config: { ...FAKE, run_py: liar },
  });
  ok('schema 不符 → ok:false 且列出问题', r.ok === false && Array.isArray(r.problems) && r.problems.length > 0,
    JSON.stringify(r.problems || r.error));
}
{
  // OS 侧明确报错（error 信封）→ 原样带出来
  const err = join(TMP, 'err.js');
  writeFileSync(err, 'console.log(JSON.stringify({ ok: false, schema: "uos.integration.error.v1", error: "参数不对" }));\n');
  const r = await adapter.query({ view: 'evidence_detail' }, {
    env: {}, config: { ...FAKE, run_py: err },
  });
  ok('OS 报错信封被原样带出', r.ok === false && /参数不对/.test(r.error), r.error);
}

// ---------- 7.（可选）真实联调：只有配了 UOS 才跑 ----------
{
  const runPy = process.env.UOS_RUN_PY || '';
  const py = process.env.UOS_PYTHON || '';
  const dataDir = process.env.UOS_DATA_DIR || '';
  if (runPy && py) {
    const r = await adapter.query({ view: 'today_summary' }, {
      config: { python: py, run_py: runPy, data_dir: dataDir, timeout_ms: 15000 },
    });
    ok('真实联调：today_summary 拿到结果', r.ok === true, r.error || JSON.stringify(r).slice(0, 160));
    if (r.ok) {
      ok('真实结果带 data.focus 数组', Array.isArray(r.data.focus));
      ok('真实结果带来源与时间', r.source === 'University OS' && !!r.fetched_at);
    }
  } else {
    skip('真实联调（today_summary）', '没设 UOS_PYTHON / UOS_RUN_PY（本测试默认不依赖真环境）');
  }
}

console.log('');
if (failures) {
  console.log(`未通过：${failures}`);
  process.exit(1);
}
console.log('全部通过');
