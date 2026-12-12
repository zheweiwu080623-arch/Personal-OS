import { spawn } from 'node:child_process';
import { existsSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

import { readLocalConfig } from '../local-config.mjs';

function pigeonRuntime(dataDir, env = process.env) {
  const cfg = readLocalConfig(dataDir, env);
  const root = resolve(
    cfg.mail_bridge_dir
      || env.PIGEON_ROOT
      || resolve(import.meta.dirname, '..', '..', '..', 'pigeon'),
  );
  const command = String(cfg.mail_bridge_cmd || env.PIGEON_PYTHON || 'python').trim();
  const parts = command.match(/(?:"[^"]+"|'[^']+'|\S+)/g)?.map((item) => item.replace(/^["']|["']$/g, '')) || ['python'];
  return { root, python: parts[0], flags: [] };
}

function runQq(args, { stdin = '', timeoutMs = 30000, dataDir, env = process.env } = {}) {
  const runtime = pigeonRuntime(dataDir, env);
  if (!existsSync(runtime.root)) {
    return Promise.resolve({
      ok: false,
      code: 'UNAVAILABLE',
      error: 'Pigeon root is unavailable',
    });
  }
  return new Promise((done) => {
    const child = spawn(
      runtime.python,
      [...runtime.flags, '-X', 'utf8', '-m', 'pigeon.qq_official', ...args],
      {
        cwd: runtime.root,
        windowsHide: true,
        stdio: ['pipe', 'pipe', 'pipe'],
        env,
      },
    );
    let stdout = '';
    let stderr = '';
    let settled = false;
    const finish = (value) => {
      if (settled) return;
      settled = true;
      done(value);
    };
    const timer = setTimeout(() => {
      try { child.kill(); } catch { /* exited */ }
      finish({ ok: false, code: 'TIMEOUT', error: 'QQ intake operation timed out' });
    }, timeoutMs);
    child.stdout.on('data', (chunk) => { stdout += String(chunk); });
    child.stderr.on('data', (chunk) => { stderr += String(chunk); });
    child.on('error', () => {
      clearTimeout(timer);
      finish({ ok: false, code: 'UNAVAILABLE', error: 'Pigeon QQ helper could not start' });
    });
    child.on('close', (code) => {
      clearTimeout(timer);
      try {
        const parsed = JSON.parse(stdout.trim() || '{}');
        finish({ ...parsed, ok: parsed.ok === true && code === 0 });
      } catch {
        finish({
          ok: false,
          code: 'INVALID_RESPONSE',
          error: stderr ? 'Pigeon QQ helper returned an error' : 'Pigeon QQ helper returned invalid JSON',
        });
      }
    });
    child.stdin.end(stdin);
  });
}

export function createQqIntakeRoutes({
  dataDir = '',
  sendJson,
  readBody = async () => ({}),
  run = runQq,
} = {}) {
  async function handleQq(req, res, url) {
    const path = url.pathname;
    if (path === '/api/learning/qq/status' && req.method === 'GET') {
      const result = await run(['status'], { dataDir });
      return sendJson(res, result.ok ? 200 : 503, result);
    }
    if (path === '/api/learning/qq/setup' && req.method === 'POST') {
      const body = await readBody(req);
      const result = await run(['setup', '--json-stdin'], {
        dataDir,
        stdin: JSON.stringify({
          app_id: body.app_id || '',
          app_secret: body.app_secret || '',
          scenario: body.scenario || 'channel',
        }),
      });
      return sendJson(res, result.ok ? 200 : 400, result);
    }
    if (path === '/api/learning/qq/pair/start' && req.method === 'POST') {
      const result = await run(['pair-start', '--ttl', '600'], { dataDir });
      return sendJson(res, result.ok ? 200 : 400, result);
    }
    if (path === '/api/learning/qq/pair/confirm' && req.method === 'POST') {
      const body = await readBody(req);
      const result = await run([
        'pair-confirm',
        '--openid', String(body.openid || ''),
        '--challenge', String(body.challenge || ''),
      ], { dataDir });
      return sendJson(res, result.ok ? 200 : 400, result);
    }
    if (path === '/api/learning/qq/mock-receive' && req.method === 'POST') {
      const body = await readBody(req);
      const temp = mkdtempSync(join(tmpdir(), 'cairn-qq-mock-'));
      const eventPath = join(temp, 'event.json');
      writeFileSync(eventPath, JSON.stringify(body.event || {}, null, 2), 'utf8');
      try {
        const result = await run(['mock-receive', '--event', eventPath], {
          dataDir,
          timeoutMs: 45000,
        });
        return sendJson(res, result.ok ? 200 : 400, result);
      } finally {
        try { rmSync(temp, { recursive: true, force: true }); } catch { /* temp cleanup */ }
      }
    }
    return sendJson(res, 404, { ok: false, code: 'NOT_FOUND', error: 'QQ intake endpoint not found' });
  }
  return { handleQq };
}
