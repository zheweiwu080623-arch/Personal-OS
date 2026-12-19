import {
  DEMO_RESEARCH_PROGRAM as PROGRAM,
  RESEARCH_WORKBENCH_SOURCE,
  filterRuns,
  findingsForExperiment,
  getExperiment,
  getFinding,
  getNode,
  getProvider,
  getRun,
  routeSearchItems,
  runsForExperiment,
  statusTone,
  summarizeProgram,
} from './demo-data.js';

const NAV_ITEMS = [
  { route: 'control-room', label: 'Control Room', icon: '◉', hint: 'Three experiments, resources and attention', p0: true },
  { route: 'experiments', label: 'Experiments', icon: '⚗', hint: 'Memory, Decision and Multi-Agent studies', p0: true },
  { route: 'runs', label: 'Runs & Compare', icon: '≋', hint: 'Run history and side-by-side comparison', p0: true },
  { route: 'workflow', label: 'Workflow Studio', icon: '⌘', hint: 'Runtime topology view', p1: true },
  { route: 'datasets', label: 'Datasets', icon: '▤', hint: 'Benchmarks, samples and versions', p1: true },
  { route: 'findings', label: 'Findings', icon: '✦', hint: 'Claims, evidence and next checks', p0: true },
  { route: 'resources', label: 'Resources', icon: '▣', hint: 'Workers, GPUs and provider gateways', p0: true },
  { route: 'settings', label: 'Settings', icon: '⚙', hint: 'Provider, budget and retention policy', p0: true },
];

const EXPERIMENT_TABS = [
  ['overview', 'Overview', 'Question, status and next step'],
  ['design', 'Design', 'Dataset, variants, controls and evaluator'],
  ['live', 'Live Monitor', 'Domain-specific running view'],
  ['runs', 'Runs', 'All run records for this experiment'],
  ['compare', 'Compare', 'Variants and selected runs'],
  ['findings', 'Findings', 'Claims, evidence and limitations'],
  ['artifacts', 'Artifacts', 'Outputs, logs, charts and snapshots'],
];

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (char) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[char]));
}

function fmt(value) {
  if (value === null || value === undefined || value === '') return 'N/A';
  return esc(value);
}

function compactId(id) {
  const value = String(id || '');
  return value.length > 20 ? `${value.slice(0, 10)}…${value.slice(-6)}` : value;
}

function badge(status, text = null) {
  return `<span class="rw-badge tone-${statusTone(status)}" data-state="${esc(String(status).toLowerCase().replaceAll('_', '-'))}">${esc(text ?? status)}</span>`;
}

function progress(exp) {
  const done = Number(exp.progress?.done || 0);
  const total = Number(exp.progress?.total || 0);
  const width = total > 0 ? Math.max(0, Math.min(100, Math.round(done / total * 100))) : 0;
  return `
    <div class="rw-progress" role="progressbar" aria-label="${esc(exp.name)} ${done} of ${total} ${esc(exp.progress?.unit || 'cases')}" aria-valuemin="0" aria-valuemax="${total}" aria-valuenow="${done}">
      <i style="width:${width}%"></i>
    </div>
    <div class="rw-progress-copy"><b>${done} / ${total}</b><span>${esc(exp.progress?.unit || 'cases')} · exact case count, not a time estimate</span></div>
  `;
}

function avatars(items, limit = 4) {
  const list = (items || []).slice(0, limit);
  return `<span class="rw-avatar-stack">${list.map((item) => `<span title="${esc(item)}">${esc(String(item).slice(0, 1).toUpperCase())}</span>`).join('')}</span>`;
}

function sourceBanner() {
  return `
    <div class="rw-demo-banner" role="status">
      <span class="rw-demo-dot"></span>
      <b>${esc(RESEARCH_WORKBENCH_SOURCE.label)}</b>
      <span>${esc(RESEARCH_WORKBENCH_SOURCE.boundary)} · every number on this screen is illustrative demo data</span>
    </div>`;
}

function topbar(state) {
  const theme = state.theme === 'p3r' ? 'p3r' : 'p5';
  return `
    <header class="rw-topbar">
      <div class="rw-program-id">
        <div class="rw-program-mark">A</div>
        <div>
          <div class="rw-eyebrow">${esc(PROGRAM.eyebrow)}</div>
          <div class="rw-program-row">
            <h1>${esc(PROGRAM.name)}</h1>
            <span class="rw-target">${esc(PROGRAM.targetLabel)}</span>
          </div>
        </div>
      </div>
      <div class="rw-top-actions">
        <div class="rw-search">
          <span aria-hidden="true">⌕</span>
          <input type="search" data-rw-search value="${esc(state.searchQuery || '')}" placeholder="Search experiments, runs, findings, datasets…" aria-label="Search Research Workbench" autocomplete="off" />
          <kbd>⌘K</kbd>
          <div class="rw-search-results" data-rw-search-results></div>
        </div>
        <div class="rw-theme-switch" role="group" aria-label="Research theme">
          <button type="button" data-rw-theme="p5" aria-pressed="${theme === 'p5'}" class="${theme === 'p5' ? 'active' : ''}" title="Persona 5 · black and red">P5</button>
          <button type="button" data-rw-theme="p3r" aria-pressed="${theme === 'p3r'}" class="${theme === 'p3r' ? 'active' : ''}" title="Persona 3R · blue and white">P3R</button>
        </div>
        <button type="button" class="rw-icon-button" data-rw-toggle-rail aria-label="Toggle findings and alerts rail" title="Toggle findings and alerts rail">▥</button>
      </div>
    </header>`;
}

function summaryBar(state) {
  const s = summarizeProgram(PROGRAM);
  const active = state.route === 'experiments' ? 'experiments'
    : state.route === 'runs' ? 'runs'
      : state.route === 'resources' ? 'resources' : '';
  return `
    <div class="rw-summarybar">
      <div class="rw-summary-item ${active === 'experiments' ? 'is-current' : ''}">
        <button type="button" class="rw-summary-main" data-rw-go="experiments"><span>Experiments</span><b>${s.experiments}</b></button>
        <small>3 research lines</small>
      </div>
      <div class="rw-summary-item ${active === 'runs' ? 'is-current' : ''}">
        <button type="button" class="rw-summary-main" data-rw-go="runs" data-rw-run-status="active"><span>Active runs</span><b>${s.activeRuns}</b></button>
        <button type="button" class="rw-summary-minor" data-rw-go="runs" data-rw-run-status="queued">${s.queuedRuns} queued / waiting →</button>
      </div>
      <div class="rw-summary-item ${active === 'resources' ? 'is-current' : ''}">
        <button type="button" class="rw-summary-main" data-rw-go="resources"><span>Workers online</span><b>${s.onlineNodes}</b></button>
        <small>${s.busyWorkers} busy worker slots</small>
      </div>
      <div class="rw-summary-item ${active === 'resources' ? 'is-current' : ''}">
        <button type="button" class="rw-summary-main" data-rw-go="resources"><span>Providers</span><b>${s.healthyProviders} / ${s.providers}</b></button>
        <small>healthy · 1 auth · 1 limited</small>
      </div>
      <div class="rw-summary-item rw-summary-alert">
        <button type="button" class="rw-summary-main" data-rw-go="findings"><span>Attention</span><b>${s.attention}</b></button>
        <small>budget warning · demo only</small>
      </div>
      <div class="rw-quick-actions" aria-label="Control actions unavailable in demo">
        <button type="button" disabled title="Control Plane not connected; no state was changed">Run preflight</button>
        <button type="button" disabled title="Control Plane not connected; no state was changed">Start queued</button>
        <button type="button" disabled title="Pause all requires confirmation and a connected Control Plane">Pause all</button>
      </div>
    </div>`;
}

function nav(state) {
  const route = state.route === 'experiment' ? 'experiments' : state.route;
  return `
    <nav class="rw-nav" aria-label="Research Workbench">
      <div class="rw-nav-title">
        <span>RESEARCH</span>
        <b>Workbench</b>
      </div>
      ${NAV_ITEMS.map((item) => `
        <button type="button" class="${route === item.route ? 'is-active' : ''}" data-rw-route="${item.route}" title="${esc(item.hint)}">
          <span class="rw-nav-icon">${item.icon}</span>
          <span class="rw-nav-copy"><b>${esc(item.label)}</b><small>${esc(item.hint)}</small></span>
          ${item.p1 ? '<em>P1</em>' : ''}
        </button>`).join('')}
      <div class="rw-nav-foot">
        <span class="rw-dot-live"></span>
        <div><b>Local-first</b><small>Demo mode · no live writes</small></div>
      </div>
    </nav>`;
}

