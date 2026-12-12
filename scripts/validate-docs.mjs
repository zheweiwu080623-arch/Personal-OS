#!/usr/bin/env node

import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { dirname, extname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const errors = [];
const warnings = [];

const requiredFiles = [
  'README.md',
  'ARCHITECTURE.md',
  'VERSION',
  'components.json',
  'schemas/public-components.v2.schema.json',
  'docs/IMPLEMENTATION_MATRIX.md',
  'docs/ROADMAP.md',
  'docs/repository-map.md',
  'docs/architecture/master-architecture-plan.md',
  'docs/architecture/plan-sync.md',
  'docs/architecture/repository-and-module-map.md',
  'docs/architecture/glossary.md',
  'docs/decisions/README.md',
  'docs/demo/README.md',
  'docs/demo/synthetic-dataset.json',
];

const skippedDirectories = new Set(['.git', 'node_modules']);
const forbiddenTrackedPatterns = [
  /(^|\/)\.env(?:\.|$)/i,
  /(^|\/)(?:id_rsa|id_ed25519|auth\.json|credentials\.json)$/i,
  /\.(?:sqlite|sqlite3|db|db-wal|db-shm|pem|key|pfx|p12|eml|msg|jsonl|log)$/i,
  /(^|\/)(?:node_modules|__pycache__|\.pytest_cache|\.mypy_cache|coverage|dist|build)(\/|$)/i,
];
const textExtensions = new Set(['.md', '.json', '.jsonl', '.yml', '.yaml', '.txt', '.mjs', '.js', '.py']);
const absolutePathPattern = /(?:[A-Za-z]:\\|\\Users\\|\/Users\/[^/\s]+\/|\/home\/[^/\s]+\/)/;
const emailPattern = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/;
const tokenPatterns = [
  /BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY/,
  /\bgh[pousr]_[A-Za-z0-9_]{20,}\b/,
  /\bgithub_pat_[A-Za-z0-9_]{20,}\b/,
  /\bsk-[A-Za-z0-9_-]{16,}\b/,
  /\bAKIA[0-9A-Z]{16}\b/,
];

function allFiles(directory) {
  const result = [];
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    if (entry.isDirectory() && skippedDirectories.has(entry.name)) continue;
    const full = join(directory, entry.name);
    if (entry.isDirectory()) result.push(...allFiles(full));
    else if (entry.isFile()) result.push(full);
  }
  return result;
}

function rel(path) {
  return relative(ROOT, path).replaceAll('\\', '/');
}

function fail(message) {
  errors.push(message);
}

function warn(message) {
  warnings.push(message);
}

function pngMetadata(file) {
  const bytes = readFileSync(file);
  const signature = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
  if (bytes.length < 8 || !bytes.subarray(0, 8).equals(signature)) {
    throw new Error('invalid PNG signature');
  }
  const chunks = [];
  let offset = 8;
  while (offset + 12 <= bytes.length) {
    const length = bytes.readUInt32BE(offset);
    const end = offset + 12 + length;
    if (end > bytes.length) throw new Error('truncated PNG chunk');
    const type = bytes.toString('ascii', offset + 4, offset + 8);
    if (['tEXt', 'zTXt', 'iTXt', 'eXIf'].includes(type)) {
      chunks.push({ type, text: bytes.subarray(offset + 8, offset + 8 + length).toString('utf8') });
    }
    offset = end;
    if (type === 'IEND') break;
  }
  return chunks;
}

function resolvePointer(rootSchema, pointer) {
  if (!pointer.startsWith('#/')) throw new Error(`unsupported schema reference: ${pointer}`);
  return pointer.slice(2).split('/').reduce((value, part) => value?.[part.replaceAll('~1', '/').replaceAll('~0', '~')], rootSchema);
}

function typeMatches(value, type) {
  if (type === 'null') return value === null;
  if (type === 'array') return Array.isArray(value);
  if (type === 'object') return value !== null && typeof value === 'object' && !Array.isArray(value);
  if (type === 'integer') return Number.isInteger(value);
  return typeof value === type;
}

