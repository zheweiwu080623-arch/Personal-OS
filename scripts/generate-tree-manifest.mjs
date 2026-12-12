#!/usr/bin/env node

import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { listIndex, readIndexBlobs, sha256 } from './git-tree-hash.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const outputPath = join(ROOT, 'docs', 'engineering', 'TARGET_TREE_MANIFEST.json');
const displayPath = 'docs/engineering/TARGET_TREE_MANIFEST.json';
const index = listIndex(ROOT);
const rows = [...index.values()]
  .filter((row) => row.path !== displayPath)
  .sort((a, b) => a.path.localeCompare(b.path));
const blobs = readIndexBlobs(ROOT, rows.map((row) => row.objectId));
const entries = rows.map((row) => {
  const bytes = blobs.get(row.objectId);
  return {
    path: row.path,
    blob_oid: row.objectId,
    bytes: bytes.length,
    sha256: sha256(bytes),
  };
});
const manifest = {
  schema: 'personal-os.final-tree-manifest.v1',
  generated_at: new Date().toISOString(),
  entry_count: entries.length,
  source_target_expected_tree_sha256: JSON.parse(
    readFileSync(join(ROOT, 'docs', 'engineering', 'source-target-manifest.json'), 'utf8'),
  ).expected_final_tree_sha256,
  entries,
};
mkdirSync(dirname(outputPath), { recursive: true });
writeFileSync(outputPath, `${JSON.stringify(manifest, null, 2)}\n`, 'utf8');
console.log(JSON.stringify({ status: 'PASS', entry_count: entries.length, output: displayPath }, null, 2));
