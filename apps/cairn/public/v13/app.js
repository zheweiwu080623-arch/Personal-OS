import {
  complexMultiply,
  courseById,
  createGeneratedCourse,
  loadState,
  markStepEvidence,
  routeFromHash,
  saveState,
  setTheme,
} from './model.js';
import {
  applyTheme,
  closeTransientMenus,
  escapeAttr,
  escapeHtml,
  icon,
  renderNotificationsOverlay,
  renderSearchOverlay,
  renderShell,
  toast,
} from './shell.js';
import { loadToday, renderToday } from './today.js';
import { loadCalendar, renderCalendar } from './calendar.js';
import { localMusic } from './music-service.js';
import { renderWallpaperPreferences, wallpaperEngine } from './wallpaper-engine.js';
import {
  loadOnboardingState,
  onboardingSteps,
  renderOnboarding,
  saveWizardPatch,
  shouldShowFirstRun,
} from './onboarding.js';
import { mountClassicSettings, renderSettingsPage, settingsApiFactory } from './settings.js';
import {
  R2_OWNER_GAPS,
  loadProjectWorkspace,
  loadTaskWorkspace,
  renderProjectEnrichment,
  renderTaskEnrichment,
} from './r2-workspace.js';
import {
  renderActivityInbox,
  renderCompanionWorkspace,
  renderControlRoom,
  renderCourseBuilder,
  renderCourseDetail,
  renderCourseRequirements,
  renderLearningCourses,
  renderLearningOverview,
  renderLearningTracks,
  renderLearningTutor,
  renderMaterialsLibrary,
  renderNotFound,
  renderPracticeAssessment,
  renderProgressMastery,
  renderProjectCatalog,
  renderResearchExperimentTask,
  renderResearchLiteratureTask,
  renderResearchWorkspace,
  renderTasksAux,
  renderUnconnectedDomains,
  renderWorkflowStudio,
} from './pages.js';
import {
  currentLessonContext,
  getTutorReply,
  hydrateLearningCanvas,
  renderLearningCanvas,
  runCellCode,
  submitCheckpoint,
  submitLessonCheckpoint,
  updateCodeGutter,
  updateDerivationDom,
  updateInteractiveCell,
  updateWorkedDom,
} from './learning-canvas.js';
import {
  createLearningProject,
  createResearchProject,
  isDemoMode,
  loadLiveWorkspace,
  submitTaskCommand,
  submitTaskIntent,
  updateLearningProject,
  updateResearchProject,
  uploadLearningMaterial,
} from './live.js';

const appRoot = document.getElementById('v13-app');
const state = loadState();
state.runtime ||= {};
state.runtime.pdfUrls ||= {};
state.learning.cellState ||= {};
state.learning.stepProgress ||= {};
state.learning.checkpoints ||= {};
state.learning.lastScroll ||= {};
state.learning.attempts ||= [];
state.learning.tracks ||= [];
state.learning.requirements ||= [];
state.learning.materials ||= [];
const demoMode = isDemoMode();
state.runtime.live ||= demoMode ? { status: 'demo' } : { status: 'loading' };

let overlay = '';
let saveTimer = 0;
let currentRoute = routeFromHash(location.hash);
let liveLoaded = false;
let pageAbort = null;
let pageRenderEpoch = 0;
let todayData = null;
let calendarData = null;
let onboardingData = null;
let firstRunGateOpen = false;
const r2ProjectCache = new Map();
const r2TaskCache = new Map();
const r2ProjectRequested = new Set();
const r2TaskRequested = new Set();

function saveNow() {
  window.clearTimeout(saveTimer);
  saveTimer = 0;
  saveState(state);
}

function saveSoon() {
  window.clearTimeout(saveTimer);
  saveTimer = window.setTimeout(saveNow, 180);
}

function routeHash(courseId, lessonId, stepIndex) {
  const query = new URLSearchParams({
    course: courseId,
    lesson: lessonId,
    step: String(Math.max(0, Number(stepIndex) || 0)),
  });
  return `#/learning/canvas?${query.toString()}`;
}

function navigate(hash) {
  if (location.hash === hash) {
    currentRoute = routeFromHash(hash);
    renderApp();
  } else {
    location.hash = hash;
  }
}

function taskFallback(route) {
  const taskId = route.taskId || 'unknown_task';
  return `<div class="v13-page" data-page="task-context-required">
    <header class="v13-page-header"><div><p class="v13-eyebrow">TASK · CONTEXT REQUIRED</p><h1>This task is not connected to a runnable workspace</h1><p class="v13-page-subtitle">The route refers to <code>${escapeHtml(taskId)}</code>, but no authoritative Task detail exists in the local frontend snapshot.</p></div><div class="v13-page-actions"><span class="v13-badge badge-yellow">NO INFERRED EXECUTION STATE</span></div></header>
    <section class="v13-panel v13-empty-state v13-empty-state--large"><span>◇</span><h2>Keep the reference, do not guess its contents</h2><p>Personal OS will not fabricate task criteria, dependencies or completion from a URL. Open the Project to choose a task with an explicit owner record.</p><div class="v13-inline-actions"><a class="v13-btn v13-btn--primary" href="#/projects">Back to Project Catalog</a><a class="v13-btn v13-btn--soft" href="#/research">Open Research Workspace</a></div></section>
  </div>`;
}

function commandsForTask(task) {
  const status = String(task.status || '').toLowerCase();
  if (status === 'done' || status === 'cancelled') return [];
  const commands = [];
  if (['todo', 'planned', 'unknown', ''].includes(status)) commands.push(['mark_ready', 'Mark Ready']);
  if (status === 'ready') commands.push(['start', 'Start']);
  if (status === 'in_progress') commands.push(['request_review', 'Request Review']);
  if (status === 'blocked') commands.push(['unblock', 'Unblock']);
  if (status === 'review' || status === 'in_review') commands.push(['complete', 'Complete']);
  commands.push(['block', 'Block'], ['cancel', 'Cancel']);
  return commands;
}

function renderLiveTask(viewState, task) {
  const live = viewState.runtime.live || {};
  const revision = live.taskLedgerRevision;
  const commands = commandsForTask(task);
  const dependencies = task.dependencies?.length
    ? task.dependencies.map((row) => `<li><code>${escapeHtml(row.dependency_id || row.id || JSON.stringify(row))}</code> · ${escapeHtml(row.status || row.reason || 'explicit dependency')}</li>`).join('')
    : '<li>No explicit dependency records returned by the Task owner.</li>';
  return `<div class="v13-page" data-page="live-task" data-task-id="${escapeAttr(task.id)}">
    ${renderLiveTaskHeader(task, viewState)}
    <div class="v13-task-meta-bar"><span><small>TASK REF</small><b><code>${escapeHtml(task.id)}</code></b></span><span><small>PROJECT</small><b>${escapeHtml(task.projectId || 'Needs context')}</b></span><span><small>OWNER SOURCE</small><b>${escapeHtml(task.source || 'unknown')}</b></span><span><small>FRESHNESS</small><b>${escapeHtml(task.freshness || 'unknown')}</b></span><span><small>TASK LEDGER REV</small><b>${escapeHtml(revision ?? 'not reported')}</b></span></div>
    <div class="v13-grid-3">
      <section class="v13-panel"><p class="v13-eyebrow">INDEPENDENT STATUS AXES</p><h2>${escapeHtml(task.title)}</h2><div class="v13-inspector-grid"><span><small>TASK STATUS</small><b>${escapeHtml(task.status)}</b></span><span><small>EXECUTION</small><b>${escapeHtml(task.execution)}</b></span><span><small>VERIFICATION</small><b>${escapeHtml(task.verification)}</b></span><span><small>ACCEPTANCE</small><b>${escapeHtml(task.acceptance)}</b></span></div><p class="v13-help">Status axes remain separate; this page does not infer completion from a title, timer or local checkbox.</p></section>
      <section class="v13-panel"><p class="v13-eyebrow">DEPENDENCIES & CONTEXT</p><h2>Explicit links only</h2><ul>${dependencies}</ul><p class="v13-help">${task.needsContext ? 'The owner reports that this Task needs Project/Stage context.' : 'An explicit parent/context reference was returned by the owner.'}</p></section>
      <section class="v13-panel"><p class="v13-eyebrow">USER COMMAND</p><h2>Queue to the Owner inbox</h2><p class="v13-help">Commands are revision-checked and idempotent. This UI reports “queued”, never a fabricated immediate transition.</p><div class="v13-inline-actions">${commands.map(([command, label]) => `<button type="button" class="v13-btn ${command === 'cancel' ? 'v13-btn--ghost' : 'v13-btn--primary'}" data-action="live-task-command" data-task="${escapeAttr(task.id)}" data-command="${command}" ${!Number.isInteger(revision) ? 'disabled title="Task ledger revision is unavailable"' : ''}>${label}</button>`).join('') || '<span class="v13-badge badge-muted">TERMINAL TASK</span>'}</div></section>
    </div>
    ${renderTaskEnrichment(r2TaskCache.get(task.id))}
    <section class="v13-panel r2-owner-gap" data-owner-gap="task-mutations"><p class="v13-eyebrow">OWNER APPROVAL REQUIRED</p><h2>Not exposed as formal Task commands</h2><p class="v13-help">${R2_OWNER_GAPS.map(escapeHtml).join(' · ')}</p><p class="v13-help">The current Task ledger exposes revision-checked queued lifecycle commands only. No UI or local state can substitute for a missing formal create/edit/assign/dependency API.</p></section>
  </div>`;
}

