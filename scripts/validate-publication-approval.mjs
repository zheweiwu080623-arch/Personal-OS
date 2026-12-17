#!/usr/bin/env node

import { execFileSync, spawnSync } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

const [remoteName = '', remoteUrl = ''] = process.argv.slice(2);
const root = resolve(process.env.PERSONAL_OS_APPROVAL_ROOT || join(import.meta.dirname, '..'));
const registry = JSON.parse(readFileSync(join(root, 'components.json'), 'utf8'));
const approvalPath = resolve(
  process.env.PERSONAL_OS_PUBLICATION_APPROVAL
    || join(root, 'artifacts', 'publication', 'PUBLICATION_APPROVAL.json'),
);
const targetBranch = 'feat/monorepo-public-snapshot-2026-12-12';
const publicationBranchRefs = new Set([
  'refs/heads/feat/monorepo-public-snapshot-2026-12-12',
  'refs/heads/main',
  'refs/heads/feat/phase-b-schedule-loop',
  'refs/heads/feat/phase-c-multiagent-framework',
]);
const targetRepository = 'zheweiwu080623-arch/Personal-OS';

function fail(message) {
  console.error(`BLOCKED: ${message}`);
  process.exit(1);
}

function git(args) {
  return execFileSync('git', args, {
    cwd: root,
    encoding: 'utf8',
  }).trim();
}

function isZeroSha(value) {
  return /^0+$/.test(String(value || ''));
}

function isAncestor(ancestor, descendant) {
  return spawnSync('git', ['merge-base', '--is-ancestor', ancestor, descendant], {
    cwd: root,
    encoding: 'utf8',
  }).status === 0;
}

function validateDevelopmentAuthorization(approval, pushedRefs) {
  const policy = approval.development_branch_policy;
  if (!policy || typeof policy !== 'object') {
    fail('development branch authorization is missing from publication approval');
  }
  if (policy.status !== 'AUTHORIZED') {
    fail(`development branch authorization is not AUTHORIZED, got ${policy.status || '<empty>'}`);
  }
  if (policy.repository !== targetRepository) {
    fail('development branch authorization repository does not match');
  }
  if (policy.mode !== 'FAST_FORWARD_FROM_APPROVED_BASELINE') {
    fail(`unsupported development branch authorization mode: ${policy.mode || '<empty>'}`);
  }
  if (policy.baseline_commit !== approval.approved_commit) {
    fail('development branch baseline must match the approved publication commit');
  }
  if (!policy.authorized_by || !policy.authorized_at || !policy.authorization_ref) {
    fail('development branch authorization requires authorizer, time and reference');
  }
  const allowed = Array.isArray(policy.allowed_refs) ? policy.allowed_refs : [];
  if (!allowed.length || allowed.some((ref) => (
    !/^refs\/heads\/frontend\/[A-Za-z0-9._/-]+$/.test(String(ref || ''))
    || String(ref).includes('..')
    || publicationBranchRefs.has(ref)
  ))) {
    fail('development branch authorization contains an invalid or release ref');
  }
  const allowedSet = new Set(allowed);
  if (pushedRefs.some(([localRef, , remoteRef]) => (
    localRef !== remoteRef || !allowedSet.has(localRef)
  ))) {
    fail('push contains a development ref outside the owner authorization');
  }
  for (const [localRef, localSha, , remoteSha] of pushedRefs) {
    if (isZeroSha(localSha)) fail('branch deletion pushes are not approved');
    if (!/^[0-9a-f]{40}$/i.test(localSha)) fail(`invalid local commit for ${localRef}`);
    if (!isAncestor(policy.baseline_commit, localSha)) {
      fail(`development push ${localRef} is not a descendant of approved baseline ${policy.baseline_commit}`);
    }
    if (!isZeroSha(remoteSha) && !isAncestor(remoteSha, localSha)) {
      fail(`development push ${localRef} is not a fast-forward`);
    }
  }
  return { allowedSet, policy };
}

if (!existsSync(approvalPath)) fail('PUBLICATION_APPROVAL.json is required');
const approval = JSON.parse(readFileSync(approvalPath, 'utf8'));

if (remoteName !== 'origin') fail(`remote name must be origin, got ${remoteName || '<empty>'}`);
const acceptedRemotes = new Set([
  `https://github.com/${targetRepository}`,
  `https://github.com/${targetRepository}.git`,
  `${['git', 'github.com:'].join('@')}${targetRepository}.git`,
]);
if (!acceptedRemotes.has(remoteUrl.replace(/\/$/, ''))) {
  fail('remote URL does not match the target repository');
}
if (approval.status !== 'APPROVED') fail('publication approval is not APPROVED');
if (!approval.approval_id) fail('approval_id is required');
if (approval.repository !== targetRepository) fail('repository does not match');
if (approval.target_branch !== targetBranch) fail('target branch does not match');
if (!approval.approved_by || !approval.approved_at) fail('approver and approval time are required');
if (!approval.dsh_final_review_ref) fail('DSH final review reference is required');
if (!/^[0-9a-f]{40}$/i.test(approval.approved_commit || '')) fail('approved_commit must be a 40-hex Git commit');
if (!/^[0-9a-f]{40}$/i.test(approval.candidate_tree_oid || '')) fail('candidate_tree_oid must be a 40-hex Git tree');
if (!/^[0-9A-F]{64}$/i.test(approval.source_target_expected_tree_sha256 || '')) {
  fail('source_target_expected_tree_sha256 must be a SHA-256 value');
}

