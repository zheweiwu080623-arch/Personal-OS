#!/usr/bin/env node

import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, extname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const manifest = JSON.parse(readFileSync(join(ROOT, 'docs', 'engineering', 'source-target-manifest.json'), 'utf8'));
const checked = [];
const errors = [];

function result(path, kind, status, detail = null) {
  checked.push({ path, kind, status, detail });
  if (status === 'FAIL') errors.push(`${path}: ${detail}`);
}

function fileSha256(path) {
  return createHash('sha256').update(readFileSync(path)).digest('hex').toUpperCase();
}

const docsCheck = spawnSync(process.execPath, ['scripts/verify-docs.mjs'], {
  cwd: ROOT,
  encoding: 'utf8',
});
const docsCheckOutput = `${docsCheck.stdout || ''}${docsCheck.stderr || ''}`;

for (const entry of (manifest.entries || []).filter((row) => row.sanitized)) {
  const absolute = join(ROOT, entry.target_path);
  if (!existsSync(absolute)) {
    result(entry.target_path, 'exists', 'FAIL', 'missing file');
    continue;
  }
  const extension = extname(entry.target_path).toLowerCase();
  const run = (executable, args, env = process.env) => spawnSync(executable, args, {
    cwd: ROOT,
    encoding: 'utf8',
    env: { ...env, ...process.env },
  });
  if (['.mjs', '.js'].includes(extension)) {
    const check = run(process.execPath, ['--check', absolute]);
    result(entry.target_path, 'node-check', check.status === 0 ? 'PASS' : 'FAIL', check.stderr);
    continue;
  }
  if (extension === '.py') {
    const check = run('python', ['-X', 'utf8', '-c', 'import ast,sys; ast.parse(open(sys.argv[1],encoding="utf-8-sig").read())', absolute]);
    result(entry.target_path, 'python-ast', check.status === 0 ? 'PASS' : 'FAIL', check.stderr);
    continue;
  }
  if (extension === '.ps1') {
    const script = '$t=$null;$e=$null;[void][System.Management.Automation.Language.Parser]::ParseFile($env:PERSONAL_OS_PARSE_FILE,[ref]$t,[ref]$e);if($e.Count){$e|ForEach-Object{[Console]::Error.WriteLine($_.Message)};exit 2}';
    const check = run('pwsh', ['-NoProfile', '-NonInteractive', '-Command', script], { PERSONAL_OS_PARSE_FILE: absolute });
    result(entry.target_path, 'powershell-parser', check.status === 0 ? 'PASS' : 'FAIL', check.stderr);
    continue;
  }
  if (extension === '.json') {
    try {
      JSON.parse(readFileSync(absolute, 'utf8'));
      result(entry.target_path, 'json-parse', 'PASS');
    } catch (error) {
      result(entry.target_path, 'json-parse', 'FAIL', error.message);
    }
    continue;
  }
  if (extension === '.cs') {
    if (entry.target_path.endsWith('/shell/PlannerShell.cs')) {
      const shellRoot = dirname(absolute);
      const sdkRoot = process.env.PERSONAL_OS_WEBVIEW2_SDK_ROOT || join(shellRoot, 'sdk');
      const compiler = process.env.WINDIR
        ? join(process.env.WINDIR, 'Microsoft.NET', 'Framework64', 'v4.0.30319', 'csc.exe')
        : null;
      const required = [
        join(sdkRoot, 'Microsoft.Web.WebView2.Core.dll'),
        join(sdkRoot, 'Microsoft.Web.WebView2.WinForms.dll'),
      ];
      if (required.every(existsSync) && compiler && existsSync(compiler)) {
        const outputRoot = join(ROOT, 'artifacts', 'verify', 'csharp');
        mkdirSync(outputRoot, { recursive: true });
        const outputPath = join(outputRoot, 'PlannerShell.exe');
        const args = [
          '/nologo',
          '/target:winexe',
          '/platform:x64',
          '/optimize+',
          `/out:${outputPath}`,
          `/reference:${required[0]}`,
          `/reference:${required[1]}`,
          '/reference:System.dll',
          '/reference:System.Core.dll',
          '/reference:System.Drawing.dll',
          '/reference:System.Windows.Forms.dll',
          absolute,
        ];
        const check = spawnSync(compiler, args, {
          cwd: shellRoot,
          encoding: 'utf8',
          env: process.env,
        });
        const compilerHelp = spawnSync(compiler, ['/help'], { encoding: 'utf8' });
        result(
          entry.target_path,
          'csharp-build',
          check.status === 0 ? 'PASS' : 'FAIL',
          JSON.stringify({
            compiler,
            compiler_version: (compilerHelp.stdout || '').split(/\r?\n/).find(Boolean) || null,
            determinism: 'BUILD_NOT_DETERMINISTIC',
            command: [compiler, ...args],
            sdk_references: required.map((path) => ({ path, sha256: fileSha256(path) })),
            exit_code: check.status,
            output: `${check.stdout || ''}${check.stderr || ''}`.trim(),
            output_sha256: existsSync(outputPath) ? fileSha256(outputPath) : null,
          }),
        );
      } else {
        result(
          entry.target_path,
          'csharp-build',
          'NOT_RUN',
          'C# compiler or WebView2 SDK reference path is unavailable.',
        );
      }
    } else {
      result(entry.target_path, 'csharp-parser', 'NOT_RUN', 'No .NET compiler is configured for this additional C# file.');
    }
    continue;
  }
  if (['.md', '.txt'].includes(extension)) {
    result(
      entry.target_path,
      'docs-validator',
      docsCheck.status === 0 ? 'PASS' : 'FAIL',
      docsCheck.status === 0
        ? 'executable root docs validator (scripts/verify-docs.mjs) passed'
        : docsCheckOutput.slice(-400),
    );
    continue;
  }
  if (['.vbs', '.cmd'].includes(extension)) {
    result(entry.target_path, 'launcher-static-review', 'NOT_RUN', 'Windows launcher is reviewed statically; no side-effect smoke test is safe in CI.');
    continue;
  }
  if (entry.target_path.endsWith('.gitignore')) {
    result(entry.target_path, 'ignore-coverage', 'PASS', 'checked by verify-repo ignore coverage evidence');
    continue;
  }
  result(entry.target_path, 'unsupported-extension', 'NOT_RUN', 'No safe parser was defined for this file type.');
}

