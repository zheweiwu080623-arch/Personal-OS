#!/usr/bin/env node

import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { cleanGitEnvironment, listIndex, readIndexBlobs, sha256 } from './git-tree-hash.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const allowDirty = process.argv.includes('--allow-dirty');
const manifestPath = join(ROOT, 'docs', 'engineering', 'TARGET_TREE_MANIFEST.json');
const manifestDisplayPath = 'docs/engineering/TARGET_TREE_MANIFEST.json';
const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
const sourceTarget = JSON.parse(readFileSync(join(ROOT, 'docs', 'engineering', 'source-target-manifest.json'), 'utf8'));
const expected = new Map((manifest.entries || []).map((entry) => [entry.path, entry]));
const errors = [];
if (manifest.source_target_expected_tree_sha256 !== sourceTarget.expected_final_tree_sha256) {
  errors.push('source-target expected tree aggregate mismatch');
}
const status = execFileSync('git', ['status', '--porcelain=v1'], {
  cwd: ROOT,
  encoding: 'utf8',
  env: cleanGitEnvironment(),
}).trim();
if (status && !allowDirty) errors.push('working tree must be clean before final-tree verification');
const index = listIndex(ROOT);
const tracked = [...index.keys()].filter((path) => path !== manifestDisplayPath).sort();
const blobs = readIndexBlobs(
  ROOT,
  tracked.map((path) => index.get(path).objectId),
);

for (const path of tracked) {
  const row = expected.get(path);
  if (!row) {
    errors.push(`unmanifested tracked file: ${path}`);
    continue;
  }
  const indexRow = index.get(path);
  const bytes = blobs.get(indexRow.objectId);
  const hash = sha256(bytes);
  if (indexRow.objectId !== row.blob_oid) errors.push(`blob mismatch: ${path}`);
  if (hash !== row.sha256 || bytes.length !== row.bytes) errors.push(`SHA-256 mismatch: ${path}`);
}
for (const path of expected.keys()) {
  if (!tracked.includes(path)) errors.push(`manifested file not tracked: ${path}`);
}

console.log(JSON.stringify({
  schema: 'personal-os.final-tree-verification.v1',
  status: errors.length === 0 ? 'PASS' : 'FAIL',
  tracked_file_count: tracked.length,
  manifest_entry_count: expected.size,
  errors,
}, null, 2));
process.exit(errors.length === 0 ? 0 : 1);
