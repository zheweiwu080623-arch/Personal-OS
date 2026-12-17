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

function initRepo(gate, withApproval, { developmentPolicy = false } = {}) {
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
  if (developmentPolicy) {
    mkdirSync(join(root, 'scripts'), { recursive: true });
    writeFileSync(
      join(root, 'scripts', 'scan-private-data.mjs'),
      "process.exit(process.env.GUARD_TEST_PRIVACY_FAIL === '1' ? 1 : 0);\n",
    );
  }
  run('git', ['add', '-A'], { cwd: root });
  run('git', ['commit', '-m', 'guard fixture'], { cwd: root });
  if (withApproval) {
    const approvedCommit = run('git', ['rev-parse', 'HEAD'], { cwd: root }).stdout.trim();
    const candidateTreeOid = run('git', ['rev-parse', 'HEAD^{tree}'], { cwd: root }).stdout.trim();
    const approval = {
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
    };
    if (developmentPolicy) {
      approval.development_branch_policy = {
        status: 'AUTHORIZED',
        repository: REPOSITORY,
        mode: 'FAST_FORWARD_FROM_APPROVED_BASELINE',
        baseline_commit: approvedCommit,
        allowed_refs: ['refs/heads/frontend/task-first', 'refs/heads/frontend/classic'],
        authorized_by: 'Owner (test-user)',
        authorized_at: '2026-12-17T00:00:00+08:00',
        authorization_ref: 'test-owner-authorization',
      };
    }
    writeFileSync(approvalPath, JSON.stringify(approval));
  }
  return { root, approvalPath };
}

function invoke(root, approvalPath, { remoteRef = TARGET_BRANCH, remoteUrl = `https://github.com/${REPOSITORY}.git`, approvedCommit, remoteSha = '0'.repeat(40), env = {} } = {}) {
  const head = run('git', ['rev-parse', 'HEAD'], { cwd: root }).stdout.trim();
  return run(process.execPath, [VALIDATOR, 'origin', remoteUrl], {
    cwd: root,
    env: {
      ...process.env,
      ...env,
      PERSONAL_OS_APPROVAL_ROOT: root,
      PERSONAL_OS_PUBLICATION_APPROVAL: approvalPath,
    },
    input: `refs/heads/${remoteRef} ${approvedCommit || head} refs/heads/${remoteRef} ${remoteSha}\n`,
  });
}

function addCommit(root, name = 'next.txt', content = 'next\n') {
  writeFileSync(join(root, name), content);
  run('git', ['add', '-A'], { cwd: root });
  run('git', ['commit', '-m', `add ${name}`], { cwd: root });
  return run('git', ['rev-parse', 'HEAD'], { cwd: root }).stdout.trim();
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

test('owner-authorized frontend branches may fast-forward from the approved baseline', () => {
  const { root, approvalPath } = initRepo('Allowed', true, { developmentPolicy: true });
  run('git', ['checkout', '-b', 'frontend/task-first'], { cwd: root });
  const head = addCommit(root, 'frontend.txt', 'task-first frontend\n');
  const result = invoke(root, approvalPath, { remoteRef: 'frontend/task-first', approvedCommit: head });
  assert.equal(result.status, 0, result.stderr || result.stdout);
  assert.match(result.stdout, /AUTHORIZED_DEVELOPMENT_PUSH/);
  assert.match(result.stdout, /refs\/heads\/frontend\/task-first/);
});

test('development authorization rejects unlisted refs, force-like updates and deletions', () => {
  const { root, approvalPath } = initRepo('Allowed', true, { developmentPolicy: true });
  run('git', ['checkout', '-b', 'frontend/not-listed'], { cwd: root });
  addCommit(root);
  const unlisted = invoke(root, approvalPath, { remoteRef: 'frontend/not-listed' });
  assert.equal(unlisted.status, 1);
  assert.match(unlisted.stderr, /outside the owner authorization/);

  const taskFirst = run('git', ['checkout', '-b', 'frontend/task-first'], { cwd: root });
  assert.equal(taskFirst.status, 0, taskFirst.stderr);
  const local = addCommit(root, 'local.txt', 'local\n');
  const ahead = addCommit(root, 'remote-ahead.txt', 'remote\n');
  const nonFastForward = invoke(root, approvalPath, {
    remoteRef: 'frontend/task-first',
    approvedCommit: local,
    remoteSha: ahead,
  });
  assert.equal(nonFastForward.status, 1);
  assert.match(nonFastForward.stderr, /not a fast-forward/);

  const deletion = invoke(root, approvalPath, {
    remoteRef: 'frontend/task-first',
    approvedCommit: '0'.repeat(40),
  });
  assert.equal(deletion.status, 1);
  assert.match(deletion.stderr, /branch deletion pushes are not approved/);
});

test('development authorization enforces a clean tree and the current-tree privacy scan', () => {
  const dirtyFixture = initRepo('Allowed', true, { developmentPolicy: true });
  run('git', ['checkout', '-b', 'frontend/task-first'], { cwd: dirtyFixture.root });
  addCommit(dirtyFixture.root);
  writeFileSync(join(dirtyFixture.root, 'dirty.txt'), 'dirty\n');
  const dirty = invoke(dirtyFixture.root, dirtyFixture.approvalPath, { remoteRef: 'frontend/task-first' });
  assert.equal(dirty.status, 1);
  assert.match(dirty.stderr, /working tree must be clean/);

  const failedFixture = initRepo('Allowed', true, { developmentPolicy: true });
  run('git', ['checkout', '-b', 'frontend/task-first'], { cwd: failedFixture.root });
  addCommit(failedFixture.root);
  const failed = invoke(failedFixture.root, failedFixture.approvalPath, {
    remoteRef: 'frontend/task-first',
    env: { GUARD_TEST_PRIVACY_FAIL: '1' },
  });
  assert.equal(failed.status, 1);
  assert.match(failed.stderr, /privacy scan failed/);
});
