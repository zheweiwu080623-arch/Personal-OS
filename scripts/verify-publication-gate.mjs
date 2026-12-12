#!/usr/bin/env node

import { execFileSync, spawnSync } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const SCRIPT_DIR = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(process.env.PERSONAL_OS_APPROVAL_ROOT || join(SCRIPT_DIR, '..'));
const approvalPath = resolve(
  process.env.PERSONAL_OS_PUBLICATION_APPROVAL
    || join(ROOT, 'artifacts', 'publication', 'PUBLICATION_APPROVAL.json'),
);
const repository = 'zheweiwu080623-arch/Personal-OS';
const targetBranch = 'feat/monorepo-public-snapshot-2026-12-12';
const privateFlagIndex = process.argv.indexOf('--repository-private');
const repositoryPrivateValue = privateFlagIndex >= 0 ? process.argv[privateFlagIndex + 1] : null;
const errors = [];

if (!['true', 'false'].includes(repositoryPrivateValue)) {
  errors.push('--repository-private must be true or false');
}

const registry = JSON.parse(readFileSync(join(ROOT, 'components.json'), 'utf8'));
const pushable = registry.components.filter((component) => component.visibility !== 'Not Located');
const unlicensed = pushable.filter((component) => component.license.status !== 'Declared');
const approvalExists = existsSync(approvalPath);
const approval = approvalExists ? JSON.parse(readFileSync(approvalPath, 'utf8')) : null;

const licenseCheck = spawnSync(process.execPath, [join(SCRIPT_DIR, 'verify-license-scope.mjs')], {
  cwd: SCRIPT_DIR,
  encoding: 'utf8',
  env: { ...process.env, PERSONAL_OS_APPROVAL_ROOT: ROOT },
});
if (licenseCheck.status !== 0) {
  errors.push(`license verification failed: ${(licenseCheck.stderr || licenseCheck.stdout || '').trim()}`);
}

if (registry.repository.public_push_gate !== 'Allowed') {
  if (approval?.status === 'APPROVED') {
    errors.push('PUBLICATION_APPROVAL.json cannot be APPROVED while registry public_push_gate is blocked');
  }
  if (repositoryPrivateValue === 'false') {
    errors.push('public repository cannot receive the full source set before the publication gate is allowed');
  }
} else {
  for (const component of pushable) {
    const blockedPaths = component.public_redistribution_blocked_paths || [];
    if (blockedPaths.length > 0) {
      errors.push(`public redistribution remains blocked for ${component.id}: ${blockedPaths.join(', ')}`);
    }
  }
  if (!approvalExists) errors.push('PUBLICATION_APPROVAL.json is required when the publication gate is Allowed');
  if (approval && approval.status !== 'APPROVED') errors.push('publication approval is not APPROVED');
  if (approval) {
    if (!approval.approval_id) errors.push('publication approval_id is required');
    if (approval.repository !== repository) errors.push('publication repository does not match');
    if (approval.target_branch !== targetBranch) errors.push('publication target branch does not match');
    if (!approval.approved_by || !approval.approved_at) errors.push('publication approver and time are required');
    if (!approval.dsh_final_review_ref) errors.push('publication DSH final review reference is required');
    if (!/^[0-9a-f]{40}$/i.test(approval.approved_commit || '')) errors.push('approved_commit must be a Git commit');
    if (!/^[0-9a-f]{40}$/i.test(approval.candidate_tree_oid || '')) errors.push('candidate_tree_oid must be a Git tree');
    if (!/^[0-9A-F]{64}$/i.test(approval.source_target_expected_tree_sha256 || '')) {
      errors.push('source_target_expected_tree_sha256 must be a SHA-256 value');
    }
    const sourceScope = new Set(approval.source_scope || []);
    const licenseScope = new Set(approval.license_scope || []);
    for (const component of pushable) {
      if (!sourceScope.has(component.id)) errors.push(`publication source scope missing ${component.id}`);
      if (!licenseScope.has(component.id)) errors.push(`publication license scope missing ${component.id}`);
    }
    if (sourceScope.size !== pushable.length) errors.push('publication source scope contains unknown or extra components');
    if (licenseScope.size !== pushable.length) errors.push('publication license scope contains unknown or extra components');
    if (existsSync(join(ROOT, '.git'))) {
      const currentHead = execFileSync('git', ['rev-parse', 'HEAD'], { cwd: ROOT, encoding: 'utf8' }).trim();
      const currentTree = execFileSync('git', ['rev-parse', 'HEAD^{tree}'], { cwd: ROOT, encoding: 'utf8' }).trim();
      if (currentHead !== approval.approved_commit) errors.push('HEAD does not match approved_commit');
      if (currentTree !== approval.candidate_tree_oid) errors.push('HEAD tree does not match candidate_tree_oid');
      const sourceTargetPath = join(ROOT, 'docs', 'engineering', 'source-target-manifest.json');
      if (!existsSync(sourceTargetPath)) {
        errors.push('source-target manifest is required for approval binding');
      } else {
        const sourceTarget = JSON.parse(readFileSync(sourceTargetPath, 'utf8'));
        if (sourceTarget.expected_final_tree_sha256 !== approval.source_target_expected_tree_sha256) {
          errors.push('source-target aggregate does not match approval');
        }
      }
    }
  }
  for (const component of unlicensed) {
    errors.push(`publication requires a declared license for ${component.id}`);
  }
}

const status = errors.length > 0
  ? 'FAIL'
  : registry.repository.public_push_gate === 'Allowed'
    ? 'PUBLIC_PUSH_APPROVED'
    : 'PRIVATE_CI_ALLOWED_PUBLIC_PUSH_BLOCKED';

console.log(JSON.stringify({
  schema: 'personal-os.publication-gate-verification.v1',
  status,
  repository_private: repositoryPrivateValue === 'true',
  registry_public_push_gate: registry.repository.public_push_gate,
  approval_present: approvalExists,
  approval_status: approval?.status || null,
  unlicensed_components: unlicensed.map((component) => component.id),
  license_verification: JSON.parse(licenseCheck.stdout || '{}'),
  errors,
}, null, 2));
process.exit(errors.length === 0 ? 0 : 1);
