import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');

test('generated artifact with a local path does not break docs verification', () => {
  const artifactDir = join(ROOT, 'artifacts', 'security');
  mkdirSync(artifactDir, { recursive: true });
  writeFileSync(join(artifactDir, 'idempotence-negative-control.json'), JSON.stringify({
    path: 'C:\\Users\\example\\runtime.json',
  }));
  const gitCheck = spawnSync('git', ['rev-parse', '--is-inside-work-tree'], {
    cwd: ROOT,
    encoding: 'utf8',
  });
  const args = gitCheck.status === 0 ? ['scripts/verify-docs.mjs'] : ['scripts/verify-docs.mjs', '--plan-assets'];
  const result = spawnSync(process.execPath, args, {
    cwd: ROOT,
    encoding: 'utf8',
  });
  assert.equal(result.status, 0, result.stderr || result.stdout);
});
