// One explicit recovery action for the University OS world-observation loop.
// It accepts no command, path, tool name or arbitrary workflow. The actual
// ownership/circuit decision remains in University OS workflow_runtime.py.

export const meta = {
  id: 'uos.workflow.recover',
  name: 'University OS World Observation Recovery',
  version: '1.0.0',
  kind: 'write',
  permissions: ['exec:shell'],
  idempotent: true,
  cost: 'none',
  ui: { label: '手动恢复世界观察', group: 'University OS', icon: '🛠' },
  model: {
    expose: 'tool',
    description: '只允许用户显式启动一次 world_observation_loop 恢复代次；由 UOS 原子认领并保留旧历史。',
  },
};

const WORKFLOW_REF = 'world_observation_loop';
const MAX_REASON = 240;
const MAX_OUTPUT = 2000;

function cleanReason(value) {
  return String(value || '用户从 Runtime 页面要求手动恢复')
    .replace(/\s+/g, ' ').trim().slice(0, MAX_REASON);
}

async function readConfig(ctx = {}) {
  try {
    const fs = await import('node:fs');
    const path = await import('node:path');
    const { fileURLToPath } = await import('node:url');
    const here = path.dirname(fileURLToPath(import.meta.url));
    const dataDir = ctx.dataDir || process.env.UOS_CAIRN_DATA_DIR || '';
    const candidates = [
      path.join(here, '_uos.json'),
      dataDir ? path.join(String(dataDir), 'capabilities', '_uos.json') : '',
    ].filter(Boolean);
    for (const file of candidates) {
      try {
        if (fs.existsSync(file)) {
          const raw = JSON.parse(fs.readFileSync(file, 'utf8'));
          if (raw && typeof raw === 'object') return raw;
        }
      } catch { /* next candidate */ }
    }
  } catch { /* configuration unavailable */ }
  return {};
}

export function buildRecoveryArgv(input = {}, config = {}) {
  const workflow = String(input.workflow_ref || WORKFLOW_REF);
  if (workflow !== WORKFLOW_REF) throw new Error('只允许手动恢复 world_observation_loop');
  const python = process.env.UOS_PYTHON || config.python || '';
  const runPy = process.env.UOS_RUN_PY || config.run_py || '';
  const dataDir = process.env.UOS_DATA_DIR || config.data_dir || '';
  if (!python || !runPy) throw new Error('University OS 适配器尚未配置 python / run.py');
  const argv = [
    python,
    ...(Array.isArray(config.flags) ? config.flags.map(String) : ['-X', 'utf8']),
    runPy,
  ];
  if (dataDir) argv.push('--data-dir', String(dataDir));
  argv.push(
    'workflow', 'recover', WORKFLOW_REF,
    '--reason', cleanReason(input.reason),
    '--principal', 'cairn-ui',
    '--timeout', String(Math.max(60, Math.min(3600, Number(config.timeout_sec) || 900))),
  );
  return argv;
}

export async function run(input = {}, ctx = {}) {
  const config = await readConfig(ctx);
  let argv;
  try { argv = buildRecoveryArgv(input, config); }
  catch (e) {
    return { ok: false, error: String((e && e.message) || e), accepted: false };
  }
  try {
    const { spawn } = await import('node:child_process');
    const child = spawn(argv[0], argv.slice(1), {
      shell: false,
      windowsHide: true,
      detached: true,
      stdio: 'ignore',
      cwd: config.cwd ? String(config.cwd) : undefined,
    });
    child.unref();
    return {
      ok: true,
      accepted: true,
      workflow_ref: WORKFLOW_REF,
      principal: 'cairn-ui',
      note: '恢复代次已提交；University OS 的原子认领会拒绝重复或未确认终止的恢复。',
      pid: child.pid || null,
    };
  } catch (e) {
    return { ok: false, accepted: false, error: String((e && e.message) || e).slice(0, MAX_OUTPUT) };
  }
}