function renderLiveProject(viewState, project) {
  const liveBadge = (label, tone = 'blue') => `<span class="v13-badge badge-${tone}">${escapeHtml(label)}</span>`;
  const liveDot = (tone = 'blue') => `<span class="v13-state-dot ${tone}"></span>`;
  const tasks = viewState.tasks.filter((task) => task.projectId === project.id && task.domain === project.domain);
  const isResearch = project.domain === 'Research';
  const projectCache = r2ProjectCache.get(project.id);
  const rawProject = projectCache?.raw?.project || projectCache?.raw?.data?.project || projectCache?.raw?.data || projectCache?.raw || {};
  const ownerFields = isResearch
    ? `<label><span>Research area</span><input name="research_area" value="${escapeAttr(rawProject.research_area || '')}" maxlength="300"></label><label><span>Motivation / goal</span><textarea name="motivation" rows="3">${escapeHtml(rawProject.motivation || project.motivation || project.summary || '')}</textarea></label><label><span>Stage</span><select name="stage">${['EXPLORATION','LITERATURE_REVIEW','QUESTION_FORMULATION','METHOD_DESIGN','PILOT','EXPERIMENT','ANALYSIS','WRITING','PAUSED','COMPLETED'].map((value) => `<option value="${value}" ${String(rawProject.stage || 'EXPLORATION').toUpperCase() === value ? 'selected' : ''}>${value}</option>`).join('')}</select></label><label><span>Maturity</span><select name="maturity">${['IDEA_ONLY','LITERATURE_SUPPORTED','PROTOCOL_REVIEWED','PILOT_RESULT','REPRODUCED','EXPERIMENTALLY_SUPPORTED','INCONCLUSIVE','CONTRADICTED'].map((value) => `<option value="${value}" ${String(rawProject.maturity || 'IDEA_ONLY').toUpperCase() === value ? 'selected' : ''}>${value}</option>`).join('')}</select></label><label><span>Next action</span><textarea name="next_action" rows="2">${escapeHtml(rawProject.next_action || '')}</textarea></label>`
    : `<label><span>Objective</span><textarea name="objective" rows="3">${escapeHtml(rawProject.objective || project.objective || project.summary || '')}</textarea></label><label><span>Motivation</span><textarea name="motivation" rows="2">${escapeHtml(rawProject.motivation || '')}</textarea></label><label><span>Status</span><select name="status">${['ACTIVE','PAUSED','COMPLETED'].map((value) => `<option value="${value}" ${String(rawProject.status || 'ACTIVE').toUpperCase() === value ? 'selected' : ''}>${value}</option>`).join('')}</select></label>`;
  return `<div class="v13-page" data-page="live-project" data-project-id="${escapeAttr(project.id)}" data-source="owner-live">
    <header class="v13-page-header"><div><p class="v13-eyebrow">${escapeHtml(project.domain.toUpperCase())} · PROJECT WORKSPACE · LIVE OWNER DATA</p><h1>${escapeHtml(project.title)}</h1><p class="v13-page-subtitle">${escapeHtml(project.summary)}</p></div><div class="v13-page-actions"><span class="v13-badge badge-green">${escapeHtml(String(project.status || 'unknown').toUpperCase())}</span><a class="v13-btn v13-btn--soft" href="#/projects">Back to Catalog</a></div></header>
    <div class="v13-project-header-card"><div><p class="v13-eyebrow">PROJECT ROOT</p><h2>${escapeHtml(project.title)}</h2><code>${escapeHtml(project.kind)}:${escapeHtml(project.id)}</code></div><div class="v13-project-meta"><span>${liveBadge(project.owner, isResearch ? 'blue' : 'purple')}</span><span>${liveBadge(project.freshness, 'green')}</span><span>Source · ${escapeHtml(project.source || 'owner')}</span><span>Updated · ${escapeHtml(project.updatedAt || 'unknown')}</span></div><div class="v13-project-goal"><div><small>OWNER OBJECTIVE</small><b>${escapeHtml(project.objective || project.summary)}</b></div><div><small>TASK COUNT</small><b>${tasks.length} projected from owner</b></div><div><small>BOUNDARY</small><b>No inferred stage or task relationship</b></div></div></div>
    ${renderProjectEnrichment(projectCache)}
    <div class="v13-grid-3">
      <section class="v13-panel v13-span-2"><div class="v13-panel-head"><div><p class="v13-eyebrow">TASKS IN THIS PROJECT</p><h2>Explicitly linked work</h2></div>${liveBadge(`${tasks.length} tasks`, 'blue')}</div><div class="v13-task-table">${tasks.length ? tasks.map((task) => `<a class="v13-task-row" href="#/projects/${escapeAttr(project.kind)}:${escapeAttr(project.id)}/tasks/${escapeAttr(task.id)}"><span>${liveDot(task.blocked ? 'yellow' : ['done', 'cancelled'].includes(String(task.status).toLowerCase()) ? 'green' : 'blue')}</span><div><b>${escapeHtml(task.title)}</b><small>${escapeHtml(task.kind)} · verification ${escapeHtml(task.verification)} · acceptance ${escapeHtml(task.acceptance)}</small></div><span>${escapeHtml(task.due || '—')}</span>${liveBadge(String(task.status || 'unknown').replaceAll('_', ' '), task.blocked ? 'yellow' : 'blue')}</a>`).join('') : '<div class="v13-empty-inline">The owner returned no Task with this explicit Project Ref.</div>'}</div></section>
      <section class="v13-panel"><p class="v13-eyebrow">EDIT THROUGH OWNER</p><h2>Project details</h2><form data-form="live-project-update" class="v13-stack-form" data-project-id="${escapeAttr(project.id)}" data-project-kind="${escapeAttr(project.kind)}" data-project-domain="${escapeAttr(project.domain)}" data-owner-hydrated="${projectCache?.raw ? '1' : '0'}"><label><span>Title</span><input name="title" value="${escapeAttr(project.title)}" required maxlength="240"></label>${ownerFields}<button type="submit" class="v13-btn v13-btn--primary v13-btn--block">Save through ${isResearch ? 'Research' : 'Learning'} API</button></form><p class="v13-help">Archive is not shown because neither existing Project API exposes an authoritative archive command. No local deletion is performed.</p></section>
      <section class="v13-panel"><p class="v13-eyebrow">NEW TASK INTENT</p><h2>Request real owner validation</h2><form data-form="live-task-intent" class="v13-stack-form" data-project-id="${escapeAttr(project.id)}" data-project-kind="${escapeAttr(project.kind)}" data-task-type="${isResearch ? 'research' : 'learning'}"><label><span>Objective</span><textarea name="objective" rows="3" required maxlength="4000"></textarea></label><label><span>Constraint (optional)</span><input name="constraint" maxlength="1000"></label><button type="submit" class="v13-btn v13-btn--primary v13-btn--block">Queue TaskIntent</button></form><p class="v13-help">This writes the existing intake contract as a user-explicit intent. The Task becomes formal only after the owner applies it; the UI does not optimistic-insert it.</p><div class="v13-empty-inline" data-owner-gap="formal-task-create"><b>BLOCKED_BY_OWNER_APPROVAL</b> · No approved formal Task create API exists; TaskIntent cannot be converted to a formal Task from this UI.</div></section>
    </div>
  </div>`;
}

