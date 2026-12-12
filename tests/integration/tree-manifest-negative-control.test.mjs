import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { copyFileSync, mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');

function run(command, args, cwd) {
  return spawnSync(command, args, { cwd, encoding: 'utf8' });
}

test('tree manifest verifier rejects a deliberately wrong hash', () => {
  const root = mkdtempSync(join(tmpdir(), 'personal-os-tree-manifest-negative-'));
  mkdirSync(join(root, 'scripts'), { recursive: true });
  mkdirSync(join(root, 'docs', 'engineering'), { recursive: true });
  copyFileSync(join(ROOT, 'scripts', 'verify-tree-manifest.mjs'), join(root, 'scripts', 'verify-tree-manifest.mjs'));
  copyFileSync(join(ROOT, 'scripts', 'git-tree-hash.mjs'), join(root, 'scripts', 'git-tree-hash.mjs'));
  writeFileSync(join(root, 'file.txt'), 'known content\n');
  writeFileSync(join(root, 'docs', 'engineering', 'source-target-manifest.json'), JSON.stringify({
    expected_final_tree_sha256: '0'.repeat(64),
  }));
  writeFileSync(join(root, 'docs', 'engineering', 'TARGET_TREE_MANIFEST.json'), JSON.stringify({
    source_target_expected_tree_sha256: '0'.repeat(64),
    entries: [{
      path: 'file.txt',
      bytes: 14,
      sha256: 'F'.repeat(64),
      blob_oid: '0'.repeat(40),
    }],
  }));
  run('git', ['init', '-b', 'main'], root);
  run('git', ['config', 'user.name', 'Tree Test'], root);
  run('git', ['config', 'user.email', 'tree@example.invalid'], root);
  run('git', ['add', '-A'], root);
  run('git', ['commit', '-m', 'fixture'], root);
  const result = run(process.execPath, ['scripts/verify-tree-manifest.mjs'], root);
  assert.equal(result.status, 1, result.stderr || result.stdout);
  const summary = JSON.parse(result.stdout);
  assert.equal(summary.status, 'FAIL');
  assert.ok(summary.errors.some((error) => error.includes('mismatch')));
});