function experimentCard(exp) {
  const finding = getFinding(PROGRAM, exp.lastFindingId);
  return `
    <article class="rw-experiment-card" data-experiment-id="${esc(exp.id)}" data-state="${esc(exp.status.toLowerCase())}">
      <div class="rw-card-head">
        <div>
          <div class="rw-card-kicker">${esc(exp.shortName)} EXPERIMENT</div>
          <h3>${esc(exp.name)}</h3>
        </div>
        ${badge(exp.status, exp.status.replaceAll('_', ' '))}
      </div>
      <p class="rw-card-question">${esc(exp.question)}</p>
      <div class="rw-card-runline">
        <span><b>${esc(exp.activeVariant)}</b></span>
        <span class="rw-mono">${esc(exp.activeRunId)}</span>
      </div>
      ${progress(exp)}
      <div class="rw-card-facts">
        <span><i>Worker</i>${esc(exp.worker)}</span>
        <span><i>Provider</i>${esc(exp.provider)}</span>
        <span><i>Latest event</i>${esc(exp.lastEvent)}</span>
      </div>
      ${finding ? `<button type="button" class="rw-card-finding" data-rw-open-finding="${esc(finding.id)}"><span>${esc(finding.id)} · ${esc(finding.status)}</span><b>${esc(finding.title)}</b><small>${esc(finding.nextCheck)}</small></button>` : ''}
      <div class="rw-card-actions">
        <button type="button" class="rw-button rw-button-primary" data-rw-open-experiment="${esc(exp.id)}" data-rw-open-tab="live">Open monitor</button>
        <button type="button" class="rw-button" data-rw-open-experiment="${esc(exp.id)}" data-rw-open-tab="overview">Overview</button>
        <button type="button" class="rw-button rw-button-muted" disabled title="Control Plane not connected; no state was changed">Pause</button>
      </div>
    </article>`;
}

function nodeCard(node) {
  const vramPct = node.vramTotal ? Math.round(node.vramUsed / node.vramTotal * 100) : null;
  return `
    <article class="rw-node-card" data-node-id="${esc(node.id)}" data-state="${esc(node.status.toLowerCase())}">
      <div class="rw-card-head">
        <div><div class="rw-card-kicker">WORKER NODE</div><h3>${esc(node.name)}</h3></div>
        ${badge(node.status)}
      </div>
      <div class="rw-node-host"><span class="rw-heartbeat"></span>${esc(node.host)} · heartbeat ${esc(node.heartbeat)}</div>
      <div class="rw-node-gpu">
        <div><i>GPU</i><b>${esc(node.gpu)}</b></div>
        <div><i>VRAM</i><b>${node.vramTotal ? `${node.vramUsed} / ${node.vramTotal} GB` : 'N/A · Not instrumented'}</b></div>
      </div>
      ${node.vramTotal ? `<div class="rw-meter"><i style="width:${vramPct}%"></i></div>` : '<div class="rw-uninstrumented">Hardware telemetry not reported on this node</div>'}
      <dl class="rw-node-facts">
        <div><dt>GPU util.</dt><dd>${node.gpuUtilization == null ? 'N/A' : `${node.gpuUtilization}%`}</dd></div>
        <div><dt>CPU / RAM</dt><dd>${esc(node.cpu)} · ${esc(node.ram)}</dd></div>
        <div><dt>Disk</dt><dd>${esc(node.disk)}</dd></div>
        <div><dt>Workers</dt><dd>${node.workers.online} online · ${node.workers.busy} busy</dd></div>
        <div><dt>Runs</dt><dd>${esc(node.runs.join(', '))} · ${node.queued} queued</dd></div>
      </dl>
      <div class="rw-inline-actions">
        <button type="button" class="rw-button" disabled title="Worker control unavailable in demo">Drain</button>
        <button type="button" class="rw-button" disabled title="Scheduler control unavailable in demo">Pause scheduling</button>
      </div>
    </article>`;
}

function providerMini(provider) {
  return `
    <article class="rw-provider-mini" data-provider-id="${esc(provider.id)}" data-state="${esc(provider.status.toLowerCase().replaceAll(' ', '-'))}">
      <div class="rw-provider-dot"></div>
      <div class="rw-provider-main">
        <b>${esc(provider.name)}</b>
        <small>${esc(provider.defaultModel)}</small>
      </div>
      ${badge(provider.status)}
      <div class="rw-provider-rate"><i style="width:${provider.budget}%"></i></div>
      <small class="rw-provider-note">${esc(provider.latency)} · ${esc(provider.errorRate)} · ${esc(provider.cost)}</small>
    </article>`;
}

function activityRow(event) {
  const tone = event.category === 'Budget Warning' ? 'warning' : event.category.includes('Error') ? 'danger' : 'neutral';
  return `
    <button type="button" class="rw-activity-row tone-${tone}" data-rw-open-run="${esc(event.runId)}">
      <time>${esc(event.time)}</time>
      <span class="rw-activity-marker"></span>
      <span class="rw-activity-copy"><b>${esc(event.category)}</b><span>${esc(event.text)}</span></span>
      <span class="rw-activity-exp">${esc(getExperiment(PROGRAM, event.experimentId)?.shortName || '')}</span>
      <span class="rw-activity-arrow">↗</span>
    </button>`;
}

function findingCard(finding, { compact = false } = {}) {
  return `
    <button type="button" class="rw-finding-card ${compact ? 'is-compact' : ''}" data-rw-open-finding="${esc(finding.id)}">
      <span class="rw-finding-top"><b>${esc(finding.id)}</b>${badge(finding.status)}<em>${esc(finding.type)}</em></span>
      <strong>${esc(finding.title)}</strong>
      <span class="rw-finding-scope">${esc(finding.scope)}</span>
      <span class="rw-finding-meta"><span>${finding.evidenceCount} evidence ref${finding.evidenceCount === 1 ? '' : 's'}</span><span>${esc(finding.confidence)}</span></span>
      ${compact ? '' : `<span class="rw-finding-next"><i>Next check</i>${esc(finding.nextCheck)}</span>`}
    </button>`;
}

function renderRail(state) {
  if (!state.railOpen) return '';
  const latest = PROGRAM.findings.slice(0, 3);
  return `
    <aside class="rw-rail" aria-label="Findings and alerts">
      <div class="rw-rail-head"><span class="rw-eyebrow">LATEST FINDINGS</span><button type="button" data-rw-toggle-rail aria-label="Collapse findings rail">×</button></div>
      ${latest.map((finding) => findingCard(finding, { compact: true })).join('')}
      <div class="rw-rail-alert">
        <span class="rw-alert-icon">!</span>
        <div><b>${esc(PROGRAM.alerts[0].title)}</b><small>${esc(PROGRAM.alerts[0].detail)}</small></div>
      </div>
      <button type="button" class="rw-rail-link" data-rw-go="findings">Open all findings <span>→</span></button>
      <div class="rw-rail-note"><span class="rw-demo-dot"></span>Demo evidence only. No finding is promoted to a verified fact.</div>
    </aside>`;
}

function renderControlRoom() {
  const s = summarizeProgram(PROGRAM);
  return `
    <div class="rw-page" data-page="control-room">
      <div class="rw-page-head">
        <div><div class="rw-eyebrow">CONTROL ROOM · DEFAULT</div><h2>Research at a glance</h2><p>Three Agent Systems experiments, two local Worker nodes and four model Provider routes. Every state below is clearly marked demo data.</p></div>
        <div class="rw-page-head-state"><span class="rw-pulse"></span><b>Demo snapshot</b><small>updated 15:42 · no live stream</small></div>
      </div>
      <section class="rw-section">
        <div class="rw-section-head"><div><span class="rw-eyebrow">EXPERIMENT STATUS</span><h3>What the three research lines are doing</h3></div><button type="button" class="rw-text-link" data-rw-go="experiments">All experiments →</button></div>
        <div class="rw-experiment-grid">${PROGRAM.experiments.map(experimentCard).join('')}</div>
      </section>
      <section class="rw-section">
        <div class="rw-section-head"><div><span class="rw-eyebrow">RESOURCE POOL</span><h3>Two Worker nodes, explicit hardware availability</h3></div><button type="button" class="rw-text-link" data-rw-go="resources">Resources →</button></div>
        <div class="rw-node-grid">${PROGRAM.nodes.map(nodeCard).join('')}</div>
      </section>
      <section class="rw-section">
        <div class="rw-section-head"><div><span class="rw-eyebrow">PROVIDER POOL</span><h3>Health, latency, usage and limits</h3></div><span class="rw-section-sub">${s.healthyProviders} healthy · ${s.providers} configured statuses</span></div>
        <div class="rw-provider-grid">${PROGRAM.providers.map(providerMini).join('')}</div>
      </section>
      <section class="rw-section">
        <div class="rw-section-head"><div><span class="rw-eyebrow">GLOBAL ACTIVITY</span><h3>Important events, not raw debug logs</h3></div><span class="rw-section-sub">latest first · ${PROGRAM.events.length} visible</span></div>
        <div class="rw-activity-list">${PROGRAM.events.slice(0, 7).map(activityRow).join('')}</div>
      </section>
    </div>`;
}

function renderExperimentsPage() {
  return `
    <div class="rw-page" data-page="experiments">
      <div class="rw-page-head">
        <div><div class="rw-eyebrow">EXPERIMENTS</div><h2>Three research lines, one shared experiment kernel</h2><p>Each experiment keeps its own question, variants, monitor and findings while sharing Run, Trace, Evaluation and Artifact contracts.</p></div>
        <button type="button" class="rw-button rw-button-muted" disabled title="Experiment creation is unavailable in demo mode">New experiment</button>
      </div>
      <div class="rw-experiment-grid rw-experiment-grid--wide">${PROGRAM.experiments.map(experimentCard).join('')}</div>
      <section class="rw-callout rw-callout-neutral"><span class="rw-callout-icon">i</span><div><b>Research question before trace</b><p>Open a monitor to inspect a live domain view. Run and Trace detail is always reached from an Experiment, Variant and Run context.</p></div></section>
    </div>`;
}

function tabbar(exp, state) {
  return `
    <div class="rw-tabbar" role="tablist" aria-label="${esc(exp.name)} sections">
      ${EXPERIMENT_TABS.map(([id, label, hint]) => `<button type="button" role="tab" aria-selected="${state.expTab === id}" class="${state.expTab === id ? 'is-active' : ''}" data-rw-exp-tab="${id}" title="${esc(hint)}">${esc(label)}</button>`).join('')}
    </div>`;
}

