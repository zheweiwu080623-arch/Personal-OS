export class WorkspaceEventBus {
  #listeners = new Map();

  on(type, listener) {
    if (typeof listener !== 'function') throw new TypeError('listener must be a function');
    const name = String(type || '');
    const set = this.#listeners.get(name) || new Set();
    set.add(listener);
    this.#listeners.set(name, set);
    return () => {
      set.delete(listener);
      if (!set.size) this.#listeners.delete(name);
    };
  }

  emit(type, payload) {
    const name = String(type || '');
    for (const listener of [...(this.#listeners.get(name) || [])]) {
      try { listener(payload); } catch { /* isolate subscribers */ }
    }
  }

  clear() {
    this.#listeners.clear();
  }
}
