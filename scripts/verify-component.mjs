#!/usr/bin/env node

import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const registry = JSON.parse(readFileSync(join(ROOT, 'components.json'), 'utf8'));
const requested = process.argv.slice(2).filter((value) => value !== '--all');
const selected = requested.length
  ? registry.components.filter((component) => requested.includes(component.id))
  : registry.components;

const registryErrors = [];
if (registry.schema !== 'personal-os.monorepo-components.v3') registryErrors.push('invalid registry schema');
const ids = new Set();
for (const component of registry.components || []) {
  if (ids.has(component.id)) registryErrors.push(`duplicate id: ${component.id}`);
  ids.add(component.id);
  if (component.path !== null && !existsSync(join(ROOT, component.path))) {
    registryErrors.push(`missing component path: ${component.id}`);
  }
  for (const entrypoint of component.entrypoints || []) {
    if (component.path === null || !existsSync(join(ROOT, component.path, entrypoint.path))) {
      registryErrors.push(`missing entrypoint: ${component.id}/${entrypoint.path}`);
    }
  }
  for (const command of component.verification?.commands || []) {
    if (!existsSync(join(ROOT, command.cwd))) registryErrors.push(`missing test cwd: ${component.id}/${command.cwd}`);
  }
}
for (const component of registry.components || []) {
  for (const dependency of component.dependencies || []) {
    if (!ids.has(dependency.component)) registryErrors.push(`unknown dependency: ${component.id} -> ${dependency.component}`);
  }
}
if (registryErrors.length) {
  console.error(JSON.stringify({ status: 'FAIL', registry_errors: registryErrors }, null, 2));
  process.exit(2);
}

if (requested.length && selected.length !== requested.length) {
  console.error(JSON.stringify({ status: 'FAIL', error: 'unknown component id in selection' }));
  process.exit(2);
}

const results = [];
for (const component of selected) {
  const commands = component.verification?.commands || [];
  if (commands.length === 0) {
    results.push({
      id: component.id,
      status: component.visibility === 'Not Located' ? 'NOT_RUN_EXPECTED' : 'NOT_RUN',
      commands: [],
      known_gaps: component.verification?.known_gaps || [],
    });
    continue;
  }
  const componentResults = [];
  let failed = false;
  for (const command of commands) {
    const started = Date.now();
    const processResult = spawnSync(command.executable, command.args, {
      cwd: join(ROOT, command.cwd),
      encoding: 'utf8',
      timeout: 15 * 60 * 1000,
      env: { ...process.env, GIT_CONFIG_COUNT: '', GIT_CONFIG_KEY_0: '', GIT_CONFIG_VALUE_0: '' },
    });
    const stdout = processResult.stdout || '';
    const stderr = processResult.stderr || '';
    const exitCode = processResult.status ?? 124;
    const expected = command.expected_exit_code ?? 0;
    const combined = `${stdout}\n${stderr}`;
    const countMatch = combined.match(new RegExp(command.count_regex, 'm'));
    const observedCount = countMatch ? Number.parseInt(countMatch[1], 10) : null;
    const countPassed = observedCount === command.expected_count;
    const passed = !processResult.error && exitCode === expected && countPassed;
    if (!passed && command.required !== false) failed = true;
    componentResults.push({
      command: [command.executable, ...command.args],
      cwd: command.cwd,
      expected_exit_code: expected,
      exit_code: exitCode,
      expected_count: command.expected_count,
      observed_count: observedCount,
      count_unit: command.count_unit,
      count_passed: countPassed,
      elapsed_ms: Date.now() - started,
      expected_summary: command.expected_summary || null,
      passed,
      stdout_tail: stdout.split(/\r?\n/).slice(-20),
      stderr_tail: stderr.split(/\r?\n/).slice(-20),
    });
  }
  const platformNotRun = component.id === 'personal-os-platform';
  const partial = component.status.tests !== 'Verified' || (component.verification?.known_gaps || []).length > 0;
  results.push({
    id: component.id,
    status: failed ? 'FAIL' : (platformNotRun ? 'PARTIAL' : (partial ? 'PASS_WITH_KNOWN_GAPS' : 'PASS')),
    partial_reasons: platformNotRun ? ['F1_FULL_VALIDATOR_NOT_RUN'] : (partial ? component.verification?.known_gaps || [] : []),
    commands: componentResults,
    known_gaps: component.verification?.known_gaps || [],
  });
}

const summary = {
  schema: 'personal-os.monorepo-verification.v1',
  generated_at: new Date().toISOString(),
  repository_public_push_gate: registry.repository.public_push_gate,
  overall_status: results.some((result) => result.status === 'FAIL')
    ? 'FAIL'
    : results.some((result) => (
      result.status.startsWith('PASS_WITH')
      || result.status === 'PARTIAL'
      || result.status === 'NOT_RUN'
      || result.status === 'NOT_RUN_EXPECTED'
    ))
      ? 'PARTIAL'
      : 'PASS',
  results,
};

const outputDir = join(ROOT, 'artifacts', 'verify');
mkdirSync(outputDir, { recursive: true });
writeFileSync(join(outputDir, 'summary.json'), JSON.stringify(summary, null, 2) + '\n');
console.log(JSON.stringify(summary, null, 2));
process.exit(summary.overall_status === 'FAIL' ? 1 : 0);