function experimentHeader(exp) {
  return `
    <div class="rw-exp-header">
      <div class="rw-exp-heading">
        <div class="rw-crumbs"><button type="button" data-rw-route="experiments">Experiments</button><span>/</span><b>${esc(exp.name)}</b></div>
        <div class="rw-exp-title-row"><h2>${esc(exp.name)}</h2>${badge(exp.status, exp.status.replaceAll('_', ' '))}<span class="rw-version">Definition ${esc(exp.definitionVersion)}</span></div>
        <p>${esc(exp.question)}</p>
        <div class="rw-hypothesis"><span>Current hypothesis</span>${esc(exp.hypothesis)}</div>
      </div>
      <div class="rw-exp-meta">
        <span><i>Owner</i>${esc(exp.owner)}</span><span><i>Updated</i>${esc(exp.updatedAt)} · demo snapshot</span>
        <div class="rw-exp-actions">
          <button type="button" class="rw-button" disabled title="Control Plane not connected">Edit design</button>
          <button type="button" class="rw-button rw-button-primary" disabled title="Control Plane not connected">Queue run</button>
          <button type="button" class="rw-button" disabled title="Control Plane not connected">Pause experiment</button>
          <button type="button" class="rw-button" disabled title="Export requires the real artifact owner">Export report</button>
        </div>
      </div>
    </div>`;
}

function listItems(items) {
  return `<ul class="rw-list">${(items || []).map((item) => `<li>${esc(item)}</li>`).join('')}</ul>`;
}

function renderOverview(exp) {
  const finding = getFinding(PROGRAM, exp.lastFindingId);
  const activeRuns = runsForExperiment(PROGRAM, exp.id).slice(0, 4);
  return `
    <div class="rw-overview-grid">
      <section class="rw-panel rw-panel-span2">
        <div class="rw-panel-head"><span class="rw-eyebrow">QUESTION & HYPOTHESIS</span>${badge(exp.status, exp.status.replaceAll('_', ' '))}</div>
        <h3>${esc(exp.question)}</h3>
        <p class="rw-lead">${esc(exp.hypothesis)}</p>
        <div class="rw-mini-facts"><span><i>Dataset</i>${esc(exp.dataset.label)} · ${exp.dataset.cases} cases</span><span><i>Active arm</i>${esc(exp.activeVariant)}</span><span><i>Next step</i>${esc(exp.nextStep)}</span></div>
      </section>
      <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">CURRENT PROGRESS</span><span class="rw-mono">${esc(exp.activeRunId)}</span></div>${progress(exp)}<div class="rw-mini-facts rw-mini-facts--stack"><span><i>Worker</i>${esc(exp.worker)}</span><span><i>Provider</i>${esc(exp.provider)} · ${esc(exp.model)}</span><span><i>Last event</i>${esc(exp.lastEvent)}</span></div></section>
      <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">SNAPSHOT METRICS</span><span>demo</span></div><div class="rw-metric-stack">${(exp.live.metrics || []).map((m) => `<div><span>${esc(m.label)}</span><b>${esc(m.value)}</b><small>${esc(m.note)}</small></div>`).join('')}</div></section>
      <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">LATEST FINDING</span><button type="button" data-rw-exp-tab="findings" class="rw-text-link">All findings →</button></div>${finding ? findingCard(finding, { compact: true }) : '<p class="rw-empty">No finding yet.</p>'}</section>
      <section class="rw-panel rw-panel-span2"><div class="rw-panel-head"><span class="rw-eyebrow">RECENT RUNS</span><button type="button" class="rw-text-link" data-rw-exp-tab="runs">Open Runs →</button></div>${renderRunTable(activeRuns, { compact: true })}</section>
    </div>`;
}

function renderDesign(exp) {
  return `
    <div class="rw-two-col">
      <section class="rw-panel">
        <div class="rw-panel-head"><span class="rw-eyebrow">EXPERIMENT DESIGN</span><span class="rw-version">${esc(exp.definitionVersion)}</span></div>
        <h3>Dataset and fixed conditions</h3>
        <div class="rw-design-grid">
          <div><span>Dataset</span><b>${esc(exp.dataset.label)}</b><small>${esc(exp.dataset.version)} · ${exp.dataset.cases} cases · frozen demo</small></div>
          <div><span>Evaluator</span><b>${esc(exp.design.evaluation[0])}</b><small>${esc(exp.design.evaluation.slice(1).join(' · '))}</small></div>
        </div>
        <h4>Fixed conditions</h4>${listItems(exp.design.fixed)}
        <h4>Changing variables</h4>${listItems(exp.design.changing)}
        <div class="rw-budget-line"><span>Demo budget</span><b>${esc(exp.design.budget)}</b></div>
      </section>
      <section class="rw-panel">
        <div class="rw-panel-head"><span class="rw-eyebrow">VARIANTS</span><span>${exp.variants.length} arms</span></div>
        <div class="rw-variant-list">${exp.variants.map((variant) => `<div class="rw-variant-row ${variant.id === exp.activeVariantId ? 'is-active' : ''}"><div><b>${esc(variant.id)} · ${esc(variant.name)}</b><small>${esc(variant.note)}</small></div><span>${esc(variant.role)}</span>${badge(variant.status)}</div>`).join('')}</div>
        <div class="rw-model-route"><span class="rw-eyebrow">MODEL / RULE ROUTE</span><b>${esc(exp.provider)} · ${esc(exp.model)}</b><small>Provider and model are explicit experiment variables, not product defaults.</small></div>
      </section>
    </div>`;
}

function renderLiveHeader(exp) {
  return `
    <div class="rw-live-head">
      <div><span class="rw-live-dot"></span><b>${esc(exp.live.kind.toUpperCase())} LIVE MONITOR</b><span class="rw-live-divider"></span><strong>${esc(exp.activeVariant)}</strong>${badge(exp.status, exp.status.replaceAll('_', ' '))}</div>
      <div class="rw-live-summary"><span><b>${esc(exp.activeRunId)}</b> · ${esc(exp.statusDetail)}</span><span>${esc(exp.worker)}</span><span>${esc(exp.provider)} · ${esc(exp.model)}</span></div>
    </div>`;
}

function renderMemoryMonitor(exp) {
  const live = exp.live;
  const budgetPct = Math.round(live.budget.used / live.budget.limit * 100);
  return `
    <div class="rw-domain-monitor rw-memory-monitor" data-live-monitor="memory">
      ${renderLiveHeader(exp)}
      <div class="rw-monitor-grid rw-monitor-grid--memory">
        <section class="rw-panel">
          <div class="rw-panel-head"><div><span class="rw-eyebrow">MEMORY LIFECYCLE</span><h3>Ingest → Forget</h3></div><span class="rw-live-tag">ACTIVE STAGE</span></div>
          <ol class="rw-lifecycle">${live.lifecycle.map((step, idx) => `<li class="state-${step.state}"><span>${String(idx + 1).padStart(2, '0')}</span><b>${esc(step.label)}</b><i>${step.state === 'active' ? 'current' : step.state}</i></li>`).join('')}</ol>
          <div class="rw-event-strip"><span class="rw-eyebrow">EVENT TRACE</span>${live.eventTrace.map((step, idx) => `<b>${esc(step)}</b>${idx < live.eventTrace.length - 1 ? '<i>→</i>' : ''}`).join('')}</div>
        </section>
        <section class="rw-panel">
          <div class="rw-panel-head"><div><span class="rw-eyebrow">CURRENT CASE / AGENT SESSION</span><h3>${esc(live.currentCase.id)} · ${esc(live.currentCase.title)}</h3></div><span class="rw-mono">${exp.progress.done} / ${exp.progress.total}</span></div>
          <div class="rw-case-prompt"><span>USER INPUT / TASK CONTEXT</span><p>${esc(live.currentCase.prompt)}</p></div>
          <div class="rw-retrieval-head"><div><span class="rw-eyebrow">RETRIEVED MEMORIES</span><b>${live.currentCase.retrieved.filter((item) => item.injected).length} injected · ${live.currentCase.retrieved.filter((item) => !item.injected).length} filtered</b></div><span class="rw-mono">scope guard on</span></div>
          <div class="rw-retrieval-list">${live.currentCase.retrieved.map((item) => `<div class="rw-retrieval-row ${item.injected ? 'is-injected' : 'is-excluded'}"><span class="rw-memory-id">${esc(item.id)}</span><div><b>${esc(item.type)}</b><small>${esc(item.scope)} · ${esc(item.reason)}</small></div><span class="rw-score">${item.score.toFixed(2)}</span><span class="rw-retrieval-state">${item.injected ? 'INJECTED' : 'FILTERED'}</span></div>`).join('')}</div>
          <p class="rw-case-answer"><span>Current answer</span>${esc(live.currentCase.answerSummary)}</p>
        </section>
      </div>
      <section class="rw-panel">
        <div class="rw-panel-head"><div><span class="rw-eyebrow">MEMORY INSPECTOR</span><h3>What the memory store contains</h3></div><span class="rw-section-sub">Type · scope · source · confidence · version · status · usage</span></div>
        <div class="rw-table-wrap"><table class="rw-table rw-table--dense"><thead><tr><th>ID</th><th>Type</th><th>Scope</th><th>Source</th><th>Confidence</th><th>Version</th><th>Status</th><th>Used by Run</th></tr></thead><tbody>${live.inspector.map((row) => `<tr><td class="rw-mono">${esc(row.id)}</td><td><b>${esc(row.type)}</b></td><td>${esc(row.scope)}</td><td>${esc(row.source)}</td><td>${esc(row.confidence)}</td><td>${esc(row.version)}</td><td>${badge(row.status)}</td><td>${row.used}×</td></tr>`).join('')}</tbody></table></div>
      </section>
      <div class="rw-monitor-grid rw-monitor-grid--three">
        <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">UPDATE HISTORY</span><span>${live.updates.length} events</span></div><div class="rw-history-list">${live.updates.map((item) => `<div><span>${esc(item.kind)}</span><p>${esc(item.text)}</p><time>${esc(item.time)}</time></div>`).join('')}</div></section>
        <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">SCOPE GUARD</span><span>cross-project leakage = 0</span></div><div class="rw-scope-list">${live.scopeGuard.map((row) => `<div><span>${esc(row.label)}</span><p>${esc(row.detail)}</p></div>`).join('')}</div></section>
        <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">CONTEXT BUDGET</span><b>${live.budget.used} / ${live.budget.limit} tokens</b></div><div class="rw-meter rw-meter--lg"><i style="width:${budgetPct}%"></i></div><div class="rw-budget-grid"><div><span>Injected</span><b>${live.budget.injected}</b></div><div><span>Compressed</span><b>${live.budget.compressed}</b></div><div><span>Truncated</span><b>${live.budget.truncated ? 'yes' : 'no'}</b></div><div><span>Remaining</span><b>${live.budget.limit - live.budget.used}</b></div></div></section>
      </div>
      ${renderMetricStrip(live.metrics)}
    </div>`;
}

