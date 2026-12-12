#!/usr/bin/env node

import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { dirname, extname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(process.env.PERSONAL_OS_DOCS_ROOT || join(dirname(fileURLToPath(import.meta.url)), '..'));
const planAssetsMode = process.argv.includes('--plan-assets');
const errors = [];
const warnings = [];

const requiredFiles = [
  'README.md',
  'ARCHITECTURE.md',
  'VERSION',
  'components.json',
  'schemas/public-components.v3.schema.json',
  'package.json',
  'docs/IMPLEMENTATION_MATRIX.md',
  'docs/ROADMAP.md',
  'docs/repository-map.md',
  'docs/architecture/master-architecture-plan.md',
  'docs/architecture/plan-sync.md',
  'docs/architecture/repository-and-module-map.md',
  'docs/architecture/glossary.md',
  'docs/decisions/README.md',
  'docs/decisions/ADR-0005-canonical-monorepo.md',
  'docs/demo/README.md',
  'docs/demo/synthetic-dataset.json',
  'docs/engineering/MONOREPO_MIGRATION_REPORT.md',
  'docs/engineering/SOURCE_LINEAGE.md',
  'docs/engineering/MIGRATION_MATRIX.md',
  'docs/engineering/REPOSITORY_CONSOLIDATION.md',
  'docs/engineering/PUBLICATION_BOUNDARY_AUDIT.md',
  'docs/engineering/VERIFICATION_REPORT.md',
  'docs/engineering/F1_ORIGINAL_PROVENANCE/MANIFEST.json',
  'docs/engineering/F1_ORIGINAL_PROVENANCE/SHA256SUMS.txt',
  'docs/engineering/LICENSE_FILE_HASHES.json',
  'docs/engineering/source-target-manifest.json',
  'docs/engineering/PROPOSED_ASSET_FREEZE.json',
  'docs/engineering/SANITIZED_SOURCE_STAGE.zip',
  'tests/fixtures/SYNTHETIC_FIXTURE_MANIFEST.json',
  'tests/integration/privacy-scanner-negative-control.test.mjs',
  'tests/integration/publication-guard.test.mjs',
  'tests/integration/docs-artifact-idempotence.test.mjs',
  'tests/integration/docs-stale-claim-negative-control.test.mjs',
  'tests/integration/docs-path-allowlist-negative-control.test.mjs',
  'tests/integration/docs-count-consistency.test.mjs',
  'tests/integration/source-lineage-binding-negative-control.test.mjs',
  'tests/integration/sanitized-stage-negative-control.test.mjs',
  'tests/integration/asset-freeze-negative-control.test.mjs',
  'tests/integration/license-scope-negative-control.test.mjs',
  'tests/integration/bom-hash-negative-control.test.mjs',
  'tests/integration/tree-manifest-negative-control.test.mjs',
  'examples/synthetic/README.md',
  'tests/integration/registry-layout.test.mjs',
  'scripts/verify-f1-derived-package.mjs',
  'scripts/verify-f1-source-evidence.mjs',
  'scripts/verify-assets-frozen.mjs',
  'scripts/verify-license-scope.mjs',
  'scripts/verify-publication-gate.mjs',
  'scripts/verify-source-hashes.mjs',
  'scripts/verify-sanitized-stage.mjs',
  'scripts/verify-sanitized-stage-archive.mjs',
  'scripts/verify-source-lineage.mjs',
  'scripts/verify-untracked-evidence.mjs',
  'scripts/verify-tree-manifest.mjs',
  'scripts/generate-tree-manifest.mjs',
  'scripts/git-tree-hash.mjs',
  'scripts/verify-source-target-committed.mjs',
  'scripts/verify-sanitized-source.mjs',
  '.github/workflows/monorepo-ci.yml',
];

const skippedDirectories = new Set(['.git', 'node_modules']);
const forbiddenTrackedPatterns = [
  /(^|\/)\.env(?:\.|$)/i,
  /(^|\/)(?:id_rsa|id_ed25519|auth\.json|credentials\.json)$/i,
  /\.(?:sqlite|sqlite3|db|db-wal|db-shm|pem|key|pfx|p12|eml|msg|ndjson|log)$/i,
  /\.(?:lock|tmp|bak)$/i,
  /(^|\/)(?:node_modules|__pycache__|\.pytest_cache|\.mypy_cache|coverage|dist|build)(\/|$)/i,
];
const textExtensions = new Set(['.md', '.json', '.jsonl', '.yml', '.yaml', '.txt', '.mjs', '.js', '.py', '.ps1', '.cmd', '.bat', '.vbs', '.cs', '.xml', '.sh', '.toml']);
const windowsUserPathPattern = /\b[A-Za-z]:(?:\\{1,2}|\/)(?:Users|Documents and Settings)(?:\\{1,2}|\/)([A-Za-z0-9._-]+)/gi;
const unixUserPathPattern = /\/(?:Users|home)\/([A-Za-z0-9._-]+)\//gi;
const knownWorkspacePathPattern = /\b[A-Za-z]:(?:\\{1,2}|\/)Personal OS establishment(?:\\{1,2}|\/|$)/i;
const genericWindowsDrivePathPattern = /\b[A-Za-z]:[\\/]{1,2}[^\s"'<>|]+/g;
const emailPattern = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/;
const emailPatternGlobal = new RegExp(emailPattern.source, 'g');
const pathPatternAllowlist = new Set([
  'scripts/verify-docs.mjs',
  'scripts/scan-private-data.mjs',
]);
const tokenPatterns = [
  /BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY/,
  /\bgh[pousr]_[A-Za-z0-9_]{20,}\b/,
  /\bgithub_pat_[A-Za-z0-9_]{20,}\b/,
  /\bsk-[A-Za-z0-9]{32,}\b|\bsk-(?:proj|svcacct)-[A-Za-z0-9_-]{40,}\b/,
  /\bAKIA[0-9A-Z]{16}\b/,
];

function allFiles(directory) {
  const result = [];
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    if (entry.isDirectory() && skippedDirectories.has(entry.name)) continue;
    if (entry.isDirectory() && entry.name === 'artifacts') continue;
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

const pathCheckIndex = process.argv.indexOf('--path-check');
const pathCheckFile = pathCheckIndex >= 0 ? process.argv[pathCheckIndex + 1] : null;
if (pathCheckFile) {
  const text = readFileSync(join(ROOT, pathCheckFile), 'utf8');
  const disallowed = hasDisallowedAbsolutePath(text, pathCheckFile)
    || hasDisallowedEmail(text)
    || tokenPatterns.some((pattern) => pattern.test(text));
  console.log(JSON.stringify({
    schema: 'personal-os.docs-path-check.v1',
    status: disallowed ? 'FAIL' : 'PASS',
    file: pathCheckFile,
    disallowed,
  }, null, 2));
  process.exit(disallowed ? 1 : 0);
}

function isSyntheticDocsWindowsPath(value, path) {
  const normalized = value.replace(/[\\/]+/g, '\\').replace(/[`'"()\[\]{},;:]+$/, '');
  if (/^[A-Za-z]:\\(?:Program(?: Files(?: \(x86\))?)?|Windows|Python\d*|poppler|Tools)(?:\\|$)/i.test(normalized)) return true;
  if (/^[XY]:\\/i.test(normalized)) return true;
  if (/^[A-Za-z]:\\(?:Users(?:\\$|$|\\(?:example|user|demo|person|alice|x)(?:\\|$))|\.\.\.(?:\\|$))/i.test(normalized)) return true;
  if (/^[A-Za-z]:\\Users\\x）/.test(normalized)) return true;
  if (/^[A-Za-z]:\\Users\\\?\(x$/i.test(normalized)) return true;
  const firstSegment = normalized.split('\\').filter(Boolean)[1] || '';
  const syntheticRoots = /^(?:a|b|c|x|app|data|数据|课件|讲义|没有这个|missing|missing-public|none|path|Startup|ExampleWorkspace|nope|tools|media|bin|OneDrive|private|repo|proj|fake|tmp|fixtures?|example-bridge|example-wallpapers|Personal)$/i;
  if (
    /(?:^|\/)(?:tests|fixtures|examples\/synthetic)\//.test(path)
    && (
      syntheticRoots.test(firstSegment)
      || syntheticRoots.test(firstSegment.replace(/\.[^.]+$/, ''))
      || /^[a-z](?:\..+)?$/i.test(firstSegment)
    )
  ) {
    return true;
  }
  if (/(?:^|\/)docs\//i.test(path) || /(?:^|\/)README\.md$/i.test(path)) {
    if (normalized.includes('...') || syntheticRoots.test(firstSegment)) return true;
  }
  return false;
}

function hasDisallowedAbsolutePath(text, path) {
  if (pathPatternAllowlist.has(path)) return false;
  if (knownWorkspacePathPattern.test(text)) return true;
  const syntheticUsers = new Set(['alice', 'demo', 'example', 'fixtures', 'person', 'user', 'x']);
  for (const pattern of [windowsUserPathPattern, unixUserPathPattern]) {
    for (const match of text.matchAll(new RegExp(pattern.source, pattern.flags))) {
      if (!syntheticUsers.has(match[1].toLowerCase())) return true;
    }
  }
  for (const match of text.matchAll(genericWindowsDrivePathPattern)) {
    if (!isSyntheticDocsWindowsPath(match[0], path)) return true;
  }
  return false;
}

function hasDisallowedEmail(text) {
  const matches = [...text.matchAll(emailPatternGlobal)].map((match) => match[0]);
  return matches.some((value) => !/@(?:users\.noreply\.github\.com|example\.(?:com|edu|invalid|net|org))$/i.test(value));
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

let tracked = [];
if (planAssetsMode) {
  warn('git ls-files unavailable in plan-assets mode: using all non-artifact files');
} else {
  try {
    tracked = execFileSync('git', ['-c', 'core.quotepath=false', 'ls-files', '-z'], {
      cwd: ROOT,
      encoding: null,
    }).toString('utf8').split('\0').filter(Boolean);
  } catch (error) {
    fail(`git ls-files failed: ${error.message}`);
  }
}
const files = planAssetsMode
  ? allFiles(ROOT)
  : tracked.map((path) => join(ROOT, path)).filter((path) => existsSync(path));
const markdownFiles = files.filter((file) => extname(file).toLowerCase() === '.md');
const textFiles = files.filter((file) => textExtensions.has(extname(file).toLowerCase()));

for (const file of textFiles) {
  const text = readFileSync(file, 'utf8');
  const path = rel(file);
  if (hasDisallowedAbsolutePath(text, path)) fail(`${path}: contains a machine-specific absolute path`);
  if (hasDisallowedEmail(text)) fail(`${path}: contains a non-synthetic email-address-shaped value`);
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
  const linkText = text
    .replace(/```[\s\S]*?```/g, '')
    .replace(/`[^`]*`/g, '');
  const fenceCount = (text.match(/^```/gm) || []).length;
  if (fenceCount % 2 !== 0) fail(`${rel(file)}: unbalanced fenced code block`);

  for (const match of linkText.matchAll(linkPattern)) {
    let target = match[1].trim();
    if (target.startsWith('<') && target.endsWith('>')) target = target.slice(1, -1);
    if (/^(?:https?:\/\/|mailto:)/i.test(target)) {
      if (/^https?:\/\//i.test(target)) externalUrls.add(target);
      continue;
    }
    if (target.startsWith('#')) continue;
    if (target.includes('<PERSONAL_OS_ROOT>') || target.includes('<USER_HOME>') || target.includes('<F1_PACKAGE_ROOT>')) continue;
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
      if (hasDisallowedAbsolutePath(chunk.text, rel(file)) || hasDisallowedEmail(chunk.text) || tokenPatterns.some((pattern) => pattern.test(chunk.text))) {
        fail(`${rel(file)}: suspicious ${chunk.type} PNG metadata text`);
      }
    }
  } catch (error) {
    fail(`${rel(file)}: PNG metadata scan failed (${error.message})`);
  }
}

for (const path of tracked) {
  if (forbiddenTrackedPatterns.some((pattern) => pattern.test(path))) {
    fail(`tracked runtime, credential or generated path: ${path}`);
  }
  if (path.endsWith('.jsonl') && !/(^|\/)(fixtures|examples\/synthetic)\//.test(path)) {
    fail(`tracked runtime JSONL outside synthetic fixture allowlist: ${path}`);
  }
  if (path === '.github/workflows/docs-ci.yml') {
    fail('legacy v2 docs-ci workflow must be removed after monorepo CI migration');
  }
}

let components;
try {
  components = JSON.parse(readFileSync(join(ROOT, 'components.json'), 'utf8'));
} catch {
  components = null;
}

if (components) {
  const componentSchema = JSON.parse(readFileSync(join(ROOT, 'schemas/public-components.v3.schema.json'), 'utf8'));
  for (const message of schemaErrors(components, componentSchema, componentSchema)) fail(`components schema: ${message}`);

  const expected = {
    schema: 'personal-os.monorepo-components.v3',
    release: readFileSync(join(ROOT, 'VERSION'), 'utf8').trim(),
  };
  if (components.schema !== expected.schema) fail(`components.json schema must be ${expected.schema}`);
  if (components.release !== expected.release) fail(`components.json release ${components.release} != VERSION ${expected.release}`);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(components.snapshot_at || '')) fail('components.json snapshot_at must be YYYY-MM-DD');
  if (!Array.isArray(components.components) || components.components.length === 0) fail('components.json requires at least one component');

  const ids = new Set();
  const allowedVisibility = new Set(['Public', 'Private', 'Local-only', 'Not Located']);

  for (const component of components.components || []) {
    if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(component.id || '')) {
      fail(`invalid component id: ${component.id}`);
    }
    if (ids.has(component.id)) fail(`duplicate component id: ${component.id}`);
    ids.add(component.id);
    if (!allowedVisibility.has(component.visibility)) {
      fail(`invalid visibility for ${component.id}`);
    }
    for (const field of ['design', 'contract', 'implementation', 'tests', 'end_to_end', 'public_reproducible']) {
      if (!component.status?.[field]) fail(`component ${component.id} missing status.${field}`);
    }
    if (component.path !== null) {
      if (!existsSync(join(ROOT, component.path))) {
        if (planAssetsMode) warn(`component path missing in plan-assets mode: ${component.id}`);
        else fail(`component path missing for ${component.id}: ${component.path}`);
      }
      for (const entrypoint of component.entrypoints || []) {
        if (!existsSync(join(ROOT, component.path, entrypoint.path))) {
          if (planAssetsMode) warn(`entrypoint missing in plan-assets mode: ${component.id}/${entrypoint.path}`);
          else fail(`entrypoint missing for ${component.id}: ${entrypoint.path}`);
        }
      }
    }
    for (const command of component.verification?.commands || []) {
      if (!existsSync(join(ROOT, command.cwd))) {
        if (planAssetsMode) warn(`verification cwd missing in plan-assets mode: ${component.id}/${command.cwd}`);
        else fail(`verification cwd missing for ${component.id}: ${command.cwd}`);
      }
    }
  }
  for (const component of components.components || []) {
    for (const dependency of component.dependencies || []) {
      if (!ids.has(dependency.component)) {
        fail(`unknown dependency ${dependency.component} referenced by ${component.id}`);
      }
    }
  }
  if (!['Allowed', 'Blocked', 'NeedsUserDecision'].includes(components.repository?.public_push_gate)) {
    fail('repository public_push_gate is invalid');
  }
}

const planSync = readFileSync(join(ROOT, 'docs/architecture/plan-sync.md'), 'utf8');
if (!/Status.*NEEDS REVIEW/i.test(planSync)) fail('plan-sync must retain NEEDS REVIEW until the source PDF is verified');

const roadmap = readFileSync(join(ROOT, 'docs/ROADMAP.md'), 'utf8');
for (const stage of ['E0', 'E1', 'E2', 'E3', 'E4', 'E5', 'E6', 'EL0', 'EL1', 'EL2', 'EL3', 'EL4', 'EL5', 'EL6', 'EL7']) {
  if (!roadmap.includes(stage)) fail(`ROADMAP.md missing stage ${stage}`);
}

const setup = readFileSync(join(ROOT, 'docs/setup-and-run.md'), 'utf8');
if (/git clone https:\/\/github\.com\/zheweiwu080623-arch\/Personal-OS\.git/i.test(setup)) {
  fail('setup-and-run.md must not instruct users to clone an unavailable public feature branch');
}
const decisions = readFileSync(join(ROOT, 'docs/decisions/README.md'), 'utf8');
if (!decisions.includes('ADR-0005')) fail('decision index must include ADR-0005');
if (!decisions.includes('Superseded by ADR-0005')) fail('decision index must mark ADR-0003 superseded');
const platformCommand = components?.components
  ?.find((component) => component.id === 'personal-os-platform')
  ?.verification?.commands?.[0];
if (!platformCommand?.args?.includes('--f1-derived-json')) {
  fail('Platform registry command must pass --f1-derived-json');
}
const releaseSafety = readFileSync(join(ROOT, 'docs/release-safety.md'), 'utf8');
if (!releaseSafety.includes('181 unallowlisted hits')) fail('release-safety must record the current 181-hit pre-sanitization scan');
const publicationBoundary = readFileSync(join(ROOT, 'docs/engineering/PUBLICATION_BOUNDARY_AUDIT.md'), 'utf8');
if (!publicationBoundary.includes('path sanitization, license review and parser checks')) {
  fail('publication boundary must require license review for portable launchers');
}
const exampleRegistry = JSON.parse(readFileSync(join(ROOT, 'components.v3.example.json'), 'utf8'));
const componentSchema = JSON.parse(readFileSync(join(ROOT, 'schemas/public-components.v3.schema.json'), 'utf8'));
for (const message of schemaErrors(exampleRegistry, componentSchema, componentSchema)) {
  fail(`components example schema: ${message}`);
}

const staleClaimFiles = [
  'README.md',
  'ARCHITECTURE.md',
  'project-status.md',
  'PUBLIC_BOUNDARIES.md',
  'SECURITY.md',
  'THIRD_PARTY_NOTICES.md',
  'docs/repository-map.md',
  'docs/release-safety.md',
  'docs/setup-and-run.md',
  'docs/verification.md',
];
const staleClaims = [
  'This repository is documentation-only',
  'public repository contains documentation and screenshots only',
  'University OS source is not distributed in this public repository',
  'does not vendor',
];
for (const file of staleClaimFiles) {
  if (!existsSync(join(ROOT, file))) continue;
  const text = readFileSync(join(ROOT, file), 'utf8');
  const normalizedText = text.replace(/\s+/g, ' ');
  for (const claim of staleClaims) {
    if (normalizedText.includes(claim)) fail(`${file}: stale claim -> ${claim}`);
  }
}

const demo = JSON.parse(readFileSync(join(ROOT, 'docs/demo/synthetic-dataset.json'), 'utf8'));
if (demo.synthetic !== true) fail('demo dataset must declare synthetic=true');

const fixtureManifest = JSON.parse(readFileSync(join(ROOT, 'tests/fixtures/SYNTHETIC_FIXTURE_MANIFEST.json'), 'utf8'));
if (fixtureManifest.schema !== 'personal-os.v3.synthetic-fixture-provenance.v1') {
  fail(`fixture manifest schema must be personal-os.v3.synthetic-fixture-provenance.v1, got ${fixtureManifest.schema}`);
}
if (!Array.isArray(fixtureManifest.entries)) fail('fixture manifest entries must be an array');
if (fixtureManifest.entry_count !== fixtureManifest.entries?.length) fail('fixture manifest entry_count mismatch');
for (const entry of fixtureManifest.entries || []) {
  if (entry.synthetic !== true) fail(`fixture is not marked synthetic: ${entry.target_path}`);
  if (!entry.target_path || !entry.expected_target_sha256) fail('fixture manifest entry is incomplete');
}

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
