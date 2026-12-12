#!/usr/bin/env node

import { existsSync, readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const manifest = JSON.parse(readFileSync(join(ROOT, 'docs', 'engineering', 'source-target-manifest.json'), 'utf8'));
const errors = [];
const workspace = resolve(process.env.PERSONAL_OS_WORKSPACE_ROOT || ROOT);
const audit = join(workspace, 'work', 'audits', '2026-12-10-monorepo-consolidation', 'private-audit');
const fullManifestPath = join(audit, 'FULL_SOURCE_MANIFEST.json');
const bindingPath = join(audit, 'SOURCE_BYTES_BINDING.json');
let baselineBinding = null;
let fullManifest = null;

for (const entry of manifest.entries || []) {
  if (!['component-repository-or-snapshot', 'external-snapshot', 'workspace-untracked'].includes(entry.source_scope)) {
    errors.push(`invalid source_scope for ${entry.target_path}`);
  }
  if (entry.source_scope === 'workspace-untracked' && entry.source_commit !== null) {
    errors.push(`workspace-untracked source must not claim a Git commit: ${entry.source_path}`);
  }
  if (entry.source_scope === 'external-snapshot' && entry.source_commit !== null) {
    errors.push(`external snapshot must not claim a Git commit: ${entry.source_path}`);
  }
  if (entry.source_commit !== null && !/^[0-9a-f]{40}(?:[0-9a-f]{24})?$/i.test(entry.source_commit)) {
    errors.push(`invalid source commit for ${entry.source_path}`);
  }
}

const workspacePrompt = (manifest.entries || []).find(
  (entry) => entry.target_path === 'work/ops/prompts/LEARNING_ROLE_PROMPTS.json',
);
if (!workspacePrompt) {
  errors.push('missing workspace learning prompt lineage entry');
} else {
  if (workspacePrompt.source_scope !== 'workspace-untracked') errors.push('learning prompt source_scope mismatch');
  if (workspacePrompt.source_commit !== null) errors.push('learning prompt source_commit must be null');
}

if (existsSync(fullManifestPath)) {
  fullManifest = JSON.parse(readFileSync(fullManifestPath, 'utf8'));
  const fullByKey = new Map(
    fullManifest.map((entry) => [
      `${entry.component_id}\0${String(entry.relative_path).replaceAll('\\', '/')}`,
      entry.sha256,
    ]),
  );
  let compared = 0;
  for (const entry of manifest.entries || []) {
    if (entry.component_id === 'f1-contract-baseline') continue;
    if (entry.source_scope === 'workspace-untracked') continue;
    const baseline = fullByKey.get(`${entry.component_id}\0${entry.source_path}`);
    if (!baseline) {
      errors.push(`source lineage has no full-manifest baseline: ${entry.source_path}`);
      continue;
    }
    if (baseline !== entry.source_sha256) {
      errors.push(`full-manifest source hash mismatch: ${entry.source_path}`);
    }
    compared += 1;
  }
  baselineBinding = {
    full_manifest_entries: fullManifest.length,
    compared_source_entries: compared,
  };
}

if (existsSync(bindingPath)) {
  const binding = JSON.parse(readFileSync(bindingPath, 'utf8'));
  const dispositionPath = join(audit, 'SOURCE_DISPOSITION.json');
  const disposition = existsSync(dispositionPath)
    ? JSON.parse(readFileSync(dispositionPath, 'utf8'))
    : null;
  const bindingErrors = [];
  if (binding.full_manifest_file_count !== fullManifest?.length) {
    bindingErrors.push('source-bytes-binding full manifest count mismatch');
  }
  for (const component of binding.components || []) {
    const fromFull = new Map();
    for (const entry of fullManifest || []) {
      if (entry.component_id === component.component_id) fromFull.set(entry.relative_path, entry.sha256);
    }
    if (fromFull.size !== component.full_manifest_file_count) {
      bindingErrors.push(`source-bytes-binding count mismatch: ${component.component_id}`);
    }
    const recomputed = createHash('sha256').update(
      [...fromFull.entries()]
        .map(([path, hash]) => `${String(path).replaceAll('\\', '/')}\0${hash}\n`)
        .sort()
        .join(''),
    ).digest('hex').toUpperCase();
    if (recomputed !== component.full_manifest_tree_sha256) {
      bindingErrors.push(`source-bytes-binding aggregate mismatch: ${component.component_id}`);
    }
    if (disposition) {
      const dispositionRows = disposition.filter((entry) => entry.component_id === component.component_id);
      const includedRows = dispositionRows.filter((entry) => entry.decision === 'include');
      const excludedRows = dispositionRows.filter((entry) => entry.decision !== 'include');
      const fullPaths = new Set(
        [...fromFull.keys()].map((path) => String(path).replaceAll('\\', '/')),
      );
      const workspaceRows = includedRows.filter(
        (entry) => !fullPaths.has(String(entry.source_path).replaceAll('\\', '/')),
      );
      const reconciled = includedRows.length + excludedRows.length - workspaceRows.length;
      if (reconciled !== component.full_manifest_file_count) {
        bindingErrors.push(
          `source-bytes-binding reconciliation mismatch: ${component.component_id} `
          + `(included ${includedRows.length} + excluded ${excludedRows.length} `
          + `- workspace ${workspaceRows.length} != full ${component.full_manifest_file_count})`,
        );
      }
      if (workspaceRows.length !== (component.disposition_workspace_rows ?? 0)) {
        bindingErrors.push(`source-bytes-binding workspace-row mismatch: ${component.component_id}`);
      }
    }
  }
  baselineBinding = { ...(baselineBinding || {}), source_bytes_binding: bindingErrors.length === 0 ? 'PASS' : 'FAIL' };
  errors.push(...bindingErrors);
}

const bindingVerified = Boolean(existsSync(fullManifestPath) && existsSync(bindingPath));
const status = errors.length > 0
  ? 'FAIL'
  : bindingVerified
    ? 'PASS'
    : 'PASS_WITH_DECLARED_NOT_RUN';
console.log(JSON.stringify({
  schema: 'personal-os.source-lineage-verification.v1',
  status,
  entry_count: manifest.entries?.length || 0,
  baseline_binding: baselineBinding
    || {
      compared_source_entries: null,
      not_run_reason: 'private audit evidence is not present in a clean clone',
    },
  errors,
}, null, 2));
process.exit(errors.length === 0 ? 0 : 1);