function renderLiveTaskHeader(task, viewState) {
  return `<header class="v13-page-header"><div><p class="v13-eyebrow">TASK · LIVE OWNER DATA</p><h1>${escapeHtml(task.title)}</h1><p class="v13-page-subtitle">${escapeHtml(task.kind)} · ${escapeHtml(task.domain)} · ${escapeHtml(task.priority)} priority · ${task.projectId ? `Project ${escapeHtml(task.projectId)}` : 'Unassigned / needs context'}</p></div><div class="v13-page-actions"><span class="v13-badge ${task.blocked ? 'badge-yellow' : 'badge-green'}">${task.blocked ? 'BLOCKED BY DEPENDENCY' : 'OWNER SNAPSHOT'}</span><a class="v13-btn v13-btn--soft" href="#/tasks">All real tasks</a></div></header>`;
}

function renderViewState() {
  if (demoMode) return state;
  const live = state.runtime.live || { status: 'loading' };
  if (live.status === 'ready' || live.status === 'partial') {
    return {
      ...state,
      projects: live.projects,
      tasks: live.tasks,
      inbox: live.actionInbox,
      activity: [],
      runtime: {
        ...state.runtime,
        live,
      },
    };
  }
  return {
    ...state,
    projects: [],
    tasks: [],
    inbox: [],
    activity: [],
    runtime: { ...state.runtime, live },
  };
}

function renderRoute(route, viewState) {
  if (route.page === 'home' && demoMode) return { html: renderControlRoom(viewState), kind: 'page' };
  if (route.page === 'today' || route.page === 'home') {
    return {
      html: renderToday(todayData || { digest: null, attention: null, state: null, jobs: null, errors: [] }, {
        state,
        live: viewState.runtime?.live,
        music: localMusic.snapshot(),
      }),
      kind: 'today',
    };
  }
  if (route.page === 'calendar') {
    return {
      html: renderCalendar(calendarData || { events: [], errors: [], timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'local' }, {
        view: route.query?.view || 'month',
        date: route.query?.date,
      }),
      kind: 'calendar',
    };
  }
  if (route.page === 'settings') return { html: renderSettingsPage(wallpaperEngine.snapshot()), kind: 'settings' };
  if (route.page === 'onboarding') {
    return { html: renderOnboarding(onboardingData || { prefs: state.preferences || {}, errors: [] }), kind: 'onboarding' };
  }
  if (route.page === 'projects') {
    if (!route.rootRef) return { html: renderProjectCatalog(viewState, route), kind: 'catalog' };
    const [kind, ...idParts] = decodeURIComponent(route.rootRef).split(':');
    const projectId = idParts.join(':');
    const liveProject = viewState.projects.find((project) => project.sample === false && project.id === projectId);
    if (route.taskId) {
      const liveTask = viewState.tasks.find((task) => task.id === route.taskId);
      if (liveTask && !liveTask.sample) {
        return { html: renderLiveTask(viewState, liveTask), kind: 'live-task' };
      }
      if (route.taskId === 'task_lit_alpha') return { html: renderResearchLiteratureTask(), kind: 'research-task' };
      if (route.taskId === 'task_exp_alpha') return { html: renderResearchExperimentTask(), kind: 'research-task' };
      return { html: taskFallback(route), kind: 'fallback' };
    }
    if (liveProject) return { html: renderLiveProject(viewState, liveProject), kind: 'live-project' };
    if (kind === 'course') {
      const direct = courseById(viewState, projectId);
      if (direct) return { html: renderCourseDetail(viewState, direct.id), kind: 'course' };
      return { html: renderCourseRequirements(viewState), kind: 'requirements' };
    }
    if (kind === 'research_project') return { html: renderResearchWorkspace(viewState), kind: 'research' };
    if (kind === 'learning_project' || kind === 'course') {
      const liveCourse = courseById(viewState, projectId);
      if (liveCourse) return { html: renderCourseDetail(viewState, liveCourse.id), kind: 'course' };
    }
    return { html: renderNotFound(route), kind: 'fallback' };
  }
  if (route.page === 'activity' || route.page === 'inbox') return { html: renderActivityInbox(viewState), kind: 'page' };
  if (route.page === 'research') {
    if (viewState.runtime?.live && viewState.runtime.live.status !== 'demo') {
      return { html: renderProjectCatalog(viewState, { query: { domain: 'research' } }), kind: 'research-live-index' };
    }
    return { html: renderResearchWorkspace(viewState), kind: 'research' };
  }
  if (route.page === 'domains' && route.section === 'unconnected') return { html: renderUnconnectedDomains(), kind: 'page' };
  if (route.page === 'workflow') return { html: renderWorkflowStudio(viewState), kind: 'workflow' };
  if (['documents', 'code', 'video'].includes(route.page)) return { html: renderCompanionWorkspace(route.page, viewState), kind: 'companion' };
  if (route.page === 'tasks') return { html: renderTasksAux(viewState), kind: 'page' };
  if (route.page === 'learning') {
    if (route.section === 'overview') {
      if (viewState.runtime?.live && viewState.runtime.live.status !== 'demo') {
        return { html: renderProjectCatalog(viewState, { query: { domain: 'learning' } }), kind: 'learning-live-index' };
      }
      return { html: renderLearningOverview(viewState), kind: 'learning' };
    }
    if (route.section === 'courses') {
      return route.id
        ? { html: renderCourseDetail(viewState, route.id), kind: 'course' }
        : { html: renderLearningCourses(viewState), kind: 'learning' };
    }
    if (route.section === 'requirements') return { html: renderCourseRequirements(viewState), kind: 'requirements' };
    if (route.section === 'tracks') return { html: renderLearningTracks(viewState), kind: 'learning' };
    if (route.section === 'builder') return { html: renderCourseBuilder(viewState), kind: 'builder' };
    if (route.section === 'materials') return { html: renderMaterialsLibrary(viewState), kind: 'learning' };
    if (route.section === 'practice') return { html: renderPracticeAssessment(viewState), kind: 'learning' };
    if (route.section === 'progress') return { html: renderProgressMastery(viewState), kind: 'learning' };
    if (route.section === 'tutor') return { html: renderLearningTutor(viewState), kind: 'learning' };
    if (route.section === 'canvas') return { html: renderLearningCanvas(viewState, route), kind: 'canvas' };
    return { html: renderNotFound(route), kind: 'fallback' };
  }
  return { html: renderNotFound(route), kind: 'fallback' };
}

function renderOverlay() {
  const root = document.getElementById('v13-overlay-root');
  if (!root) return;
  if (overlay === 'search') root.innerHTML = renderSearchOverlay(demoMode ? state : renderViewState());
  else if (overlay === 'notifications') root.innerHTML = renderNotificationsOverlay();
  else root.innerHTML = '';
  if (overlay) {
    requestAnimationFrame(() => {
      root.querySelector('[data-search-input], button, a')?.focus();
    });
  }
}

async function refreshTodayPage({ silent = false } = {}) {
  const epoch = ++pageRenderEpoch;
  pageAbort?.abort();
  const controller = new AbortController();
  pageAbort = controller;
  try {
    const data = await loadToday({ signal: controller.signal });
    if (epoch !== pageRenderEpoch || currentRoute.page !== 'today') return;
    todayData = data;
    renderApp({ hydrate: false });
    if (!silent && data.errors?.length) toast(`${data.errors.length} Today source warning(s). Unknowns remain visible.`, 'warning');
  } catch (error) {
    if (error?.name === 'AbortError') return;
    if (epoch === pageRenderEpoch) {
      todayData = { digest: null, attention: null, state: null, jobs: null, errors: [String(error?.message || error)] };
      renderApp({ hydrate: false });
    }
  }
}

