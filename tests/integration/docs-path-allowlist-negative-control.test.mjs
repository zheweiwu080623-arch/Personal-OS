import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
const SCRIPT = join(ROOT, 'scripts', 'scan-private-data.mjs');
const VERIFY_DOCS = join(ROOT, 'scripts', 'verify-docs.mjs');
const WINDOWS_SEPARATOR = String.fromCharCode(92);

function scanTree(content) {
  const root = mkdtempSync(join(tmpdir(), 'personal-os-docs-path-'));
  const tree = join(root, 'tree');
  mkdirSync(join(tree, 'docs'), { recursive: true });
  writeFileSync(join(tree, 'docs', 'boundary.md'), content);
  const result = spawnSync(process.execPath, [
    SCRIPT,
    '--tree', tree,
    '--output', join(root, 'output'),
  ], {
    cwd: ROOT,
    encoding: 'utf8',
  });
  rmSync(root, { recursive: true, force: true });
  return result;
}

test('docs may use an explicit synthetic Windows path', () => {
  const examplePath = ['D:', 'ExampleWorkspace', 'runtime.json'].join(WINDOWS_SEPARATOR);
  const result = scanTree(`Example: \`${examplePath}\`\n`);
  assert.equal(result.status, 0, result.stderr || result.stdout);
  const summary = JSON.parse(result.stdout);
  assert.equal(summary.status, 'PASS');
  assert.ok(summary.hits.some((hit) => hit.allowlist === 'synthetic-windows-path'));
});

test('docs still reject a real-looking Windows path', () => {
  const realPath = ['D:', 'ClientWorkspace', 'runtime.json'].join(WINDOWS_SEPARATOR);
  const result = scanTree(`Leak: \`${realPath}\`\n`);
  assert.equal(result.status, 1);
  const summary = JSON.parse(result.stdout);
  assert.equal(summary.status, 'FAIL');
  assert.ok(summary.hits.some((hit) => hit.pattern === 'windows-absolute-path' && hit.allowlist === null));
});

function verifyDocsPathCheck(content) {
  const root = mkdtempSync(join(tmpdir(), 'personal-os-verify-docs-path-'));
  mkdirSync(join(root, 'docs'), { recursive: true });
  writeFileSync(join(root, 'docs', 'boundary.md'), content);
  const result = spawnSync(process.execPath, [VERIFY_DOCS, '--path-check', 'docs/boundary.md'], {
    cwd: ROOT,
    encoding: 'utf8',
    env: { ...process.env, PERSONAL_OS_DOCS_ROOT: root },
  });
  rmSync(root, { recursive: true, force: true });
  return result;
}

test('verify-docs accepts an explicit synthetic Windows path', () => {
  const examplePath = ['D:', 'ExampleWorkspace', 'runtime.json'].join(WINDOWS_SEPARATOR);
  const result = verifyDocsPathCheck(`Example: \`${examplePath}\`\n`);
  assert.equal(result.status, 0, result.stderr || result.stdout);
  assert.match(result.stdout, /"status": "PASS"/);
});

test('verify-docs rejects a real-looking Windows path in the same boundary', () => {
  const realPath = ['D:', 'ClientWorkspace', 'runtime.json'].join(WINDOWS_SEPARATOR);
  const result = verifyDocsPathCheck(`Leak: \`${realPath}\`\n`);
  assert.equal(result.status, 1);
  assert.match(result.stdout, /"status": "FAIL"/);
});
