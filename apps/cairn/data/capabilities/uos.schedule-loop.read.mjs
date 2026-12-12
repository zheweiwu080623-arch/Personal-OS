// uos.schedule-loop.read —— Cairn × Mini Collaboration Loop 的只读适配器
//
// 白名单：只调用 `python -m university_os.schedule_loop.review_cli view`（只读）。
// 固定可执行文件 + 固定 argv 数组 + shell:false + 超时 + schema 校验，
// 与 uos.read.mjs 同一条纪律。

export const meta = {
  id: 'uos.schedule-loop.read',
  name: 'Schedule Loop 只读投影',
  version: '0.1.0',
  kind: 'read',
  permissions: ['exec:shell'],
  idempotent: true,
  cost: 'none',
  ui: { label: 'Schedule Loop', group: '自写', icon: '📅' },
  model: {
    expose: 'tool',
    description: '读 Mini Collaboration Loop 的脱敏投影（任务 / 日程块 / 待审批变更 / 检查点）。不写任何东西。',
  },
  notes: '只读：view 子命令没有写路径；输出经 schema 校验后原样返回。',
};

const TIMEOUT_MS = 15000;
const MAX_OUTPUT_BYTES = 2 * 1024 * 1024;

export async function run(input = {}, ctx = {}) {
  const runtime = ctx.runtime || {};
  const dataDir = runtime.dataDir || process.env.SCHEDULE_LOOP_DATA_DIR;
  if (!dataDir) {
    return { ok: false, os_available: false, error: 'SCHEDULE_LOOP_DATA_DIR 未配置' };
  }
  const started = Date.now();
  const { spawn } = await import('node:child_process');
  const argv = [
    ...(runtime.flags || ['-X', 'utf8']),
    runtime.runPy || 'python',
    '-m',
    'university_os.schedule_loop.review_cli',
    '--data-dir',
    dataDir,
    'view',
  ];
  const result = spawn(argv[1] === 'python' ? 'python' : argv[1], argv.slice(2), {
    cwd: runtime.uosCwd || process.env.SCHEDULE_LOOP_UOS_CWD || undefined,
    shell: false,
    timeout: TIMEOUT_MS,
    maxBuffer: MAX_OUTPUT_BYTES,
  });
  let stdout = '';
  let stderr = '';
  result.stdout?.on('data', (chunk) => { stdout += chunk; });
  result.stderr?.on('data', (chunk) => { stderr += chunk; });
  const code = await new Promise((resolveCode) => {
    result.on('error', () => resolveCode(-1));
    result.on('close', resolveCode);
  });
  const duration_ms = Date.now() - started;
  if (code !== 0) {
    return { ok: false, os_available: false, duration_ms, error: `schedule-loop view failed (exit ${code}): ${String(stderr).slice(0, 200)}` };
  }
  let payload = null;
  try {
    payload = JSON.parse(String(stdout).trim() || 'null');
  } catch {
    return { ok: false, os_available: false, duration_ms, error: '返回不是合法 JSON' };
  }
  if (!payload || payload.schema !== 'personal-os.schedule-loop.view.v1') {
    return { ok: false, os_available: false, duration_ms, error: '返回结构不符合 schedule-loop.view.v1' };
  }
  return { ...payload, ok: true, os_available: true, duration_ms };
}

export function isView() {
  return true;
}