async function refreshCalendarPage() {
  const epoch = ++pageRenderEpoch;
  pageAbort?.abort();
  const controller = new AbortController();
  pageAbort = controller;
  try {
    const data = await loadCalendar({ signal: controller.signal });
    if (epoch !== pageRenderEpoch || currentRoute.page !== 'calendar') return;
    calendarData = data;
    renderApp({ hydrate: false });
  } catch (error) {
    if (error?.name === 'AbortError') return;
    if (epoch === pageRenderEpoch) {
      calendarData = { events: [], errors: [String(error?.message || error)], timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'local' };
      renderApp({ hydrate: false });
    }
  }
}

async function refreshOnboardingPage({ paint = true } = {}) {
  const data = await loadOnboardingState();
  onboardingData = data;
  if (paint && ['onboarding', 'settings'].includes(currentRoute.page)) renderApp({ hydrate: false });
  return data;
}

function removeFirstRunGate() {
  document.getElementById('unified-onboarding-gate')?.remove();
  document.body.classList.remove('onboarding-gated');
  firstRunGateOpen = false;
}

async function maybeOpenFirstRunGate() {
  try {
    const data = await refreshOnboardingPage({ paint: false });
    onboardingData = data;
    if (!shouldShowFirstRun(data) || firstRunGateOpen) return;
    firstRunGateOpen = true;
    document.body.classList.add('onboarding-gated');
    const host = document.createElement('div');
    host.id = 'unified-onboarding-gate-host';
    host.innerHTML = renderOnboarding(data, { gate: true });
    document.body.append(host);
  } catch {
    // Preference unavailability must not block Today. The Settings page will expose the failure.
  }
}

async function hydrateSettingsPage() {
  const host = document.getElementById('unified-classic-settings-host');
  if (!host) return;
  try {
    await mountClassicSettings(host, {
      onMessage: (message, tone) => toast(message, tone === 'red' ? 'error' : tone === 'green' ? 'success' : 'info'),
      navigate: (hash) => navigate(hash),
    });
  } catch (error) {
    host.innerHTML = `<div class="v13-empty-state"><h3>Settings module unavailable</h3><p>${escapeHtml(String(error?.message || error))}</p></div>`;
  }
}

async function hydrateR2ProjectCache() {
  const [kind, ...idParts] = decodeURIComponent(currentRoute.rootRef || '').split(':');
  const id = idParts.join(':');
  if (!kind || !id || r2ProjectCache.has(id) || r2ProjectRequested.has(id)) return;
  const project = state.runtime.live?.projects?.find((row) => row.id === id && row.kind === kind)
    || state.runtime.live?.projects?.find((row) => row.id === id);
  if (!project) return;
  r2ProjectRequested.add(id);
  try {
    const result = await loadProjectWorkspace(project);
    r2ProjectCache.set(id, result);
  } finally {
    if (currentRoute.rootRef?.includes(id)) renderApp({ hydrate: false });
  }
}

async function hydrateR2TaskCache() {
  const taskId = currentRoute.taskId;
  if (!taskId || r2TaskCache.has(taskId) || r2TaskRequested.has(taskId)) return;
  const task = state.runtime.live?.tasks?.find((row) => row.id === taskId);
  if (!task) return;
  r2TaskRequested.add(taskId);
  try {
    const result = await loadTaskWorkspace(taskId);
    r2TaskCache.set(taskId, result);
  } finally {
    if (currentRoute.taskId === taskId) renderApp({ hydrate: false });
  }
}

function hydrateCurrentPage(rendered) {
  if (rendered.kind === 'today') void refreshTodayPage();
  else if (rendered.kind === 'calendar') void refreshCalendarPage();
  else if (rendered.kind === 'settings') void hydrateSettingsPage();
  else if (rendered.kind === 'onboarding') void refreshOnboardingPage();
  else if (rendered.kind === 'live-project') void hydrateR2ProjectCache();
  else if (rendered.kind === 'live-task') void hydrateR2TaskCache();
  else if (rendered.kind === 'canvas') hydrateLearningCanvas(state, currentRoute);
  renderOverlay();
  saveSoon();
}

function renderApp({ focus = false, hydrate = true } = {}) {
  let nextRoute = routeFromHash(location.hash);
  if (nextRoute.page === 'home' && !demoMode) {
    history.replaceState(null, '', `${location.pathname}${location.search}#/today`);
    nextRoute = routeFromHash(location.hash);
  } else if (nextRoute.page === 'inbox') {
    history.replaceState(null, '', `${location.pathname}${location.search}#/activity`);
    nextRoute = routeFromHash(location.hash);
  }
  if (nextRoute.page !== 'today' && currentRoute.page === 'today') {
    pageRenderEpoch += 1;
    pageAbort?.abort();
  }
  currentRoute = nextRoute;
  const viewState = renderViewState();
  const rendered = renderRoute(currentRoute, viewState);
  appRoot.innerHTML = renderShell(rendered.html, viewState, currentRoute);
  document.body.dataset.route = currentRoute.page;
  document.body.dataset.routeSection = currentRoute.section || currentRoute.taskId || currentRoute.rootRef || '';
  const theme = state.preferences.theme || 'p5';
  applyTheme(theme, { persist: false });
  if (hydrate) hydrateCurrentPage(rendered);
  else renderOverlay();
  if (focus) document.getElementById('v13-main')?.focus({ preventScroll: true });
}

function defaultDraft() {
  return { title: '', goal: '', level: 'Intermediate', materials: [], generated: null };
}

function getDraft() {
  state.learning.builderDraft ||= defaultDraft();
  state.learning.builderDraft.materials ||= [];
  return state.learning.builderDraft;
}

function fileKind(name, type = '') {
  const lower = String(name || '').toLowerCase();
  if (lower.endsWith('.pdf') || type === 'application/pdf') return 'pdf';
  if (lower.endsWith('.js') || lower.endsWith('.mjs') || lower.endsWith('.ts') || lower.endsWith('.py')) return 'code';
  return 'markdown';
}

function getCellBlock(key) {
  const context = currentLessonContext(state, currentRoute);
  const cellId = key.includes(':') ? key.slice(key.indexOf(':') + 1) : key;
  let found = null;
  for (const step of context.lesson.steps || []) {
    found = (step.blocks || []).find((block) => block.id === cellId);
    if (found) break;
  }
  return { context, block: found, cellId };
}

function selectedFilterLabel(button) {
  return String(button.textContent || '').trim().toLowerCase();
}

function applyFilterTab(button) {
  const group = button.closest('.v13-filter-tabs, .v13-learning-filters');
  if (!group) return;
  group.querySelectorAll('button').forEach((item) => item.classList.toggle('is-active', item === button));
  const label = selectedFilterLabel(button);
  const page = button.closest('[data-page]')?.dataset.page;

  if (page === 'activity') {
    document.querySelectorAll('.v13-activity-card').forEach((card) => {
      const text = card.textContent.toLowerCase();
      const show = label === 'all'
        || (label === 'running' && text.includes('running'))
        || (label === 'waiting' && text.includes('waiting'))
        || (label === 'history' && (text.includes('completed') || text.includes('history')));
      card.hidden = !show;
    });
    return;
  }
  if (page === 'learning-courses') {
    document.querySelectorAll('[data-course-card]').forEach((card) => {
      const course = courseById(state, card.dataset.courseCard);
      card.hidden = label === 'formal requirements' || (label === 'independent' && course?.kind !== 'independent');
    });
    return;
  }
  if (page === 'learning-materials') {
    document.querySelectorAll('[data-material-id]').forEach((row) => {
      const text = row.textContent.toLowerCase();
      const show = label === 'all materials'
        || (label === 'pdf' && text.includes('pdf'))
        || (label === 'markdown' && text.includes('markdown'))
        || (label === 'code' && text.includes('code'))
        || (label === 'needs processing' && (text.includes('pending') || text.includes('metadata only')));
      row.hidden = !show;
    });
    return;
  }
  if (page === 'research') {
    document.querySelectorAll('.v13-task-table .v13-task-row').forEach((row) => {
      const text = row.textContent.toLowerCase();
      const show = label === 'now' ? (text.includes('ready') || text.includes('in progress'))
        : label === 'waiting' ? text.includes('waiting')
          : label === 'blocked' ? text.includes('blocked')
            : label === 'done' ? text.includes('done')
              : label === 'next' ? (text.includes('planned') || text.includes('not started')) : true;
      row.hidden = !show;
    });
    return;
  }
  toast('This demo tab changes its local lens only; no backend view is queried.', 'info');
}

