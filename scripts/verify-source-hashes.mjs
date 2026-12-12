#!/usr/bin/env node

import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(process.env.PERSONAL_OS_APPROVAL_ROOT || join(dirname(fileURLToPath(import.meta.url)), '..'));
const manifestPath = join(ROOT, 'docs', 'engineering', 'source-target-manifest.json');
const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
const errors = [];
const seen = new Set();

function sha256(buffer) {
  return createHash('sha256').update(buffer).digest('hex').toUpperCase();
}

function canonicalSha256(buffer, contentType) {
  if (contentType !== 'text') return sha256(buffer);
  let text = buffer.toString('utf8').replaceAll('\r\n', '\n').replaceAll('\r', '\n');
  return sha256(Buffer.from(text, 'utf8'));
}

for (const entry of manifest.entries || []) {
  if (seen.has(entry.target_path)) {
    errors.push(`duplicate target path: ${entry.target_path}`);
    continue;
  }
  seen.add(entry.target_path);
  const absolute = join(ROOT, entry.target_path);
  if (!existsSync(absolute)) {
    errors.push(`missing target: ${entry.target_path}`);
    continue;
  }
  const actual = canonicalSha256(readFileSync(absolute), entry.content_type);
  if (actual !== entry.final_expected_sha256) {
    errors.push(`target hash mismatch: ${entry.target_path}`);
  }
}

console.log(JSON.stringify({
  schema: 'personal-os.source-target-verification.v1',
  status: errors.length === 0 ? 'PASS' : 'FAIL',
  target_count: seen.size,
  errors,
}, null, 2));
process.exit(errors.length === 0 ? 0 : 1);
