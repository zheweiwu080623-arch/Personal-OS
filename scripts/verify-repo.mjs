#!/usr/bin/env node

import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
function repositoryPrivateValue() {
  const explicit = process.env.PERSONAL_OS_REPOSITORY_PRIVATE;
  if (explicit === 'true' || explicit === 'false') return explicit;
  const remote = spawnSync('git', ['-C', ROOT, 'remote', 'get-url', '--push', 'origin'], { encoding: 'utf8' });
  if (remote.status === 0 && String(remote.stdout).trim().startsWith('DISABLED://')) return 'true';
  throw new Error('PERSONAL_OS_REPOSITORY_PRIVATE must be true or false when origin is not a disabled local sentinel');
}
const repositoryPrivate = repositoryPrivateValue();
const steps = [
  ['docs', 'node', ['scripts/verify-docs.mjs']],
  ['license-scope', 'node', ['scripts/verify-license-scope.mjs']],
  ['publication-gate', 'node', ['scripts/verify-publication-gate.mjs', '--repository-private', repositoryPrivate]],
  ['source-hashes', 'node', ['scripts/verify-source-hashes.mjs']],
  ['source-lineage', 'node', ['scripts/verify-source-lineage.mjs']],
  ['untracked-evidence', 'node', ['scripts/verify-untracked-evidence.mjs']],
  ['sanitized-stage', 'node', ['scripts/verify-sanitized-stage-archive.mjs']],
  ['source-target-committed', 'node', ['scripts/verify-source-target-committed.mjs']],
  ['sanitized-source', 'node', ['scripts/verify-sanitized-source.mjs']],
  ['tree-manifest', 'node', ['scripts/verify-tree-manifest.mjs']],
  ['f1-derived-package', 'node', ['scripts/verify-f1-derived-package.mjs']],
  ['f1-source-evidence', 'node', ['scripts/verify-f1-source-evidence.mjs']],
  ['components', 'node', ['scripts/verify-component.mjs', '--all']],
  ['asset-freeze', 'node', ['scripts/verify-assets-frozen.mjs', '--freeze', 'docs/engineering/PROPOSED_ASSET_FREEZE.json', '--tree', '.', ...(process.env.PERSONAL_OS_ASSET_ROOT ? ['--assets', process.env.PERSONAL_OS_ASSET_ROOT] : [])]],
  ['integration', 'node', ['--test', 'tests/integration/registry-layout.test.mjs', 'tests/integration/privacy-scanner-negative-control.test.mjs', 'tests/integration/publication-guard.test.mjs', 'tests/integration/publication-gate.test.mjs', 'tests/integration/license-scope-negative-control.test.mjs', 'tests/integration/docs-artifact-idempotence.test.mjs', 'tests/integration/docs-stale-claim-negative-control.test.mjs', 'tests/integration/docs-path-allowlist-negative-control.test.mjs', 'tests/integration/docs-count-consistency.test.mjs', 'tests/integration/source-lineage-binding-negative-control.test.mjs', 'tests/integration/sanitized-stage-negative-control.test.mjs', 'tests/integration/asset-freeze-negative-control.test.mjs', 'tests/integration/bom-hash-negative-control.test.mjs', 'tests/integration/tree-manifest-negative-control.test.mjs', 'tests/integration/task2-phase1.test.mjs']],
  ['privacy', 'node', ['scripts/scan-private-data.mjs', '--enforce-fixtures']],
  ['privacy-history', 'node', [
    'scripts/scan-private-data.mjs',
    ...(process.env.PERSONAL_OS_HISTORY_REF ? ['--history-ref', process.env.PERSONAL_OS_HISTORY_REF] : []),
    '--history',
  ]],
];

const results = [];
for (const [name, executable, args] of steps) {
  const started = new Date().toISOString();
  const result = spawnSync(executable, args, {
    cwd: ROOT,
    encoding: 'utf8',
    timeout: 30 * 60 * 1000,
  });
  const output = `${result.stdout || ''}${result.stderr || ''}`;
  results.push({
    name,
    command: [executable, ...args],
    exit_code: result.status ?? 124,
    started_at: started,
    completed_at: new Date().toISOString(),
    output_sha256: createHash('sha256').update(output).digest('hex').toUpperCase(),
    output_tail: output.split(/\r?\n/).slice(-120),
  });
}

const registry = JSON.parse(readFileSync(join(ROOT, 'components.json'), 'utf8'));
const publicationBlocked = registry.repository.public_push_gate !== 'Allowed'
  || registry.components.some((component) => component.visibility !== 'Not Located' && component.license.status !== 'Declared');
const failed = results.some((result) => result.exit_code !== 0);
const summary = {
  schema: 'personal-os.monorepo-root-verification.v1',
  generated_at: new Date().toISOString(),
  registry_public_push_gate: registry.repository.public_push_gate,
  repository_private: repositoryPrivate,
  status: failed
    ? 'FAIL'
    : publicationBlocked
      ? 'PARTIAL_PUBLICATION_BLOCKED'
      : 'PASS_WITH_DECLARED_PARTIALS',
  results,
};
const outputDir = join(ROOT, 'artifacts', 'verify');
mkdirSync(outputDir, { recursive: true });
writeFileSync(join(outputDir, 'root-summary.json'), JSON.stringify(summary, null, 2) + '\n');
console.log(JSON.stringify(summary, null, 2));
process.exit(failed ? 1 : 0);