function schemaErrors(value, schema, rootSchema, path = '$') {
  const found = [];
  if (!schema || typeof schema !== 'object') return found;
  if (schema.$ref) {
    return schemaErrors(value, resolvePointer(rootSchema, schema.$ref), rootSchema, path);
  }
  if (schema.oneOf) {
    const matches = schema.oneOf.filter((branch) => schemaErrors(value, branch, rootSchema, path).length === 0);
    if (matches.length !== 1) found.push(`${path}: expected exactly one oneOf branch, got ${matches.length}`);
    return found;
  }
  if ('const' in schema && value !== schema.const) found.push(`${path}: expected const ${JSON.stringify(schema.const)}`);
  if (schema.enum && !schema.enum.includes(value)) found.push(`${path}: value is not in enum`);
  if (schema.type) {
    const types = Array.isArray(schema.type) ? schema.type : [schema.type];
    if (!types.some((type) => typeMatches(value, type))) {
      found.push(`${path}: expected type ${types.join('|')}`);
      return found;
    }
  }
  if (typeof value === 'string') {
    if (schema.minLength !== undefined && value.length < schema.minLength) found.push(`${path}: shorter than minLength`);
    if (schema.pattern && !(new RegExp(schema.pattern).test(value))) found.push(`${path}: does not match pattern`);
    if (schema.format === 'date' && !/^\d{4}-\d{2}-\d{2}$/.test(value)) found.push(`${path}: invalid date format`);
  }
  if (Array.isArray(value)) {
    if (schema.minItems !== undefined && value.length < schema.minItems) found.push(`${path}: fewer than minItems`);
    if (schema.items) value.forEach((item, index) => found.push(...schemaErrors(item, schema.items, rootSchema, `${path}[${index}]`)));
  }
  if (value !== null && typeof value === 'object' && !Array.isArray(value)) {
    for (const required of schema.required || []) {
      if (!(required in value)) found.push(`${path}: missing required property ${required}`);
    }
    for (const [key, child] of Object.entries(value)) {
      if (schema.properties?.[key]) {
        found.push(...schemaErrors(child, schema.properties[key], rootSchema, `${path}.${key}`));
      } else if (schema.additionalProperties === false) {
        found.push(`${path}: unexpected property ${key}`);
      }
    }
  }
  return found;
}

for (const file of requiredFiles) {
  if (!existsSync(join(ROOT, file))) fail(`missing required file: ${file}`);
}

const files = allFiles(ROOT);
const markdownFiles = files.filter((file) => extname(file).toLowerCase() === '.md');
const textFiles = files.filter((file) => textExtensions.has(extname(file).toLowerCase()));

for (const file of textFiles) {
  const text = readFileSync(file, 'utf8');
  const path = rel(file);
  if (path === 'scripts/validate-docs.mjs') continue;
  if (absolutePathPattern.test(text)) fail(`${path}: contains a machine-specific absolute path`);
  if (emailPattern.test(text)) fail(`${path}: contains an email-address-shaped value`);
  for (const pattern of tokenPatterns) {
    if (pattern.test(text)) fail(`${path}: contains a credential-shaped value`);
  }
}

for (const file of files.filter((entry) => extname(entry).toLowerCase() === '.json')) {
  try {
    JSON.parse(readFileSync(file, 'utf8'));
  } catch (error) {
    fail(`${rel(file)}: invalid JSON (${error.message})`);
  }
}

