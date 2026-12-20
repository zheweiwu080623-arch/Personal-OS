const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ESC[char]);

async function read(path) {
  const response = await fetch(path + (path.includes('?') ? '&' : '?') + `_t=${Date.now()}`, {
    cache: 'no-store',
    headers: { Accept: 'application/json' },
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok || payload?.ok === false) throw new Error(payload?.error || `HTTP ${response.status}`);
  return payload;
}

export async function loadOnboardingState() {
  const [prefs, connectors, profile, flows, capabilities] = await Promise.allSettled([
    read('/api/prefs'),
    read('/api/connectors'),
    read('/api/profile'),
    read('/api/flows'),
    read('/api/capabilities'),
  ]);
  const value = (result) => result.status === 'fulfilled' ? result.value : null;
  const data = {
    prefs: value(prefs) || {},
    connectors: value(connectors),
    profile: value(profile),
    flows: value(flows),
    capabilities: value(capabilities),
    errors: [],
  };
  [prefs, connectors, profile, flows, capabilities].forEach((result, index) => {
    if (result.status === 'rejected') data.errors.push(`${['prefs', 'connectors', 'profile', 'flows', 'capabilities'][index]}: ${String(result.reason?.message || result.reason)}`);
  });
  return data;
}

export function onboardingSteps(data) {
  const prefs = data.prefs || {};
  const wizard = prefs.wizard || {};
  const done = wizard.done || {};
  const skipped = wizard.skipped || {};
  const configuredSources = data.connectors
    ? Object.values(data.connectors.counts || {}).filter((count) => Number(count) > 0).length
    : 0;
  const keywords = data.profile?.profile?.keywords || data.profile?.keywords || [];
  const flowCount = Number(data.flows?.count || 0);
  const themePicked = Boolean(prefs.theme || (() => { try { return localStorage.getItem('planner-theme'); } catch { return false; } })());
  return [
    { id: 'sources', number: 1, title: 'Connect Sources', detail: configuredSources ? `${configuredSources} source${configuredSources === 1 ? '' : 's'} configured` : 'No source is configured yet', done: configuredSources > 0, target: '#/settings', action: 'Open Sources' },
    { id: 'interests', number: 2, title: 'Describe Interests', detail: keywords.length ? `${keywords.length} interest keyword${keywords.length === 1 ? '' : 's'} stored` : 'No profile keywords stored yet', done: keywords.length > 0, target: '#/settings', action: 'Open Profile' },
    { id: 'modules', number: 3, title: 'Choose Modules', detail: done.modules ? 'The user confirmed module choices' : 'Review real modules, then confirm', done: Boolean(done.modules), target: '#/settings', action: 'Review / confirm', manual: true },
    { id: 'flow', number: 4, title: 'Compose Capability Flow', detail: flowCount ? `${flowCount} saved capability flow${flowCount === 1 ? '' : 's'}` : 'No capability flow saved yet', done: flowCount > 0, target: '#/workflow', action: 'Open Workflow' },
    { id: 'appearance', number: 5, title: 'Appearance', detail: themePicked ? 'Theme preference is stored' : 'Default P5R appearance', done: themePicked, target: '#/settings', action: 'Appearance controls' },
  ].map((step) => ({ ...step, skipped: Boolean(skipped[step.id]) }));
}

export function shouldShowFirstRun(data) {
  const wizard = data.prefs?.wizard || data.prefs?.onboarding_wizard || {};
  return !wizard.dismissed && !wizard.completed_at && !wizard.shown_at;
}

export async function saveWizardPatch(patch) {
  const response = await fetch('/api/prefs', {
    method: 'POST',
    headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
    body: JSON.stringify({ wizard: patch }),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || data.ok === false) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

export function renderOnboarding(data, { gate = false } = {}) {
  const steps = onboardingSteps(data);
  const completed = steps.filter((step) => step.done).length;
  const body = `<div class="unified-onboarding ${gate ? 'is-gate' : ''}" data-page="onboarding" ${gate ? 'id="unified-onboarding-gate"' : ''}>
    <header class="unified-onboarding-head"><div><p class="v13-eyebrow">${gate ? 'FIRST-RUN GATE' : 'SETTINGS / HELP'}</p><h1>Five-step onboarding</h1><p>Completion comes from real preference and Owner state. Skipping or closing never fabricates completed steps.</p></div><span class="v13-badge badge-blue">${completed}/5 COMPLETE</span></header>
    ${data.errors?.length ? `<details class="unified-source-warning"><summary>${data.errors.length} onboarding source warning${data.errors.length === 1 ? '' : 's'}</summary><ul>${data.errors.map((error) => `<li>${esc(error)}</li>`).join('')}</ul></details>` : ''}
    <div class="unified-onboarding-steps">${steps.map((step) => `<article class="${step.done ? 'is-done' : ''} ${step.skipped ? 'is-skipped' : ''}" data-onboarding-step="${step.id}"><div class="unified-onboarding-number">${step.done ? '✓' : step.number}</div><div><p class="v13-eyebrow">STEP ${step.number}</p><h2>${esc(step.title)}</h2><p>${esc(step.detail)}</p><div class="unified-onboarding-actions">${step.target ? `<a class="v13-btn v13-btn--soft" href="${step.target}" data-onboarding-nav>${esc(step.action)}</a>` : ''}${step.manual ? `<button class="v13-btn v13-btn--primary" data-onboarding-done="modules">${step.done ? 'Confirmed' : 'Confirm module review'}</button>` : ''}<button class="v13-btn v13-btn--ghost" data-onboarding-skip="${step.id}">${step.skipped ? 'Resume step' : 'Skip step'}</button></div></div></article>`).join('')}</div>
    <footer class="unified-onboarding-footer"><button class="v13-btn v13-btn--ghost" data-onboarding-action="dismiss">Skip onboarding and enter Today</button><button class="v13-btn v13-btn--primary" data-onboarding-action="complete">Finish and enter Today</button></footer>
  </div>`;
  return body;
}