function updatePdfFrame(cell, stored) {
  if (!cell || !stored) return;
  const url = state.runtime.pdfUrls?.[cell.dataset.pdfCell]
    || (stored.materialId ? `/api/learning/materials/${encodeURIComponent(stored.materialId)}/file` : '');
  const page = Math.max(1, Number(stored.page) || 1);
  const zoom = Math.max(50, Math.min(250, Number(stored.zoom) || 100));
  const frame = cell.querySelector('[data-pdf-frame]');
  const empty = cell.querySelector('[data-pdf-empty]');
  if (frame && url) {
    frame.src = `${url}#page=${page}&zoom=${zoom}`;
    frame.hidden = false;
    if (empty) empty.hidden = true;
  }
  const pageNode = cell.querySelector('[data-pdf-page]');
  const zoomNode = cell.querySelector('[data-pdf-zoom]');
  const nameNode = cell.querySelector('[data-pdf-name]');
  if (pageNode) pageNode.textContent = String(page);
  if (zoomNode) zoomNode.textContent = String(zoom);
  if (nameNode && stored.name) nameNode.textContent = stored.name;
}

async function handlePdfInput(input) {
  const key = input.dataset.cell;
  const file = input.files?.[0];
  if (!key || !file) return;
  const previous = state.runtime.pdfUrls[key];
  if (previous) URL.revokeObjectURL(previous);
  const url = URL.createObjectURL(file);
  state.runtime.pdfUrls[key] = url;
  state.learning.cellState[key] = {
    ...(state.learning.cellState[key] || {}),
    name: file.name,
    page: 1,
    zoom: 100,
    storageState: demoMode ? 'browser-session-demo' : 'uploading-to-owner',
    uploadError: '',
  };
  const cell = input.closest('[data-pdf-cell]');
  updatePdfFrame(cell, state.learning.cellState[key]);
  saveSoon();
  if (demoMode) {
    toast(`Design-demo PDF preview loaded: ${file.name}. This mode is browser-session only.`, 'info');
    return;
  }
  try {
    const stored = await uploadLearningMaterial(file, {
      accompanyingText: `Uploaded from Personal OS v1.3 Learning Canvas: ${file.name}`,
    });
    state.learning.cellState[key] = {
      ...(state.learning.cellState[key] || {}),
      materialId: stored.intake?.id || null,
      materialRef: stored.cairn_ref || null,
      contentSha256: stored.intake?.content_sha256 || null,
      storageState: 'durable-owner-stored',
      uploadError: '',
    };
    saveNow();
    updatePdfFrame(cell, state.learning.cellState[key]);
    toast(`PDF stored durably by Cairn and linked to the University OS Learning inbox${stored.deduplicated ? ' (deduplicated)' : ''}.`, 'success');
  } catch (error) {
    state.learning.cellState[key] = {
      ...(state.learning.cellState[key] || {}),
      storageState: 'owner-upload-failed',
      uploadError: String(error?.message || error),
    };
    saveNow();
    toast(`PDF preview is local only; durable owner upload failed: ${error.message}`, 'error');
  }
}

function handleFiles(input) {
  const files = [...(input.files || [])];
  if (!files.length) return;
  if (input.matches('[data-builder-file]')) {
    const draft = getDraft();
    for (const file of files) {
      draft.materials.push({
        id: `local_${Date.now().toString(36)}_${draft.materials.length}`,
        title: file.name,
        kind: fileKind(file.name, file.type),
        status: 'metadata only · local',
      });
    }
    saveNow();
    renderApp();
    toast(`${files.length} local material${files.length === 1 ? '' : 's'} added as metadata.`, 'success');
    return;
  }
  if (input.matches('[data-library-file]')) {
    for (const file of files) {
      state.learning.materials.unshift({
        id: `mat_local_${Date.now().toString(36)}_${state.learning.materials.length}`,
        title: file.name,
        kind: fileKind(file.name, file.type),
        courseId: null,
        status: 'metadata only',
        source: 'User-selected local file · not uploaded',
        version: 'local',
      });
    }
    saveNow();
    renderApp();
    toast(`${files.length} local material${files.length === 1 ? '' : 's'} registered in this browser.`, 'success');
    return;
  }
  if (input.matches('[data-pdf-input]')) handlePdfInput(input);
}

function handleTutor(prompt, target) {
  const context = currentLessonContext(state, currentRoute);
  const text = String(prompt || '').trim();
  if (!text) {
    toast('Write a question for the Tutor first.', 'warning');
    return;
  }
  getTutorReply(text, context, state);
  saveSoon();
  renderApp();
  if (target?.dataset.action === 'tutor-send') toast('Tutor answered with the current lesson context only.', 'info');
}

function handleBuilderAccept() {
  const draft = getDraft();
  if (!draft.generated) {
    toast('Generate the outline before accepting it.', 'warning');
    return;
  }
  const course = createGeneratedCourse(draft);
  const module = course.modules[0];
  const lesson = module.units[0].lessons[0];
  if (draft.generated.moduleTitle) module.title = draft.generated.moduleTitle;
  if (draft.generated.lessonTitle) lesson.title = draft.generated.lessonTitle;
  state.learning.courses ||= {};
  state.learning.courses[course.id] = course;
  state.learning.tracks.push({
    id: course.trackId,
    title: course.title,
    goal: course.goal,
    level: course.level,
    status: 'active',
    courseIds: [course.id],
    fixture: false,
  });
  (draft.materials || []).forEach((material, index) => {
    state.learning.materials.push({
      id: `mat_${course.id}_${index}`,
      title: material.title,
      kind: material.kind || 'markdown',
      courseId: course.id,
      status: 'metadata only',
      source: 'User-selected local file · not uploaded',
      version: 'local',
    });
  });
  delete state.learning.builderDraft;
  saveNow();
  navigate(`#/learning/courses/${course.id}`);
  toast('Editable course accepted into this browser-local demo state.', 'success');
}

