#!/usr/bin/env node

import { createHash } from 'node:crypto';
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { extname, join, relative, resolve } from 'node:path';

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

function isText(path) {
  if (path.startsWith('docs/engineering/F1_ORIGINAL_PROVENANCE/')) return false;
  return [
    '.md', '.txt', '.json', '.jsonl', '.yml', '.yaml', '.mjs', '.js', '.py',
    '.ps1', '.cmd', '.bat', '.vbs', '.cs', '.xml', '.sh', '.toml', '.ini',
    '.css', '.html', '.svg',
  ].includes(extname(path).toLowerCase());
}

function canonicalSha256(buffer, path) {
  if (!isText(path)) return sha256(buffer);
  return sha256(Buffer.from(
    buffer.toString('utf8').replaceAll('\r\n', '\n').replaceAll('\r', '\n'),
    'utf8',
  ));
}

function walk(directory) {
  const files = [];
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    if (entry.name === 'artifacts') continue;
    const full = join(directory, entry.name);
    if (entry.isDirectory()) files.push(...walk(full));
    else if (entry.isFile()) files.push(full);
  }
  return files;
}

const args = parseArgs(process.argv.slice(2));
const freezePath = resolve(args.freeze || 'docs/engineering/PROPOSED_ASSET_FREEZE.json');
const freeze = JSON.parse(readFileSync(freezePath, 'utf8'));
const treeRoot = args.tree ? resolve(args.tree) : null;
const assetsRoot = args.assets ? resolve(args.assets) : null;
if (!treeRoot && !assetsRoot) throw new Error('--tree or --assets is required');
const errors = [];
const listedSources = new Set();
const listedTargets = new Set();

for (const entry of freeze.entries || []) {
  if (!entry.source_path || !entry.target_path || !/^[0-9A-F]{64}$/i.test(entry.source_sha256 || '')) {
    errors.push('invalid freeze entry');
    continue;
  }
  listedSources.add(entry.source_path);
  listedTargets.add(entry.target_path);
  if (assetsRoot) {
    const source = join(assetsRoot, entry.source_path);
    if (!existsSync(source) || !statSync(source).isFile()) {
      errors.push(`frozen proposed asset is missing: ${entry.source_path}`);
    } else if (canonicalSha256(readFileSync(source), entry.source_path) !== entry.source_sha256) {
      errors.push(`proposed asset hash drift: ${entry.source_path}`);
    }
  }
  if (treeRoot) {
    const target = join(treeRoot, entry.target_path);
    if (!existsSync(target) || !statSync(target).isFile()) {
      errors.push(`frozen target is missing from tree: ${entry.target_path}`);
    } else if (canonicalSha256(readFileSync(target), entry.target_path) !== entry.source_sha256) {
      errors.push(`frozen target hash drift: ${entry.target_path}`);
    }
  }
}

if (assetsRoot) {
  for (const file of walk(assetsRoot)) {
    const sourcePath = relative(assetsRoot, file).replaceAll('\\', '/');
    if (sourcePath === 'docs/engineering/PROPOSED_ASSET_FREEZE.json') continue;
    if (!listedSources.has(sourcePath)) errors.push(`unfrozen extra asset: ${sourcePath}`);
  }
}

if (freeze.asset_count !== listedSources.size) {
  errors.push(`asset_count mismatch: declared=${freeze.asset_count}, listed=${listedSources.size}`);
}

console.log(JSON.stringify({
  schema: 'personal-os.proposed-asset-freeze-verification.v2',
  status: errors.length === 0 ? 'PASS' : 'FAIL',
  frozen_asset_count: listedSources.size,
  frozen_target_count: listedTargets.size,
  tree_checked: Boolean(treeRoot),
  assets_checked: Boolean(assetsRoot),
  source_asset_check: assetsRoot ? 'PASS' : 'NOT_RUN',
  source_asset_not_run_reason: assetsRoot
    ? null
    : 'The private proposed-assets source snapshot is not present in a clean clone; the committed target copies remain frozen and checked.',
  errors,
}, null, 2));
process.exit(errors.length === 0 ? 0 : 1);
