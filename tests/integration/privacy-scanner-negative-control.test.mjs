import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
const SCANNER = join(ROOT, 'scripts', 'scan-private-data.mjs');

function cleanEnv() {
  const env = { ...process.env };
  for (const key of Object.keys(env)) {
    if (key.startsWith('GIT_CONFIG_KEY_') || key.startsWith('GIT_CONFIG_VALUE_')) delete env[key];
  }
  delete env.GIT_CONFIG_COUNT;
  return env;
}

function run(command, args, options = {}) {
  const result = spawnSync(command, args, {
    encoding: 'utf8',
    env: cleanEnv(),
    ...options,
  });
  assert.equal(result.status, options.expectedStatus ?? 0, result.stderr || result.stdout);
  return result;
}

function git(cwd, ...args) {
  return run('git', ['-C', cwd, ...args]);
}

function scan(args) {
  const output = mkdtempSync(join(tmpdir(), 'personal-os-scan-output-'));
  const result = spawnSync(process.execPath, [SCANNER, ...args, '--output', output], {
    cwd: ROOT,
    encoding: 'utf8',
    env: cleanEnv(),
  });
  return { result, summary: JSON.parse(result.stdout), output };
}

function initRepo() {
  const root = mkdtempSync(join(tmpdir(), 'personal-os-scanner-repo-'));
  git(root, 'init', '-b', 'main');
  git(root, 'config', 'user.name', 'Scanner Test');
  git(root, 'config', 'user.email', 'scanner@example.invalid');
  return root;
}

function commitAll(root, message) {
  git(root, 'add', '-A');
  git(root, 'commit', '-m', message);
}

test('unreviewed fixture is rejected even without a known credential pattern', () => {
  const tree = mkdtempSync(join(tmpdir(), 'personal-os-private-fixture-'));
  const fixture = join(tree, 'tests', 'fixtures', 'unreviewed-private-task.json');
  mkdirSync(dirname(fixture), { recursive: true });
  writeFileSync(fixture, JSON.stringify({ title: 'Private task title', task_id: '11111111-2222-4333-8444-555555555555' }));
  const { result, summary } = scan(['--tree', tree, '--fixture-manifest', join(tree, 'missing.json')]);
  assert.equal(result.status, 1, JSON.stringify(summary));
  assert.ok(summary.hits.some((hit) => hit.pattern === 'unreviewed-fixture'));
});

test('non-ASCII tracked file is enumerated by the default git path', () => {
  const repo = initRepo();
  const token = ['gh', 'p', '_', 'A'.repeat(32)].join('');
  writeFileSync(join(repo, '中文-任务.txt'), `token=${token}\n`);
  commitAll(repo, 'initial');
  const { result, summary } = scan(['--repo', repo]);
  assert.equal(result.status, 1);
  assert.ok(summary.hits.some((hit) => hit.pattern === 'github-token'));
});

test('browser credential path is detected before file scanning', () => {
  const tree = mkdtempSync(join(tmpdir(), 'personal-os-browser-profile-'));
  const cookie = join(tree, 'chrome-profile', 'Cookies');
  mkdirSync(dirname(cookie), { recursive: true });
  writeFileSync(cookie, 'not-readable-runtime-state');
  const { result, summary } = scan(['--tree', tree, '--fixture-manifest', join(tree, 'missing.json')]);
  assert.equal(result.status, 1);
  assert.ok(summary.hits.some((hit) => hit.pattern === 'browser-profile-path'));
});

test('reviewed fixture cannot allowlist a private key', () => {
  const tree = mkdtempSync(join(tmpdir(), 'personal-os-reviewed-private-key-'));
  const fixture = join(tree, 'tests', 'fixtures', 'reviewed.json');
  mkdirSync(dirname(fixture), { recursive: true });
  const privateKeyHeader = ['-----BEGIN ', 'PRIVATE KEY-----'].join('');
  const content = `${privateKeyHeader}\nplaceholder\n`;
  writeFileSync(fixture, content);
  const manifest = join(tree, 'fixture-manifest.json');
  writeFileSync(manifest, JSON.stringify({
    entries: [{
      target_path: 'tests/fixtures/reviewed.json',
      reviewed_sha256: createHash('sha256').update(content).digest('hex').toUpperCase(),
      allowed_patterns: ['email'],
      synthetic: true,
    }],
  }));
  const { result, summary } = scan(['--tree', tree, '--fixture-manifest', manifest]);
  assert.equal(result.status, 1);
  assert.ok(summary.hits.some((hit) => hit.pattern === 'private-key' && !hit.allowlist));
});

