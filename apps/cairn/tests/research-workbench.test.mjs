import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import {
  DEMO_RESEARCH_PROGRAM,
  RESEARCH_WORKBENCH_SOURCE,
  filterRuns,
  getExperiment,
  getRun,
  routeSearchItems,
  summarizeProgram,
} from '../modules/research-workbench/demo-data.js';
import { renderWorkbench } from '../modules/research-workbench/render.js';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');

function state(overrides = {}) {
  return {
    route: 'control-room',
    experimentId: 'memory',
    expTab: 'live',
    runId: '',
    findingId: '',
    runStatus: 'all',
    runExperiment: 'all',
    compareIds: ['run-014', 'run-022'],
    railOpen: true,
    searchQuery: '',
    theme: 'p5',
    toast: '',
    ...overrides,
  };
}

test('Research Workbench demo model is explicit, comprehensive and internally resolvable', () => {
  assert.equal(RESEARCH_WORKBENCH_SOURCE.connected, false);
  assert.match(RESEARCH_WORKBENCH_SOURCE.boundary, /Control Plane not connected/i);
  assert.deepEqual(DEMO_RESEARCH_PROGRAM.experiments.map((exp) => exp.id), ['memory', 'decision', 'multi-agent']);
  assert.deepEqual(DEMO_RESEARCH_PROGRAM.experiments.map((exp) => exp.live.kind), ['memory', 'decision', 'multi-agent']);
  assert.equal(DEMO_RESEARCH_PROGRAM.nodes.length, 2);
  assert.equal(DEMO_RESEARCH_PROGRAM.providers.length, 4);
  assert.deepEqual(DEMO_RESEARCH_PROGRAM.providers.map((provider) => provider.id), ['deepseek', 'openai', 'claude', 'gemini']);

  for (const run of DEMO_RESEARCH_PROGRAM.runs) {
    const exp = getExperiment(DEMO_RESEARCH_PROGRAM, run.experimentId);
    assert.ok(exp, `run ${run.id} must resolve experiment`);
    assert.ok(exp.variants.some((variant) => variant.id === run.variantId), `run ${run.id} must resolve variant`);
    assert.equal(run.dataset, exp.dataset.version);
    assert.ok(Array.isArray(run.trace) && run.trace.length > 0);
  }
  for (const finding of DEMO_RESEARCH_PROGRAM.findings) {
    assert.ok(getExperiment(DEMO_RESEARCH_PROGRAM, finding.experimentId));
    for (const ref of finding.evidenceRefs) {
      if (ref.startsWith('run:')) assert.ok(getRun(DEMO_RESEARCH_PROGRAM, ref.slice(4)), `${ref} must resolve`);
    }
    if (finding.status === 'Hypothesis') assert.equal(finding.evidenceCount, 0);
  }
  assert.equal(summarizeProgram(DEMO_RESEARCH_PROGRAM).experiments, 3);
  assert.equal(summarizeProgram(DEMO_RESEARCH_PROGRAM).activeRuns, 2);
  assert.equal(summarizeProgram(DEMO_RESEARCH_PROGRAM).onlineNodes, 2);
});

test('Run filters and global search stay inside the demo model', () => {
  assert.deepEqual(filterRuns(DEMO_RESEARCH_PROGRAM, { experimentId: 'memory' }).map((run) => run.id), ['run-014', 'run-015', 'run-016', 'run-017']);
  assert.ok(filterRuns(DEMO_RESEARCH_PROGRAM, { status: 'active' }).every((run) => ['RUNNING', 'STARTING', 'VERIFYING'].includes(run.status)));
  assert.ok(filterRuns(DEMO_RESEARCH_PROGRAM, { status: 'queued' }).every((run) => run.status.startsWith('WAITING') || run.status === 'QUEUED'));
  assert.ok(routeSearchItems(DEMO_RESEARCH_PROGRAM, 'run-014').some((item) => item.kind === 'Run' && item.label === 'run-014'));
  assert.ok(routeSearchItems(DEMO_RESEARCH_PROGRAM, 'M-007').some((item) => item.kind === 'Finding' && item.label === 'M-007'));
  assert.ok(routeSearchItems(DEMO_RESEARCH_PROGRAM, 'Decision Architecture').some((item) => item.kind === 'Experiment'));
  assert.deepEqual(routeSearchItems(DEMO_RESEARCH_PROGRAM, ''), []);
});

test('Control Room renders three experiment cards, resources, providers, findings and honest demo boundaries', () => {
  const html = renderWorkbench(state());
  assert.match(html, /DEMO SNAPSHOT/);
  assert.match(html, /Control Plane not connected/);
  assert.match(html, /data-experiment-id="memory"/);
  assert.match(html, /data-experiment-id="decision"/);
  assert.match(html, /data-experiment-id="multi-agent"/);
  assert.match(html, /data-node-id="node-a"/);
  assert.match(html, /data-node-id="node-b"/);
  assert.match(html, /data-provider-id="deepseek"/);
  assert.match(html, /data-provider-id="gemini"/);
  assert.match(html, /data-rw-open-finding="M-007"/);
  assert.match(html, /Run preflight<\/button>/);
  assert.match(html, /title="Control Plane not connected; no state was changed"/);
  assert.doesNotMatch(html, /sk-[A-Za-z0-9]{12,}/);
});

