import {
  DEMO_RESEARCH_PROGRAM as PROGRAM,
  getFinding,
  getRun,
} from './demo-data.js';
import {
  copyableConfig,
  renderSearchResultsFor,
  renderWorkbench,
} from './render.js';

const HASH_PREFIX = '#research-workbench/';
const ROUTES = new Set(['control-room', 'experiments', 'experiment', 'runs', 'workflow', 'datasets', 'findings', 'resources', 'settings']);
const EXP_TABS = new Set(['overview', 'design', 'live', 'runs', 'compare', 'findings', 'artifacts']);

const state = {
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
};

let activeSession = null;

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (char) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[char]));
}

function ensureStyles() {
  const existing = document.getElementById('research-workbench-styles');
  if (existing?.sheet) return Promise.resolve();
  if (existing) {
    return new Promise((resolve) => {
      existing.addEventListener('load', resolve, { once: true });
      existing.addEventListener('error', resolve, { once: true });
      if (existing.sheet) resolve();
    });
  }
  const link = document.createElement('link');
  link.id = 'research-workbench-styles';
  link.rel = 'stylesheet';
  link.href = new URL('./research-workbench.css?v=20261219b', import.meta.url).href;
  const loaded = new Promise((resolve) => {
    link.addEventListener('load', resolve, { once: true });
    link.addEventListener('error', resolve, { once: true });
  });
  document.head.appendChild(link);
  return loaded;
}

function currentTheme() {
  if (document.body?.dataset?.theme === 'p3r') return 'p3r';
  return 'p5';
}

function queryParams() {
  const raw = String(window.location.hash || '').startsWith(HASH_PREFIX)
    ? window.location.hash.slice(HASH_PREFIX.length)
    : '';
  const at = raw.indexOf('?');
  return new URLSearchParams(at >= 0 ? raw.slice(at + 1) : '');
}

function syncFromLocation() {
  const hash = String(window.location.hash || '');
  if (!hash.startsWith(HASH_PREFIX)) return false;
  const raw = hash.slice(HASH_PREFIX.length);
  const at = raw.indexOf('?');
  const path = (at >= 0 ? raw.slice(0, at) : raw).replace(/^\/+|\/+$/g, '');
  const parts = path.split('/').filter(Boolean).map((part) => {
    try { return decodeURIComponent(part); } catch { return ''; }
  });
  const requestedRoute = parts[0] || 'control-room';
  const params = queryParams();
  state.runId = '';
  state.findingId = '';
  state.searchQuery = '';
  state.toast = '';
  state.theme = currentTheme();

  if (requestedRoute === 'experiment' && parts[1]) {
    state.route = 'experiment';
    state.experimentId = parts[1];
    state.expTab = EXP_TABS.has(params.get('tab')) ? params.get('tab') : 'live';
  } else {
    state.route = ROUTES.has(requestedRoute) && requestedRoute !== 'experiment' ? requestedRoute : 'control-room';
    if (state.route !== 'experiment') state.expTab = 'live';
  }
  if (state.route === 'runs') {
    state.runStatus = ['all', 'active', 'queued', 'stopped', 'failed', 'complete'].includes(params.get('status')) ? params.get('status') : 'all';
    state.runExperiment = PROGRAM.experiments.some((exp) => exp.id === params.get('experiment')) ? params.get('experiment') : 'all';
  } else {
    state.runStatus = 'all';
    state.runExperiment = 'all';
  }
  const runId = params.get('run') || '';
  const findingId = params.get('finding') || '';
  if (runId && getRun(PROGRAM, runId)) state.runId = runId;
  if (findingId && getFinding(PROGRAM, findingId)) state.findingId = findingId;
  return true;
}

function buildHash() {
  let path = state.route;
  if (state.route === 'experiment') path = `experiment/${encodeURIComponent(state.experimentId)}`;
  const params = new URLSearchParams();
  if (state.route === 'experiment') params.set('tab', state.expTab);
  if (state.route === 'runs' && state.runStatus !== 'all') params.set('status', state.runStatus);
  if (state.route === 'runs' && state.runExperiment !== 'all') params.set('experiment', state.runExperiment);
  if (state.runId) params.set('run', state.runId);
  if (state.findingId) params.set('finding', state.findingId);
  const query = params.toString();
  return `${HASH_PREFIX}${path}${query ? `?${query}` : ''}`;
}

function clearOverlays() {
  state.runId = '';
  state.findingId = '';
}

