import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { spawnSync } from 'node:child_process';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
const SCRIPT = join(ROOT, 'scripts', 'verify-assets-frozen.mjs');

function sha256(value) {
  return createHash('sha256').update(value).digest('hex').toUpperCase();
}

function fixture(content, sourcePath = 'file.md', targetPath = 'file.md') {
  const root = mkdtempSync(join(tmpdir(), 'personal-os-asset-freeze-'));
  const assets = join(root, 'assets');
  mkdirSync(dirname(join(assets, sourcePath)), { recursive: true });
  writeFileSync(join(assets, sourcePath), content);
  const tree = join(root, 'tree');
  mkdirSync(dirname(join(tree, targetPath)), { recursive: true });
  writeFileSync(join(tree, targetPath), 'frozen\r\n');
  const freeze = join(root, 'freeze.json');
  writeFileSync(freeze, JSON.stringify({
    asset_count: 1,
    entries: [{
      source_path: sourcePath,
      target_path: targetPath,
      source_sha256: sha256(Buffer.from('frozen\n')),
    }],
  }));
  return { root, assets, tree, freeze };
}

test('frozen proposed assets and override mapping match the tree', () => {
  const { assets, tree, freeze } = fixture('frozen\r\n', 'overrides/file.md', 'file.md');
  const result = spawnSync(process.execPath, [SCRIPT, '--assets', assets, '--tree', tree, '--freeze', freeze], {
    cwd: ROOT,
    encoding: 'utf8',
  });
  assert.equal(result.status, 0, result.stderr || result.stdout);
});

test('clean-clone tree verification declares the source check NOT_RUN', () => {
  const { tree, freeze } = fixture('frozen\r\n');
  const result = spawnSync(process.execPath, [SCRIPT, '--tree', tree, '--freeze', freeze], {
    cwd: ROOT,
    encoding: 'utf8',
  });
  assert.equal(result.status, 0, result.stderr || result.stdout);
  const summary = JSON.parse(result.stdout);
  assert.equal(summary.assets_checked, false);
  assert.equal(summary.source_asset_check, 'NOT_RUN');
  assert.match(summary.source_asset_not_run_reason, /not present in a clean clone/);
});

test('proposed asset hash drift is rejected', () => {
  const { assets, tree, freeze } = fixture('changed\n');
  const result = spawnSync(process.execPath, [SCRIPT, '--assets', assets, '--tree', tree, '--freeze', freeze], {
    cwd: ROOT,
    encoding: 'utf8',
  });
  assert.equal(result.status, 1);
  assert.match(result.stdout, /proposed asset hash drift/);
});

test('deleted or extra assets are rejected', () => {
  const missing = fixture('frozen\r\n');
  rmSync(join(missing.assets, 'file.md'));
  const missingResult = spawnSync(process.execPath, [SCRIPT, '--assets', missing.assets, '--freeze', missing.freeze], {
    cwd: ROOT,
    encoding: 'utf8',
  });
  assert.equal(missingResult.status, 1);
  assert.match(missingResult.stdout, /frozen proposed asset is missing/);

  const extra = fixture('frozen\r\n');
  writeFileSync(join(extra.assets, 'extra.md'), 'extra\n');
  const extraResult = spawnSync(process.execPath, [SCRIPT, '--assets', extra.assets, '--freeze', extra.freeze], {
    cwd: ROOT,
    encoding: 'utf8',
  });
  assert.equal(extraResult.status, 1);
  assert.match(extraResult.stdout, /unfrozen extra asset/);
});