if (process.stdin.isTTY) fail('pre-push refs are required on stdin');
const pushedRefs = readFileSync(0, 'utf8')
  .split(/\r?\n/)
  .filter(Boolean)
  .map((line) => line.trim().split(/\s+/));
if (pushedRefs.length === 0) fail('no pushed refs were supplied');
for (const fields of pushedRefs) {
  if (fields.length !== 4) fail(`invalid pre-push ref record: ${fields.join(' ')}`);
}

const publicationPush = pushedRefs.every(([localRef, , remoteRef]) => (
  publicationBranchRefs.has(localRef) && publicationBranchRefs.has(remoteRef)
));
const developmentPush = !publicationPush && pushedRefs.every(([localRef, , remoteRef]) => (
  localRef.startsWith('refs/heads/frontend/') && localRef === remoteRef
));
if (!publicationPush && !developmentPush) {
  const [localRef, , remoteRef] = pushedRefs[0];
  fail(`only approved publication branches may be pushed; got ${localRef} -> ${remoteRef}`);
}

const currentBranch = git(['branch', '--show-current']);
const workingTree = git(['status', '--porcelain=v1']);
if (workingTree) fail('working tree must be clean before public Push');

if (developmentPush) {
  const authorization = validateDevelopmentAuthorization(approval, pushedRefs);
  if (!authorization.allowedSet.has(`refs/heads/${currentBranch}`)) {
    fail(`checked-out branch is not owner-authorized for development push, got ${currentBranch || '<detached>'}`);
  }
  const currentHead = git(['rev-parse', 'HEAD']);
  if (!isAncestor(authorization.policy.baseline_commit, currentHead)) {
    fail('checked-out development HEAD is not a descendant of the approved baseline');
  }
  const privacyScript = join(root, 'scripts', 'scan-private-data.mjs');
  if (!existsSync(privacyScript)) fail('development branch privacy scanner is unavailable');
  const privacy = spawnSync(process.execPath, [privacyScript, '--enforce-fixtures'], {
    cwd: root,
    encoding: 'utf8',
  });
  if (privacy.status !== 0) {
    fail(`development branch privacy scan failed: ${(privacy.stderr || privacy.stdout || '').slice(-500)}`);
  }
} else {
  for (const [localRef, localSha, remoteRef, remoteSha] of pushedRefs) {
    if (!publicationBranchRefs.has(localRef) || !publicationBranchRefs.has(remoteRef)) {
      fail(`only approved publication branches may be pushed; got ${localRef} -> ${remoteRef}`);
    }
    if (isZeroSha(localSha)) fail('branch deletion pushes are not approved');
    if (localSha !== approval.approved_commit) fail('pushed commit does not match approved_commit');
    if (!isZeroSha(remoteSha) && !isAncestor(remoteSha, localSha)) {
      fail('remote branch is ahead of the approved commit; non-fast-forward/force pushes are not approved');
    }
  }
  if (!publicationBranchRefs.has(`refs/heads/${currentBranch}`)) {
    fail(`checked-out branch must be an approved publication branch, got ${currentBranch || '<detached>'}`);
  }
  const currentHead = git(['rev-parse', 'HEAD']);
  if (currentHead !== approval.approved_commit) fail(`HEAD ${currentHead} does not match approved_commit`);
  const currentTree = git(['rev-parse', 'HEAD^{tree}']);
  if (currentTree !== approval.candidate_tree_oid) {
    fail(`HEAD tree ${currentTree} does not match candidate_tree_oid`);
  }
  const sourceTargetManifest = JSON.parse(
    readFileSync(join(root, 'docs', 'engineering', 'source-target-manifest.json'), 'utf8'),
  );
  if (sourceTargetManifest.expected_final_tree_sha256 !== approval.source_target_expected_tree_sha256) {
    fail('source-target aggregate does not match publication approval');
  }
}

const pushable = registry.components.filter((component) => component.visibility !== 'Not Located');
const approvedSources = new Set(approval.source_scope || []);
for (const component of pushable) {
  if (!approvedSources.has(component.id)) fail(`source scope missing ${component.id}`);
  if (component.license.status !== 'Declared') fail(`license unresolved for ${component.id}`);
}
if (approvedSources.size !== pushable.length) fail('source scope contains unknown or extra components');

const approvedLicenses = new Set(approval.license_scope || []);
for (const component of pushable) {
  if (!approvedLicenses.has(component.id)) fail(`license scope missing ${component.id}`);
}
const blockedPaths = pushable.flatMap((component) => component.public_redistribution_blocked_paths || []);
if (blockedPaths.length > 0) {
  fail(`public redistribution blocked paths remain: ${blockedPaths.join(', ')}`);
}

if (registry.repository.public_push_gate !== 'Allowed') {
  fail(`registry public_push_gate must be Allowed, got ${registry.repository.public_push_gate}`);
}

console.log(JSON.stringify({
  status: developmentPush ? 'AUTHORIZED_DEVELOPMENT_PUSH' : 'APPROVED',
  approval_id: approval.approval_id,
  remote_name: remoteName,
  remote_url: remoteUrl,
  repository: approval.repository,
  components: [...approvedSources],
  development_refs: developmentPush
    ? pushedRefs.map(([localRef]) => localRef)
    : undefined,
}, null, 2));
