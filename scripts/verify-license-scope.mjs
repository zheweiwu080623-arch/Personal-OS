#!/usr/bin/env node

import { existsSync, readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(process.env.PERSONAL_OS_APPROVAL_ROOT || join(dirname(fileURLToPath(import.meta.url)), '..'));
const registry = JSON.parse(readFileSync(join(ROOT, 'components.json'), 'utf8'));
const notices = readFileSync(join(ROOT, 'THIRD_PARTY_NOTICES.md'), 'utf8');
const licenseHashesPath = join(ROOT, 'docs', 'engineering', 'LICENSE_FILE_HASHES.json');
const errors = [];
const cairn = registry.components.find((component) => component.id === 'cairn');
const pushable = registry.components.filter((component) => component.visibility !== 'Not Located');
const blockedComponents = pushable
  .filter((component) => component.license.status !== 'Declared')
  .map((component) => ({
    id: component.id,
    license_status: component.license.status,
    public_redistribution: 'blocked',
  }));
const declaredComponents = pushable
  .filter((component) => component.license.status === 'Declared')
  .map((component) => component.id);
const publicationReady = registry.repository.public_push_gate === 'Allowed' && blockedComponents.length === 0;
const licenseHashes = existsSync(licenseHashesPath)
  ? JSON.parse(readFileSync(licenseHashesPath, 'utf8'))
  : null;

for (const component of pushable.filter((candidate) => candidate.license.status === 'Declared')) {
  if (!component.license.spdx || !/^[A-Za-z0-9.()+\- ]+$/.test(component.license.spdx)) {
    errors.push(`declared component requires a non-null SPDX expression: ${component.id}`);
  }
  if (!Array.isArray(component.license.paths) || component.license.paths.length === 0) {
    errors.push(`declared component requires at least one license path: ${component.id}`);
    continue;
  }
  if (!component.path) {
    errors.push(`declared component has no source path: ${component.id}`);
    continue;
  }
  for (const path of component.license.paths) {
    if (!existsSync(join(ROOT, component.path, path))) {
      errors.push(`missing license path for ${component.id}: ${path}`);
    }
  }
}

if (!licenseHashes) {
  errors.push('LICENSE_FILE_HASHES.json is required');
} else {
  if (licenseHashes.schema !== 'personal-os.license-file-hashes.v2') {
    errors.push(`unsupported license hash schema: ${licenseHashes.schema || 'missing'}`);
  }
  for (const entry of licenseHashes.entries || []) {
    const absolute = join(ROOT, entry.path);
    if (!existsSync(absolute)) {
      errors.push(`missing audited license file: ${entry.path}`);
      continue;
    }
    const actual = createHash('sha256')
      .update(readFileSync(absolute))
      .digest('hex')
      .toUpperCase();
    if (actual !== entry.sha256) errors.push(`license file hash mismatch: ${entry.path}`);
    if (entry.id !== 'license_scope') {
      const copyright = readFileSync(absolute, 'utf8')
        .split(/\r?\n/)
        .find((line) => /^Copyright \(c\)/.test(line));
      const actualCopyright = copyright
        ? createHash('sha256').update(copyright, 'utf8').digest('hex').toUpperCase()
        : null;
      if (!entry.copyright_sha256 || actualCopyright !== entry.copyright_sha256) {
        errors.push(`license copyright notice mismatch: ${entry.path}`);
      }
    }
  }
}

for (const path of cairn?.license?.paths || []) {
  const absolute = join(ROOT, cairn.path, path);
  if (!existsSync(absolute)) errors.push(`missing Cairn license path: ${path}`);
}
for (const item of cairn?.license?.third_party || []) {
  if (!notices.includes(item.name)) errors.push(`third-party notice missing name: ${item.name}`);
  if (!notices.includes(item.path)) errors.push(`third-party notice missing path: ${item.path}`);
  if (!notices.includes(item.license)) errors.push(`third-party notice missing license: ${item.license}`);
}
if (!notices.includes('package-lock.json')) errors.push('notice must mention the included Cairn lockfile');
if (!notices.includes('MIT AND (MPL-2.0 OR Apache-2.0)')) errors.push('notice must state aggregate Cairn distribution expression');

console.log(JSON.stringify({
  schema: 'personal-os.license-scope-verification.v1',
  status: errors.length > 0
    ? 'FAIL'
    : publicationReady
      ? 'PASS'
      : 'PARTIAL_PUBLICATION_BLOCKED',
  public_push_gate: registry.repository.public_push_gate,
  declared_components: declaredComponents,
  public_redistribution_blocked_components: blockedComponents,
  pending_publication_approval_components: pushable.map((component) => component.id),
  cairn_license_paths: cairn?.license?.paths?.length || 0,
  third_party_entries: cairn?.license?.third_party?.length || 0,
  license_file_hashes_checked: licenseHashes?.entries?.length || 0,
  license_files: (licenseHashes?.entries || []).map(({ id, path, sha256 }) => ({ id, path, sha256 })),
  errors,
}, null, 2));
process.exit(errors.length === 0 ? 0 : 1);