const declaredLaunchers = (manifest.entries || [])
  .filter((entry) => /\.(?:vbs|cmd)$/i.test(entry.target_path))
  .map((entry) => ({
    path: entry.target_path,
    kind: 'launcher-static-review',
    status: 'NOT_RUN',
    detail: 'Windows launcher is reviewed statically; no side-effect smoke test is safe in CI.',
  }));

const pigeonLauncher = join(ROOT, 'services', 'pigeon', 'windows', 'PigeonLauncher.ps1');
if (existsSync(pigeonLauncher)) {
  const text = readFileSync(pigeonLauncher, 'utf8');
  result('services/pigeon/windows/PigeonLauncher.ps1', 'root-resolution', text.includes('$PSScriptRoot') && !text.includes('<PIGEON_ROOT>') ? 'PASS' : 'FAIL');
}

const notRunCount = checked.filter((row) => row.status === 'NOT_RUN').length;
const summary = {
  schema: 'personal-os.sanitized-source-verification.v1',
  status: errors.length > 0
    ? 'FAIL'
    : notRunCount > 0
      ? 'PASS_WITH_DECLARED_NOT_RUN'
      : 'PASS',
  changed_file_count: checked.filter((row, index, rows) => rows.findIndex((candidate) => candidate.path === row.path) === index).length,
  pass_count: checked.filter((row) => row.status === 'PASS').length,
  not_run_count: notRunCount,
  declared_launcher_not_run_count: declaredLaunchers.length,
  csharp_artifact_determinism: 'BUILD_NOT_DETERMINISTIC',
  errors,
  checked,
  declared_launchers: declaredLaunchers,
};
const outputRoot = join(ROOT, 'artifacts', 'verify');
mkdirSync(outputRoot, { recursive: true });
writeFileSync(join(outputRoot, 'sanitized-source-summary.json'), `${JSON.stringify(summary, null, 2)}\n`, 'utf8');
console.log(JSON.stringify(summary, null, 2));
process.exit(errors.length === 0 ? 0 : 1);