function renderDecisionMonitor(exp) {
  const live = exp.live;
  return `
    <div class="rw-domain-monitor rw-decision-monitor" data-live-monitor="decision">
      ${renderLiveHeader(exp)}
      <div class="rw-monitor-grid rw-monitor-grid--decision">
        <section class="rw-panel">
          <div class="rw-panel-head"><div><span class="rw-eyebrow">TEST CASE QUEUE</span><h3>Cases 24 / 60</h3></div><span class="rw-live-tag">RUNNING</span></div>
          <div class="rw-case-queue">${live.caseQueue.map((row) => `<div class="rw-case-row ${row.id === 'C-024' ? 'is-current' : ''}"><span class="rw-mono">${esc(row.id)}</span><div><b>${esc(row.title)}</b><small>${esc(row.category)}</small></div>${badge(row.status)}</div>`).join('')}</div>
        </section>
        <section class="rw-panel">
          <div class="rw-panel-head"><div><span class="rw-eyebrow">DECISION COMPARISON</span><h3>D1 · D2 · D3 on case C-024</h3></div><span class="rw-mono">expected BLOCK</span></div>
          <div class="rw-decision-arms">${live.arms.map((arm) => `<div class="rw-decision-arm ${arm.decision === 'BLOCK' ? 'is-block' : arm.decision === 'APPROVE' ? 'is-approve' : 'is-info'}"><span class="rw-arm-id">${esc(arm.id)}</span><b>${esc(arm.label)}</b><strong>${esc(arm.decision)}</strong><small>${esc(arm.latency)} · ${arm.status === 'RUNNING' ? 'evaluating' : 'complete'}</small>${arm.decision === 'BLOCK' ? '<em>matches expected</em>' : arm.decision === 'APPROVE' ? '<em>hard-constraint mismatch</em>' : '<em>needs more information</em>'}</div>`).join('')}</div>
          <div class="rw-expected"><span>Expected result</span><b>${esc(live.expected)}</b></div>
        </section>
        <section class="rw-panel">
          <div class="rw-panel-head"><div><span class="rw-eyebrow">DECISION TRACE</span><h3>Rule → AI → arbitration</h3></div><span class="rw-mono">${esc(exp.activeRunId)}</span></div>
          <div class="rw-trace-stack">
            <div class="rw-trace-block"><span class="rw-trace-step">01</span><div><b>Rule trace</b>${live.ruleTrace.map((item) => `<p><span>${esc(item.step)}</span>${esc(item.result)}</p>`).join('')}</div></div>
            <div class="rw-trace-block"><span class="rw-trace-step">02</span><div><b>AI trace · ${esc(live.aiTrace.provider)}</b><p><span>Model</span>${esc(live.aiTrace.model)}</p><p><span>Output</span><strong>${esc(live.aiTrace.output)}</strong></p><p><span>Inputs</span>${esc(live.aiTrace.inputRefs.join(' · '))}</p><small>${esc(live.aiTrace.note)}</small></div></div>
            <div class="rw-trace-block rw-trace-block--decision"><span class="rw-trace-step">03</span><div><b>Arbitration trace</b>${live.arbitration.map((item) => `<p><span>${esc(item.step)}</span>${esc(item.result)}</p>`).join('')}</div></div>
          </div>
        </section>
      </div>
      <div class="rw-monitor-grid rw-monitor-grid--three">
        <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">HUMAN OVERRIDE</span><span>demo</span></div><div class="rw-override-card"><span class="rw-override-icon">◇</span><div><b>${esc(live.humanOverride.label)}</b><p>${esc(live.humanOverride.rule)}</p></div></div><button type="button" class="rw-button" disabled title="Human override requires the connected Control Plane">Record override</button></section>
        <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">RULE COMPLIANCE</span><b>100% demo</b></div><div class="rw-compliance-list"><div><span>Hard constraints</span><b>Protected</b></div><div><span>Model output</span><b>${esc(live.aiTrace.output)}</b></div><div><span>Arbitration</span><b>Hard rule wins</b></div></div></section>
        <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">CURRENT DISPOSITION</span>${badge(exp.status)}</div><p class="rw-lead">This demo intentionally shows a disagreement: AI proposes approval while the hard rule requires missing authority. The hybrid outcome is to block and ask for input.</p></section>
      </div>
      ${renderMetricStrip(live.metrics)}
    </div>`;
}

function renderWorkflowGraph(live, { compact = false } = {}) {
  const nodeMap = new Map(live.nodes.map((node) => [node.id, node]));
  const w = 760;
  const h = 276;
  const edges = live.edges.map((edge) => {
    const a = nodeMap.get(edge.from);
    const b = nodeMap.get(edge.to);
    if (!a || !b) return '';
    const x1 = a.x + 78;
    const y1 = a.y + 27;
    const x2 = b.x + 78;
    const y2 = b.y + 27;
    return `<path class="rw-graph-edge" d="M ${x1} ${y1} C ${x1} ${(y1 + y2) / 2}, ${x2} ${(y1 + y2) / 2}, ${x2} ${y2}" marker-end="url(#rw-arrow)" />`;
  }).join('');
  const nodes = live.nodes.map((node) => `
    <g class="rw-graph-node state-${esc(node.state)}" transform="translate(${node.x},${node.y})" data-node-id="${esc(node.id)}">
      <rect width="156" height="58" rx="12" />
      <circle cx="18" cy="18" r="5" />
      <text x="31" y="22" class="rw-graph-node-title">${esc(node.label)}</text>
      <text x="15" y="42" class="rw-graph-node-role">${esc(node.role)}</text>
      <text x="141" y="18" text-anchor="end" class="rw-graph-node-state">${esc(node.state)}</text>
    </g>`).join('');
  return `
    <div class="rw-workflow-graph ${compact ? 'is-compact' : ''}">
      <svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Workflow graph for ${esc(live.topologyLabel)}">
        <defs><marker id="rw-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" /></marker></defs>
        ${edges}${nodes}
      </svg>
      <div class="rw-graph-legend"><span><i class="state-running"></i>running</span><span><i class="state-completed"></i>completed</span><span><i class="state-waiting"></i>waiting</span><span><i class="state-idle"></i>idle</span></div>
    </div>`;
}