const linkPattern = /!?\[[^\]]*]\(([^)]+)\)/g;
const externalUrls = new Set();
let pngMetadataChunks = 0;
for (const file of markdownFiles) {
  const text = readFileSync(file, 'utf8');
  const fenceCount = (text.match(/^```/gm) || []).length;
  if (fenceCount % 2 !== 0) fail(`${rel(file)}: unbalanced fenced code block`);

  for (const match of text.matchAll(linkPattern)) {
    let target = match[1].trim();
    if (target.startsWith('<') && target.endsWith('>')) target = target.slice(1, -1);
    if (/^(?:https?:\/\/|mailto:)/i.test(target)) {
      if (/^https?:\/\//i.test(target)) externalUrls.add(target);
      continue;
    }
    if (target.startsWith('#')) continue;
    target = target.split('#', 1)[0];
    if (!target) continue;
    const decoded = decodeURIComponent(target);
    const candidate = resolve(dirname(file), decoded);
    if (!existsSync(candidate)) {
      fail(`${rel(file)}: broken internal link -> ${target}`);
    }
  }

  for (const match of text.matchAll(/https?:\/\/[^\s<>"')]+/g)) externalUrls.add(match[0]);

  for (const match of text.matchAll(/```mermaid\s*\n([\s\S]*?)```/g)) {
    const body = match[1].trim();
    if (!/^(?:flowchart|graph|sequenceDiagram|stateDiagram|classDiagram|erDiagram)/m.test(body)) {
      fail(`${rel(file)}: Mermaid block does not start with a supported diagram type`);
    }
  }
}

for (const file of files.filter((entry) => extname(entry).toLowerCase() === '.png')) {
  try {
    const chunks = pngMetadata(file);
    pngMetadataChunks += chunks.length;
    for (const chunk of chunks) {
      if (absolutePathPattern.test(chunk.text) || emailPattern.test(chunk.text) || tokenPatterns.some((pattern) => pattern.test(chunk.text))) {
        fail(`${rel(file)}: suspicious ${chunk.type} PNG metadata text`);
      }
    }
  } catch (error) {
    fail(`${rel(file)}: PNG metadata scan failed (${error.message})`);
  }
}

let tracked;
try {
  tracked = execFileSync('git', ['ls-files'], { cwd: ROOT, encoding: 'utf8' })
    .split(/\r?\n/)
    .filter(Boolean);
} catch (error) {
  fail(`git ls-files failed: ${error.message}`);
  tracked = [];
}

for (const path of tracked) {
  if (forbiddenTrackedPatterns.some((pattern) => pattern.test(path))) {
    fail(`tracked runtime, credential or generated path: ${path}`);
  }
}

let components;
try {
  components = JSON.parse(readFileSync(join(ROOT, 'components.json'), 'utf8'));
} catch {
  components = null;
}

if (components) {
  const componentSchema = JSON.parse(readFileSync(join(ROOT, 'schemas/public-components.v2.schema.json'), 'utf8'));
  for (const message of schemaErrors(components, componentSchema, componentSchema)) fail(`components schema: ${message}`);

  const expected = {
    schema: 'personal-os.public-components.v2',
    release: readFileSync(join(ROOT, 'VERSION'), 'utf8').trim(),
  };
  if (components.schema !== expected.schema) fail(`components.json schema must be ${expected.schema}`);
  if (components.release !== expected.release) fail(`components.json release ${components.release} != VERSION ${expected.release}`);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(components.snapshot_at || '')) fail('components.json snapshot_at must be YYYY-MM-DD');
  if (!Array.isArray(components.components) || components.components.length === 0) fail('components.json requires at least one component');

  const ids = new Set();
  const allowedVisibility = new Set(['public', 'private', 'local-only', 'not-located']);
  const allowedStatus = new Set([
    'implemented', 'implemented-private', 'prototype-private', 'prototype-local',
    'design-only', 'partial', 'planned', 'blocked', 'unknown', 'deprecated',
  ]);

  for (const component of components.components || []) {
    if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(component.component_id || '')) {
      fail(`invalid component_id: ${component.component_id}`);
    }
    if (ids.has(component.component_id)) fail(`duplicate component_id: ${component.component_id}`);
    ids.add(component.component_id);
    if (!allowedVisibility.has(component.repository_visibility)) {
      fail(`invalid repository_visibility for ${component.component_id}`);
    }
    if (!allowedStatus.has(component.status)) fail(`invalid status for ${component.component_id}`);
    if (component.repository_visibility === 'public') {
      if (!/^https:\/\/github\.com\//.test(component.repository_url || '')) {
        fail(`public component ${component.component_id} requires a GitHub repository URL`);
      }
      if (!/^[0-9a-f]{40}$/.test(component.commit_sha || '')) {
        fail(`public component ${component.component_id} requires a full commit SHA`);
      }
    }
    if (!/^\d{4}-\d{2}-\d{2}$/.test(component.last_verified_at || '')) {
      fail(`invalid last_verified_at for ${component.component_id}`);
    }
  }
}

const planSync = readFileSync(join(ROOT, 'docs/architecture/plan-sync.md'), 'utf8');
if (!/Status.*NEEDS REVIEW/i.test(planSync)) fail('plan-sync must retain NEEDS REVIEW until the source PDF is verified');

const roadmap = readFileSync(join(ROOT, 'docs/ROADMAP.md'), 'utf8');
for (const stage of ['E0', 'E1', 'E2', 'E3', 'E4', 'E5', 'E6', 'EL0', 'EL1', 'EL2', 'EL3', 'EL4', 'EL5', 'EL6', 'EL7']) {
  if (!roadmap.includes(stage)) fail(`ROADMAP.md missing stage ${stage}`);
}

const demo = JSON.parse(readFileSync(join(ROOT, 'docs/demo/synthetic-dataset.json'), 'utf8'));
if (demo.synthetic !== true) fail('demo dataset must declare synthetic=true');

if (externalUrls.size > 0) warn(`${externalUrls.size} external URL(s) were counted but not checked for availability`);

console.log(JSON.stringify({
  status: errors.length === 0 ? 'PASS' : 'FAIL',
  markdown_files: markdownFiles.length,
  json_files: files.filter((entry) => extname(entry).toLowerCase() === '.json').length,
  tracked_files: tracked.length,
  components: components?.components?.length ?? 0,
  external_urls_not_checked: externalUrls.size,
  png_metadata_chunks_scanned: pngMetadataChunks,
  errors,
  warnings,
}, null, 2));

process.exit(errors.length === 0 ? 0 : 1);
