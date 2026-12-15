#!/usr/bin/env node

import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { dirname, extname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const args = process.argv.slice(2);
const manifestIndex = args.indexOf('--manifest');
const workspaceIndex = args.indexOf('--workspace');
const treeIndex = args.indexOf('--tree');
const repoIndex = args.indexOf('--repo');
const outputIndex = args.indexOf('--output');
const fixtureManifestIndex = args.indexOf('--fixture-manifest');
const historyMode = args.includes('--history');
const historyRefIndex = args.indexOf('--history-ref');
const historyRef = historyRefIndex >= 0 ? args[historyRefIndex + 1] : null;
const enforceReviewedFixtures = args.includes('--enforce-fixtures');
const manifestPath = manifestIndex >= 0 ? resolve(args[manifestIndex + 1]) : null;
const workspace = workspaceIndex >= 0 ? resolve(args[workspaceIndex + 1]) : ROOT;
const treeRoot = treeIndex >= 0 ? resolve(args[treeIndex + 1]) : null;
const repoRoot = repoIndex >= 0 ? resolve(args[repoIndex + 1]) : ROOT;
const outputRoot = outputIndex >= 0 ? resolve(args[outputIndex + 1]) : join(ROOT, 'artifacts', 'security');
const fixtureManifestPath = fixtureManifestIndex >= 0
  ? resolve(args[fixtureManifestIndex + 1])
  : join(ROOT, 'tests', 'fixtures', 'SYNTHETIC_FIXTURE_MANIFEST.json');

const patterns = [
  { id: 'private-key', regex: /BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY/g },
  { id: 'github-token', regex: /\bgh[pousr]_[A-Za-z0-9_]{20,}\b|\bgithub_pat_[A-Za-z0-9_]{20,}\b/g },
  { id: 'openai-token', regex: /\bsk-[A-Za-z0-9]{32,}\b|\bsk-(?:proj|svcacct)-[A-Za-z0-9_-]{40,}\b/g },
  { id: 'aws-key', regex: /\bAKIA[0-9A-Z]{16}\b/g },
  { id: 'bearer-token', regex: /\bBearer\s+[A-Za-z0-9._~+/=-]{20,}/g },
  { id: 'secret-assignment', regex: /\b(?:password|passwd|api[_-]?key|secret|access[_-]?token)\b\s*[:=]\s*["'][^"'\r\n]{8,}["']/gi },
  { id: 'machine-workspace-path', regex: /D:[\\/]Personal OS establishment/gi },
  { id: 'machine-user-path', regex: /C:[\\/]Users[\\/]75424/gi },
  { id: 'machine-research-path', regex: /D:[\\/]Personal-Workflow-Research/gi },
  { id: 'personal-display-name', regex: /空庭/g },
  { id: 'personal-university-identity', regex: /(?:上海交通大学浦江国际学院|SJTU\s+浦江国际学院)/g },
  { id: 'personal-academic-goal', regex: /(?:顶尖\s*CS\s*PhD|ACM\s*班|大一\s*\/\s*大二进正式科研组)/g },
  { id: 'personal-media-identity', regex: /(?:Neo-Soul|neo-soul|John Mayer|john mayer|johnmayer|李荣浩|li ronghao)/g },
  { id: 'personal-place-identity', regex: /上海本地音乐活动/g },
  { id: 'personal-university-account', regex: /ZheweiWu\d{4}/g },
  { id: 'personal-account-uid', regex: /202689/g },
  { id: 'windows-absolute-path', regex: /\b[A-Za-z]:(?:[\\/]{1,2})[^\s"'<>|]+/g },
  { id: 'unix-user-path', regex: /(?:^|\s)(?:\/Users\/[^/\s]+\/|\/home\/[^/\s]+\/)/gm },
  { id: 'email', regex: /\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g },
  { id: 'browser-profile-path', regex: /(?:^|[\\/])(?:chrome-profile|edge-profile|Cookies|Login Data|History|Session Storage|Local Storage)(?:[\\/]|$)/gim },
];

const allowlist = [
  {
    id: 'license-copyright-notice',
    applies: (path, patternId) => patternId === 'personal-display-name' && /(^|\/)LICENSE(?:\.[^/]*)?$/i.test(path),
  },
];
const allowlistIds = [
  ...allowlist.map((item) => item.id),
  'public-github-noreply',
  'public-github-author-metadata',
  'synthetic-or-public-example-email',
  'scanner-pattern-definition',
  'reviewed-provenance-path',
  'content-placeholder-value',
  'synthetic-windows-path',
];

function cleanGitEnvironment() {
  const env = { ...process.env };
  for (const key of Object.keys(env)) {
    if (key.startsWith('GIT_CONFIG_KEY_') || key.startsWith('GIT_CONFIG_VALUE_')) delete env[key];
  }
  delete env.GIT_CONFIG_COUNT;
  return env;
}

function sha256(buffer) {
  return createHash('sha256').update(buffer).digest('hex').toUpperCase();
}

function canonicalSha256(buffer, contentType) {
  if (contentType !== 'text') return sha256(buffer);
  let value = buffer.toString('utf8').replaceAll('\r\n', '\n').replaceAll('\r', '\n');
  return sha256(Buffer.from(value, 'utf8'));
}

function isSyntheticWindowsPath(value, path) {
  const normalized = value.replace(/[\\/]+/g, '\\').replace(/[`'"()\[\]{},;:]+$/, '');
  if (/^[A-Za-z]:\\(?:Program(?: Files(?: \(x86\))?)?|Windows|Python\d*|poppler|Tools)(?:\\|$)/i.test(normalized)) return true;
  if (/^[XY]:\\/i.test(normalized)) return true;
  if (/^[A-Za-z]:\\(?:Users(?:\\$|$|\\(?:example|user|demo|person|alice|x)(?:\\|$))|\.\.\.(?:\\|$))/i.test(normalized)) return true;
  if (/^[A-Za-z]:\\Users\\x）/.test(normalized)) return true;
  if (/^[A-Za-z]:\\Users\\\?\(x$/i.test(normalized)) return true;
  const firstSegment = normalized.split('\\').filter(Boolean)[1] || '';
  // Historical workspace-route tests used C:/cairn and C:/uos-a|b|c purely as
  // synthetic precedence inputs.  Keep that allowance narrow to test paths and
  // those exact synthetic root names; real user/workspace paths remain blocked.
  if (
    /(?:^|\/)tests\//.test(path)
    && /^[A-Za-z]:\\(?:cairn|uos-(?:a|b|c))(?:\\|$)/i.test(normalized)
  ) return true;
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

let reviewedFixturePaths = new Map();
if (existsSync(fixtureManifestPath)) {
  const fixtureManifest = JSON.parse(readFileSync(fixtureManifestPath, 'utf8'));
  for (const entry of fixtureManifest.entries || []) {
    for (const path of [entry.path, entry.source_path, entry.source_path_from_workspace, entry.target_path].filter(Boolean)) {
      reviewedFixturePaths.set(path, entry);
    }
  }
}
const fixtureManifestDisplay = displayPath(fixtureManifestPath);

function pngMetadataText(buffer) {
  const signature = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
  if (buffer.length < 8 || !buffer.subarray(0, 8).equals(signature)) return '';
  const text = [];
  let offset = 8;
  while (offset + 12 <= buffer.length) {
    const length = buffer.readUInt32BE(offset);
    const end = offset + 12 + length;
    if (end > buffer.length) break;
    const type = buffer.toString('ascii', offset + 4, offset + 8);
    if (['tEXt', 'zTXt', 'iTXt', 'eXIf'].includes(type)) {
      text.push(buffer.subarray(offset + 8, offset + 8 + length).toString('utf8'));
    }
    offset = end;
    if (type === 'IEND') break;
  }
  return text.join('\n');
}

function walkFiles(directory) {
  const files = [];
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const filePath = join(directory, entry.name);
    if (entry.isDirectory()) {
      files.push(...walkFiles(filePath));
    } else if (entry.isFile()) {
      files.push(filePath);
    }
  }
  return files;
}

let entries;
let historyText = null;
if (historyMode) {
  const revArgs = historyRef ? historyRef.split(/\s+/) : ['--all'];
  const history = execFileSync('git', ['-C', repoRoot, 'log', ...revArgs, '--full-history', '-m', '--no-color', '-p', '--binary'], {
    encoding: 'utf8',
    env: cleanGitEnvironment(),
    maxBuffer: 512 * 1024 * 1024,
  });
  historyText = history;
  entries = [];
  for (const commitBlock of history.split(/(?=^commit [0-9a-f]{40,64}$)/gm).filter((block) => block.trim())) {
    const firstDiff = commitBlock.search(/^diff --git /m);
    if (firstDiff < 0) {
      entries.push({ displayPath: 'git-history-metadata', filePath: null, text: commitBlock, history: true });
      continue;
    }
    if (firstDiff > 0) {
      entries.push({
        displayPath: 'git-history-metadata',
        filePath: null,
        text: commitBlock.slice(0, firstDiff),
        history: true,
      });
    }
    for (const section of commitBlock.slice(firstDiff).split(/(?=^diff --git )/m).filter(Boolean)) {
      const header = section.split(/\r?\n/, 1)[0];
      const quoted = header.match(/^diff --git "a\/(.+)" "b\/(.+)"$/);
      const plain = header.match(/^diff --git a\/(.+) b\/(.+)$/);
      const path = (quoted?.[2] || plain?.[2] || 'git-history-unparsed-file')
        .replaceAll('\\"', '"')
        .replaceAll('\\\\', '\\');
      entries.push({ displayPath: path, filePath: null, text: section, history: true });
    }
  }
} else if (manifestPath) {
  const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
  const rows = Array.isArray(manifest) ? manifest : manifest.entries || manifest.runs || [];
  const dispositionMode = rows.some((entry) => typeof entry.decision === 'string');
  entries = rows
    .filter((entry) => dispositionMode ? entry.decision === 'include' : Boolean(entry.source_path_from_workspace))
    .map((entry) => ({
      displayPath: entry.source_path_from_workspace || entry.source_path,
      filePath: join(workspace, entry.source_path_from_workspace || entry.source_path),
    }));
} else if (treeRoot) {
  if (!existsSync(treeRoot) || !statSync(treeRoot).isDirectory()) {
    throw new Error(`Tree root does not exist: ${treeRoot}`);
  }
  entries = walkFiles(treeRoot).map((filePath) => ({
    displayPath: relative(treeRoot, filePath).replaceAll('\\', '/'),
    filePath,
  }));
} else {
  const tracked = execFileSync('git', ['-C', repoRoot, '-c', 'core.quotepath=false', 'ls-files', '-co', '--exclude-standard', '-z'], {
    encoding: null,
    env: cleanGitEnvironment(),
  })
    .toString('utf8')
    .split('\0')
    .filter(Boolean);
  entries = tracked.map((path) => ({ displayPath: path, filePath: join(repoRoot, path) }));
}

const hits = [];
const scanned = [];
for (const entry of entries) {
  if (entry.filePath !== null && !existsSync(entry.filePath)) continue;
  const path = entry.displayPath.replaceAll('\\', '/');
  const isFixturePath = /(?:^|\/)(?:fixtures|examples\/synthetic)(?:\/|$)/.test(path);
  const isFixtureManifestPath = path === 'tests/fixtures/SYNTHETIC_FIXTURE_MANIFEST.json';
  const reviewedEntry = reviewedFixturePaths.get(path);
  if (!historyMode && (treeRoot || enforceReviewedFixtures) && isFixturePath && !isFixtureManifestPath && !reviewedEntry) {
    hits.push({ path, pattern: 'unreviewed-fixture', allowlist: null });
    continue;
  }
  if (/(?:^|\/)(?:chrome-profile|edge-profile|Default|Cookies|Login Data|History|Web Data|Session Storage|Local Storage|Network Persistent State|Preferences|Secure Preferences)(?:\/|$)/i.test(path)) {
    hits.push({ path, pattern: 'browser-profile-path', allowlist: null });
    continue;
  }
  const buffer = entry.filePath === null ? Buffer.from(entry.text, 'utf8') : readFileSync(entry.filePath);
  const extension = extname(path).toLowerCase();
  const textExtensions = new Set(['.md', '.txt', '.json', '.jsonl', '.yml', '.yaml', '.mjs', '.js', '.py', '.ps1', '.cmd', '.bat', '.vbs', '.cs', '.xml', '.sh', '.toml', '.ini', '.css', '.html', '.svg', '.lock', '.tmp', '.bak']);
  const textBasenames = new Set(['.gitignore', '.gitattributes', 'LICENSE', 'VERSION', '.synthetic-only']);
  const text = entry.history
    ? buffer.toString('utf8')
    : extension === '.png'
      ? pngMetadataText(buffer)
      : textExtensions.has(extension) || textBasenames.has(path.split('/').at(-1))
        ? buffer.toString('utf8')
        : '';
  scanned.push({ path, bytes: buffer.length });
  if (reviewedEntry && (treeRoot || enforceReviewedFixtures) && path === reviewedEntry.target_path && reviewedEntry.reviewed_sha256) {
    const actual = canonicalSha256(buffer, reviewedEntry.content_type);
    if (actual !== reviewedEntry.reviewed_sha256) {
      hits.push({ path, pattern: 'fixture-provenance-hash-mismatch', allowlist: null });
      continue;
    }
  }
  for (const pattern of patterns) {
    if (pattern.id === 'browser-profile-path') continue;
    const matches = [...text.matchAll(new RegExp(pattern.regex.source, pattern.regex.flags))]
      .map((match) => match[0]);
    if (pattern.id === 'browser-profile-path' && new RegExp(pattern.regex.source, pattern.regex.flags).test(path)) {
      matches.push(path);
    }
    if (matches.length === 0) continue;
    const pathAllowance = allowlist.find((item) => item.applies(path, pattern.id));
    let allowance = historyMode && pathAllowance?.id !== 'license-copyright-notice'
      ? null
      : pathAllowance;
    if (pattern.id === 'email' && matches.every((value) => /@users\.noreply\.github\.com$/i.test(value.trim()))) {
      allowance = { id: 'public-github-noreply' };
    }
    if (
      entry.history
      && entry.filePath === null
      && pattern.id === 'personal-display-name'
      && /^(?:Author|Commit):[^\n]*@users\.noreply\.github\.com>/m.test(text)
      && matches.every((value) => new RegExp(`^(?:Author|Commit):[^\\n]*${value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}[^\\n]*@users\\.noreply\\.github\\.com>`, 'm').test(text))
    ) {
      allowance = { id: 'public-github-author-metadata' };
    }
    if (reviewedEntry && (treeRoot || enforceReviewedFixtures) && path === reviewedEntry.target_path) {
      if ((reviewedEntry.allowed_patterns || []).includes(pattern.id)) {
        allowance = { id: 'reviewed-provenance-path' };
      }
    }
    if (pattern.id === 'email' && matches.every((value) => /@(?:users\.noreply\.github\.com|example\.(?:com|edu|invalid|net|org))$/i.test(value))) {
      allowance = { id: 'synthetic-or-public-example-email' };
    }
    if (
      pattern.id === 'secret-assignment'
      && matches.every((value) => /(?:abcd|secret|hunter2|do-not-print|placeholder|dummy|redacted|hidden|fixture|test)/i.test(value))
    ) {
      allowance = { id: 'content-placeholder-value' };
    }
    if (
      pattern.id === 'unix-user-path'
      && matches.every((value) => /\/(?:home|Users)\/(?:alice|x)(?:\/|$)/i.test(value.trim()))
    ) {
      allowance = { id: 'content-placeholder-value' };
    }
    if (pattern.id === 'windows-absolute-path' && matches.every((value) => isSyntheticWindowsPath(value, path))) {
      allowance = { id: 'synthetic-windows-path' };
    }
    if (
      path === 'scripts/scan-private-data.mjs'
      && [
        'machine-workspace-path',
        'machine-user-path',
        'machine-research-path',
        'windows-absolute-path',
        'unix-user-path',
        'personal-display-name',
        'personal-university-identity',
        'personal-academic-goal',
        'personal-media-identity',
        'personal-place-identity',
        'personal-university-account',
        'personal-account-uid',
      ].includes(pattern.id)
    ) {
      allowance = { id: 'scanner-pattern-definition' };
    }
    if (
      path === 'apps/cairn/scripts/public-check.py'
      && pattern.id === 'windows-absolute-path'
    ) {
      allowance = { id: 'scanner-pattern-definition' };
    }
    hits.push({ path, pattern: pattern.id, allowlist: allowance?.id || null });
  }
}

const unallowlisted = hits.filter((hit) => hit.allowlist === null);
function displayPath(value) {
  const candidate = resolve(value);
  const relativePath = relative(ROOT, candidate);
  if (relativePath === '') return '.';
  return relativePath.startsWith('..') ? '<external-input>' : relativePath.replaceAll('\\', '/');
}

const summary = {
  schema: 'personal-os.privacy-scan.v1',
  generated_at: new Date().toISOString(),
  command: ['node', 'scripts/scan-private-data.mjs', ...args.map((arg) => existsSync(arg) ? displayPath(arg) : arg)].join(' '),
  scope: historyMode
    ? 'git-history'
    : manifestPath
      ? 'source-disposition-include-set'
      : treeRoot
        ? 'derived-source-tree'
        : 'git-nonignored-working-tree',
  workspace: displayPath(treeRoot || repoRoot || workspace),
  scanned_file_count: scanned.length,
  scanned_bytes: scanned.reduce((sum, file) => sum + file.bytes, 0),
  pattern_ids: patterns.map((pattern) => pattern.id),
  allowlist_ids: allowlistIds,
  fixture_manifest: fixtureManifestDisplay,
  fixture_manifest_present: existsSync(fixtureManifestPath),
  reviewed_fixture_entry_count: existsSync(fixtureManifestPath)
    ? JSON.parse(readFileSync(fixtureManifestPath, 'utf8')).entries?.length ?? 0
    : 0,
  reviewed_fixture_path_alias_count: reviewedFixturePaths.size,
  history_merge_aware: historyMode,
  history_ref: historyMode ? (historyRef || '--all') : null,
  history_commit_delta_count: historyMode
    ? ((historyText || '').match(/^commit [0-9a-f]{40,64}$/gm) || []).length
    : null,
  hit_count: hits.length,
  unallowlisted_hit_count: unallowlisted.length,
  status: unallowlisted.length === 0 ? 'PASS' : 'FAIL',
  hits,
};

mkdirSync(outputRoot, { recursive: true });
writeFileSync(join(outputRoot, 'privacy-scan.json'), JSON.stringify(summary, null, 2) + '\n');
console.log(JSON.stringify(summary, null, 2));
process.exit(unallowlisted.length === 0 ? 0 : 1);