function applyRouteSpec(spec) {
  const [pathPart, queryPart = ''] = String(spec || '').split('?');
  const params = new URLSearchParams(queryPart);
  const parts = pathPart.split('/').filter(Boolean).map((part) => {
    try { return decodeURIComponent(part); } catch { return ''; }
  });
  clearOverlays();
  state.searchQuery = '';
  if (parts[0] === 'experiment' && parts[1]) {
    state.route = 'experiment';
    state.experimentId = parts[1];
    state.expTab = EXP_TABS.has(params.get('tab')) ? params.get('tab') : 'live';
  } else {
    state.route = ROUTES.has(parts[0]) && parts[0] !== 'experiment' ? parts[0] : 'control-room';
    state.expTab = 'live';
    if (state.route !== 'runs') {
      state.runStatus = 'all';
      state.runExperiment = 'all';
    }
  }
  if (params.get('run') && getRun(PROGRAM, params.get('run'))) state.runId = params.get('run');
  if (params.get('finding') && getFinding(PROGRAM, params.get('finding'))) state.findingId = params.get('finding');
}

function setTheme(id, rootEl) {
  const next = id === 'p3r' ? 'p3r' : 'p5';
  state.theme = next;
  if (typeof window.__cairnApplyTheme === 'function') {
    window.__cairnApplyTheme(next);
  } else {
    document.body.dataset.theme = next;
    try { localStorage.setItem('planner-theme', next); } catch { /* optional */ }
  }
  rootEl?.querySelectorAll('[data-rw-theme]').forEach((button) => {
    const active = button.dataset.rwTheme === next;
    button.classList.toggle('active', active);
    if (button.tagName === 'BUTTON' && button.closest('.rw-theme-switch')) button.setAttribute('aria-pressed', String(active));
  });
}

async function copyText(text) {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch { /* fall through */ }
  }
  try {
    const area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    const copied = document.execCommand('copy');
    area.remove();
    return copied;
  } catch {
    return false;
  }
}

