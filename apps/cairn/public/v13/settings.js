import { renderWallpaperPreferences, wallpaperEngine } from './wallpaper-engine.js';

const PAGE_ALIASES = {
  hub: '#/today',
  home: '#/today',
  today: '#/today',
  calendar: '#/calendar',
  projects: '#/projects',
  inbox: '#/activity',
  activity: '#/activity',
  settings: '#/settings',
};

export function settingsApiFactory(onMessage = () => {}) {
  return async function api(method, path, body) {
    const options = {
      method,
      cache: 'no-store',
      headers: body === undefined ? { Accept: 'application/json' } : { Accept: 'application/json', 'Content-Type': 'application/json' },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    };
    const response = await fetch(path, options);
    const payload = await response.json().catch(() => ({}));
    if (!response.ok || payload?.ok === false) {
      const error = new Error(payload?.error || `HTTP ${response.status}`);
      error.payload = payload;
      throw error;
    }
    return payload;
  };
}

export async function mountClassicSettings(host, { onMessage, navigate }) {
  const api = settingsApiFactory(onMessage);
  const module = await import('../modules/settings/panel.js');
  await module.mount(host, {
    api,
    toast: (message, tone = '') => onMessage(String(message), tone),
    nav: (target) => {
      const route = PAGE_ALIASES[target] || `#/${String(target || 'today').replace(/^#?\/?/, '')}`;
      navigate(route);
    },
    mountWallpaper: (target) => {
      target.innerHTML = renderWallpaperPreferences(wallpaperEngine.snapshot());
    },
    applyLayout: async () => {},
    initialTab: 'sources',
  });
}

export function renderSettingsPage(wallpaperSnapshot) {
  return `<div class="v13-page unified-settings-page" data-page="settings">
    <header class="v13-page-header"><div><p class="v13-eyebrow">CORNER CONTROL SURFACE</p><h1>Settings</h1><p class="v13-page-subtitle">Existing Cairn preferences, sources, modules, health, backups and local directories inside the unified Shell.</p></div><div class="v13-page-actions"><span class="v13-badge badge-blue">OWNER APIs</span><a class="v13-btn v13-btn--soft" href="#/onboarding">Reopen onboarding</a></div></header>
    <section class="v13-panel unified-settings-wallpaper">${renderWallpaperPreferences(wallpaperSnapshot)}</section>
    <section class="v13-panel unified-settings-classic"><div class="unified-classic-host" id="unified-classic-settings-host"><div class="v13-empty-inline">Loading existing Settings module…</div></div></section>
  </div>`;
}
