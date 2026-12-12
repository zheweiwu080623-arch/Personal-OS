import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { spawnSync } from 'node:child_process';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
const SCRIPT = join(ROOT, 'scripts', 'verify-license-scope.mjs');

function fixture(spdx = 'MIT', withLicense = true) {
  const root = mkdtempSync(join(tmpdir(), 'personal-os-license-scope-'));
  const pigeon = join(root, 'services', 'pigeon');
  mkdirSync(pigeon, { recursive: true });
  const licenseText = 'MIT\n';
  const copyrightLine = 'Copyright (c) Example';
  if (withLicense) writeFileSync(join(pigeon, 'LICENSE'), `${licenseText}${copyrightLine}\n`);
  writeFileSync(join(root, 'THIRD_PARTY_NOTICES.md'), 'package-lock.json\nMIT AND (MPL-2.0 OR Apache-2.0)\n');
  writeFileSync(join(root, 'components.json'), JSON.stringify({
    repository: { public_push_gate: 'Blocked' },
    components: [{
      id: 'pigeon',
      path: 'services/pigeon',
      visibility: 'Private',
      license: { spdx, status: 'Declared', paths: ['LICENSE'] },
    }],
  }));
  mkdirSync(join(root, 'docs', 'engineering'), { recursive: true });
  writeFileSync(join(root, 'docs', 'engineering', 'LICENSE_FILE_HASHES.json'), JSON.stringify({
    schema: 'personal-os.license-file-hashes.v2',
    entries: [{
      id: 'pigeon',
      path: 'services/pigeon/LICENSE',
      sha256: createHash('sha256').update(Buffer.from(`${licenseText}${copyrightLine}\n`)).digest('hex').toUpperCase(),
      copyright_sha256: createHash('sha256').update(copyrightLine, 'utf8').digest('hex').toUpperCase(),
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

test('declared license requires SPDX and an existing license path', () => {
  assert.equal(invoke(fixture()).status, 0);
  assert.equal(invoke(fixture(null)).status, 1);
  const missing = fixture();
  rmSync(join(missing, 'services', 'pigeon', 'LICENSE'));
  const result = invoke(missing);
  assert.equal(result.status, 1);
  assert.match(result.stdout, /missing license path for pigeon/);
});

test('license audit rejects an altered copyright notice', () => {
  const root = fixture();
  const licensePath = join(root, 'services', 'pigeon', 'LICENSE');
  const altered = 'MIT\nCopyright (c) Altered\n';
  writeFileSync(licensePath, altered);
  const evidencePath = join(root, 'docs', 'engineering', 'LICENSE_FILE_HASHES.json');
  const evidence = JSON.parse(readFileSync(evidencePath, 'utf8'));
  evidence.entries[0].sha256 = createHash('sha256').update(Buffer.from(altered)).digest('hex').toUpperCase();
  writeFileSync(evidencePath, JSON.stringify(evidence));
  const result = invoke(root);
  assert.equal(result.status, 1);
  assert.match(result.stdout, /license copyright notice mismatch/);
});