test('arbitrary test file cannot hide a real password assignment', () => {
  const tree = mkdtempSync(join(tmpdir(), 'personal-os-real-password-'));
  const testFile = join(tree, 'tests', 'test_real.py');
  mkdirSync(dirname(testFile), { recursive: true });
  const passwordField = ['pass', 'word'].join('');
  writeFileSync(testFile, `${passwordField} = "${['correct','horse','battery','staple'].join('')}"\n`);
  const { result, summary } = scan(['--tree', tree, '--fixture-manifest', join(tree, 'missing.json')]);
  assert.equal(result.status, 1);
  assert.ok(summary.hits.some((hit) => hit.pattern === 'secret-assignment' && !hit.allowlist));
});

test('merge-only secret is detected in full history', () => {
  const repo = initRepo();
  const file = join(repo, 'shared.txt');
  writeFileSync(file, 'base\n');
  commitAll(repo, 'base');
  git(repo, 'switch', '-c', 'side');
  writeFileSync(file, 'side\n');
  commitAll(repo, 'side');
  git(repo, 'switch', 'main');
  writeFileSync(file, 'main\n');
  commitAll(repo, 'main');
  run('git', ['-C', repo, 'merge', 'side'], { expectedStatus: 1 });
  const password = ['merge','only','correct','horse'].join('');
  const passwordField = ['pass', 'word'].join('');
  writeFileSync(file, `${passwordField} = "${password}"\n`);
  commitAll(repo, 'merge with secret resolution');
  const { result, summary } = scan(['--repo', repo, '--history']);
  assert.equal(result.status, 1);
  assert.equal(summary.history_merge_aware, true);
  assert.ok(summary.hits.some((hit) => hit.pattern === 'secret-assignment'));
});

test('C# source containing a machine user path is scanned', () => {
  const tree = mkdtempSync(join(tmpdir(), 'personal-os-csharp-source-'));
  const source = join(tree, 'tests', 'launcher.cs');
  mkdirSync(dirname(source), { recursive: true });
  const machinePath = ['C:', 'Users', 'real-owner', 'private'].join('\\');
  writeFileSync(source, `var root = @"${machinePath}";\n`);
  const { result, summary } = scan(['--tree', tree, '--fixture-manifest', join(tree, 'missing.json')]);
  assert.equal(result.status, 1);
  assert.ok(summary.hits.some((hit) => hit.pattern === 'windows-absolute-path' && !hit.allowlist));
});

test('non-reserved university email domain is not generically allowed', () => {
  const tree = mkdtempSync(join(tmpdir(), 'personal-os-email-domain-'));
  const source = join(tree, 'notes', 'contact.txt');
  mkdirSync(dirname(source), { recursive: true });
  const email = ['real.person', 'b.edu'].join('@');
  writeFileSync(source, `contact=${email}\n`);
  const { result, summary } = scan(['--tree', tree, '--fixture-manifest', join(tree, 'missing.json')]);
  assert.equal(result.status, 1);
  assert.ok(summary.hits.some((hit) => hit.pattern === 'email' && !hit.allowlist));
});

test('semantic personal identity markers are rejected', () => {
  const tree = mkdtempSync(join(tmpdir(), 'personal-os-semantic-privacy-'));
  const source = join(tree, 'notes', 'profile.txt');
  mkdirSync(dirname(source), { recursive: true });
  const markers = [
    String.fromCodePoint(0x7A7A, 0x5EAD),
    String.fromCodePoint(0x4E0A, 0x6D77, 0x4EA4, 0x901A, 0x5927, 0x5B66, 0x6D66, 0x6C5F, 0x56FD, 0x9645, 0x5B66, 0x9662),
    String.fromCodePoint(0x9876, 0x5C16, 0x20, 0x43, 0x53, 0x20, 0x50, 0x68, 0x44),
    String.fromCodePoint(0x4A, 0x6F, 0x68, 0x6E, 0x20, 0x4D, 0x61, 0x79, 0x65, 0x72),
    String.fromCodePoint(0x4E0A, 0x6D77, 0x672C, 0x5730, 0x97F3, 0x4E50, 0x6D3B, 0x52A8),
    String.fromCodePoint(0x5A, 0x68, 0x65, 0x77, 0x65, 0x69, 0x57, 0x75, 0x30, 0x36, 0x32, 0x33),
  ].join(' | ');
  const accountUid = ['2', '0', '2', '6', '8', '9'].join('');
  writeFileSync(source, `${markers} | ${accountUid}\n`);
  const { result, summary } = scan(['--tree', tree, '--fixture-manifest', join(tree, 'missing.json')]);
  assert.equal(result.status, 1);
  assert.ok(summary.hits.some((hit) => hit.pattern === 'personal-display-name'));
  assert.ok(summary.hits.some((hit) => hit.pattern === 'personal-university-identity'));
  assert.ok(summary.hits.some((hit) => hit.pattern === 'personal-academic-goal'));
  assert.ok(summary.hits.some((hit) => hit.pattern === 'personal-media-identity'));
  assert.ok(summary.hits.some((hit) => hit.pattern === 'personal-place-identity'));
  assert.ok(summary.hits.some((hit) => hit.pattern === 'personal-university-account'));
  assert.ok(summary.hits.some((hit) => hit.pattern === 'personal-account-uid'));
});