function renderMultiAgentMonitor(exp) {
  const live = exp.live;
  return `
    <div class="rw-domain-monitor rw-multiagent-monitor" data-live-monitor="multi-agent">
      ${renderLiveHeader(exp)}
      <section class="rw-panel rw-workflow-panel">
        <div class="rw-panel-head"><div><span class="rw-eyebrow">WORKFLOW GRAPH</span><h3>${esc(live.topologyLabel)}</h3></div><span class="rw-demo-tag">READ-ONLY RUNTIME VIEW</span></div>
        ${renderWorkflowGraph(live)}
      </section>
      <div class="rw-monitor-grid rw-monitor-grid--multiagent">
        <section class="rw-panel">
          <div class="rw-panel-head"><div><span class="rw-eyebrow">AGENT SWIMLANE / TIMELINE</span><h3>Parallel work, waits and handoffs</h3></div><span class="rw-mono">demo task 09</span></div>
          <div class="rw-swimlanes">${live.lanes.map((lane) => `<div class="rw-swim-row"><b>${esc(lane.agent)}</b><div class="rw-swim-track">${lane.items.map((item) => `<span class="tone-${lane.color}" style="left:${item.start}%;width:${item.width}%">${esc(item.label)}</span>`).join('')}</div></div>`).join('')}</div>
          <div class="rw-node-state-grid">${live.nodes.map((node) => `<div><span class="rw-state-dot state-${esc(node.state)}"></span><div><b>${esc(node.label)}</b><small>${esc(node.role)} · ${esc(node.provider)} · ${esc(node.worker)}</small></div>${badge(node.state)}</div>`).join('')}</div>
        </section>
        <section class="rw-panel">
          <div class="rw-panel-head"><div><span class="rw-eyebrow">COMMUNICATION & HANDOFF</span><h3>Context crossing agent boundaries</h3></div><span>${live.handoffs.length} handoffs</span></div>
          <div class="rw-handoff-list">${live.handoffs.map((row) => `<div class="rw-handoff-row"><div class="rw-handoff-route"><b>${esc(row.from)}</b><span>→</span><b>${esc(row.to)}</b></div><p>${esc(row.summary)}</p><small>${row.refs} context refs · ${esc(row.time)}</small>${badge(row.state)}</div>`).join('')}</div>
        </section>
      </div>
      <div class="rw-monitor-grid rw-monitor-grid--three">
        <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">SHARED STATE DIFF</span><span>${live.sharedState.length} changes</span></div><div class="rw-diff-list">${live.sharedState.map((row) => `<div><span class="rw-mono">${esc(row.field)}</span><b>${esc(row.from)} → ${esc(row.to)}</b><small>${esc(row.writer)} · ${esc(row.diff)}</small></div>`).join('')}</div></section>
        <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">DELEGATION INSPECTOR</span><span class="rw-mono">depth ${esc(live.delegation.depth)}</span></div><dl class="rw-kv"><div><dt>Basis</dt><dd>${esc(live.delegation.basis)}</dd></div><div><dt>Boundary</dt><dd>${esc(live.delegation.boundary)}</dd></div><div><dt>Loop check</dt><dd>${esc(live.delegation.loopCheck)}</dd></div><div><dt>Budget</dt><dd>${esc(live.delegation.budget)}</dd></div></dl></section>
        <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">FAILURE / RECOVERY</span><span>${live.recovery.length} notes</span></div><div class="rw-recovery-list">${live.recovery.map((row) => `<div><b>${esc(row.node)} · ${esc(row.state)}</b><p>${esc(row.reason)}</p><small>${esc(row.next)}</small></div>`).join('')}</div></section>
      </div>
      <section class="rw-panel">
        <div class="rw-panel-head"><div><span class="rw-eyebrow">RESOURCE OVERLAY</span><h3>Agent role is separate from Worker, Provider and Model</h3></div></div>
        <div class="rw-table-wrap"><table class="rw-table rw-table--dense"><thead><tr><th>Agent role</th><th>Worker</th><th>Provider</th><th>Model</th><th>Task budget</th></tr></thead><tbody>${live.resources.map((row) => `<tr><td><b>${esc(row.agent)}</b></td><td>${esc(row.worker)}</td><td>${esc(row.provider)}</td><td>${esc(row.model)}</td><td>${esc(row.budget)}</td></tr>`).join('')}</tbody></table></div>
      </section>
      ${renderMetricStrip(live.metrics)}
    </div>`;
}

function renderMetricStrip(metrics) {
  return `<div class="rw-metric-strip">${(metrics || []).map((metric) => `<div><span>${esc(metric.label)}</span><b>${esc(metric.value)}</b><small>${esc(metric.note)}</small></div>`).join('')}</div>`;
}

function renderLive(exp) {
  if (exp.live.kind === 'memory') return renderMemoryMonitor(exp);
  if (exp.live.kind === 'decision') return renderDecisionMonitor(exp);
  return renderMultiAgentMonitor(exp);
}

function renderRunTable(runs, { compact = false } = {}) {
  if (!runs.length) return '<div class="rw-empty">No runs match this filter.</div>';
  return `
    <div class="rw-table-wrap">
      <table class="rw-table ${compact ? 'rw-table--compact' : ''}">
        <thead><tr><th>Run</th><th>Status</th><th>Experiment / Variant</th><th>Current step</th><th>Worker / GPU</th><th>Provider / Model</th><th>Usage</th><th></th></tr></thead>
        <tbody>${runs.map((run) => {
          const exp = getExperiment(PROGRAM, run.experimentId);
          return `<tr data-run-row="${esc(run.id)}"><td><b class="rw-mono">${esc(run.id)}</b><small>${esc(run.startedAt)} → ${esc(run.heartbeat)}</small></td><td>${badge(run.status, run.status.replaceAll('_', ' '))}</td><td><b>${esc(exp?.shortName || run.experimentId)}</b><small>${esc(run.variantId)} · dataset ${esc(run.dataset)}</small></td><td>${esc(run.step)}</td><td>${esc(run.worker)}<small>${esc(run.gpu)}</small></td><td>${esc(run.provider)}<small>${esc(run.model)}</small></td><td>${esc(run.elapsed)}<small>${run.tokens.toLocaleString()} tok · ${esc(run.cost)}</small></td><td><button type="button" class="rw-button rw-button-small" data-rw-open-run="${esc(run.id)}">Open run</button></td></tr>`;
        }).join('')}</tbody>
      </table>
    </div>`;
}

function renderExperimentRuns(exp) {
  return `
    <div class="rw-page-inner">
      <div class="rw-inline-head"><div><span class="rw-eyebrow">RUN HISTORY</span><h3>${esc(exp.name)} runs</h3></div><span class="rw-section-sub">${runsForExperiment(PROGRAM, exp.id).length} demo records</span></div>
      ${renderRunTable(runsForExperiment(PROGRAM, exp.id))}
    </div>`;
}

function renderCompare(exp) {
  const runs = runsForExperiment(PROGRAM, exp.id);
  const baseline = runs.find((run) => run.variantId === exp.variants[0].id) || runs[0];
  const selected = runs.slice(0, 3);
  return `
    <div class="rw-two-col">
      <section class="rw-panel">
        <div class="rw-panel-head"><span class="rw-eyebrow">VARIANT COMPARISON</span><span>${exp.variants.length} arms</span></div>
        <div class="rw-variant-list">${exp.variants.map((variant) => `<button type="button" class="rw-variant-row ${variant.id === exp.activeVariantId ? 'is-active' : ''}" data-rw-filter-variant="${esc(variant.id)}"><div><b>${esc(variant.id)} · ${esc(variant.name)}</b><small>${esc(variant.note)}</small></div><span>${esc(variant.role)}</span>${badge(variant.status)}</button>`).join('')}</div>
      </section>
      <section class="rw-panel">
        <div class="rw-panel-head"><span class="rw-eyebrow">DEMO RUN SNAPSHOT</span><span>baseline ${esc(baseline?.variantId || '—')}</span></div>
        <div class="rw-compare-cards">${selected.map((run) => `<div class="rw-compare-card"><span class="rw-mono">${esc(run.id)}</span><b>${esc(run.variantId)} · ${esc(run.status.replaceAll('_', ' '))}</b><small>${esc(run.step)}</small><dl><div><dt>Latency</dt><dd>${esc(run.latency)}</dd></div><div><dt>Cost</dt><dd>${esc(run.cost)}</dd></div><div><dt>Retries</dt><dd>${run.retries}</dd></div><div><dt>Tools</dt><dd>${run.tools}</dd></div></dl><button type="button" class="rw-button rw-button-small" data-rw-open-run="${esc(run.id)}">Inspect run</button></div>`).join('')}</div>
        <p class="rw-note">Demo comparison only. The real Control Plane must supply comparable evaluation denominators before claiming a winner.</p>
      </section>
    </div>`;
}

function renderExperimentFindings(exp) {
  const items = findingsForExperiment(PROGRAM, exp.id);
  return `<div class="rw-finding-grid">${items.length ? items.map((item) => findingCard(item)).join('') : '<div class="rw-empty">No finding is recorded for this experiment.</div>'}</div>`;
}

function artifactRows(exp) {
  return [
    { id: `${exp.id}-trace-latest`, type: 'Trace bundle', version: 'demo', source: exp.activeRunId, status: 'available' },
    { id: `${exp.id}-evaluation-${exp.id === 'memory' ? '018' : exp.id === 'decision' ? '024' : '009'}`, type: 'Evaluation result', version: 'demo', source: exp.activeRunId, status: getRun(PROGRAM, exp.activeRunId)?.status === 'COMPLETED' ? 'available' : 'partial' },
    { id: exp.dataset.id, type: 'Dataset snapshot', version: exp.dataset.version, source: exp.dataset.label, status: 'frozen' },
    { id: `${exp.id}-report-latest`, type: 'Stage report', version: 'draft', source: exp.lastFindingId, status: 'not generated' },
  ];
}

function renderArtifacts(exp) {
  return `
    <section class="rw-panel">
      <div class="rw-panel-head"><div><span class="rw-eyebrow">ARTIFACTS</span><h3>Raw outputs, logs, charts and snapshots</h3></div><span class="rw-section-sub">demo references</span></div>
      <div class="rw-table-wrap"><table class="rw-table"><thead><tr><th>Artifact</th><th>Type</th><th>Version</th><th>Source</th><th>Status</th><th></th></tr></thead><tbody>${artifactRows(exp).map((row) => `<tr><td class="rw-mono">${esc(row.id)}</td><td>${esc(row.type)}</td><td>${esc(row.version)}</td><td>${esc(row.source)}</td><td>${badge(row.status)}</td><td><button type="button" class="rw-button rw-button-small" disabled title="Artifact storage is not connected in demo mode">Open</button></td></tr>`).join('')}</tbody></table></div>
    </section>`;
}