function mountSession(rootEl) {
  state.theme = currentTheme();
  state.route = 'control-room';
  state.experimentId = 'memory';
  state.expTab = 'live';
  clearOverlays();
  state.runStatus = 'all';
  state.runExperiment = 'all';
  state.railOpen = true;

  if (!String(window.location.hash || '').startsWith(HASH_PREFIX)) {
    try { window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}${HASH_PREFIX}control-room`); }
    catch { window.location.hash = `${HASH_PREFIX}control-room`; }
  }
  syncFromLocation();

  const controller = new AbortController();
  let toastTimer = null;

  function showToast(message) {
    state.toast = message;
    const node = rootEl.querySelector('.rw-toast');
    if (!node) return;
    node.textContent = message;
    node.classList.add('is-visible');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      state.toast = '';
      node.classList.remove('is-visible');
    }, 3200);
  }

  function render() {
    state.theme = currentTheme();
    rootEl.innerHTML = renderWorkbench(state);
  }

  function commit(replace = false) {
    const next = buildHash();
    if (window.location.hash === next) {
      render();
      return;
    }
    try {
      if (replace) window.history.replaceState(null, '', next);
      else window.history.pushState(null, '', next);
    } catch {
      window.location.hash = next;
      return;
    }
    render();
  }

  function openRun(id) {
    if (!getRun(PROGRAM, id)) return;
    state.runId = id;
    state.findingId = '';
    state.searchQuery = '';
    commit();
  }

  function openFinding(id) {
    if (!getFinding(PROGRAM, id)) return;
    state.findingId = id;
    state.runId = '';
    state.searchQuery = '';
    commit();
  }

  function updateSearchResults() {
    const box = rootEl.querySelector('[data-rw-search-results]');
    if (!box) return;
    box.innerHTML = renderSearchResultsFor(state);
    box.classList.toggle('is-open', Boolean(state.searchQuery));
  }

  function onLocationChange() {
    if (!String(window.location.hash || '').startsWith(HASH_PREFIX)) return;
    syncFromLocation();
    render();
  }

  function onClick(event) {
    const target = event.target.closest('button, [data-rw-theme]');
    if (!target || !rootEl.contains(target)) return;
    if (target.disabled) return;

    if (target.matches('[data-rw-theme]')) {
      setTheme(target.dataset.rwTheme, rootEl);
      return;
    }
    if (target.matches('[data-rw-toggle-rail]')) {
      state.railOpen = !state.railOpen;
      render();
      return;
    }
    if (target.matches('[data-rw-close-drawer]')) {
      clearOverlays();
      commit();
      return;
    }
    if (target.matches('[data-rw-copy-config]')) {
      const text = copyableConfig(target.dataset.rwCopyConfig);
      copyText(text).then((ok) => showToast(ok ? 'Demo config snapshot copied. No rerun was started.' : 'Copy unavailable in this browser context.'));
      return;
    }
    if (target.matches('[data-rw-clear-compare]')) {
      state.compareIds = [];
      render();
      return;
    }
    if (target.matches('[data-rw-open-run]')) {
      openRun(target.dataset.rwOpenRun);
      return;
    }
    if (target.matches('[data-rw-open-finding]')) {
      openFinding(target.dataset.rwOpenFinding);
      return;
    }
    if (target.matches('[data-rw-open-experiment]')) {
      const expId = target.dataset.rwOpenExperiment;
      if (!PROGRAM.experiments.some((exp) => exp.id === expId)) return;
      state.route = 'experiment';
      state.experimentId = expId;
      state.expTab = EXP_TABS.has(target.dataset.rwOpenTab) ? target.dataset.rwOpenTab : 'live';
      clearOverlays();
      state.searchQuery = '';
      commit();
      return;
    }
    if (target.matches('[data-rw-exp-tab]')) {
      const tab = target.dataset.rwExpTab;
      if (!EXP_TABS.has(tab)) return;
      state.route = 'experiment';
      state.expTab = tab;
      clearOverlays();
      commit();
      return;
    }
    if (target.matches('[data-rw-filter-variant]')) {
      state.route = 'runs';
      state.runExperiment = state.experimentId;
      state.runStatus = 'all';
      clearOverlays();
      commit();
      return;
    }
    if (target.matches('[data-rw-search-target]')) {
      applyRouteSpec(target.dataset.rwSearchTarget);
      commit();
      return;
    }
    if (target.matches('[data-rw-go]')) {
      const next = target.dataset.rwGo;
      const nextRoute = ROUTES.has(next) && next !== 'experiment' ? next : 'control-room';
      state.route = nextRoute;
      state.expTab = 'live';
      clearOverlays();
      state.searchQuery = '';
      state.runStatus = target.dataset.rwRunStatus && ['all', 'active', 'queued', 'stopped', 'failed', 'complete'].includes(target.dataset.rwRunStatus)
        ? target.dataset.rwRunStatus : 'all';
      state.runExperiment = target.dataset.rwRunExperiment || 'all';
      commit();
      return;
    }
    if (target.matches('[data-rw-route]')) {
      const next = target.dataset.rwRoute;
      if (!ROUTES.has(next) || next === 'experiment') return;
      state.route = next;
      state.expTab = 'live';
      clearOverlays();
      state.searchQuery = '';
      if (next !== 'runs') {
        state.runStatus = 'all';
        state.runExperiment = 'all';
      }
      commit();
    }
  }

  function onChange(event) {
    const target = event.target;
    if (!target || !rootEl.contains(target)) return;
    if (target.matches('[data-rw-run-filter]')) {
      const field = target.dataset.rwRunFilter;
      if (field === 'status') state.runStatus = target.value;
      if (field === 'experiment') state.runExperiment = target.value;
      state.route = 'runs';
      clearOverlays();
      commit();
      return;
    }
    if (target.matches('[data-rw-compare-run]')) {
      const id = target.dataset.rwCompareRun;
      if (!getRun(PROGRAM, id)) return;
      if (target.checked) {
        if (!state.compareIds.includes(id) && state.compareIds.length < 3) state.compareIds.push(id);
      } else {
        state.compareIds = state.compareIds.filter((item) => item !== id);
      }
      render();
    }
  }

  function onInput(event) {
    const target = event.target;
    if (target?.matches?.('[data-rw-search]')) {
      state.searchQuery = target.value.trim();
      updateSearchResults();
    }
  }

  function onKeydown(event) {
    if (event.key === 'Escape') {
      if (state.runId || state.findingId) {
        clearOverlays();
        commit();
      } else if (state.searchQuery) {
        state.searchQuery = '';
        render();
      }
      return;
    }
    if ((event.ctrlKey || event.metaKey) && String(event.key).toLowerCase() === 'k') {
      event.preventDefault();
      rootEl.querySelector('[data-rw-search]')?.focus();
    }
  }

  rootEl.addEventListener('click', onClick, { signal: controller.signal });
  rootEl.addEventListener('change', onChange, { signal: controller.signal });
  rootEl.addEventListener('input', onInput, { signal: controller.signal });
  window.addEventListener('hashchange', onLocationChange, { signal: controller.signal });
  window.addEventListener('popstate', onLocationChange, { signal: controller.signal });
  window.addEventListener('keydown', onKeydown, { signal: controller.signal });
  render();

  return () => {
    controller.abort();
    clearTimeout(toastTimer);
    rootEl.innerHTML = '';
  };
}

export async function mount(rootEl, ctx = null) {
  if (!rootEl) return;
  await ensureStyles();
  activeSession?.cleanup?.();
  const cleanup = mountSession(rootEl);
  activeSession = { cleanup, ctx };
}

export function unmount() {
  activeSession?.cleanup?.();
  activeSession = null;
}

export function __testState() {
  return structuredClone(state);
}
