#!/usr/bin/env node

import { readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { listIndex, readIndexBlobs, sha256 } from './git-tree-hash.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const manifest = JSON.parse(readFileSync(join(ROOT, 'docs', 'engineering', 'source-target-manifest.json'), 'utf8'));
const errors = [];
const index = listIndex(ROOT);
const entries = manifest.entries || [];
const blobs = readIndexBlobs(
  ROOT,
  entries.map((entry) => index.get(entry.target_path)?.objectId).filter(Boolean),
);

function canonicalSha256(buffer, contentType) {
  if (contentType !== 'text') return sha256(buffer);
  let text = buffer.toString('utf8').replaceAll('\r\n', '\n').replaceAll('\r', '\n');
  return sha256(Buffer.from(text, 'utf8'));
}

for (const entry of entries) {
  const indexEntry = index.get(entry.target_path);
  if (!indexEntry) {
    errors.push(`missing committed path: ${entry.target_path}`);
    continue;
  }
  const bytes = blobs.get(indexEntry.objectId);
  const actual = canonicalSha256(bytes, entry.content_type);
  if (actual !== entry.final_expected_sha256) {
    errors.push(`committed canonical hash mismatch: ${entry.target_path}`);
  }
}

const expectedAggregate = entries
  .map((entry) => `${entry.target_path}\0${entry.final_expected_sha256}\n`)
  .sort()
  .join('');
const aggregate = sha256(Buffer.from(expectedAggregate, 'utf8'));
if (aggregate !== manifest.expected_final_tree_sha256) {
  errors.push('expected final source-target aggregate mismatch');
}
if (manifest.content_sanitized_count !== entries.filter((entry) => entry.sanitized).length) {
  errors.push('content_sanitized_count mismatch');
}
if (manifest.sanitized_count !== entries.filter((entry) => entry.final_origin === 'sanitized').length) {
  errors.push('sanitized_count mismatch');
}
if (manifest.overlaid_or_generated_count !== entries.filter((entry) => entry.final_origin === 'overlaid-or-generated').length) {
  errors.push('overlaid_or_generated_count mismatch');
}
if (manifest.unchanged_count !== entries.filter((entry) => entry.final_origin === 'unchanged').length) {
  errors.push('unchanged_count mismatch');
}
const originSum = manifest.sanitized_count + manifest.overlaid_or_generated_count + manifest.unchanged_count;
if (originSum !== manifest.entry_count) {
  errors.push(`origin counts do not sum to entry_count: ${originSum} != ${manifest.entry_count}`);
}

console.log(JSON.stringify({
  schema: 'personal-os.committed-source-target-verification.v1',
  status: errors.length === 0 ? 'PASS' : 'FAIL',
  target_count: entries.length,
  sanitized_count: manifest.sanitized_count,
  content_sanitized_count: manifest.content_sanitized_count,
  overlaid_or_generated_count: manifest.overlaid_or_generated_count,
  unchanged_count: manifest.unchanged_count,
  expected_final_tree_sha256: manifest.expected_final_tree_sha256,
  errors,
}, null, 2));
process.exit(errors.length === 0 ? 0 : 1);
