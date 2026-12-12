import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { spawnSync } from 'node:child_process';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
const SCRIPT = join(ROOT, 'scripts', 'verify-source-hashes.mjs');
const BOM = Buffer.from([0xEF, 0xBB, 0xBF]);

function sha256(buffer) {
  return createHash('sha256').update(buffer).digest('hex').toUpperCase();
}

function fixture(withBom) {
  const root = mkdtempSync(join(tmpdir(), 'personal-os-bom-hash-'));
  const target = join(root, 'script.ps1');
  writeFileSync(target, Buffer.concat([withBom ? BOM : Buffer.alloc(0), Buffer.from('Write-Output ok\r\n')]));
  mkdirSync(join(root, 'docs', 'engineering'), { recursive: true });
  writeFileSync(join(root, 'docs', 'engineering', 'source-target-manifest.json'), JSON.stringify({
    entries: [{
      target_path: 'script.ps1',
      content_type: 'text',
      final_expected_sha256: sha256(Buffer.concat([BOM, Buffer.from('Write-Output ok\n')])),
    }],
  }));
  return root;
}

function invoke(root) {
  return spawnSync(process.execPath, [SCRIPT], {
    cwd: ROOT,
    encoding: 'utf8',
    env: { ...process.env, PERSONAL_OS_APPROVAL_ROOT: root },
  });
}

test('BOM is part of canonical text hashes', () => {
  assert.equal(invoke(fixture(true)).status, 0);
  const withoutBom = invoke(fixture(false));
  assert.equal(withoutBom.status, 1);
  assert.match(withoutBom.stdout, /target hash mismatch/);
});
