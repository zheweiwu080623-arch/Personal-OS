import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
const SCRIPT = join(ROOT, 'scripts', 'verify-publication-gate.mjs');
const REPOSITORY = 'zheweiwu080623-arch/Personal-OS';
const BRANCH = 'feat/monorepo-public-snapshot-2026-12-12';

function fixture(gate, withApproval = false, blockedPaths = []) {
  const root = mkdtempSync(join(tmpdir(), 'personal-os-publication-gate-'));
  const cairn = join(root, 'apps', 'cairn');
  mkdirSync(join(cairn, 'public', 'vendor', 'dompurify'), { recursive: true });
  mkdirSync(join(cairn, 'public', 'vendor', 'katex'), { recursive: true });
  mkdirSync(join(cairn, 'public', 'vendor', 'marked'), { recursive: true });
  const cairnLicense = 'MIT\nCopyright (c) Example\n';
  writeFileSync(join(cairn, 'LICENSE'), cairnLicense);
  writeFileSync(join(cairn, 'public', 'vendor', 'dompurify', 'LICENSE'), 'MPL-2.0 OR Apache-2.0\n');
  writeFileSync(join(cairn, 'public', 'vendor', 'katex', 'LICENSE'), 'MIT\n');
  writeFileSync(join(cairn, 'public', 'vendor', 'marked', 'LICENSE.md'), 'MIT\n');
  writeFileSync(join(root, 'THIRD_PARTY_NOTICES.md'), 'package-lock.json\nMIT AND (MPL-2.0 OR Apache-2.0)\n');
  writeFileSync(join(root, 'components.json'), JSON.stringify({
    repository: { public_push_gate: gate },
    components: [{
      id: 'cairn',
      path: 'apps/cairn',
      visibility: 'Private',
      public_redistribution_blocked_paths: blockedPaths,
      license: {
        spdx: 'MIT',
        status: 'Declared',
        paths: ['LICENSE', 'public/vendor/dompurify/LICENSE', 'public/vendor/katex/LICENSE', 'public/vendor/marked/LICENSE.md'],
        third_party: [],
      },
    }],
  }));
  mkdirSync(join(root, 'docs', 'engineering'), { recursive: true });
  writeFileSync(join(root, 'docs', 'engineering', 'LICENSE_FILE_HASHES.json'), JSON.stringify({
    schema: 'personal-os.license-file-hashes.v2',
    entries: [{
      id: 'cairn',
      path: 'apps/cairn/LICENSE',
      sha256: createHash('sha256').update(cairnLicense).digest('hex').toUpperCase(),
      copyright_sha256: createHash('sha256')
        .update('Copyright (c) Example', 'utf8')
        .digest('hex')
        .toUpperCase(),
    }],
  }));
  if (withApproval) {
    mkdirSync(join(root, 'artifacts', 'publication'), { recursive: true });
    writeFileSync(join(root, 'artifacts', 'publication', 'PUBLICATION_APPROVAL.json'), JSON.stringify({
      status: 'APPROVED',
      approval_id: 'test-approval',
      repository: REPOSITORY,
      target_branch: BRANCH,
      approved_commit: '1'.repeat(40),
      candidate_tree_oid: '2'.repeat(40),
      source_target_expected_tree_sha256: 'A'.repeat(64),
      source_scope: ['cairn'],
      license_scope: ['cairn'],
      dsh_final_review_ref: 'test-dsh-final',
      approved_by: 'test-user',
      approved_at: '2026-12-10T00:00:00+08:00',
    }));
  }
  return root;
}

function invoke(root, repositoryPrivate) {
  return spawnSync(process.execPath, [SCRIPT, '--repository-private', String(repositoryPrivate)], {
    cwd: root,
    encoding: 'utf8',
    env: { ...process.env, PERSONAL_OS_APPROVAL_ROOT: root },
  });
}

test('blocked publication gate rejects a public repository', () => {
  const root = fixture('Blocked');
  const result = invoke(root, false);
  assert.equal(result.status, 1);
  assert.match(result.stdout, /public repository cannot receive the full source set/i);
});

test('blocked publication gate permits private CI while keeping public Push blocked', () => {
  const root = fixture('Blocked');
  const result = invoke(root, true);
  assert.equal(result.status, 0, result.stderr || result.stdout);
  assert.match(result.stdout, /PRIVATE_CI_ALLOWED_PUBLIC_PUSH_BLOCKED/);
});

test('allowed publication gate requires exact approval scope', () => {
  const missing = fixture('Allowed');
  const missingResult = invoke(missing, true);
  assert.equal(missingResult.status, 1);
  assert.match(missingResult.stdout, /PUBLICATION_APPROVAL\.json is required/i);

  const approved = fixture('Allowed', true);
  const approvedResult = invoke(approved, true);
  assert.equal(approvedResult.status, 0, approvedResult.stderr || approvedResult.stdout);
  assert.match(approvedResult.stdout, /PUBLIC_PUSH_APPROVED/);
});

test('allowed gate rejects remaining blocked redistribution paths', () => {
  const root = fixture('Allowed', true, ['apps/cairn/private/t2i_template.html']);
  const result = invoke(root, true);
  assert.equal(result.status, 1);
  assert.match(result.stdout, /public redistribution remains blocked/);
});