test('a noreply domain in the path cannot allowlist a real email', () => {
  const tree = mkdtempSync(join(tmpdir(), 'personal-os-noreply-path-'));
  const dir = join(tree, 'commits', 'users.noreply.github.com');
  mkdirSync(dir, { recursive: true });
  const email = ['real.person', 'company.com'].join('@');
  writeFileSync(join(dir, 'note.txt'), `contact=${email}\n`);
  const { result, summary } = scan(['--tree', tree, '--fixture-manifest', join(tree, 'missing.json')]);
  assert.equal(result.status, 1);
  assert.ok(summary.hits.some((hit) => hit.pattern === 'email' && hit.allowlist === null));
});

test('a real-looking D:\\media path outside fixtures is not synthetic', () => {
  const tree = mkdtempSync(join(tmpdir(), 'personal-os-media-path-'));
  const source = join(tree, 'src', 'worker.txt');
  mkdirSync(dirname(source), { recursive: true });
  const machinePath = ['D:', 'media', 'captures', 'runtime.json'].join('\\');
  writeFileSync(source, `root=${machinePath}\n`);
  const { result, summary } = scan(['--tree', tree, '--fixture-manifest', join(tree, 'missing.json')]);
  assert.equal(result.status, 1);
  assert.ok(summary.hits.some((hit) => hit.pattern === 'windows-absolute-path' && hit.allowlist === null));
});

test('a forward-slash D:/media path outside fixtures is not synthetic', () => {
  const tree = mkdtempSync(join(tmpdir(), 'personal-os-media-fwd-path-'));
  const source = join(tree, 'src', 'worker.txt');
  mkdirSync(dirname(source), { recursive: true });
  const machinePath = ['D:', 'media', 'captures', 'runtime.json'].join('/');
  writeFileSync(source, `root=${machinePath}\n`);
  const { result, summary } = scan(['--tree', tree, '--fixture-manifest', join(tree, 'missing.json')]);
  assert.equal(result.status, 1);
  assert.ok(summary.hits.some((hit) => hit.pattern === 'windows-absolute-path' && hit.allowlist === null));
});

test('a production Pigeon workspace path outside a scoped fixture is rejected', () => {
  const tree = mkdtempSync(join(tmpdir(), 'personal-os-pigeon-path-'));
  const source = join(tree, 'systems', 'university-os', 'university_os', 'plugins', 'attachment_router.py');
  mkdirSync(dirname(source), { recursive: true });
  const machinePath = ['D:', 'pigeon', 'workspace', 'inbox_files'].join('/');
  writeFileSync(source, `inbox = pathlib.Path("${machinePath}")\n`);
  const { result, summary } = scan(['--tree', tree, '--fixture-manifest', join(tree, 'missing.json')]);
  assert.equal(result.status, 1);
  assert.ok(summary.hits.some((hit) => hit.pattern === 'windows-absolute-path' && hit.allowlist === null));
});

test('a one-letter-rooted drive path outside fixtures is not synthetic', () => {
  const tree = mkdtempSync(join(tmpdir(), 'personal-os-one-letter-root-'));
  const source = join(tree, 'src', 'worker.txt');
  mkdirSync(dirname(source), { recursive: true });
  const machinePath = ['D:', 'x', 'private'].join('/');
  writeFileSync(source, `root=${machinePath}\n`);
  const { result, summary } = scan(['--tree', tree, '--fixture-manifest', join(tree, 'missing.json')]);
  assert.equal(result.status, 1);
  assert.ok(summary.hits.some((hit) => hit.pattern === 'windows-absolute-path' && hit.allowlist === null));
});

test('a path-rooted drive path outside fixtures is not synthetic', () => {
  const tree = mkdtempSync(join(tmpdir(), 'personal-os-path-root-'));
  const source = join(tree, 'src', 'worker.txt');
  mkdirSync(dirname(source), { recursive: true });
  const machinePath = ['D:', 'path', 'private'].join('/');
  writeFileSync(source, `root=${machinePath}\n`);
  const { result, summary } = scan(['--tree', tree, '--fixture-manifest', join(tree, 'missing.json')]);
  assert.equal(result.status, 1);
  assert.ok(summary.hits.some((hit) => hit.pattern === 'windows-absolute-path' && hit.allowlist === null));
});

