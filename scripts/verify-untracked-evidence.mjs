#!/usr/bin/env node

import { createHash } from 'node:crypto';
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const workspace = resolve(process.env.PERSONAL_OS_WORKSPACE_ROOT || ROOT);
const audit = join(workspace, 'work', 'audits', '2026-12-10-monorepo-consolidation', 'private-audit');
const evidence = join(audit, 'MIGRATION_EVIDENCE');
if (!existsSync(join(audit, 'SOURCE_DISPOSITION.json')) || !existsSync(join(evidence, 'UNTRACKED_INCLUDED_SOURCE_MANIFEST.json'))) {
  console.log(JSON.stringify({
    schema: 'personal-os.untracked-source-evidence-verification.v1',
    status: 'NOT_RUN',
    included_count: null,
    excluded_count: null,
    not_run_reason: 'private audit evidence is not present in a clean clone',
    errors: [],
  }, null, 2));
  process.exit(0);
}
const disposition = JSON.parse(readFileSync(join(audit, 'SOURCE_DISPOSITION.json'), 'utf8'));
const included = JSON.parse(readFileSync(join(evidence, 'UNTRACKED_INCLUDED_SOURCE_MANIFEST.json'), 'utf8'));
const excluded = JSON.parse(readFileSync(join(evidence, 'UNTRACKED_EXCLUDED_SOURCE_MANIFEST.json'), 'utf8'));
const byKey = new Map(disposition.map((entry) => [`${entry.component_id}\0${entry.source_path}`, entry]));
const errors = [];
const snapshotRoot = join(evidence, 'UNTRACKED_INCLUDED_SOURCE');
const excludedStoreRoot = join(evidence, 'UNTRACKED_EXCLUDED_SOURCE');
const expectedSnapshotPaths = new Map();

for (const row of included) {
  const entry = byKey.get(`${row.component_id}\0${row.source_path}`);
  if (!entry || entry.decision !== 'include') errors.push(`included row not in disposition include set: ${row.source_path}`);
  if (entry && row.target_path !== entry.target_path) errors.push(`included target mismatch: ${row.source_path}`);
  if (row.sha256 && entry?.source_sha256 && row.sha256 !== entry.source_sha256) {
    errors.push(`included source hash mismatch: ${row.source_path}`);
  }
  expectedSnapshotPaths.set(join(snapshotRoot, row.component_id, row.source_path), row);
}
for (const row of excluded) {
  const entry = byKey.get(`${row.component_id}\0${row.source_path}`);
  if (entry?.decision === 'include') errors.push(`excluded row is an included disposition entry: ${row.source_path}`);
  if (row.target_path !== null) errors.push(`excluded row must have null target_path: ${row.source_path}`);
}
const excludedStoreFileCount = existsSync(excludedStoreRoot)
  ? walkFiles(excludedStoreRoot).length
  : 0;
const excludedStoreRows = excluded.filter((row) => row.sha256);
for (const row of excludedStoreRows) {
  const file = join(excludedStoreRoot, row.component_id, row.source_path);
  if (!existsSync(file) || !statSync(file).isFile()) {
    errors.push(`stored excluded file missing: ${row.source_path}`);
    continue;
  }
  const actual = createHash('sha256').update(readFileSync(file)).digest('hex').toUpperCase();
  if (actual !== row.sha256) errors.push(`stored excluded hash mismatch: ${row.source_path}`);
  if (row.source_bytes !== statSync(file).size) errors.push(`stored excluded size mismatch: ${row.source_path}`);
}
if (excludedStoreFileCount !== excludedStoreRows.length) {
  errors.push(`stored excluded file count ${excludedStoreFileCount} does not match hashed rows ${excludedStoreRows.length}`);
}
const promptRows = included.filter((row) => row.source_scope === 'workspace-untracked');
if (promptRows.length !== 1) errors.push(`expected one workspace-untracked include row, got ${promptRows.length}`);

function walkFiles(directory) {
  if (!existsSync(directory)) return [];
  const files = [];
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const full = join(directory, entry.name);
    if (entry.isDirectory()) files.push(...walkFiles(full));
    else files.push(full);
  }
  return files;
}
for (const file of walkFiles(snapshotRoot)) {
  const row = expectedSnapshotPaths.get(file);
  if (!row) {
    errors.push(`snapshot contains a file that is not in the included manifest: ${file}`);
    continue;
  }
  const actual = createHash('sha256').update(readFileSync(file)).digest('hex').toUpperCase();
  if (row.sha256 && actual !== row.sha256) errors.push(`snapshot hash mismatch: ${row.source_path}`);
}
for (const row of included) {
  const file = join(snapshotRoot, row.component_id, row.source_path);
  if (!existsSync(file) || !statSync(file).isFile()) errors.push(`missing included snapshot copy: ${row.source_path}`);
}
for (const row of excluded) {
  const file = join(snapshotRoot, row.component_id, row.source_path);
  if (existsSync(file)) errors.push(`excluded row is present in the included snapshot: ${row.source_path}`);
}

console.log(JSON.stringify({
  schema: 'personal-os.untracked-source-evidence-verification.v1',
  status: errors.length === 0 ? 'PASS' : 'FAIL',
  included_count: included.length,
  excluded_count: excluded.length,
  excluded_store_file_count: excludedStoreFileCount,
  excluded_store_hashed_rows: excludedStoreRows.length,
  excluded_inventory_only: excluded.length - excludedStoreFileCount,
  errors,
}, null, 2));
process.exit(errors.length === 0 ? 0 : 1);
