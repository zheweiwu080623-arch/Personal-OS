import { ROUTES, THEMES } from './model.js';

const ICONS = {
  home: '<path d="M3 11.5 12 4l9 7.5v8a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
  folder: '<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2h8.5A1.5 1.5 0 0 1 21 8.5v9A1.5 1.5 0 0 1 19.5 19h-15A1.5 1.5 0 0 1 3 17.5z"/>',
  research: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 5 5M8 10.5h5M10.5 8v5"/>',
  learning: '<path d="m3 8 9-4 9 4-9 4zM6 10.5V16c3 2 9 2 12 0v-5.5M21 8v6"/>',
  workflow: '<circle cx="5" cy="6" r="2"/><circle cx="19" cy="6" r="2"/><circle cx="12" cy="18" r="2"/><path d="M7 6h10M6 8l5 8M18 8l-5 8"/>',
  docs: '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/>',
  more: '<circle cx="5" cy="12" r="1.5"/><circle cx="12" cy="12" r="1.5"/><circle cx="19" cy="12" r="1.5"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 5 5"/>',
  bell: '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  arrow: '<path d="M5 12h14M14 7l5 5-5 5"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
};

export function icon(name, size = 17, className = '') {
  return `<svg class="v13-icon ${className}" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ''}</svg>`;
}

export function routeForPath(path) {
  return ROUTES.find(([, hash]) => hash.split('?')[0] === `#${path}`)?.[1] || null;
}

function navItem(page, route, iconName, label, active) {
  return `<a class="v13-nav-item${active ? ' is-active' : ''}" href="#/${page}" data-nav="${page}">
    ${icon(iconName, 17)}<span>${label}</span>
  </a>`;
}

export function applyTheme(theme, { persist = true, storage = globalThis.localStorage } = {}) {
  const chosen = THEMES[theme] ? theme : 'p5';
  document.body.dataset.theme = chosen;
  document.documentElement.dataset.theme = chosen;
  if (persist) {
    try { storage?.setItem('planner-theme', chosen); } catch {}
  }
  return chosen;
}

export async function hydrateWallpaper(theme, state, fetchImpl = globalThis.fetch) {
  const layer = document.getElementById('v13-bg');
  if (!layer) return null;
  layer.dataset.theme = theme;
  try {
    const response = await fetchImpl('/api/wallpapers');
    if (!response.ok) throw new Error('wallpaper source unavailable');
    const data = await response.json();
    const mapped = data.map?.[theme] || (theme === 'p3r' ? data.map?.blue : data.map?.dark) || null;
    const entry = Array.isArray(data.wallpapers) ? data.wallpapers.find((row) => row.id === mapped) : null;
    const preview = entry?.preview || (mapped ? `/api/wallpapers/${encodeURIComponent(mapped)}/preview` : '');
    if (preview) {
      layer.style.setProperty('--v13-wallpaper', `url("${preview}")`);
      layer.classList.add('has-wallpaper');
      state.runtime.wallpaper = mapped || null;
      return mapped;
    }
  } catch {
    layer.style.removeProperty('--v13-wallpaper');
    layer.classList.remove('has-wallpaper');
  }
  return null;
}

export function renderShell(content, state, route) {
  const theme = state.preferences.theme || 'p5';
  const activeRoot = route.page === 'learning' || route.page === 'research' ? 'projects' : route.page;
  const nav = [
    navItem('today', route, 'home', 'Today', activeRoot === 'today'),
    navItem('calendar', route, 'sun', 'Calendar', activeRoot === 'calendar'),
    navItem('projects', route, 'folder', 'Projects', activeRoot === 'projects'),
    navItem('activity', route, 'bell', 'Activity', activeRoot === 'activity' || activeRoot === 'inbox'),
  ].join('');
  const moreItems = [
    ['tasks', 'All Tasks · auxiliary', 'All Tasks'],
    ['research', 'Research lens', 'Research'],
    ['learning', 'Learning lens', 'Learning'],
    ['workflow', 'Workflow capability', 'Workflow'],
    ['documents', 'Documents · unavailable', 'Documents'],
    ['video', 'Video Companion · unavailable', 'Video'],
    ['code', 'Code Companion · unavailable', 'Code'],
    ['domains/unconnected', 'Unconnected domains', 'Domains'],
  ].map(([path, label]) => path === 'calendar'
    ? `<a href="/index.html?classic=1&tab=calendar" data-external-link>${label}</a>`
    : `<a href="#/${path}">${label}</a>`).join('');
  const themeLabel = THEMES[theme]?.label || THEMES.p5.label;
  return `
    <div class="v13-app-shell" data-theme="${theme}">
      <header class="v13-topbar" role="banner">
        <a href="#/today" class="v13-brand" aria-label="Personal OS Today">
          <span class="v13-brand-mark" aria-hidden="true">◇</span><strong>Personal OS</strong>
        </a>
        <nav class="v13-primary-nav" aria-label="Global navigation">${nav}</nav>
        <div class="v13-top-actions">
          <button type="button" class="v13-search-trigger" data-action="open-search" aria-label="Search anything">
            ${icon('search', 18)}<span>Search anything…</span><kbd>Ctrl K</kbd>
          </button>
          <button type="button" class="v13-icon-btn v13-more-btn" data-action="toggle-more" aria-label="More destinations">${icon('more', 20)}</button>
          <div class="v13-more-menu" data-menu="more" hidden>
            <div class="v13-menu-title">More destinations</div>${moreItems}
          </div>
          <button type="button" class="v13-icon-btn" data-action="notifications" aria-label="Notifications">
            ${icon('bell', 19)}<i class="v13-dot"></i>
          </button>
          <a class="v13-icon-btn" href="#/settings" data-action="open-settings" aria-label="Settings" title="Settings">⚙</a>
          <button type="button" class="v13-profile-btn" data-action="toggle-theme" title="Switch theme · ${themeLabel}" aria-label="Switch visual theme">
            <span class="v13-avatar">U</span>${icon('sun', 16)}<span class="v13-theme-tag">${THEMES[theme]?.short || 'P5'}</span>
          </button>
        </div>
      </header>
      <main id="v13-main" class="v13-main" tabindex="-1">${content}</main>
      <div class="v13-overlay-root" id="v13-overlay-root"></div>
      <div class="v13-toast-stack" id="v13-toast-stack" aria-live="polite"></div>
    </div>`;
}

