import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { cpSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');

test('wrapped stale vendor claim is rejected', () => {
  const copyRoot = mkdtempSync(join(tmpdir(), 'personal-os-docs-stale-claim-'));
  cpSync(ROOT, copyRoot, {
    recursive: true,
    filter: (source) => !/[\\/](?:node_modules|artifacts)(?:[\\/]|$)/.test(source),
  });
  const releaseSafety = join(copyRoot, 'docs', 'release-safety.md');
  const text = readFileSync(releaseSafety, 'utf8');
  writeFileSync(releaseSafety, `${text}\nThe migration branch does\nnot vendor these files.\n`);
  const result = spawnSync(process.execPath, ['scripts/verify-docs.mjs', '--plan-assets'], {
    cwd: copyRoot,
    encoding: 'utf8',
    env: { ...process.env, PERSONAL_OS_DOCS_ROOT: copyRoot },
  });
  assert.equal(result.status, 1);
  assert.match(result.stdout, /stale claim -> does not vendor/);
});

test('workspace path detection does not retain state across files', () => {
  const copyRoot = mkdtempSync(join(tmpdir(), 'personal-os-docs-path-state-'));
  cpSync(ROOT, copyRoot, {
    recursive: true,
    filter: (source) => !/[\\/](?:node_modules|artifacts)(?:[\\/]|$)/.test(source),
  });
  const firstPath = ['D:', 'Personal OS establishment', 'first'].join('\\');
  const secondPath = ['D:', 'Personal OS establishment', 'second'].join('\\');
  writeFileSync(join(copyRoot, 'docs', 'a-first.md'), `${firstPath}\n`);
  writeFileSync(join(copyRoot, 'docs', 'z-second.md'), `${secondPath}\n`);
  const result = spawnSync(process.execPath, ['scripts/verify-docs.mjs', '--plan-assets'], {
    cwd: copyRoot,
    encoding: 'utf8',
    env: { ...process.env, PERSONAL_OS_DOCS_ROOT: copyRoot },
  });
  assert.equal(result.status, 1);
  assert.match(result.stdout, /docs\/a-first\.md: contains a machine-specific absolute path/);
  assert.match(result.stdout, /docs\/z-second\.md: contains a machine-specific absolute path/);
});

test('the production redaction file still rejects a real machine path', () => {
  const copyRoot = mkdtempSync(join(tmpdir(), 'personal-os-redaction-path-'));
  cpSync(ROOT, copyRoot, {
    recursive: true,
    filter: (source) => !/[\\/](?:node_modules|artifacts)(?:[\\/]|$)/.test(source),
  });
  const redaction = join(copyRoot, 'docs', 'release-safety.md');
  const realPath = ['C:', 'Users', '75424', 'notes'].join('\\');
  writeFileSync(redaction, `${readFileSync(redaction, 'utf8')}\n# ${realPath}\n`);
  const result = spawnSync(process.execPath, ['scripts/verify-docs.mjs', '--plan-assets'], {
    cwd: copyRoot,
    encoding: 'utf8',
    env: { ...process.env, PERSONAL_OS_DOCS_ROOT: copyRoot },
  });
  assert.equal(result.status, 1);
  assert.match(result.stdout, /docs\/release-safety\.md: contains a machine-specific absolute path/);
});