test('all primary Research Workbench routes render and retain shared navigation semantics', () => {
  for (const route of ['control-room', 'experiments', 'runs', 'workflow', 'datasets', 'findings', 'resources', 'settings']) {
    const html = renderWorkbench(state({ route }));
    assert.match(html, new RegExp(`data-route="${route}"`));
    for (const label of ['Control Room', 'Experiments', 'Runs &amp; Compare', 'Findings', 'Resources', 'Settings']) {
      assert.ok(html.includes(label), `${route} should keep nav item ${label}`);
    }
    assert.ok((html.match(/disabled/g) || []).length >= 1, `${route} should expose unavailable write controls honestly`);
  }
});

test('experiment detail tabs and three domain-specific Live Monitors are distinct', () => {
  for (const tab of ['overview', 'design', 'runs', 'compare', 'findings', 'artifacts']) {
    const html = renderWorkbench(state({ route: 'experiment', experimentId: 'memory', expTab: tab }));
    assert.match(html, new RegExp(`data-tab="${tab}"`));
    assert.match(html, /Definition v0\.4/);
  }
  const memory = renderWorkbench(state({ route: 'experiment', experimentId: 'memory', expTab: 'live' }));
  assert.match(memory, /data-live-monitor="memory"/);
  assert.match(memory, /Memory Lifecycle|MEMORY LIFECYCLE/i);
  assert.match(memory, /Memory Inspector|MEMORY INSPECTOR/i);
  assert.match(memory, /Scope Guard|SCOPE GUARD/i);
  assert.match(memory, /M-071/);

  const decision = renderWorkbench(state({ route: 'experiment', experimentId: 'decision', expTab: 'live' }));
  assert.match(decision, /data-live-monitor="decision"/);
  assert.match(decision, /Rule trace/);
  assert.match(decision, /AI trace/);
  assert.match(decision, /Arbitration trace/);
  assert.match(decision, /NEED_INFO/);

  const multi = renderWorkbench(state({ route: 'experiment', experimentId: 'multi-agent', expTab: 'live' }));
  assert.match(multi, /data-live-monitor="multi-agent"/);
  assert.match(multi, /WORKFLOW GRAPH/);
  assert.match(multi, /AGENT SWIMLANE/);
  assert.match(multi, /COMMUNICATION & HANDOFF/);
  assert.match(multi, /SHARED STATE DIFF/);
  assert.match(multi, /RESOURCE OVERLAY/);
});

test('Run and Finding drawers expose reproducible evidence without claiming backend control', () => {
  const runHtml = renderWorkbench(state({ route: 'runs', runId: 'run-014' }));
  assert.match(runHtml, /data-drawer="run"/);
  assert.match(runHtml, /data-run-id="run-014"/);
  assert.match(runHtml, /TIMELINE \/ TRACE TREE/);
  assert.match(runHtml, /REPRODUCIBLE CONFIG SNAPSHOT/);
  assert.match(runHtml, /does not trigger a rerun/i);
  const findingHtml = renderWorkbench(state({ route: 'findings', findingId: 'M-007' }));
  assert.match(findingHtml, /data-drawer="finding"/);
  assert.match(findingHtml, /data-finding-id="M-007"/);
  assert.match(findingHtml, /Applicable scope/);
  assert.match(findingHtml, /NEXT CHECK/);
  assert.match(findingHtml, /run:run-014/);
});

test('Research entry and full-height domain rail are wired into the existing shell', () => {
  const indexHtml = readFileSync(join(ROOT, 'public', 'index.html'), 'utf8');
  const appJs = readFileSync(join(ROOT, 'public', 'app.js'), 'utf8');
  const styles = readFileSync(join(ROOT, 'public', 'styles.css'), 'utf8');
  const researchStyles = readFileSync(
    join(ROOT, 'modules', 'research-workbench', 'research-workbench.css'),
    'utf8',
  );
  assert.match(indexHtml, /data-domain-tab="research-hub" data-open-tab="research-workbench"/);
  assert.match(appJs, /button\.dataset\.openTab \|\| button\.dataset\.domainTab/);
  assert.match(appJs, /research-workbench/);
  assert.match(styles, /#app \{ padding-left: 148px; \}/);
  assert.match(styles, /\.domain-rail \{[\s\S]*height: 100dvh;/);
  assert.match(styles, /\.domain-rail button \{[\s\S]*justify-content: flex-start;/);
  assert.match(researchStyles, /--rw-font-display: "Segoe UI", "Microsoft YaHei", Tahoma, sans-serif;/);
  assert.match(researchStyles, /\.rw-program-row h1 \{[\s\S]*font-family: var\(--rw-font-display\)/);
  assert.match(researchStyles, /\.rw-page-head h2 \{[^}]*font-family: var\(--rw-font-display\)/);
  assert.doesNotMatch(researchStyles, /body\[data-theme="p5"\] \.rw-(?:program-row h1|page-head h2)[^{]*\{[^}]*skewX/);
});