export function toast(message, tone = 'info') {
  const stack = document.getElementById('v13-toast-stack');
  if (!stack) return;
  const node = document.createElement('div');
  node.className = `v13-toast v13-toast--${tone}`;
  node.textContent = message;
  stack.append(node);
  setTimeout(() => node.remove(), 3600);
}

export function closeTransientMenus(except = '') {
  document.querySelectorAll('[data-menu]').forEach((menu) => {
    if (menu.dataset.menu !== except) menu.hidden = true;
  });
}

export function renderSearchOverlay(state) {
  const courses = Object.values(state.learning.courses || {});
  const results = [
    ...ROUTES.map(([id, hash, label]) => ({ kind: 'Page', label, hash, meta: id })),
    ...courses.map((course) => ({ kind: 'Course', label: course.title, hash: `#/learning/courses/${course.id}`, meta: course.goal })),
    ...state.projects.map((project) => ({ kind: 'Project', label: project.title, hash: `#/projects/${project.kind}:${project.id}`, meta: project.summary })),
    ...state.tasks.map((task) => ({
      kind: 'Task',
      label: task.title,
      hash: task.sample !== false && !task.projectKind
        ? `#/projects/research_project:${task.projectId}/tasks/${task.id}`
        : task.projectId
          ? `#/projects/${task.projectKind || 'project'}:${task.projectId}/tasks/${task.id}`
          : `#/projects/unassigned/tasks/${task.id}`,
      meta: `${task.domain} · ${task.status}`,
    })),
  ];
  return `<div class="v13-modal-backdrop" data-action="close-overlay">
    <section class="v13-command-palette" role="dialog" aria-modal="true" aria-label="Search Personal OS">
      <div class="v13-command-input">${icon('search', 19)}<input data-search-input autofocus placeholder="Search pages, courses, projects and tasks…" aria-label="Search"><button type="button" data-action="close-overlay">${icon('close', 17)}</button></div>
      <div class="v13-command-results" data-search-results>
        ${results.map((r) => `<a href="${r.hash}" class="v13-command-result" data-search-result data-label="${escapeAttr(`${r.kind} ${r.label} ${r.meta}`)}"><span>${escapeHtml(r.label)}</span><small>${r.kind} · ${escapeHtml(r.meta || '')}</small></a>`).join('')}
      </div>
      <footer><span>↵ open</span><span>Esc close</span><span>Scope: Global OS</span></footer>
    </section>
  </div>`;
}

export function renderNotificationsOverlay() {
  return `<div class="v13-modal-backdrop" data-action="close-overlay">
    <aside class="v13-side-popover" role="dialog" aria-label="Notifications">
      <header><strong>Notifications</strong><button data-action="close-overlay">${icon('close', 17)}</button></header>
      <article><span class="v13-state-dot green"></span><div><b>Literature extraction is running</b><p>Memory Research · task_lit_alpha</p></div></article>
      <article><span class="v13-state-dot yellow"></span><div><b>Course update waits for approval</b><p>3 proposed Task changes</p></div></article>
      <article><span class="v13-state-dot blue"></span><div><b>Weekly Research review completed</b><p>One finding is ready in Inbox</p></div></article>
      <footer><a href="#/activity">Open Activity + Inbox</a><a href="#/tasks">All Tasks</a></footer>
    </aside>
  </div>`;
}

export function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
}

export function escapeAttr(value) {
  return escapeHtml(value).replace(/\n/g, ' ');
}

