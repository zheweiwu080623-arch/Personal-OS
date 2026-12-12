#!/usr/bin/env node

import { createHash } from 'node:crypto';
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { join, relative, resolve } from 'node:path';

function parseArgs(argv) {
  const values = {};
  for (let index = 0; index < argv.length; index += 2) {
    const key = argv[index];
    const value = argv[index + 1];
    if (!key?.startsWith('--') || !value) throw new Error(`Invalid argument ${key ?? '<end>'}`);
    values[key.slice(2)] = value;
  }
  return values;
}

function sha256(buffer) {
  return createHash('sha256').update(buffer).digest('hex').toUpperCase();
}

function canonicalSha256(buffer, contentType) {
  if (contentType !== 'text') return sha256(buffer);
  let text = buffer.toString('utf8').replaceAll('\r\n', '\n').replaceAll('\r', '\n');
  return sha256(Buffer.from(text, 'utf8'));
}

function walkFiles(directory) {
  const files = [];
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const full = join(directory, entry.name);
    if (entry.isDirectory()) {
      files.push(...walkFiles(full));
    } else if (entry.isFile()) {
      files.push(full);
    }
  }
  return files;
}

const args = parseArgs(process.argv.slice(2));
if (!args.manifest || !args.tree) {
  throw new Error('--manifest and --tree are required');
}
const manifestPath = resolve(args.manifest);
const treeRoot = resolve(args.tree);
const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
const errors = [];
const seen = new Set();
const treeFiles = new Set(
  walkFiles(treeRoot).map((file) => relative(treeRoot, file).replaceAll('\\', '/')),
);

for (const entry of manifest.entries || []) {
  if (seen.has(entry.target_path)) {
    errors.push(`duplicate target path: ${entry.target_path}`);
    continue;
  }
  seen.add(entry.target_path);
  const target = join(treeRoot, entry.target_path);
  if (!existsSync(target) || !statSync(target).isFile()) {
    errors.push(`missing sanitized target: ${entry.target_path}`);
    continue;
  }
  const actual = canonicalSha256(readFileSync(target), entry.content_type);
  if (actual !== entry.sanitized_expected_sha256) {
    errors.push(`sanitized-stage hash mismatch: ${entry.target_path}`);
  }
}

for (const path of treeFiles) {
  if (!seen.has(path)) {
    errors.push(`extra sanitized-stage entry not declared in the manifest: ${path}`);
  }
}

const aggregate = sha256(Buffer.from(
  (manifest.entries || [])
    .map((entry) => `${entry.target_path}\0${entry.sanitized_expected_sha256}\n`)
    .sort()
    .join(''),
  'utf8',
));
if (aggregate !== manifest.sanitized_target_tree_sha256) {
  errors.push('sanitized-stage aggregate mismatch');
}
if (manifest.entry_count !== seen.size) {
  errors.push(`entry count mismatch: manifest=${manifest.entry_count}, checked=${seen.size}`);
}

console.log(JSON.stringify({
  schema: 'personal-os.sanitized-stage-verification.v1',
  status: errors.length === 0 ? 'PASS' : 'FAIL',
  manifest: manifestPath,
  tree: treeRoot,
  target_count: seen.size,
  sanitized_target_tree_sha256: aggregate,
  errors,
}, null, 2));
process.exit(errors.length === 0 ? 0 : 1);