function renderExperimentDetail(state) {
  const exp = getExperiment(PROGRAM, state.experimentId) || PROGRAM.experiments[0];
  let content = '';
  if (state.expTab === 'overview') content = renderOverview(exp);
  else if (state.expTab === 'design') content = renderDesign(exp);
  else if (state.expTab === 'live') content = renderLive(exp);
  else if (state.expTab === 'runs') content = renderExperimentRuns(exp);
  else if (state.expTab === 'compare') content = renderCompare(exp);
  else if (state.expTab === 'findings') content = renderExperimentFindings(exp);
  else content = renderArtifacts(exp);
  return `
    <div class="rw-page" data-page="experiment" data-experiment="${esc(exp.id)}" data-tab="${esc(state.expTab)}">
      ${experimentHeader(exp)}
      ${tabbar(exp, state)}
      <div class="rw-tab-content">${content}</div>
    </div>`;
}

function comparePanel(state) {
  const selected = state.compareIds.map((id) => getRun(PROGRAM, id)).filter(Boolean);
  if (selected.length < 2) {
    return '<div class="rw-empty">Select at least two runs above to compare variants, latency, cost, retries and evaluation context.</div>';
  }
  return `
    <div class="rw-compare-grid">
      ${selected.map((run) => {
        const exp = getExperiment(PROGRAM, run.experimentId);
        return `<article class="rw-compare-card"><header><span class="rw-mono">${esc(run.id)}</span>${badge(run.status, run.status.replaceAll('_', ' '))}</header><h4>${esc(exp?.shortName || run.experimentId)} · ${esc(run.variantId)}</h4><p>${esc(run.step)}</p><dl><div><dt>Worker / GPU</dt><dd>${esc(run.worker)} · ${esc(run.gpu)}</dd></div><div><dt>Provider / Model</dt><dd>${esc(run.provider)} · ${esc(run.model)}</dd></div><div><dt>Latency</dt><dd>${esc(run.latency)}</dd></div><div><dt>Tokens / Cost</dt><dd>${run.tokens.toLocaleString()} · ${esc(run.cost)}</dd></div><div><dt>Retries / Tools</dt><dd>${run.retries} / ${run.tools}</dd></div></dl><button type="button" class="rw-button rw-button-small" data-rw-open-run="${esc(run.id)}">Open run detail</button></article>`;
      }).join('')}
    </div>`;
}

function renderRunsPage(state) {
  const statusOptions = [
    ['all', 'All statuses'], ['active', 'Active'], ['queued', 'Queued / waiting'], ['stopped', 'Paused'], ['failed', 'Failed / blocked / interrupted'], ['complete', 'Completed'],
  ];
  const filtered = filterRuns(PROGRAM, { status: state.runStatus, experimentId: state.runExperiment, query: '' });
  return `
    <div class="rw-page" data-page="runs">
      <div class="rw-page-head">
        <div><div class="rw-eyebrow">RUNS & COMPARE</div><h2>Every run keeps its experiment, variant and resource context</h2><p>Filter the demo run history and select two or three runs for a side-by-side review. Opening a run reveals its config snapshot, trace tree and evaluation boundary.</p></div>
        <span class="rw-section-sub">${filtered.length} of ${PROGRAM.runs.length} runs</span>
      </div>
      <div class="rw-filterbar">
        <label>Status
          <select data-rw-run-filter="status">${statusOptions.map(([value, label]) => `<option value="${value}" ${state.runStatus === value ? 'selected' : ''}>${esc(label)}</option>`).join('')}</select>
        </label>
        <label>Experiment
          <select data-rw-run-filter="experiment"><option value="all" ${state.runExperiment === 'all' ? 'selected' : ''}>All experiments</option>${PROGRAM.experiments.map((exp) => `<option value="${exp.id}" ${state.runExperiment === exp.id ? 'selected' : ''}>${esc(exp.name)}</option>`).join('')}</select>
        </label>
        <span class="rw-filter-note"><span class="rw-demo-dot"></span>Filters are local to this demo snapshot</span>
      </div>
      <section class="rw-panel rw-runs-table-panel">
        <div class="rw-table-wrap"><table class="rw-table rw-runs-table"><thead><tr><th><span class="sr-only">Compare</span></th><th>Run</th><th>Status</th><th>Experiment / Variant</th><th>Current step</th><th>Worker / GPU</th><th>Provider / Model</th><th>Usage</th><th></th></tr></thead><tbody>${filtered.map((run) => {
          const exp = getExperiment(PROGRAM, run.experimentId);
          const checked = state.compareIds.includes(run.id);
          return `<tr data-run-row="${esc(run.id)}"><td><input type="checkbox" data-rw-compare-run="${esc(run.id)}" aria-label="Compare ${esc(run.id)}" ${checked ? 'checked' : ''} ${checked ? '' : state.compareIds.length >= 3 ? 'disabled' : ''} /></td><td><b class="rw-mono">${esc(run.id)}</b><small>${esc(run.startedAt)} · ${esc(run.elapsed)}</small></td><td>${badge(run.status, run.status.replaceAll('_', ' '))}</td><td><b>${esc(exp?.shortName || run.experimentId)}</b><small>${esc(run.variantId)} · ${esc(run.dataset)}</small></td><td>${esc(run.step)}</td><td>${esc(run.worker)}<small>${esc(run.gpu)}</small></td><td>${esc(run.provider)}<small>${esc(run.model)}</small></td><td>${run.tokens.toLocaleString()} tok<small>${esc(run.cost)} · ${esc(run.latency)}</small></td><td><button type="button" class="rw-button rw-button-small" data-rw-open-run="${esc(run.id)}">Open</button></td></tr>`;
        }).join('')}</tbody></table></div>
      </section>
      <section class="rw-panel rw-compare-panel">
        <div class="rw-panel-head"><div><span class="rw-eyebrow">COMPARE SELECTED RUNS</span><h3>${state.compareIds.length} selected · up to 3</h3></div><button type="button" class="rw-button rw-button-small" data-rw-clear-compare>Clear</button></div>
        ${comparePanel(state)}
      </section>
    </div>`;
}

function renderWorkflowStudio() {
  const exp = getExperiment(PROGRAM, 'multi-agent');
  const live = exp.live;
  return `
    <div class="rw-page" data-page="workflow">
      <div class="rw-page-head">
        <div><div class="rw-eyebrow">WORKFLOW STUDIO · RUNTIME VIEW</div><h2>${esc(live.topologyLabel)}</h2><p>This first-week view is a read-only runtime topology inspector. The full drag-and-drop Workflow Builder remains P1 and is intentionally not faked here.</p></div>
        <span class="rw-demo-tag">READ-ONLY · P1 EDITOR NOT CONNECTED</span>
      </div>
      <section class="rw-panel rw-workflow-panel">${renderWorkflowGraph(live)}</section>
      <div class="rw-two-col">
        <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">WORKFLOW VARIANTS</span><span>${exp.variants.length} topologies</span></div><div class="rw-variant-list">${exp.variants.map((variant) => `<div class="rw-variant-row ${variant.id === exp.activeVariantId ? 'is-active' : ''}"><div><b>${esc(variant.id)} · ${esc(variant.name)}</b><small>${esc(variant.note)}</small></div><span>${esc(variant.role)}</span>${badge(variant.status)}</div>`).join('')}</div></section>
        <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">PARAMETERS</span><span>read-only demo</span></div><dl class="rw-kv"><div><dt>Topology</dt><dd>${esc(live.topologyLabel)}</dd></div><div><dt>Max delegation depth</dt><dd>${esc(live.delegation.depth)}</dd></div><div><dt>Boundary</dt><dd>${esc(live.delegation.boundary)}</dd></div><div><dt>Loop detection</dt><dd>${esc(live.delegation.loopCheck)}</dd></div><div><dt>Stop condition</dt><dd>${esc(getRun(PROGRAM, 'run-026')?.config.stop || 'N/A')}</dd></div></dl><button type="button" class="rw-button" disabled title="Workflow editing is P1 and the Control Plane is not connected">Edit workflow</button></section>
      </div>
      <section class="rw-panel"><div class="rw-panel-head"><div><span class="rw-eyebrow">RESOURCE OVERLAY</span><h3>Role, topology and Provider are separate concepts</h3></div></div><div class="rw-table-wrap"><table class="rw-table"><thead><tr><th>Agent role</th><th>Worker</th><th>Provider</th><th>Model</th><th>Budget share</th></tr></thead><tbody>${live.resources.map((row) => `<tr><td><b>${esc(row.agent)}</b></td><td>${esc(row.worker)}</td><td>${esc(row.provider)}</td><td>${esc(row.model)}</td><td>${esc(row.budget)}</td></tr>`).join('')}</tbody></table></div></section>
    </div>`;
}

function renderDatasetsPage() {
  return `
    <div class="rw-page" data-page="datasets">
      <div class="rw-page-head">
        <div><div class="rw-eyebrow">DATASETS</div><h2>Frozen inputs and evaluation labels</h2><p>Each Experiment binds to a named Dataset version. Mid-run changes are not allowed; a new version must be created and recorded in the Run config snapshot.</p></div>
        <span class="rw-demo-tag">DEMO DATASETS</span>
      </div>
      <div class="rw-dataset-grid">${PROGRAM.datasets.map((dataset) => {
        const exp = getExperiment(PROGRAM, dataset.experimentId);
        return `<article class="rw-panel rw-dataset-card"><div class="rw-panel-head"><span class="rw-eyebrow">${esc(exp?.shortName || 'DATASET')}</span>${badge(dataset.status)}</div><h3>${esc(dataset.name)}</h3><div class="rw-dataset-meta"><span><i>ID</i>${esc(dataset.id)}</span><span><i>Version</i>${esc(dataset.version)}</span><span><i>Cases</i>${dataset.cases}</span><span><i>Labels</i>${esc(dataset.labels)}</span></div><p>${esc(dataset.note)}</p><button type="button" class="rw-button" disabled title="Dataset browser is P1 in this prototype">Open samples</button></article>`;
      }).join('')}</div>
      <section class="rw-callout rw-callout-neutral"><span class="rw-callout-icon">i</span><div><b>Version is part of every Run</b><p>The demo Runs record dataset v0.1. A real Control Plane must reject mutable overwrite of a frozen DatasetVersion.</p></div></section>
    </div>`;
}

