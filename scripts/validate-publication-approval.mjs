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
const allowedBranchRefs = new Set([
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
  const [localRef, localSha, remoteRef, remoteSha] = fields;
  if (!allowedBranchRefs.has(localRef) || !allowedBranchRefs.has(remoteRef)) {
    fail(`only approved publication branches may be pushed; got ${localRef} -> ${remoteRef}`);
  }
  if (/^0+$/.test(localSha)) fail('branch deletion pushes are not approved');
  if (localSha !== approval.approved_commit) fail('pushed commit does not match approved_commit');
  if (!/^0+$/.test(remoteSha)) {
    const ancestorCheck = spawnSync('git', ['merge-base', '--is-ancestor', remoteSha, localSha], {
      cwd: root,
      encoding: 'utf8',
    });
    if (ancestorCheck.status !== 0) {
      fail('remote branch is ahead of the approved commit; non-fast-forward/force pushes are not approved');
    }
  }
}

const currentBranch = execFileSync('git', ['branch', '--show-current'], {
  cwd: root,
  encoding: 'utf8',
}).trim();
if (!allowedBranchRefs.has(`refs/heads/${currentBranch}`)) {
  fail(`checked-out branch must be an approved publication branch, got ${currentBranch || '<detached>'}`);
}
const currentHead = execFileSync('git', ['rev-parse', 'HEAD'], {
  cwd: root,
  encoding: 'utf8',
}).trim();
if (currentHead !== approval.approved_commit) fail(`HEAD ${currentHead} does not match approved_commit`);
const currentTree = execFileSync('git', ['rev-parse', 'HEAD^{tree}'], {
  cwd: root,
  encoding: 'utf8',
}).trim();
if (currentTree !== approval.candidate_tree_oid) fail(`HEAD tree ${currentTree} does not match candidate_tree_oid`);
const sourceTargetManifest = JSON.parse(
  readFileSync(join(root, 'docs', 'engineering', 'source-target-manifest.json'), 'utf8'),
);
if (sourceTargetManifest.expected_final_tree_sha256 !== approval.source_target_expected_tree_sha256) {
  fail('source-target aggregate does not match publication approval');
}
const workingTree = execFileSync('git', ['status', '--porcelain=v1'], {
  cwd: root,
  encoding: 'utf8',
}).trim();
if (workingTree) fail('working tree must be clean before public Push');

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
  status: 'APPROVED',
  approval_id: approval.approval_id,
  remote_name: remoteName,
  remote_url: remoteUrl,
  repository: approval.repository,
  target_branch: approval.target_branch,
  components: [...approvedSources],
}, null, 2));