function requestKey(prefix) {
  const random = globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}`;
  return `${prefix}-${random}`;
}

async function refreshLiveWorkspace({ notify = false } = {}) {
  if (demoMode) return;
  state.runtime.live = { ...(state.runtime.live || {}), status: 'loading' };
  renderApp();
  try {
    state.runtime.live = await loadLiveWorkspace();
  } catch (error) {
    state.runtime.live = {
      status: 'unavailable',
      loadedAt: new Date().toISOString(),
      projects: [],
      tasks: [],
      actionInbox: [],
      errors: [String(error?.message || error)],
      warnings: [],
    };
  }
  renderApp();
  if (notify) {
    const live = state.runtime.live;
    toast(
      live.status === 'ready' ? 'Owner-backed workspace data refreshed.' : `Owner refresh: ${live.status}${live.errors?.length ? ` — ${live.errors[0]}` : ''}`,
      live.status === 'ready' ? 'success' : 'warning',
    );
  }
}

document.addEventListener('click', (event) => {
  const actionEl = event.target.closest('[data-action]');
  if (actionEl) {
    const action = actionEl.dataset.action;
    if (action === 'close-overlay') {
      if (actionEl.classList.contains('v13-modal-backdrop') && event.target !== actionEl) return;
      overlay = '';
      renderOverlay();
      return;
    }
    if (action === 'open-search') {
      overlay = 'search';
      closeTransientMenus();
      renderOverlay();
      return;
    }
    if (action === 'notifications') {
      overlay = overlay === 'notifications' ? '' : 'notifications';
      closeTransientMenus();
      renderOverlay();
      return;
    }
    if (action === 'toggle-more') {
      const menu = document.querySelector('[data-menu="more"]');
      if (menu) menu.hidden = !menu.hidden;
      return;
    }
    if (action === 'toggle-theme') {
      const next = state.preferences.theme === 'p5' ? 'p3r' : 'p5';
      setTheme(state, next);
      applyTheme(next, { persist: true });
      saveNow();
      renderApp();
      wallpaperEngine.setTheme(next);
      toast(`Theme switched to ${next === 'p5' ? 'Black / Red' : 'Blue / White'}.`, 'info');
      return;
    }
    if (action === 'domain-filter') {
      const domain = actionEl.dataset.domain;
      navigate(domain === 'all' ? '#/projects' : `#/projects?domain=${encodeURIComponent(domain)}`);
      return;
    }
    if (action === 'refresh-live') {
      void refreshLiveWorkspace({ notify: true });
      return;
    }
    if (action === 'live-task-command') {
      const taskId = actionEl.dataset.task;
      const command = actionEl.dataset.command;
      const expectedRevision = state.runtime.live?.taskLedgerRevision;
      const task = state.runtime.live?.tasks?.find((row) => row.id === taskId);
      if (!task || !Number.isInteger(expectedRevision)) {
        toast('Task ledger revision is unavailable. Refresh owner data before retrying.', 'warning');
        return;
      }
      actionEl.disabled = true;
      submitTaskCommand(task, command, {
        expectedRevision,
        idempotencyKey: requestKey(`ui-${taskId}-${command}`),
      }).then((result) => {
        toast(`Command ${result.command_id} queued for owner validation. This is not an immediate state change.`, 'success');
        r2TaskCache.delete(taskId);
        r2TaskRequested.delete(taskId);
        void hydrateR2TaskCache();
      }).catch((error) => {
        actionEl.disabled = false;
        toast(`Command was not queued: ${error.message}`, 'warning');
      });
      return;
    }
    if (action === 'r2-accept-receipt') {
      const taskId = actionEl.dataset.task;
      const receiptId = actionEl.dataset.receipt;
      actionEl.disabled = true;
      const api = settingsApiFactory();
      api('POST', `/api/workspace/tasks/${encodeURIComponent(taskId)}/receipts/${encodeURIComponent(receiptId)}/accept`, {})
        .then((result) => {
          const data = result.data || result;
          toast(`Receipt acceptance ${data.accept_id || 'request'} queued. Acceptance is not applied until the owner reads it back.`, 'success');
          r2TaskCache.delete(taskId);
          r2TaskRequested.delete(taskId);
          void hydrateR2TaskCache();
        })
        .catch((error) => {
          actionEl.disabled = false;
          toast(`Receipt acceptance was not queued: ${error.message}`, 'warning');
        });
      return;
    }
    if (action === 'toast') {
      toast(actionEl.dataset.message || 'This is a prototype boundary.', actionEl.dataset.tone || 'info');
      return;
    }
    if (action === 'inbox-action') {
      const item = state.inbox.find((row) => row.id === actionEl.dataset.id);
      if (item) item.reviewedAt = new Date().toISOString();
      saveSoon();
      renderApp();
      toast('Reviewed locally. No approval, message or owner write was sent.', 'info');
      return;
    }
    if (action === 'new-track') {
      navigate('#/learning/builder');
      return;
    }
    if (action === 'builder-generate' || action === 'builder-regenerate') {
      const draft = getDraft();
      if (!String(draft.title || '').trim() || !String(draft.goal || '').trim()) {
        toast('Add a track title and learning goal before generating an outline.', 'warning');
        return;
      }
      draft.generated = {
        moduleTitle: `Module 1 · ${draft.title.trim()}`,
        lessonTitle: `1.1 Start with ${draft.title.trim()}`,
        generatedAt: new Date().toISOString(),
      };
      saveNow();
      renderApp();
      toast('Deterministic demo outline generated. Edit it before accepting.', 'success');
      return;
    }
    if (action === 'builder-demo-reset') {
      state.learning.builderDraft = defaultDraft();
      saveNow();
      renderApp();
      toast('Builder draft cleared.', 'info');
      return;
    }
    if (action === 'builder-accept') {
      handleBuilderAccept();
      return;
    }
    if (action === 'toggle-requirement') {
      const req = state.learning.requirements.find((row) => row.id === actionEl.dataset.id);
      if (!req) return;
      if (req.status === 'done') {
        req.status = req.previousStatus || 'todo';
        delete req.previousStatus;
        delete req.completedAt;
      } else {
        req.previousStatus = req.status;
        req.status = 'done';
        req.completedAt = new Date().toISOString();
      }
      saveNow();
      renderApp();
      toast(req.status === 'done' ? 'Marked complete locally.' : 'Returned to its previous local status.', 'success');
      return;
    }
    if (action === 'toggle-outline-module') {
      const module = actionEl.closest('.lc-outline-module');
      if (!module) return;
      const open = actionEl.getAttribute('aria-expanded') !== 'false';
      actionEl.setAttribute('aria-expanded', String(!open));
      module.querySelectorAll('.lc-outline-unit').forEach((unit) => { unit.hidden = open; });
      const marker = actionEl.querySelector('span');
      if (marker) marker.textContent = open ? '›' : '⌄';
      return;
    }
    if (action === 'toggle-drawer') {
      const shell = document.querySelector('.lc-shell');
      if (!shell) return;
      const drawer = actionEl.dataset.drawer;
      const next = shell.dataset.drawer === drawer ? '' : drawer;
      if (next) shell.dataset.drawer = next;
      else delete shell.dataset.drawer;
      return;
    }
    if (action === 'go-step') {
      navigate(routeHash(actionEl.dataset.course, actionEl.dataset.lesson, actionEl.dataset.index));
      return;
    }
    if (action === 'step-prev' || action === 'step-next') {
      const shell = document.querySelector('.lc-shell');
      if (!shell) return;
      const delta = action === 'step-prev' ? -1 : 1;
      navigate(routeHash(shell.dataset.course, shell.dataset.lesson, Number(shell.dataset.step) + delta));
      return;
    }
    if (action === 'checkpoint-submit') {
      const context = currentLessonContext(state, currentRoute);
      const result = submitCheckpoint(state, context, actionEl.dataset.cell);
      if (!result.ok) {
        toast(result.error || 'Choose an answer first.', 'warning');
        return;
      }
      saveNow();
      renderApp();
      toast(result.correct ? 'Correct — demonstrated evidence recorded.' : 'Not yet. Feedback and a weak-point record were saved.', result.correct ? 'success' : 'warning');
      return;
    }
    if (action === 'checkpoint-hint') {
      const key = actionEl.dataset.cell;
      state.learning.cellState[key] = { ...(state.learning.cellState[key] || {}), hint: true };
      saveNow();
      renderApp();
      return;
    }
    if (action === 'checkpoint-retry') {
      const key = actionEl.dataset.cell;
      state.learning.cellState[key] = {
        ...(state.learning.cellState[key] || {}),
        selected: '',
        submitted: false,
        correct: false,
        feedback: '',
        hint: false,
      };
      saveNow();
      renderApp();
      return;
    }
    if (action === 'lesson-checkpoint-submit') {
      const context = currentLessonContext(state, currentRoute);
      const result = submitLessonCheckpoint(state, context);
      if (!result.ok) {
        toast(result.error || 'Answer all checkpoint questions.', 'warning');
        return;
      }
      saveNow();
      renderApp();
      toast(`Checkpoint scored ${result.score}/${result.total}. Attempt history is preserved.`, result.score === result.total ? 'success' : 'warning');
      return;
    }
    if (action === 'lesson-checkpoint-retry') {
      const context = currentLessonContext(state, currentRoute);
      const key = `${context.course.id}:${context.lesson.id}`;
      if (state.learning.checkpoints[key]) state.learning.checkpoints[key].lastResult = null;
      saveNow();
      renderApp();
      return;
    }
    if (action === 'derivation-next' || action === 'derivation-all' || action === 'derivation-hide'
      || action === 'worked-next' || action === 'worked-all' || action === 'worked-hide') {
      const key = actionEl.dataset.cell;
      const current = state.learning.cellState[key] || {};
      const root = document.querySelector(`[${action.startsWith('derivation') ? 'data-derivation-cell' : 'data-worked-cell'}="${CSS.escape(key)}"]`);
      const total = action.startsWith('derivation')
        ? Number(root?.dataset.lines || 0)
        : root?.querySelectorAll('[data-worked-line]').length || 0;
      const old = Math.max(1, Number(current.revealed) || 1);
      const revealed = action.endsWith('-all') ? total : action.endsWith('-hide') ? 1 : Math.min(total, old + 1);
      state.learning.cellState[key] = { ...current, revealed };
      if (action.startsWith('derivation')) updateDerivationDom(key, revealed);
      else updateWorkedDom(key, revealed);
      saveSoon();
      return;
    }
    if (action === 'cell-reset') {
      const key = actionEl.dataset.cell;
      delete state.learning.cellState[key];
      saveSoon();
      renderApp();
      toast('Interactive cell reset to its lesson defaults.', 'info');
      return;
    }
    if (action === 'code-run') {
      const key = actionEl.dataset.cell;
      const textarea = document.querySelector(`[data-code-input][data-cell="${CSS.escape(key)}"]`);
      if (textarea) state.learning.cellState[key] = { ...(state.learning.cellState[key] || {}), code: textarea.value };
      const result = runCellCode(state, key);
      state.learning.cellState[key] = {
        ...(state.learning.cellState[key] || {}),
        status: result.ok ? 'ok' : 'error',
        output: result.output,
        error: result.error,
        durationMs: result.durationMs,
      };
      const context = currentLessonContext(state, currentRoute);
      markStepEvidence(state, context.course.id, context.lesson.id, context.stepIndex, { practiced: true });
      saveNow();
      renderApp();
      toast(result.ok ? 'Controlled teaching-code cell completed.' : result.error, result.ok ? 'success' : 'warning');
      return;
    }
    if (action === 'code-reset') {
      const key = actionEl.dataset.cell;
      const textarea = document.querySelector(`[data-code-input][data-cell="${CSS.escape(key)}"]`);
      const fallback = textarea?.dataset.defaultCode || '';
      state.learning.cellState[key] = {
        ...(state.learning.cellState[key] || {}),
        code: fallback,
        status: 'idle',
        output: null,
        error: null,
      };
      saveNow();
      renderApp();
      return;
    }
    if (action === 'pdf-page' || action === 'pdf-zoom') {
      const key = actionEl.dataset.cell;
      const current = state.learning.cellState[key] || { page: 1, zoom: 100 };
      const delta = Number(actionEl.dataset.delta) || 0;
      if (action === 'pdf-page') current.page = Math.max(1, (Number(current.page) || 1) + delta);
      else current.zoom = Math.max(50, Math.min(250, (Number(current.zoom) || 100) + delta));
      state.learning.cellState[key] = current;
      updatePdfFrame(actionEl.closest('[data-pdf-cell]'), current);
      saveSoon();
      return;
    }
    if (action === 'pdf-search') {
      const key = actionEl.dataset.cell;
      const input = actionEl.closest('.lc-pdf-search')?.querySelector('[data-pdf-search]');
      const query = input?.value || '';
      state.learning.cellState[key] = { ...(state.learning.cellState[key] || {}), search: query };
      const status = actionEl.closest('.lc-pdf-search')?.querySelector('span');
      if (status) status.textContent = query ? `Saved search “${query}”. Text extraction needs a PDF parser.` : 'Enter a term to search the source.';
      saveSoon();
      if (query) toast('Search term saved. Extracting PDF text is not connected in this demo.', 'info');
      return;
    }
    if (action === 'workflow-select') {
      state.runtime.workflowSelected = actionEl.dataset.node || 'review';
      renderApp();
      return;
    }
    if (action === 'tutor-prompt' || action === 'tutor-global') {
      handleTutor(actionEl.dataset.prompt, actionEl);
      return;
    }
    if (action === 'tutor-send') {
      const input = actionEl.closest('.lc-tutor-input')?.querySelector('[data-tutor-input]');
      handleTutor(input?.value || '', actionEl);
      return;
    }
    if (action === 'tutor-attach') {
      toast('Context attached: current lesson, current step and source excerpts. No other project is included.', 'info');
      return;
    }
    if (action === 'tutor-edit-source') {
      toast('Source editing stays in the Materials owner; this demo does not rewrite source text.', 'info');
      return;
    }
  }

  const filter = event.target.closest('.v13-filter-tabs button, .v13-learning-filters button');
  if (filter) {
    applyFilterTab(filter);
    return;
  }
  if (!event.target.closest('[data-menu]') && !event.target.closest('[data-action="toggle-more"]')) {
    closeTransientMenus();
  }
  if (event.target.closest('a[href^="#/"]')) {
    overlay = '';
    closeTransientMenus();
  }
});

