#!/usr/bin/env node

import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(process.env.PERSONAL_OS_APPROVAL_ROOT || join(dirname(fileURLToPath(import.meta.url)), '..'));
const evidenceRoot = join(ROOT, 'docs', 'engineering', 'F1_ORIGINAL_PROVENANCE');
const manifestPath = join(evidenceRoot, 'MANIFEST.json');
const sumsPath = join(evidenceRoot, 'SHA256SUMS.txt');
const expected = {
  manifest: 'C99C671D67B90393468882789BD1C83DC0B33B3A808F1994A869D22430A0585F',
  sums: '718CFC3C41285B61A0CA24402731EBA03E9C648CBF185F3292BA440B5B1D2A9C',
};
const errors = [];

function hash(path) {
  return createHash('sha256').update(readFileSync(path)).digest('hex').toUpperCase();
}

for (const [label, path] of [['manifest', manifestPath], ['sums', sumsPath]]) {
  if (!existsSync(path)) {
    errors.push(`missing ${label}: ${path}`);
  }
}
const actual = {
  manifest: existsSync(manifestPath) ? hash(manifestPath) : null,
  sums: existsSync(sumsPath) ? hash(sumsPath) : null,
};
if (actual.manifest && actual.manifest !== expected.manifest) errors.push('original sealed MANIFEST hash mismatch');
if (actual.sums && actual.sums !== expected.sums) errors.push('original sealed SHA256SUMS hash mismatch');

console.log(JSON.stringify({
  schema: 'personal-os.f1-source-evidence-verification.v1',
  status: errors.length === 0 ? 'PASS' : 'FAIL',
  expected,
  actual,
  errors,
}, null, 2));
process.exit(errors.length === 0 ? 0 : 1);
