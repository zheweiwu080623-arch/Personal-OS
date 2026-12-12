import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, dirname, join, resolve } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
const VALIDATOR = join(ROOT, 'scripts', 'validate-publication-approval.mjs');
const TARGET_BRANCH = 'feat/monorepo-public-snapshot-2026-12-12';
const REPOSITORY = 'zheweiwu080623-arch/Personal-OS';

function run(command, args, options = {}) {
  return spawnSync(command, args, {
    encoding: 'utf8',
    ...options,
  });
}

function initRepo(gate, withApproval) {
  const root = mkdtempSync(join(tmpdir(), 'personal-os-publication-guard-'));
  const approvalPath = join(dirname(root), `${basename(root)}-approval.json`);
  run('git', ['init', '-b', TARGET_BRANCH], { cwd: root });
  run('git', ['config', 'user.name', 'Guard Test'], { cwd: root });
  run('git', ['config', 'user.email', 'guard@example.invalid'], { cwd: root });
  writeFileSync(join(root, 'README.md'), 'guard test\n');
  writeFileSync(join(root, 'components.json'), JSON.stringify({
    repository: { name: 'Personal-OS', public_push_gate: gate },
    components: [{
      id: 'cairn',
      visibility: 'Private',
      license: { status: 'Declared' },
    }],
  }));
  mkdirSync(join(root, 'docs', 'engineering'), { recursive: true });
  const sourceTargetHash = 'A'.repeat(64);
  writeFileSync(join(root, 'docs', 'engineering', 'source-target-manifest.json'), JSON.stringify({
    expected_final_tree_sha256: sourceTargetHash,
  }));
  run('git', ['add', '-A'], { cwd: root });
  run('git', ['commit', '-m', 'guard fixture'], { cwd: root });
  if (withApproval) {
    const approvedCommit = run('git', ['rev-parse', 'HEAD'], { cwd: root }).stdout.trim();
    const candidateTreeOid = run('git', ['rev-parse', 'HEAD^{tree}'], { cwd: root }).stdout.trim();
    writeFileSync(approvalPath, JSON.stringify({
      schema: 'personal-os.publication-approval.v1',
      status: 'APPROVED',
      approval_id: 'test-approval',
      repository: REPOSITORY,
      target_branch: TARGET_BRANCH,
      approved_commit: approvedCommit,
      candidate_tree_oid: candidateTreeOid,
      source_target_expected_tree_sha256: sourceTargetHash,
      source_scope: ['cairn'],
      license_scope: ['cairn'],
      dsh_final_review_ref: 'test-dsh-final',
      approved_by: 'test-user',
      approved_at: '2026-12-10T00:00:00+08:00',
    }));
  }
  return { root, approvalPath };
}

function invoke(root, approvalPath, { remoteRef = TARGET_BRANCH, remoteUrl = `https://github.com/${REPOSITORY}.git`, approvedCommit, remoteSha = '0'.repeat(40) } = {}) {
  const head = run('git', ['rev-parse', 'HEAD'], { cwd: root }).stdout.trim();
  return run(process.execPath, [VALIDATOR, 'origin', remoteUrl], {
    cwd: root,
    env: {
      ...process.env,
      PERSONAL_OS_APPROVAL_ROOT: root,
      PERSONAL_OS_PUBLICATION_APPROVAL: approvalPath,
    },
    input: `refs/heads/${remoteRef} ${approvedCommit || head} refs/heads/${remoteRef} ${remoteSha}\n`,
  });
}

test('blocked gate rejects a push without approval', () => {
  const { root, approvalPath } = initRepo('Blocked', false);
  const result = invoke(root, approvalPath);
  assert.equal(result.status, 1);
  assert.match(result.stderr, /APPROVED|approval/i);
});

test('approved gate permits the publication branches and rejects others', () => {
  const { root, approvalPath } = initRepo('Allowed', true);
  const allowed = invoke(root, approvalPath);
  assert.equal(allowed.status, 0, allowed.stderr || allowed.stdout);
  const mainPush = invoke(root, approvalPath, { remoteRef: 'main' });
  assert.equal(mainPush.status, 0, mainPush.stderr || mainPush.stdout);
  const wrong = invoke(root, approvalPath, { remoteRef: 'docs/personal-os-portfolio-remediation' });
  assert.equal(wrong.status, 1);
  assert.match(wrong.stderr, /only approved publication branches may be pushed/);
});

test('guard rejects fork remote and stale commit binding', () => {
  const fork = initRepo('Allowed', true);
  const forkResult = invoke(fork.root, fork.approvalPath, {
    remoteUrl: `https://github.com/example/prefix-${REPOSITORY}.git`,
  });
  assert.equal(forkResult.status, 1);
  assert.match(forkResult.stderr, /remote URL does not match/);

  const stale = initRepo('Allowed', true);
  const staleResult = invoke(stale.root, stale.approvalPath, { approvedCommit: '1'.repeat(40) });
  assert.equal(staleResult.status, 1);
  assert.match(staleResult.stderr, /pushed commit does not match approved_commit/);
});

test('guard rejects a remote branch ahead of the approved commit', () => {
  const { root, approvalPath } = initRepo('Allowed', true);
  writeFileSync(join(root, 'newer.txt'), 'remote advanced\n');
  run('git', ['add', '-A'], { cwd: root });
  run('git', ['commit', '-m', 'remote advanced'], { cwd: root });
  const ahead = run('git', ['rev-parse', 'HEAD'], { cwd: root }).stdout.trim();
  const approved = JSON.parse(readFileSync(approvalPath, 'utf8')).approved_commit;
  const result = invoke(root, approvalPath, { approvedCommit: approved, remoteSha: ahead });
  assert.equal(result.status, 1);
  assert.match(result.stderr, /non-fast-forward|ancestor/);
});
