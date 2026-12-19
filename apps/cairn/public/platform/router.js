import { decodeRoute, encodeRoute } from './route-codec.js';

export class WorkspaceRouter {
  #win;
  #store;
  #lastHash = '';
  #bound = false;
  #onHashChange;

  constructor({ win = globalThis.window, store } = {}) {
    if (!store) throw new TypeError('WorkspaceRouter requires a WorkspaceContextStore');
    this.#win = win;
    this.#store = store;
    this.#onHashChange = () => this.#restoreFromLocation();
  }

  start() {
    if (!this.#win?.location) return this.#store.getSnapshot();
    if (!this.#bound) {
      this.#win.addEventListener?.('hashchange', this.#onHashChange);
      this.#win.addEventListener?.('popstate', this.#onHashChange);
      this.#bound = true;
    }
    return this.#restoreFromLocation({ replaceInitial: true });
  }

  dispose() {
    if (!this.#bound) return;
    this.#win.removeEventListener?.('hashchange', this.#onHashChange);
    this.#win.removeEventListener?.('popstate', this.#onHashChange);
    this.#bound = false;
  }

  navigate(patch = {}, { replace = false } = {}) {
    const next = this.#store.navigate(patch);
    this.#write(encodeRoute(next), { replace });
    return next;
  }

  replace(context = {}) {
    const next = this.#store.replace(context);
    this.#write(encodeRoute(next), { replace: true });
    return next;
  }

  #restoreFromLocation({ replaceInitial = false } = {}) {
    const hash = String(this.#win?.location?.hash || '');
    const decoded = decodeRoute(hash || '#/projects');
    const next = this.#store.replace(decoded.context);
    const canonical = encodeRoute(next);
    if (decoded.migrated || replaceInitial) {
      this.#lastHash = hash;
      this.#write(canonical, { replace: true });
    } else {
      this.#lastHash = canonical;
    }
    return next;
  }

  #write(hash, { replace }) {
    if (!this.#win?.history || hash === this.#lastHash) return;
    try {
      if (replace) this.#win.history.replaceState(null, '', hash);
      else this.#win.history.pushState(null, '', hash);
      this.#lastHash = hash;
    } catch {
      // Sandboxed/webview contexts can forbid history writes; store state stays valid.
      try { this.#win.location.hash = hash.replace(/^#/, ''); } catch { /* no-op */ }
    }
  }
}

export function createRouter(options) {
  return new WorkspaceRouter(options);
}