test('history detects forward-slash machine user paths', () => {
  const repo = initRepo();
  const machinePath = ['C:', 'Users', '75424', 'private', 'file.txt'].join('/');
  writeFileSync(join(repo, 'notes.txt'), `path=${machinePath}\n`);
  commitAll(repo, 'initial');
  const { result, summary } = scan(['--repo', repo, '--history']);
  assert.equal(result.status, 1);
  assert.ok(summary.hits.some((hit) => hit.pattern === 'machine-user-path' && hit.allowlist === null));
});

test('runtime lock files are scanned as text', () => {
  const tree = mkdtempSync(join(tmpdir(), 'personal-os-lock-file-'));
  const passwordField = ['pass', 'word'].join('');
  const password = ['open', 'support', 'value'].join('');
  writeFileSync(join(tree, 'runtime.lock'), `${passwordField} = "${password}"\n`);
  const { result, summary } = scan(['--tree', tree, '--fixture-manifest', join(tree, 'missing.json')]);
  assert.equal(result.status, 1);
  assert.ok(summary.hits.some((hit) => hit.pattern === 'secret-assignment'));
});

test('root fixture enforcement rejects an unreviewed fixture', () => {
  const repo = initRepo();
  const fixture = join(repo, 'tests', 'fixtures', 'unreviewed.json');
  mkdirSync(dirname(fixture), { recursive: true });
  writeFileSync(fixture, '{"title":"unreviewed synthetic fixture"}\n');
  const manifest = join(repo, 'fixture-manifest.json');
  writeFileSync(manifest, JSON.stringify({ entries: [] }));
  commitAll(repo, 'initial');
  const { result, summary } = scan(['--repo', repo, '--enforce-fixtures', '--fixture-manifest', manifest]);
  assert.equal(result.status, 1);
  assert.ok(summary.hits.some((hit) => hit.pattern === 'unreviewed-fixture'));
});

test('root fixture enforcement rejects a reviewed fixture hash change', () => {
  const repo = initRepo();
  const fixture = join(repo, 'tests', 'fixtures', 'reviewed.json');
  mkdirSync(dirname(fixture), { recursive: true });
  const content = '{"title":"reviewed fixture"}\n';
  writeFileSync(fixture, content);
  const manifest = join(repo, 'fixture-manifest.json');
  writeFileSync(manifest, JSON.stringify({
    entries: [{
      target_path: 'tests/fixtures/reviewed.json',
      reviewed_sha256: createHash('sha256').update(content).digest('hex').toUpperCase(),
      allowed_patterns: [],
      synthetic: true,
      content_type: 'text',
    }],
  }));
  commitAll(repo, 'reviewed');
  writeFileSync(fixture, '{"title":"tampered fixture"}\n');
  const { result, summary } = scan(['--repo', repo, '--enforce-fixtures', '--fixture-manifest', manifest]);
  assert.equal(result.status, 1, JSON.stringify(summary));
  assert.ok(summary.hits.some((hit) => hit.pattern === 'fixture-provenance-hash-mismatch'));
});

test('history permits legal copyright notices only in LICENSE files', () => {
  const repo = initRepo();
  const marker = String.fromCodePoint(0x7A7A, 0x5EAD);
  writeFileSync(join(repo, 'LICENSE'), `Copyright (c) 2026 ${marker}\n`);
  commitAll(repo, 'license');
  const allowed = scan(['--repo', repo, '--history']);
  assert.equal(allowed.result.status, 0, allowed.result.stderr || allowed.result.stdout);
  assert.ok(allowed.summary.hits.some(
    (hit) => hit.pattern === 'personal-display-name' && hit.allowlist === 'license-copyright-notice',
  ));

  writeFileSync(join(repo, 'profile.txt'), `${marker}\n`);
  commitAll(repo, 'profile');
  const rejected = scan(['--repo', repo, '--history']);
  assert.equal(rejected.result.status, 1);
  assert.ok(rejected.summary.hits.some(
    (hit) => hit.path === 'profile.txt'
      && hit.pattern === 'personal-display-name'
      && hit.allowlist === null,
  ));
});

test('VBS and extensionless text files are scanned', () => {
  const tree = mkdtempSync(join(tmpdir(), 'personal-os-vbs-and-gitignore-'));
  const vbs = join(tree, 'launcher.vbs');
  const ignore = join(tree, '.gitignore');
  const token = ['gh', 'p', '_', 'B'.repeat(32)].join('');
  writeFileSync(vbs, `msgbox "${token}"\n`);
  writeFileSync(ignore, `token=${token}\n`);
  const { result, summary } = scan(['--tree', tree, '--fixture-manifest', join(tree, 'missing.json')]);
  assert.equal(result.status, 1);
  assert.ok(summary.hits.some((hit) => hit.pattern === 'github-token' && hit.path === 'launcher.vbs'));
  assert.ok(summary.hits.some((hit) => hit.pattern === 'github-token' && hit.path === '.gitignore'));
});
