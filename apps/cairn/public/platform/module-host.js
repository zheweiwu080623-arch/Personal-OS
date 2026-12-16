function invokeSafely(callback, onError, detail) {
  if (typeof callback !== 'function') return undefined;
  try {
    const value = callback();
    if (value && typeof value.then === 'function') {
      return Promise.resolve(value).catch((error) => onError(error, detail));
    }
    return value;
  } catch (error) {
    onError(error, detail);
    return undefined;
  }
}

/**
 * One owner for module roots, AbortControllers and registered cleanup. A
 * duplicate key is unmounted before a new instance is created.
 */
export class ModuleHost {
  #container;
  #doc;
  #onError;
  #instances = new Map();

  constructor({
    container,
    document: doc = container?.ownerDocument || globalThis.document,
    onError = () => {},
  } = {}) {
    if (!container) throw new TypeError('ModuleHost requires a container');
    this.#container = container;
    this.#doc = doc;
    this.#onError = typeof onError === 'function' ? onError : () => {};
  }

  get size() {
    return this.#instances.size;
  }

  has(key) {
    return this.#instances.has(String(key));
  }

  async mount(key, module, mountContext = {}) {
    const id = String(key);
    await this.unmount(id);
    const controller = new AbortController();
    const root = this.#doc.createElement('div');
    if (root.dataset) root.dataset.moduleKey = id;
    if (typeof root.setAttribute === 'function') {
      root.setAttribute('data-module-key', id);
    }
    this.#container.append(root);
    const instance = {
      id,
      controller,
      root,
      handle: {},
      cleanups: [],
      disposed: false,
    };
    const registerCleanup = (cleanup) => {
      if (typeof cleanup !== 'function') return;
      if (instance.disposed) {
        invokeSafely(cleanup, this.#onError, { key: id, phase: 'late-cleanup' });
        return;
      }
      instance.cleanups.push(cleanup);
    };
    this.#instances.set(id, instance);
    const context = {
      ...mountContext,
      key: id,
      root,
      document: this.#doc,
      signal: controller.signal,
      registerCleanup,
      host: this,
    };
    const mount = typeof module === 'function' ? module : module?.mount;
    if (typeof mount !== 'function') {
      await this.#dispose(instance, { unregister: true });
      throw new TypeError(`Module ${id} does not export mount()`);
    }
    try {
      const handle = await mount(context);
      if (instance.disposed) {
        await invokeSafely(() => handle?.unmount?.(), this.#onError, { key: id, phase: 'late-unmount' });
        return null;
      }
      instance.handle = handle && typeof handle === 'object' ? handle : {};
    } catch (error) {
      await this.#dispose(instance, { unregister: true });
      throw error;
    }
    const host = this;
    return {
      get active() {
        return !instance.disposed && host.#instances.get(id) === instance;
      },
      refresh: (...args) => this.#call(id, instance, 'refresh', args),
      focus: (...args) => this.#call(id, instance, 'focus', args),
      activate: (...args) => this.#call(id, instance, 'activate', args),
      deactivate: (...args) => this.#call(id, instance, 'deactivate', args),
      unmount: () => this.unmount(id, instance),
    };
  }

  #call(key, instance, method, args) {
    if (instance.disposed || this.#instances.get(key) !== instance) return undefined;
    const callback = instance.handle?.[method];
    if (typeof callback !== 'function') return undefined;
    try {
      const value = callback.apply(instance.handle, args);
      if (value && typeof value.then === 'function') {
        return Promise.resolve(value).catch((error) => this.#onError(error, { key, phase: method }));
      }
      return value;
    } catch (error) {
      this.#onError(error, { key, phase: method });
      return undefined;
    }
  }

  async unmount(key, expected = null) {
    const id = String(key);
    const instance = this.#instances.get(id);
    if (!instance || (expected && instance !== expected)) return false;
    this.#instances.delete(id);
    await this.#dispose(instance, { unregister: false });
    return true;
  }

  async dispose() {
    const instances = [...this.#instances.values()];
    this.#instances.clear();
    for (const instance of instances) await this.#dispose(instance, { unregister: false });
  }

  async #dispose(instance, { unregister }) {
    if (instance.disposed) return;
    instance.disposed = true;
    if (unregister && this.#instances.get(instance.id) === instance) {
      this.#instances.delete(instance.id);
    }
    invokeSafely(() => instance.controller.abort(), this.#onError, {
      key: instance.id,
      phase: 'abort',
    });
    await invokeSafely(() => instance.handle?.unmount?.(), this.#onError, {
      key: instance.id,
      phase: 'unmount',
    });
    for (const cleanup of instance.cleanups.reverse()) {
      await invokeSafely(cleanup, this.#onError, {
        key: instance.id,
        phase: 'cleanup',
      });
    }
    instance.cleanups.length = 0;
    await invokeSafely(() => instance.root.remove?.(), this.#onError, {
      key: instance.id,
      phase: 'remove-root',
    });
  }
}
