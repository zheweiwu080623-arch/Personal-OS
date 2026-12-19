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
  hydrateWallpaper,
  icon,
  renderNotificationsOverlay,
  renderSearchOverlay,
  renderShell,
  toast,
} from './shell.js';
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

let overlay = '';
let saveTimer = 0;
let currentRoute = routeFromHash(location.hash);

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

function renderRoute(route) {
  if (route.page === 'home') return { html: renderControlRoom(state), kind: 'page' };
  if (route.page === 'projects') {
    if (!route.rootRef) return { html: renderProjectCatalog(state, route), kind: 'catalog' };
    const [kind, ...idParts] = decodeURIComponent(route.rootRef).split(':');
    const projectId = idParts.join(':');
    if (kind === 'course') {
      const direct = courseById(state, projectId);
      if (direct) return { html: renderCourseDetail(state, direct.id), kind: 'course' };
      return { html: renderCourseRequirements(state), kind: 'requirements' };
    }
    if (route.taskId) {
      if (route.taskId === 'task_lit_alpha') return { html: renderResearchLiteratureTask(), kind: 'research-task' };
      if (route.taskId === 'task_exp_alpha') return { html: renderResearchExperimentTask(), kind: 'research-task' };
      return { html: taskFallback(route), kind: 'fallback' };
    }
    if (kind === 'research_project') return { html: renderResearchWorkspace(state), kind: 'research' };
    return { html: renderNotFound(route), kind: 'fallback' };
  }
  if (route.page === 'activity' || route.page === 'inbox') return { html: renderActivityInbox(state), kind: 'page' };
  if (route.page === 'research') return { html: renderResearchWorkspace(state), kind: 'research' };
  if (route.page === 'domains' && route.section === 'unconnected') return { html: renderUnconnectedDomains(), kind: 'page' };
  if (route.page === 'workflow') return { html: renderWorkflowStudio(state), kind: 'workflow' };
  if (['documents', 'code', 'video'].includes(route.page)) return { html: renderCompanionWorkspace(route.page, state), kind: 'companion' };
  if (route.page === 'tasks') return { html: renderTasksAux(state), kind: 'page' };
  if (route.page === 'learning') {
    if (route.section === 'overview') return { html: renderLearningOverview(state), kind: 'learning' };
    if (route.section === 'courses') {
      return route.id
        ? { html: renderCourseDetail(state, route.id), kind: 'course' }
        : { html: renderLearningCourses(state), kind: 'learning' };
    }
    if (route.section === 'requirements') return { html: renderCourseRequirements(state), kind: 'requirements' };
    if (route.section === 'tracks') return { html: renderLearningTracks(state), kind: 'learning' };
    if (route.section === 'builder') return { html: renderCourseBuilder(state), kind: 'builder' };
    if (route.section === 'materials') return { html: renderMaterialsLibrary(state), kind: 'learning' };
    if (route.section === 'practice') return { html: renderPracticeAssessment(state), kind: 'learning' };
    if (route.section === 'progress') return { html: renderProgressMastery(state), kind: 'learning' };
    if (route.section === 'tutor') return { html: renderLearningTutor(state), kind: 'learning' };
    if (route.section === 'canvas') return { html: renderLearningCanvas(state, route), kind: 'canvas' };
    return { html: renderNotFound(route), kind: 'fallback' };
  }
  return { html: renderNotFound(route), kind: 'fallback' };
}

function renderOverlay() {
  const root = document.getElementById('v13-overlay-root');
  if (!root) return;
  if (overlay === 'search') root.innerHTML = renderSearchOverlay(state);
  else if (overlay === 'notifications') root.innerHTML = renderNotificationsOverlay();
  else root.innerHTML = '';
  if (overlay) {
    requestAnimationFrame(() => {
      root.querySelector('[data-search-input], button, a')?.focus();
    });
  }
}

function hydrateCurrentPage(rendered) {
  if (rendered.kind === 'canvas') hydrateLearningCanvas(state, currentRoute);
  renderOverlay();
  saveSoon();
}

function renderApp({ focus = false } = {}) {
  currentRoute = routeFromHash(location.hash);
  const rendered = renderRoute(currentRoute);
  appRoot.innerHTML = renderShell(rendered.html, state, currentRoute);
  document.body.dataset.route = currentRoute.page;
  document.body.dataset.routeSection = currentRoute.section || currentRoute.taskId || currentRoute.rootRef || '';
  const theme = state.preferences.theme || 'p5';
  applyTheme(theme, { persist: false });
  hydrateCurrentPage(rendered);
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
  const url = state.runtime.pdfUrls?.[cell.dataset.pdfCell];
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

function handlePdfInput(input) {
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
  };
  const cell = input.closest('[data-pdf-cell]');
  updatePdfFrame(cell, state.learning.cellState[key]);
  saveSoon();
  toast(`Local PDF preview loaded: ${file.name}. It is not uploaded.`, 'success');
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
      hydrateWallpaper(next, state);
      toast(`Theme switched to ${next === 'p5' ? 'Black / Red' : 'Blue / White'}.`, 'info');
      return;
    }
    if (action === 'domain-filter') {
      const domain = actionEl.dataset.domain;
      navigate(domain === 'all' ? '#/projects' : `#/projects?domain=${encodeURIComponent(domain)}`);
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

document.addEventListener('submit', (event) => {
  if (event.target.matches('[data-builder-form]')) event.preventDefault();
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

const queryTheme = new URLSearchParams(location.search).get('theme');
if (queryTheme === 'p5' || queryTheme === 'p3r') setTheme(state, queryTheme);
if (!location.hash) history.replaceState(null, '', `${location.pathname}${location.search}#/projects`);
applyTheme(state.preferences.theme, { persist: false });
renderApp();
hydrateWallpaper(state.preferences.theme, state);
saveNow();
void escapeAttr;
void icon;
