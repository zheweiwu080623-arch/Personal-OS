import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';

export function cleanGitEnvironment() {
  const env = { ...process.env };
  for (const key of Object.keys(env)) {
    if (key.startsWith('GIT_CONFIG_KEY_') || key.startsWith('GIT_CONFIG_VALUE_')) delete env[key];
  }
  delete env.GIT_CONFIG_COUNT;
  return env;
}

export function sha256(buffer) {
  return createHash('sha256').update(buffer).digest('hex').toUpperCase();
}

export function listIndex(root) {
  const raw = execFileSync('git', ['ls-files', '-s', '-z'], {
    cwd: root,
    encoding: null,
    env: cleanGitEnvironment(),
  }).toString('utf8');
  const entries = new Map();
  for (const record of raw.split('\0').filter(Boolean)) {
    const match = /^(\d+) ([0-9a-f]+) (\d)\t(.+)$/.exec(record);
    if (!match) throw new Error(`Unexpected git ls-files record: ${record}`);
    const [, mode, objectId, stage, path] = match;
    if (stage !== '0') throw new Error(`Unmerged index entry: ${path}`);
    entries.set(path, { mode, objectId, stage, path });
  }
  return entries;
}

export function readIndexBlobs(root, objectIds) {
  const unique = [...new Set(objectIds)];
  if (unique.length === 0) return new Map();
  const output = execFileSync('git', ['cat-file', '--batch'], {
    cwd: root,
    input: `${unique.join('\n')}\n`,
    encoding: null,
    env: cleanGitEnvironment(),
    maxBuffer: 512 * 1024 * 1024,
  });
  const blobs = new Map();
  let offset = 0;
  while (offset < output.length) {
    const newline = output.indexOf(0x0A, offset);
    if (newline < 0) throw new Error('Truncated git cat-file header');
    const header = output.subarray(offset, newline).toString('utf8');
    const match = /^([0-9a-f]+) (\S+) (\d+)$/.exec(header);
    if (!match) throw new Error(`Unexpected git cat-file header: ${header}`);
    const [, objectId, type, sizeText] = match;
    if (type !== 'blob') throw new Error(`Expected blob for ${objectId}, got ${type}`);
    const size = Number.parseInt(sizeText, 10);
    const start = newline + 1;
    const end = start + size;
    if (end > output.length) throw new Error(`Truncated git blob ${objectId}`);
    blobs.set(objectId, output.subarray(start, end));
    offset = end + 1;
  }
  return blobs;
}
