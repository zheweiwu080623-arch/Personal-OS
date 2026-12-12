import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { spawnSync } from 'node:child_process';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
const SCRIPT = join(ROOT, 'scripts', 'verify-sanitized-stage.mjs');

function sha256(buffer) {
  return createHash('sha256').update(buffer).digest('hex').toUpperCase();
}

function fixture() {
  const root = mkdtempSync(join(tmpdir(), 'personal-os-sanitized-stage-'));
  const tree = join(root, 'tree');
  mkdirSync(join(tree, 'nested'), { recursive: true });
  writeFileSync(join(tree, 'nested', 'sample.txt'), 'synthetic\n');
  const hash = sha256(Buffer.from('synthetic\n'));
  const aggregate = sha256(Buffer.from(`nested/sample.txt\0${hash}\n`));
  const manifest = join(root, 'manifest.json');
  writeFileSync(manifest, JSON.stringify({
    entry_count: 1,
    sanitized_target_tree_sha256: aggregate,
    entries: [{
      target_path: 'nested/sample.txt',
      content_type: 'text',
      sanitized_expected_sha256: hash,
    }],
  }));
  return { root, tree, manifest };
}

test('sanitized-stage hash and aggregate verify', () => {
  const { tree, manifest } = fixture();
  const result = spawnSync(process.execPath, [SCRIPT, '--manifest', manifest, '--tree', tree], {
    cwd: ROOT,
    encoding: 'utf8',
  });
  assert.equal(result.status, 0, result.stderr || result.stdout);
});

test('one-byte sanitized-stage change fails', () => {
  const { tree, manifest } = fixture();
  writeFileSync(join(tree, 'nested', 'sample.txt'), 'synthetic!\n');
  const result = spawnSync(process.execPath, [SCRIPT, '--manifest', manifest, '--tree', tree], {
    cwd: ROOT,
    encoding: 'utf8',
  });
  assert.equal(result.status, 1);
  assert.match(result.stdout, /sanitized-stage hash mismatch/);
});

test('an extra sanitized-stage entry not in the manifest fails', () => {
  const { tree, manifest } = fixture();
  writeFileSync(join(tree, 'nested', 'private-extra.txt'), 'undeclared\n');
  const result = spawnSync(process.execPath, [SCRIPT, '--manifest', manifest, '--tree', tree], {
    cwd: ROOT,
    encoding: 'utf8',
  });
  assert.equal(result.status, 1);
  assert.match(result.stdout, /extra sanitized-stage entry not declared in the manifest/);
});