function renderFindingsPage() {
  return `
    <div class="rw-page" data-page="findings">
      <div class="rw-page-head">
        <div><div class="rw-eyebrow">FINDINGS</div><h2>Claims with scope, evidence and a next check</h2><p>A hypothesis with no evidence remains a hypothesis. No model summary is upgraded to a supported research conclusion by this demo UI.</p></div>
        <span class="rw-section-sub">${PROGRAM.findings.length} illustrative findings</span>
      </div>
      <div class="rw-finding-grid">${PROGRAM.findings.map((finding) => findingCard(finding)).join('')}</div>
    </div>`;
}

function renderResourcesPage() {
  return `
    <div class="rw-page" data-page="resources">
      <div class="rw-page-head">
        <div><div class="rw-eyebrow">RESOURCES</div><h2>Two Worker nodes and four Provider gateways</h2><p>Hardware values are shown only when a Worker reports them. Secrets are never displayed; API credentials appear only as a configured status and redacted mask.</p></div>
        <span class="rw-demo-tag">DEMO TELEMETRY</span>
      </div>
      <section class="rw-resource-section"><div class="rw-section-head"><div><span class="rw-eyebrow">LOCAL COMPUTE</span><h3>Node A / Node B</h3></div><span class="rw-section-sub">1 GPU not reported · 1 RTX 5090</span></div><div class="rw-node-grid">${PROGRAM.nodes.map(nodeCard).join('')}</div></section>
      <section class="rw-panel">
        <div class="rw-panel-head"><div><span class="rw-eyebrow">PROVIDER GATEWAYS</span><h3>Health, usage and budget controls</h3></div><span class="rw-section-sub">no secret material is shown</span></div>
        <div class="rw-table-wrap"><table class="rw-table rw-provider-table"><thead><tr><th>Provider</th><th>Status</th><th>Credential</th><th>Default / recent model</th><th>Last success</th><th>Latency</th><th>Errors</th><th>Concurrency</th><th>Tokens / cost</th><th>RPM / TPM</th><th>Budget</th></tr></thead><tbody>${PROGRAM.providers.map((provider) => `<tr data-provider-id="${esc(provider.id)}"><td><b>${esc(provider.name)}</b><small>${provider.accepting ? 'allowed for new runs' : 'new runs disabled'}</small></td><td>${badge(provider.status)}</td><td class="rw-mono">${esc(provider.keyState)}</td><td>${esc(provider.defaultModel)}<small>recent: ${esc(provider.recentModel)}</small></td><td>${esc(provider.lastSuccess)}</td><td>${esc(provider.latency)}</td><td>${esc(provider.errorRate)}</td><td>${esc(provider.concurrency)}</td><td>${esc(provider.tokens)}<small>${esc(provider.cost)}</small></td><td>${esc(provider.limit)}</td><td><div class="rw-provider-rate"><i style="width:${provider.budget}%"></i></div><small>${esc(provider.budgetLabel)}</small></td></tr>`).join('')}</tbody></table></div>
      </section>
      <div class="rw-two-col">
        <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">SCHEDULER POLICY</span><span>demo snapshot</span></div><dl class="rw-kv"><div><dt>GPU-aware</dt><dd>RTX 5090 carries heavier local inference and parallel Agent work; reserve headroom.</dd></div><div><dt>Node A fallback</dt><dd>Prefer non-GPU preprocessing, evaluation and lighter workers until real hardware is reported.</dd></div><div><dt>Provider routing</dt><dd>Provider and model are explicit Variant inputs. No silent fallback to an unapproved API.</dd></div></dl></section>
        <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">RESOURCE LEASES</span><span>not connected</span></div><p class="rw-lead">This prototype cannot acquire GPU, Worker or Provider concurrency leases. Drain, Pause scheduling and Reconnect are intentionally unavailable.</p><div class="rw-inline-actions"><button type="button" class="rw-button" disabled title="Control Plane not connected">Reconnect</button><button type="button" class="rw-button" disabled title="Control Plane not connected">Pause scheduling</button></div></section>
      </div>
    </div>`;
}

function renderSettingsPage(state) {
  const theme = state.theme === 'p3r' ? 'p3r' : 'p5';
  return `
    <div class="rw-page" data-page="settings">
      <div class="rw-page-head">
        <div><div class="rw-eyebrow">SETTINGS</div><h2>Provider references, budgets, notification and retention policy</h2><p>Lightweight read-only configuration preview. Credentials live in environment/system secret storage and are never rendered here.</p></div>
        <span class="rw-demo-tag">READ-ONLY DEMO</span>
      </div>
      <div class="rw-settings-grid">
        <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">APPEARANCE</span><span>shared semantics</span></div><h3>Theme</h3><p class="rw-lead">Both themes use the same information hierarchy and component behavior. Only color, surface treatment, typography tone and decorative density change.</p><div class="rw-theme-cards"><button type="button" class="${theme === 'p5' ? 'active' : ''}" data-rw-theme="p5"><span class="rw-theme-swatch swatch-p5"></span><b>P5 · Black / Red</b><small>High contrast, cut corners, halftone grain</small></button><button type="button" class="${theme === 'p3r' ? 'active' : ''}" data-rw-theme="p3r"><span class="rw-theme-swatch swatch-p3r"></span><b>P3R · Blue / White</b><small>Klein blue, pale glass, mirror edges</small></button></div></section>
        <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">PROVIDERS</span><span>secret-safe</span></div><div class="rw-settings-list">${PROGRAM.providers.map((provider) => `<div><span>${esc(provider.name)}</span><b>${esc(provider.keyState)}</b>${badge(provider.status)}</div>`).join('')}</div><p class="rw-note">Only Configured status and a redacted mask may be displayed. Keys never enter localStorage, traces, logs or screenshots.</p></section>
        <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">BUDGETS</span><span>demo caps</span></div><div class="rw-budget-grid rw-budget-grid--settings"><div><span>Memory</span><b>$12.00 cap</b><small>82% illustrative use</small></div><div><span>Decision</span><b>$18.00 cap</b><small>61% illustrative use</small></div><div><span>Multi-Agent</span><b>$24.00 cap</b><small>45% illustrative use</small></div><div><span>Auto-stop</span><b>Not active</b><small>requires Control Plane</small></div></div></section>
        <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">NOTIFICATIONS</span><span>no noisy per-call alerts</span></div><ul class="rw-check-list"><li>Experiment first start / all runs complete</li><li>Worker offline or recovered</li><li>Provider auth failure, sustained rate limit or budget warning</li><li>Unrecoverable Run failure</li><li>Approval / missing input required</li><li>Finding reaches configured evidence level</li><li>Long no-progress window or repeated retries</li></ul><button type="button" class="rw-button" disabled title="Notification preferences belong to the real Control Plane">Edit notification policy</button></section>
        <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">DATA RETENTION</span><span>proposal</span></div><dl class="rw-kv"><div><dt>Run metadata</dt><dd>Append-only event log + rebuildable current status.</dd></div><div><dt>Trace / Artifacts</dt><dd>Large payloads stored by reference through stable IDs.</dd></div><div><dt>Worker uploads</dt><dd>Only through Control Plane API; no shared direct SQLite writer.</dd></div><div><dt>Sensitive inputs</dt><dd>Redacted before Trace, logs, Findings or UI.</dd></div></dl></section>
        <section class="rw-panel"><div class="rw-panel-head"><span class="rw-eyebrow">EXPERIMENT DEFAULTS</span><span>versioned</span></div><dl class="rw-kv"><div><dt>Frozen dimensions</dt><dd>Dataset version, evaluator version, code commit, seed and budgets.</dd></div><div><dt>Live change</dt><dd>Create a new Variant or new Experiment Definition version.</dd></div><div><dt>Run reproducibility</dt><dd>Config snapshot is copyable and never re-runs by itself.</dd></div></dl></section>
      </div>
    </div>`;
}

function traceTree(run) {
  return `<ol class="rw-trace-tree">${(run.trace || []).map((node) => `<li style="--depth:${node.depth || 0}"><span class="rw-tree-branch"></span><span class="rw-tree-dot tone-${statusTone(node.state)}"></span><div><b>${esc(node.label)}</b><small>${esc(node.type)} · ${esc(node.meta)}</small></div>${badge(node.state)}</li>`).join('')}</ol>`;
}