document.addEventListener('click', (event) => {
  const refresh = event.target.closest('[data-action="refresh-today"]');
  if (refresh) {
    refresh.disabled = true;
    void refreshTodayPage().finally(() => { if (refresh.isConnected) refresh.disabled = false; });
    return;
  }

  const habit = event.target.closest('[data-habit-toggle]');
  if (habit) {
    habit.disabled = true;
    const api = settingsApiFactory();
    api('POST', `/api/habits/${encodeURIComponent(habit.dataset.habitToggle)}/toggle`, { date: habit.dataset.date })
      .then(() => refreshTodayPage({ silent: true }))
      .catch((error) => toast(`Habit update failed: ${error.message}`, 'error'))
      .finally(() => { if (habit.isConnected) habit.disabled = false; });
    return;
  }

  const musicAction = event.target.closest('[data-music-action]')?.dataset.musicAction;
  if (musicAction) {
    if (musicAction === 'play') localMusic.play();
    else if (musicAction === 'pause') localMusic.pause();
    else if (musicAction === 'next') localMusic.next();
    else if (musicAction === 'previous') localMusic.previous();
    else if (musicAction === 'scan') void localMusic.scan();
    if (currentRoute.page === 'today') renderApp({ hydrate: false });
    return;
  }

  const wallpaperUse = event.target.closest('[data-wallpaper-use]');
  if (wallpaperUse) {
    wallpaperUse.disabled = true;
    void wallpaperEngine.select(wallpaperUse.dataset.wallpaperUse)
      .then(() => { if (currentRoute.page === 'settings') renderApp({ hydrate: false }); })
      .catch((error) => toast(`Wallpaper update failed: ${error.message}`, 'error'))
      .finally(() => { if (wallpaperUse.isConnected) wallpaperUse.disabled = false; });
    return;
  }
  const wallpaperAction = event.target.closest('[data-wallpaper-action]')?.dataset.wallpaperAction;
  if (wallpaperAction) {
    const promise = wallpaperAction === 'shuffle' ? wallpaperEngine.shuffle() : wallpaperEngine.refresh();
    void promise.then(() => { if (currentRoute.page === 'settings') renderApp({ hydrate: false }); })
      .catch((error) => toast(`Wallpaper update failed: ${error.message}`, 'error'));
    return;
  }

  const onboarding = event.target.closest('[data-onboarding-action], [data-onboarding-done], [data-onboarding-skip], [data-onboarding-nav]');
  if (onboarding) {
    const run = async () => {
      if (onboarding.dataset.onboardingDone) {
        await saveWizardPatch({ done: { [onboarding.dataset.onboardingDone]: true } });
        await refreshOnboardingPage({ paint: true });
      } else if (onboarding.dataset.onboardingSkip) {
        const id = onboarding.dataset.onboardingSkip;
        const step = onboardingSteps(onboardingData || { prefs: {} }).find((item) => item.id === id);
        await saveWizardPatch({ skipped: { [id]: !(step?.skipped) } });
        await refreshOnboardingPage({ paint: true });
      } else if (onboarding.dataset.onboardingNav) {
        removeFirstRunGate();
      } else if (onboarding.dataset.onboardingAction === 'dismiss') {
        await saveWizardPatch({ dismissed: true });
        removeFirstRunGate();
        navigate('#/today');
      } else if (onboarding.dataset.onboardingAction === 'complete') {
        await saveWizardPatch({ completed_at: new Date().toISOString() });
        removeFirstRunGate();
        navigate('#/today');
      }
    };
    onboarding.disabled = true;
    void run().catch((error) => toast(`Onboarding preference update failed: ${error.message}`, 'error'))
      .finally(() => { if (onboarding.isConnected) onboarding.disabled = false; });
  }
});

