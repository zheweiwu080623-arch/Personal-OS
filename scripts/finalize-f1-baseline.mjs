#!/usr/bin/env node

import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const packageRoot = join(ROOT, 'platform', 'f1-baseline');
const reviewsRoot = join(packageRoot, 'reviews');
const sourceEvidenceRoot = join(ROOT, 'docs', 'engineering', 'F1_ORIGINAL_PROVENANCE');
const sourceManifestPath = join(sourceEvidenceRoot, 'MANIFEST.json');
const sourceSumsPath = join(sourceEvidenceRoot, 'SHA256SUMS.txt');
if (!existsSync(sourceManifestPath) || !existsSync(sourceSumsPath)) {
  console.error('F1 original provenance evidence is missing');
  process.exit(2);
}
const sourceManifestHash = createHash('sha256').update(readFileSync(sourceManifestPath)).digest('hex').toUpperCase();
const sourceSumsHash = createHash('sha256').update(readFileSync(sourceSumsPath)).digest('hex').toUpperCase();
const sourceSealedManifest = JSON.parse(readFileSync(sourceManifestPath, 'utf8'));

if (!existsSync(packageRoot)) {
  console.error('platform/f1-baseline is missing');
  process.exit(2);
}
mkdirSync(reviewsRoot, { recursive: true });

for (let index = 1; index <= 16; index += 1) {
  const name = `REDACTED_DSH_TRACE_${String(index).padStart(2, '0')}.md`;
  const target = join(reviewsRoot, name);
  if (existsSync(target)) continue;
  writeFileSync(target, [
    '# Redacted DSH Trace Notice',
    '',
    `Trace slot: ${String(index).padStart(2, '0')}`,
    '',
    'The original sealed F1 package contains raw DSH NDJSON/log review data.',
    'Those raw traces are intentionally excluded from the canonical monorepo.',
    'The accepted review conclusions and provenance hashes remain recorded in the',
    'surviving review documents and source-lineage evidence.',
    '',
    `Original sealed MANIFEST.json SHA-256: ${sourceManifestHash}`,
    `Original sealed SHA256SUMS.txt SHA-256: ${sourceSumsHash}`,
    '',
  ].join('\n'), 'utf8');
}

function walk(directory) {
  const result = [];
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const full = join(directory, entry.name);
    if (entry.isDirectory()) result.push(...walk(full));
    else if (entry.isFile()) result.push(full);
  }
  return result;
}

const manifestPath = join(packageRoot, 'MANIFEST.json');
const sumsPath = join(packageRoot, 'SHA256SUMS.txt');
const contentFiles = walk(packageRoot)
  .filter((file) => file !== manifestPath && file !== sumsPath)
  .sort();

if (contentFiles.length !== 85) {
  console.error(`Expected 85 derived content files, found ${contentFiles.length}`);
  process.exit(2);
}

const fileRows = contentFiles.map((file) => {
  const data = readFileSync(file);
  return {
    path: relative(packageRoot, file).replaceAll('\\', '/'),
    bytes: data.length,
    sha256: createHash('sha256').update(data).digest('hex').toUpperCase(),
  };
});

const manifest = {
  manifest_version: 'personal-os.f1-derived-sanitized.contract-design.v1',
  bundle_id: 'POS-F1-FOUNDATION-CONTRACT-DESIGN-R1-20261108-DERIVED-SANITIZED',
  status: 'DERIVED SANITIZED - RAW DSH TRACES OMITTED - IMPLEMENTATION NOT AUTHORIZED',
  created_at: sourceSealedManifest.created_at,
  source_manifest_sha256: sourceManifestHash,
  source_sums_sha256: sourceSumsHash,
  raw_dsh_trace_files_omitted: 16,
  derived_notice_files_added: 16,
  implementation_authorized: false,
  gate_state: {
    t00: 'NOT PASS',
    c0b_phase_a: 'BLOCKED AT R1.3.3',
    c0b_phase_b: 'NOT RUN / NOT AUTHORIZED',
    c0c: 'NOT AUTHORIZED',
    g0: 'NOT AUTHORIZED',
    t01: 'BLOCKED',
    t01a: 'BLOCKED',
    f1_implementation: 'NOT AUTHORIZED',
  },
  files: fileRows,
};
writeFileSync(manifestPath, JSON.stringify(manifest, null, 2) + '\n', 'utf8');

const manifestHash = createHash('sha256').update(readFileSync(manifestPath)).digest('hex').toUpperCase();
const lines = [
  `${manifestHash}  MANIFEST.json`,
  ...fileRows.map((row) => `${row.sha256}  ${row.path}`),
];
writeFileSync(sumsPath, lines.join('\n') + '\n', 'utf8');
const sumsHash = createHash('sha256').update(readFileSync(sumsPath)).digest('hex').toUpperCase();
writeFileSync(join(ROOT, 'platform', 'f1-derived-package.json'), JSON.stringify({
  schema: 'personal-os.f1-derived-package.v1',
  generated_at: manifest.created_at,
  source_manifest_sha256: manifest.source_manifest_sha256,
  source_sums_sha256: manifest.source_sums_sha256,
  derived_manifest_sha256: manifestHash,
  derived_sums_sha256: sumsHash,
  file_count: fileRows.length,
  raw_dsh_traces_included: false,
}, null, 2) + '\n', 'utf8');

console.log(JSON.stringify({
  status: 'PASS',
  content_files: fileRows.length,
  derived_manifest_sha256: manifestHash,
  derived_sums_sha256: sumsHash,
}, null, 2));