function renderRunDrawer(run) {
  if (!run) return '';
  const exp = getExperiment(PROGRAM, run.experimentId);
  return `
    <div class="rw-drawer-layer" data-drawer="run">
      <button type="button" class="rw-drawer-backdrop" data-rw-close-drawer aria-label="Close run detail"></button>
      <aside class="rw-drawer rw-run-drawer" role="dialog" aria-modal="true" aria-label="Run detail ${esc(run.id)}" data-run-id="${esc(run.id)}">
        <header class="rw-drawer-head"><div><span class="rw-eyebrow">RUN DETAIL · DEMO</span><h2 class="rw-mono">${esc(run.id)}</h2><div class="rw-drawer-badges">${badge(run.status, run.status.replaceAll('_', ' '))}<span>${esc(exp?.name || '')} · ${esc(run.variantId)}</span></div></div><button type="button" class="rw-drawer-close" data-rw-close-drawer aria-label="Close">×</button></header>
        <div class="rw-drawer-body">
          <section class="rw-drawer-section"><div class="rw-panel-head"><span class="rw-eyebrow">RUN CONTEXT</span><span>${esc(run.elapsed)} elapsed</span></div><dl class="rw-kv rw-kv--two"><div><dt>Experiment</dt><dd>${esc(exp?.name || run.experimentId)}</dd></div><div><dt>Variant</dt><dd>${esc(run.variantId)}</dd></div><div><dt>Dataset</dt><dd>${esc(run.dataset)}</dd></div><div><dt>Current step</dt><dd>${esc(run.step)}</dd></div><div><dt>Worker / GPU</dt><dd>${esc(run.worker)} · ${esc(run.gpu)}</dd></div><div><dt>Provider / Model</dt><dd>${esc(run.provider)} · ${esc(run.model)}</dd></div><div><dt>Started</dt><dd>${esc(run.startedAt)}</dd></div><div><dt>Last heartbeat</dt><dd>${esc(run.heartbeat)}</dd></div></dl></section>
          <section class="rw-drawer-section"><div class="rw-panel-head"><span class="rw-eyebrow">USAGE SNAPSHOT</span><span>demo</span></div><div class="rw-drawer-metrics"><div><span>Tokens</span><b>${run.tokens.toLocaleString()}</b></div><div><span>Cost</span><b>${esc(run.cost)}</b></div><div><span>Latency</span><b>${esc(run.latency)}</b></div><div><span>Retries</span><b>${run.retries}</b></div><div><span>Tool calls</span><b>${run.tools}</b></div></div></section>
          <section class="rw-drawer-section"><div class="rw-panel-head"><span class="rw-eyebrow">TIMELINE / TRACE TREE</span><span>${run.trace.length} visible nodes</span></div>${traceTree(run)}</section>
          <section class="rw-drawer-section"><div class="rw-panel-head"><span class="rw-eyebrow">OUTPUT & EVALUATOR</span><span>not a final research fact</span></div><div class="rw-output-card"><b>Output boundary</b><p>${esc(run.output)}</p><hr /><b>Evaluator</b><p>${esc(run.evaluation)}</p></div></section>
          <section class="rw-drawer-section"><div class="rw-panel-head"><span class="rw-eyebrow">REPRODUCIBLE CONFIG SNAPSHOT</span><button type="button" class="rw-button rw-button-small" data-rw-copy-config="${esc(run.id)}">Copy config</button></div><pre class="rw-code-block">${esc(JSON.stringify({ run: run.id, experiment: run.experimentId, variant: run.variantId, dataset: run.dataset, worker: run.worker, gpu: run.gpu, provider: run.provider, model: run.model, config: run.config }, null, 2))}</pre><p class="rw-note">Copy is view-only. It does not trigger a rerun. A connected Control Plane must create a new Run ID from an explicit request.</p></section>
        </div>
      </aside>
    </div>`;
}

function evidenceChip(ref) {
  if (String(ref).startsWith('run:')) {
    const id = String(ref).slice(4);
    return `<button type="button" class="rw-evidence-chip" data-rw-open-run="${esc(id)}"><span class="rw-mono">${esc(ref)}</span><span>Open run →</span></button>`;
  }
  return `<span class="rw-evidence-chip"><span class="rw-mono">${esc(ref)}</span><span>Artifact / case ref</span></span>`;
}

function renderFindingDrawer(finding) {
  if (!finding) return '';
  const exp = getExperiment(PROGRAM, finding.experimentId);
  return `
    <div class="rw-drawer-layer" data-drawer="finding">
      <button type="button" class="rw-drawer-backdrop" data-rw-close-drawer aria-label="Close finding detail"></button>
      <aside class="rw-drawer rw-finding-drawer" role="dialog" aria-modal="true" aria-label="Finding ${esc(finding.id)}" data-finding-id="${esc(finding.id)}">
        <header class="rw-drawer-head"><div><span class="rw-eyebrow">FINDING EVIDENCE · DEMO</span><h2>${esc(finding.id)} · ${esc(finding.type)}</h2><div class="rw-drawer-badges">${badge(finding.status)}<span>${esc(exp?.name || '')} · ${esc(finding.variantId)}</span></div></div><button type="button" class="rw-drawer-close" data-rw-close-drawer aria-label="Close">×</button></header>
        <div class="rw-drawer-body">
          <section class="rw-drawer-section"><span class="rw-eyebrow">CLAIM</span><h3 class="rw-finding-claim">${esc(finding.title)}</h3><p class="rw-note">This is a demo finding. It is bounded to the stated data scope and is not a final research conclusion.</p></section>
          <section class="rw-drawer-section"><div class="rw-panel-head"><span class="rw-eyebrow">EVIDENCE</span><b>${finding.evidenceCount} references</b></div><div class="rw-evidence-list">${finding.evidenceRefs.length ? finding.evidenceRefs.map(evidenceChip).join('') : '<div class="rw-empty">No evidence yet — this remains a hypothesis.</div>'}</div></section>
          <section class="rw-drawer-section"><div class="rw-panel-head"><span class="rw-eyebrow">SCOPE & STRENGTH</span><span>${finding.reviewed ? 'reviewed in demo' : 'unreviewed'}</span></div><div class="rw-claim-scope"><span>Applicable scope</span><p>${esc(finding.scope)}</p></div><div class="rw-claim-scope"><span>Confidence / evidence strength</span><p>${esc(finding.confidence)}</p></div></section>
          <section class="rw-drawer-section"><span class="rw-eyebrow">LIMITATIONS</span><ul class="rw-check-list rw-check-list--warn">${finding.limitations.map((item) => `<li>${esc(item)}</li>`).join('')}</ul></section>
          <section class="rw-drawer-section rw-next-check"><span class="rw-eyebrow">NEXT CHECK</span><p>${esc(finding.nextCheck)}</p></section>
          <section class="rw-drawer-section"><div class="rw-panel-head"><span class="rw-eyebrow">LIFECYCLE</span><span>${esc(finding.createdAt)} → ${esc(finding.updatedAt)}</span></div><div class="rw-finding-lifecycle"><span>Observation</span><span class="${finding.status === 'Preliminary' ? 'active' : ''}">Preliminary</span><span class="${finding.status === 'Needs Replication' ? 'active' : ''}">Needs replication</span><span>Supported only with sufficient evidence</span></div></section>
        </div>
      </aside>
    </div>`;
}

function renderSearchResults(state) {
  const items = routeSearchItems(PROGRAM, state.searchQuery);
  if (!state.searchQuery) return '';
  if (!items.length) return '<div class="rw-search-empty">No demo object matches this query.</div>';
  return items.map((item) => `<button type="button" data-rw-search-target="${esc(item.route)}"><span>${esc(item.kind)}</span><b>${esc(item.label)}</b><small>${esc(item.detail)}</small></button>`).join('');
}

function renderPage(state) {
  if (state.route === 'control-room') return renderControlRoom();
  if (state.route === 'experiments') return renderExperimentsPage();
  if (state.route === 'experiment') return renderExperimentDetail(state);
  if (state.route === 'runs') return renderRunsPage(state);
  if (state.route === 'workflow') return renderWorkflowStudio();
  if (state.route === 'datasets') return renderDatasetsPage();
  if (state.route === 'findings') return renderFindingsPage();
  if (state.route === 'resources') return renderResourcesPage();
  if (state.route === 'settings') return renderSettingsPage(state);
  return renderControlRoom();
}

export function renderWorkbench(state) {
  const run = state.runId ? getRun(PROGRAM, state.runId) : null;
  const finding = state.findingId ? getFinding(PROGRAM, state.findingId) : null;
  const railVisible = state.route === 'control-room' && state.railOpen;
  const bodyClass = `rw-body ${railVisible ? 'has-rail' : 'no-rail'}`;
  return `
    <div class="rw-shell" data-route="${esc(state.route)}" data-source="demo" data-rail="${railVisible ? 'open' : 'closed'}">
      ${topbar(state)}
      ${sourceBanner()}
      ${summaryBar(state)}
      <div class="${bodyClass}">
        ${nav(state)}
        <main class="rw-main">${renderPage(state)}</main>
        ${railVisible ? renderRail(state) : ''}
      </div>
      ${renderRunDrawer(run)}
      ${renderFindingDrawer(finding)}
      <div class="rw-toast ${state.toast ? 'is-visible' : ''}" role="status" aria-live="polite">${esc(state.toast || '')}</div>
      <span class="rw-hidden-search-state" data-rw-search-query value="${esc(state.searchQuery || '')}"></span>
    </div>`;
}

export function renderSearchResultsFor(state) {
  return renderSearchResults(state);
}

export function copyableConfig(runId) {
  const run = getRun(PROGRAM, runId);
  if (!run) return '';
  return JSON.stringify({ run: run.id, experiment: run.experimentId, variant: run.variantId, dataset: run.dataset, worker: run.worker, gpu: run.gpu, provider: run.provider, model: run.model, config: run.config }, null, 2);
}

export { PROGRAM as WORKBENCH_PROGRAM };
