import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');

test('prose count claims match the machine manifests', () => {
  const manifest = JSON.parse(readFileSync(
    join(ROOT, 'docs', 'engineering', 'source-target-manifest.json'),
    'utf8',
  ));
  const report = readFileSync(join(ROOT, 'docs', 'engineering', 'VERIFICATION_REPORT.md'), 'utf8');
  const lineage = readFileSync(join(ROOT, 'docs', 'engineering', 'SOURCE_LINEAGE.md'), 'utf8');
  const migration = readFileSync(join(ROOT, 'docs', 'engineering', 'MONOREPO_MIGRATION_REPORT.md'), 'utf8');
  assert.equal(manifest.content_sanitized_count, manifest.sanitized_count);
  assert.equal(manifest.entry_count, manifest.sanitized_count + manifest.overlaid_or_generated_count + manifest.unchanged_count);
  assert.ok(report.includes(`${manifest.sanitized_count} content changes`));
  assert.ok(new RegExp(`${manifest.sanitized_count}\\s+sanitized,`).test(report));
  assert.ok(lineage.includes(`**${manifest.sanitized_count}** source files`));
  assert.ok(migration.includes(`${manifest.sanitized_count} content changes`));
  assert.ok(report.includes(manifest.expected_final_tree_sha256));
  assert.ok(lineage.includes(manifest.expected_final_tree_sha256));
  assert.ok(!report.includes('CE587E30D80AE93BCF90EF87806CED9DEB9026C2E6468C5647E5DB862079AC52'));
  const integrationFiles = [
    'registry-layout.test.mjs',
    'privacy-scanner-negative-control.test.mjs',
    'publication-guard.test.mjs',
    'publication-gate.test.mjs',
    'license-scope-negative-control.test.mjs',
    'docs-artifact-idempotence.test.mjs',
    'docs-stale-claim-negative-control.test.mjs',
    'docs-path-allowlist-negative-control.test.mjs',
    'source-lineage-binding-negative-control.test.mjs',
    'sanitized-stage-negative-control.test.mjs',
    'asset-freeze-negative-control.test.mjs',
    'bom-hash-negative-control.test.mjs',
    'tree-manifest-negative-control.test.mjs',
  ].map((file) => join('tests', 'integration', file));
  const childEnv = { ...process.env };
  delete childEnv.NODE_TEST_CONTEXT;
  const run = spawnSync(process.execPath, ['--test', ...integrationFiles], {
    cwd: ROOT,
    encoding: 'utf8',
    env: childEnv,
  });
  const combined = `${run.stdout || ''}\n${run.stderr || ''}`;
  const testsMatch = combined.match(/\btests\s+(\d+)/);
  const passMatch = combined.match(/\bpass\s+(\d+)/);
  assert.ok(testsMatch && passMatch, combined);
  assert.equal(Number(passMatch[1]), Number(testsMatch[1]), combined);
  const machineDerivedTotal = Number(testsMatch[1]) + 1; // this file contributes one test
  assert.ok(report.includes(`${machineDerivedTotal}/${machineDerivedTotal}`));
});
