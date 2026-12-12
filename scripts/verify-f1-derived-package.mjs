#!/usr/bin/env node

import { createHash } from 'node:crypto';
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const packageRoot = join(ROOT, 'platform', 'f1-baseline');
const manifestPath = join(packageRoot, 'MANIFEST.json');
const sumsPath = join(packageRoot, 'SHA256SUMS.txt');
const derivedPath = join(ROOT, 'platform', 'f1-derived-package.json');
const sourceEvidencePath = join(ROOT, 'docs', 'engineering', 'F1_ORIGINAL_PROVENANCE', 'MANIFEST.json');
const errors = [];

for (const file of [manifestPath, sumsPath, derivedPath, sourceEvidencePath]) {
  if (!existsSync(file)) errors.push(`missing ${relative(ROOT, file).replaceAll('\\', '/')}`);
}

if (errors.length === 0) {
  const manifestBytes = readFileSync(manifestPath);
  const sumsBytes = readFileSync(sumsPath);
  const manifest = JSON.parse(manifestBytes.toString('utf8'));
  const derived = JSON.parse(readFileSync(derivedPath, 'utf8'));
  const sourceEvidence = JSON.parse(readFileSync(sourceEvidencePath, 'utf8'));
  const files = manifest.files || [];
  if (manifest.created_at !== sourceEvidence.created_at) {
    errors.push('derived manifest timestamp does not match retained sealed source timestamp');
  }
  if (files.length !== 85) errors.push(`expected 85 derived files, got ${files.length}`);
  if (manifest.implementation_authorized !== false) errors.push('F1 implementation must remain unauthorized');
  if (manifest.raw_dsh_trace_files_omitted !== 16) errors.push('expected 16 omitted raw DSH traces');
  if (derived.file_count !== files.length) errors.push('derived package file count mismatch');

  for (const row of files) {
    const absolute = join(packageRoot, row.path);
    if (!existsSync(absolute)) {
      errors.push(`missing derived file: ${row.path}`);
      continue;
    }
    const bytes = readFileSync(absolute);
    const hash = createHash('sha256').update(bytes).digest('hex').toUpperCase();
    if (hash !== row.sha256) errors.push(`hash mismatch: ${row.path}`);
  }

  const actualManifestHash = createHash('sha256').update(manifestBytes).digest('hex').toUpperCase();
  const actualSumsHash = createHash('sha256').update(sumsBytes).digest('hex').toUpperCase();
  if (actualManifestHash !== derived.derived_manifest_sha256) errors.push('derived manifest hash mismatch');
  if (actualSumsHash !== derived.derived_sums_sha256) errors.push('derived checksum-ledger hash mismatch');

  const reviewFiles = readdirSync(join(packageRoot, 'reviews')).filter((name) => /^REDACTED_DSH_TRACE_\d{2}\.md$/.test(name));
  if (reviewFiles.length !== 16) errors.push(`expected 16 redacted review notices, got ${reviewFiles.length}`);
}

const output = {
  schema: 'personal-os.f1-derived-verification.v1',
  status: errors.length === 0 ? 'PASS' : 'FAIL',
  implementation_authorized: false,
  errors,
};
console.log(JSON.stringify(output, null, 2));
process.exit(errors.length === 0 ? 0 : 1);