document.addEventListener('change', (event) => {
  const field = event.target.closest('[data-wallpaper-pref]');
  if (!field) return;
  const patch = { [field.dataset.wallpaperPref]: field.value };
  if (field.dataset.wallpaperPref === 'mode' && field.value !== 'rotate') {
    // period remains stored; the server normalizes and keep the value bounded.
  }
  void wallpaperEngine.setPrefs(patch)
    .then(() => { if (currentRoute.page === 'settings') renderApp({ hydrate: false }); })
    .catch((error) => toast(`Wallpaper preference failed: ${error.message}`, 'error'));
});

document.addEventListener('input', (event) => {
  const target = event.target;
  if (target.matches('[data-search-input]')) {
    const query = target.value.trim().toLowerCase();
    document.querySelectorAll('[data-search-result]').forEach((row) => {
      row.hidden = Boolean(query) && !String(row.dataset.label || '').toLowerCase().includes(query);
    });
    return;
  }
  if (target.matches('[data-cell-param]')) {
    const cell = target.closest('[data-interactive-cell]');
    const key = cell?.dataset.interactiveCell;
    if (!key) return;
    state.learning.cellState[key] = {
      ...(state.learning.cellState[key] || {}),
      [target.dataset.cellParam]: Number(target.value),
    };
    if (cell) updateInteractiveCell(document, key, state);
    saveSoon();
    return;
  }
  if (target.matches('[data-code-input]')) {
    const key = target.dataset.cell;
    state.learning.cellState[key] = { ...(state.learning.cellState[key] || {}), code: target.value };
    updateCodeGutter(target);
    saveSoon();
    return;
  }
  if (target.matches('[data-builder-field]')) {
    const draft = getDraft();
    draft[target.dataset.builderField] = target.value;
    saveSoon();
    return;
  }
  if (target.matches('[data-outline-field]')) {
    const draft = getDraft();
    if (draft.generated) draft.generated[target.dataset.outlineField] = target.value;
    saveSoon();
    return;
  }
  if (target.matches('[data-pdf-note]')) {
    const key = target.dataset.cell;
    state.learning.cellState[key] = { ...(state.learning.cellState[key] || {}), note: target.value };
    saveSoon();
    return;
  }
  if (target.matches('[data-pdf-search]')) {
    const key = target.dataset.cell;
    state.learning.cellState[key] = { ...(state.learning.cellState[key] || {}), search: target.value };
    saveSoon();
  }
});

document.addEventListener('change', (event) => {
  const target = event.target;
  if (target.matches('input[type="file"]')) {
    handleFiles(target);
    return;
  }
  if (target.matches('input[type="radio"]') && target.closest('[data-checkpoint-cell]')) {
    const cell = target.closest('[data-checkpoint-cell]');
    const key = cell?.dataset.checkpointCell;
    if (key) {
      state.learning.cellState[key] = { ...(state.learning.cellState[key] || {}), selected: target.value };
      saveSoon();
    }
    return;
  }
  if (target.matches('[data-builder-field]')) {
    const draft = getDraft();
    draft[target.dataset.builderField] = target.value;
    saveSoon();
  }
});

document.addEventListener('submit', async (event) => {
  const form = event.target.closest('form[data-form]');
  if (!form) return;
  event.preventDefault();
  const data = new FormData(form);
  const text = (name) => String(data.get(name) || '').trim();
  const submit = form.querySelector('button[type="submit"]');
  if (submit) submit.disabled = true;
  try {
    if (form.dataset.form === 'live-research-create') {
      const created = await createResearchProject({
        title: text('title'),
        researchArea: text('researchArea'),
        motivation: text('motivation'),
      });
      await refreshLiveWorkspace();
      const id = created?.project?.id || created?.id;
      if (id) navigate(`#/projects/research_project:${encodeURIComponent(id)}`);
      toast('Research Project created by the University OS Research owner.', 'success');
      return;
    }
    if (form.dataset.form === 'live-learning-create') {
      const created = await createLearningProject({
        title: text('title'),
        objective: text('objective'),
        motivation: text('motivation'),
      });
      await refreshLiveWorkspace();
      const id = created?.project?.id || created?.id;
      if (id) navigate(`#/projects/learning_project:${encodeURIComponent(id)}`);
      toast('Learning Project created by the University OS Learning owner.', 'success');
      return;
    }
    if (form.dataset.form === 'live-project-update') {
      const projectId = form.dataset.projectId;
      const kind = form.dataset.projectKind;
      if (kind === 'research_project') {
        const patch = {
          title: text('title'),
          motivation: text('motivation'),
        };
        if (form.dataset.ownerHydrated === '1') {
          const researchArea = text('research_area');
          if (researchArea) patch.research_area = researchArea;
          patch.stage = text('stage');
          patch.maturity = text('maturity');
          patch.next_action = text('next_action');
        }
        await updateResearchProject(projectId, patch);
      } else {
        const patch = {
          title: text('title'),
          objective: text('objective'),
          motivation: text('motivation'),
        };
        if (form.dataset.ownerHydrated === '1') patch.status = text('status');
        await updateLearningProject(projectId, patch);
      }
      r2ProjectCache.delete(projectId);
      r2ProjectRequested.delete(projectId);
      await refreshLiveWorkspace();
      toast('Project update accepted by its owner API.', 'success');
      return;
    }
    if (form.dataset.form === 'live-task-intent') {
      const project = state.runtime.live?.projects?.find((row) => row.id === form.dataset.projectId);
      const constraint = text('constraint');
      const result = await submitTaskIntent({
        taskType: form.dataset.taskType,
        objective: text('objective'),
        projectRef: project?.sourceRef || null,
        constraints: constraint ? [constraint] : [],
        idempotencyKey: requestKey('ui-task-intent'),
      });
      form.reset();
      toast(`TaskIntent ${result.intent_id || ''} queued. It is not a formal Task until the owner applies it.`, 'success');
      return;
    }
  } catch (error) {
    toast(`Owner write failed: ${error.message}`, 'error');
  } finally {
    if (submit?.isConnected) submit.disabled = false;
  }
});

document.addEventListener('keydown', (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault();
    overlay = 'search';
    renderOverlay();
    return;
  }
  if (event.key === 'Escape') {
    overlay = '';
    renderOverlay();
    closeTransientMenus();
  }
});

window.addEventListener('hashchange', () => {
  overlay = '';
  renderApp({ focus: true });
  window.scrollTo({ top: 0, behavior: 'instant' });
});

window.addEventListener('pagehide', saveNow);

window.__PERSONAL_OS_V13__ = Object.freeze({
  version: '1.3.0',
  getState: () => state,
  getRoute: () => currentRoute,
  complexMultiply,
});
window.__PERSONAL_OS_WALLPAPER__ = wallpaperEngine;
window.__PERSONAL_OS_MUSIC__ = localMusic;

const queryTheme = new URLSearchParams(location.search).get('theme');
if (queryTheme === 'p5' || queryTheme === 'p3r') setTheme(state, queryTheme);
if (!location.hash) history.replaceState(null, '', `${location.pathname}${location.search}#/today`);
applyTheme(state.preferences.theme, { persist: false });
void wallpaperEngine.start(state.preferences.theme);
void localMusic.start();
renderApp();
if (!demoMode) void refreshLiveWorkspace();
void maybeOpenFirstRunGate();
saveNow();
void escapeAttr;
void icon;
