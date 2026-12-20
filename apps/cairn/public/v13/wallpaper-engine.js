const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ESC[char]);

async function jsonRequest(path, { method = 'GET', body, signal } = {}) {
  const response = await fetch(path, {
    method,
    cache: 'no-store',
    headers: body === undefined ? { Accept: 'application/json' } : { Accept: 'application/json', 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok || payload?.ok === false) throw new Error(payload?.error || `HTTP ${response.status}`);
  return payload;
}

/**
 * Browser wallpaper layer owned by the Desktop Shell, not by a routed page.
 * It never reads Calendar state or accepts Calendar events as input.
 */
class WallpaperEngineService {
  constructor() {
    this.started = false;
    this.status = 'idle';
    this.error = '';
    this.theme = 'p5';
    this.wallpapers = [];
    this.map = { p5: 'p5r', p3r: '3210179384' };
    this.prefs = { mode: 'theme', period: 'day', offset: 0 };
    this.current = null;
    this.pools = { p5: [], p3r: [], other: [], all: [] };
    this.dirConfigured = false;
    this.listeners = new Set();
    this.host = null;
    this.layer = null;
    this.video = null;
    this.timer = null;
    this.generation = 0;
    this.startCount = 0;
    this.instanceId = `wp_${Date.now()}_${Math.random().toString(36).slice(2)}`;
  }

  ensureHost() {
    if (this.host || typeof document === 'undefined') return;
    let host = document.getElementById('wallpaper-engine-root');
    if (!host) {
      host = document.createElement('div');
      host.id = 'wallpaper-engine-root';
      host.className = 'v13-bg wallpaper-engine-global';
      host.setAttribute('aria-hidden', 'true');
      host.innerHTML = '<video class="wallpaper-engine-video" muted loop playsinline preload="none"></video><div class="wallpaper-engine-still"></div>';
      document.body.prepend(host);
    }
    this.host = host;
    this.video = host.querySelector('video');
    this.layer = host.querySelector('.wallpaper-engine-still');
  }

  subscribe(listener) {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  emit() {
    const snapshot = this.snapshot();
    for (const listener of this.listeners) {
      try { listener(snapshot); } catch { /* picker UI must not break the global service */ }
    }
  }

  snapshot() {
    const byId = Object.fromEntries(this.wallpapers.map((item) => [item.id, item]));
    return {
      status: this.status,
      error: this.error,
      theme: this.theme,
      started: this.started,
      startCount: this.startCount,
      instanceId: this.instanceId,
      dirConfigured: this.dirConfigured,
      wallpapers: this.wallpapers,
      prefs: { ...this.prefs },
      current: this.current,
      currentMeta: this.current ? byId[this.current] || null : null,
      pools: this.pools,
      map: { ...this.map },
      browserLayerOnly: true,
    };
  }

  async start(theme = 'p5') {
    this.ensureHost();
    this.theme = theme === 'p3r' ? 'p3r' : 'p5';
    if (this.started) {
      await this.apply();
      return this.snapshot();
    }
    this.started = true;
    this.startCount += 1;
    if (!this.timer) {
      this.timer = setInterval(() => {
        if (this.prefs.mode === 'rotate' && document.visibilityState !== 'hidden') void this.refresh();
      }, 60_000);
    }
    return this.refresh();
  }

  async refresh() {
    this.status = this.wallpapers.length ? 'refreshing' : 'loading';
    this.error = '';
    this.emit();
    try {
      const data = await jsonRequest('/api/wallpapers');
      this.wallpapers = Array.isArray(data.wallpapers) ? data.wallpapers : [];
      this.map = { ...this.map, ...(data.map || {}) };
      this.prefs = { ...this.prefs, ...(data.prefs || {}) };
      this.pools = data.pools || { p5: [], p3r: [], other: [], all: this.wallpapers.map((item) => item.id) };
      this.current = this.current;
      this.dirConfigured = Boolean(data.dir_configured);
      this._serverCurrent = data.current || null;
      this.status = 'ready';
      this.apply();
    } catch (error) {
      this.status = 'unavailable';
      this.error = String(error?.message || error);
      this.clearVisual();
    }
    this.emit();
    return this.snapshot();
  }

  chooseId() {
    const theme = this.theme === 'p3r' ? 'p3r' : 'p5';
    if (this.prefs.mode === 'rotate') {
      const current = this._serverCurrent;
      if (typeof current === 'string') return current;
      if (current && typeof current === 'object') return current[theme] || current.p3r || current.p5 || '';
    }
    if (this.prefs.mode === 'random') {
      const pool = (this.pools[theme]?.length ? this.pools[theme] : this.pools.all) || [];
      if (!pool.length) return '';
      if (!this._random || this._randomTheme !== theme) {
        this._random = pool[Math.floor(Math.random() * pool.length)];
        this._randomTheme = theme;
      }
      return this._random;
    }
    return this.map[theme] || this.map.p3r || this.pools.all?.[0] || '';
  }

  clearVisual() {
    if (!this.host) return;
    this.host.classList.remove('has-wallpaper', 'has-video');
    if (this.video) {
      try { this.video.pause(); } catch { /* ignore */ }
      this.video.removeAttribute('src');
      this.video.removeAttribute('poster');
      this.video.load();
    }
    if (this.layer) this.layer.style.backgroundImage = '';
  }

  apply() {
    this.ensureHost();
    if (!this.host) return;
    this.host.dataset.theme = this.theme;
    const id = this.chooseId();
    const meta = this.wallpapers.find((item) => item.id === id) || null;
    this.current = meta?.id || id || null;
    this.clearVisual();
    if (!meta) {
      this.host.classList.remove('has-wallpaper');
      return;
    }
    const preview = meta.preview_url || meta.preview || `/api/wallpapers/${encodeURIComponent(meta.id)}/preview`;
    const video = meta.video_url || meta.video || null;
    if (this.layer) this.layer.style.backgroundImage = `url("${preview}")`;
    if (video && this.video) {
      this.video.src = video;
      this.video.poster = preview;
      this.video.preload = 'auto';
      this.host.classList.add('has-wallpaper', 'has-video');
      this.video.play().catch(() => {
        // Autoplay may be blocked. The poster remains a valid image fallback.
        this.host.classList.remove('has-video');
      });
    } else {
      this.host.classList.add('has-wallpaper');
    }
  }

  setTheme(theme) {
    this.theme = theme === 'p3r' ? 'p3r' : 'p5';
    this._random = '';
    this.apply();
    this.emit();
  }

  async setPrefs(patch) {
    try {
      const data = await jsonRequest('/api/wallpapers/prefs', { method: 'POST', body: patch });
      this.prefs = { ...this.prefs, ...(data.prefs || patch) };
      this._serverCurrent = data.current || null;
      this.status = 'ready';
      this.error = '';
      this.apply();
    } catch (error) {
      this.status = 'degraded';
      this.error = String(error?.message || error);
      this.emit();
      throw error;
    }
    this.emit();
    return this.snapshot();
  }

  async select(id) {
    try {
      const data = await jsonRequest(`/api/wallpapers/${encodeURIComponent(id)}/use`, { method: 'POST', body: { theme: this.theme } });
      this.map[this.theme] = data.id || id;
      if (this.prefs.mode !== 'theme') this.prefs.mode = 'theme';
      this.status = 'ready';
      this.error = '';
      this.apply();
    } catch (error) {
      this.status = 'degraded';
      this.error = String(error?.message || error);
      this.emit();
      throw error;
    }
    this.emit();
    return this.snapshot();
  }

  async shuffle() {
    try {
      const data = await jsonRequest('/api/wallpapers/shuffle', { method: 'POST', body: {} });
      this.prefs = { ...this.prefs, ...(data.prefs || {}) };
      this._serverCurrent = data.current || null;
      this.status = 'ready';
      this.error = '';
      this.apply();
    } catch (error) {
      this.status = 'degraded';
      this.error = String(error?.message || error);
      this.emit();
      throw error;
    }
    this.emit();
    return this.snapshot();
  }
}

export const wallpaperEngine = new WallpaperEngineService();

export function renderWallpaperPreferences(snapshot = wallpaperEngine.snapshot()) {
  const items = snapshot.wallpapers || [];
  const mode = snapshot.prefs?.mode || 'theme';
  const period = snapshot.prefs?.period || 'day';
  return `<section class="unified-wallpaper-settings" data-source="wallpaper-engine">
    <div class="unified-wallpaper-head"><div><p class="v13-eyebrow">DESKTOP GLOBAL SERVICE</p><h2>Wallpaper Engine</h2><p>Cairn browser wallpaper layer · independent from Calendar and routed pages.</p></div><span class="v13-badge ${snapshot.status === 'ready' ? 'badge-green' : 'badge-yellow'}">${esc(String(snapshot.status || 'idle').toUpperCase())}</span></div>
    ${snapshot.error ? `<div class="unified-source-warning">${esc(snapshot.error)}</div>` : ''}
    <div class="unified-wallpaper-mode"><label>Mode <select data-wallpaper-pref="mode"><option value="theme" ${mode === 'theme' ? 'selected' : ''}>Theme</option><option value="rotate" ${mode === 'rotate' ? 'selected' : ''}>Rotate</option><option value="random" ${mode === 'random' ? 'selected' : ''}>Random</option></select></label><label>Period <select data-wallpaper-pref="period" ${mode === 'rotate' ? '' : 'disabled'}><option value="open" ${period === 'open' ? 'selected' : ''}>Each open</option><option value="hour" ${period === 'hour' ? 'selected' : ''}>Hour</option><option value="day" ${period === 'day' ? 'selected' : ''}>Day</option></select></label><button class="v13-btn v13-btn--soft" data-wallpaper-action="shuffle" ${mode === 'rotate' ? '' : 'disabled'}>Shuffle now</button><button class="v13-btn v13-btn--soft" data-wallpaper-action="refresh">Refresh</button></div>
    <p class="v13-help">Configured local directory: <b>${snapshot.dirConfigured ? 'yes' : 'no'}</b>. Preferences are owned by the existing local Wallpaper API, not Calendar.</p>
    <div class="unified-wallpaper-grid">${items.length ? items.map((item) => {
      const selected = item.id === snapshot.current && item.id === snapshot.map?.[snapshot.theme];
      return `<article class="unified-wallpaper-card ${selected ? 'is-selected' : ''}"><div class="unified-wallpaper-thumb" style="background-image:url('${esc(item.preview_url || `/api/wallpapers/${encodeURIComponent(item.id)}/preview`)}')"><span>${item.has_video ? 'VIDEO' : 'IMAGE'}</span></div><div><h3>${esc(item.name || item.id)}</h3><p>${esc(item.style || 'unclassified')} · ${esc(item.id)}</p><button class="v13-btn ${selected ? 'v13-btn--primary' : 'v13-btn--soft'}" data-wallpaper-use="${esc(item.id)}">${selected ? 'Selected' : 'Use wallpaper'}</button></div></article>`;
    }).join('') : '<div class="v13-empty-state"><h3>No wallpaper resources</h3><p>The local directory is not configured or the isolated environment has no media. No sample wallpaper is invented.</p></div>'}</div>
  </section>`;
}
