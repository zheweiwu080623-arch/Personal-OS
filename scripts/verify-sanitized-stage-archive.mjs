#!/usr/bin/env node

import { spawnSync } from 'node:child_process';
import { existsSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const archive = process.env.PERSONAL_OS_SANITIZED_STAGE_ARCHIVE
  || join(ROOT, 'docs', 'engineering', 'SANITIZED_SOURCE_STAGE.zip');
const manifest = join(ROOT, 'docs', 'engineering', 'source-target-manifest.json');
const verifier = join(ROOT, 'scripts', 'verify-sanitized-stage.mjs');
if (!existsSync(archive)) {
  console.log(JSON.stringify({
    schema: 'personal-os.sanitized-stage-archive-verification.v1',
    status: 'REQUIRED_NOT_RUN',
    errors: ['sanitized stage archive is missing'],
  }, null, 2));
  process.exit(1);
}

const extractRoot = mkdtempSync(join(tmpdir(), 'personal-os-sanitized-archive-'));
try {
  const extract = spawnSync('python', ['-X', 'utf8', '-m', 'zipfile', '-e', archive, extractRoot], {
    cwd: ROOT,
    encoding: 'utf8',
  });
  if (extract.status !== 0) {
    throw new Error(`zip extraction failed: ${extract.stderr || extract.stdout}`);
  }
  const verify = spawnSync(process.execPath, [verifier, '--manifest', manifest, '--tree', extractRoot], {
    cwd: ROOT,
    encoding: 'utf8',
  });
  console.log(JSON.stringify({
    schema: 'personal-os.sanitized-stage-archive-verification.v1',
    status: verify.status === 0 ? 'PASS' : 'FAIL',
    archive,
    verifier_output: JSON.parse(verify.stdout || '{}'),
    errors: verify.status === 0 ? [] : [(verify.stderr || verify.stdout || '').trim()],
  }, null, 2));
  process.exit(verify.status === 0 ? 0 : 1);
} finally {
  rmSync(extractRoot, { recursive: true, force: true });
}
