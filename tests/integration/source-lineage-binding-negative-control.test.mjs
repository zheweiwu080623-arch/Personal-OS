import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
const SCRIPT = join(ROOT, 'scripts', 'verify-source-lineage.mjs');

test('a tampered source-bytes binding is rejected', () => {
  const workspace = mkdtempSync(join(tmpdir(), 'personal-os-lineage-binding-'));
  const audit = join(workspace, 'work', 'audits', '2026-12-10-monorepo-consolidation', 'private-audit');
  mkdirSync(audit, { recursive: true });
  const manifest = JSON.parse(readFileSync(
    join(ROOT, 'docs', 'engineering', 'source-target-manifest.json'),
    'utf8',
  ));
  const full = manifest.entries
    .filter((entry) => entry.component_id !== 'f1-contract-baseline' && entry.source_scope !== 'workspace-untracked')
    .map((entry) => ({
      component_id: entry.component_id,
      relative_path: entry.source_path,
      sha256: entry.source_sha256,
    }));
  writeFileSync(join(audit, 'FULL_SOURCE_MANIFEST.json'), JSON.stringify(full));
  const components = [...new Set(full.map((entry) => entry.component_id))].map((id) => {
    const rows = full.filter((entry) => entry.component_id === id);
    return {
      component_id: id,
      full_manifest_file_count: rows.length,
      full_manifest_tree_sha256: 'F'.repeat(64),
    };
  });
  writeFileSync(join(audit, 'SOURCE_BYTES_BINDING.json'), JSON.stringify({
    schema: 'personal-os.v3.source-bytes-binding.v1',
    full_manifest_file_count: full.length,
    disposition_row_count: 0,
    components,
  }));
  const result = spawnSync(process.execPath, [SCRIPT], {
    cwd: ROOT,
    encoding: 'utf8',
    env: { ...process.env, PERSONAL_OS_WORKSPACE_ROOT: workspace },
  });
  assert.equal(result.status, 1);
  assert.match(result.stdout, /source-bytes-binding aggregate mismatch/);
});
