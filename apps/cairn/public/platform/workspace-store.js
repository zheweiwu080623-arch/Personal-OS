import {
  mergeWorkspaceContext,
  normalizeWorkspaceContext,
  publicContext,
} from './context.js';

/**
 * Focus/navigation state only. Business records are read from repositories
 * and are never stored here.
 */
export class WorkspaceContextStore {
  #snapshot;
  #listeners = new Set();
  #now;

  constructor(initial = {}, { now = () => new Date() } = {}) {
    this.#now = now;
    this.#snapshot = normalizeWorkspaceContext(initial, { now });
  }

  getSnapshot() {
    return publicContext(this.#snapshot);
  }

  subscribe(listener) {
    if (typeof listener !== 'function') throw new TypeError('listener must be a function');
    this.#listeners.add(listener);
    return () => this.#listeners.delete(listener);
  }

  replace(next = {}) {
    this.#snapshot = normalizeWorkspaceContext(next, { now: this.#now });
    this.#emit();
    return this.getSnapshot();
  }

  update(patch = {}) {
    this.#snapshot = mergeWorkspaceContext(this.#snapshot, patch, { now: this.#now });
    this.#emit();
    return this.getSnapshot();
  }

  navigate(patch = {}) {
    const returnTo = patch.return_to ?? this.#snapshot.return_to;
    return this.update({ ...patch, return_to: returnTo });
  }

  setDomain(domain) {
    // Changing a view/filter domain never clears ProjectRef, TaskRef or RunRef.
    return this.update({ domain: domain ? String(domain) : null });
  }

  setFilters(filters = {}) {
    return this.update({ filters: { ...filters } });
  }

  selectProject(project) {
    return this.navigate({
      project_ref: project || null,
      task_ref: null,
      workflow_run_ref: null,
      artifact_ref: null,
      side_panel: { selected_run_ref: null },
      view: project ? 'projects' : 'projects',
    });
  }

  selectTask(task) {
    return this.navigate({
      task_ref: task || null,
      workflow_run_ref: null,
      artifact_ref: null,
      side_panel: { selected_run_ref: null },
      view: task ? 'task-workbench' : 'tasks',
    });
  }

  selectRun(run) {
    // Selecting an optional execution context never replaces TaskRef.
    return this.update({
      workflow_run_ref: run || null,
      side_panel: {
        type: 'workflow',
        selected_run_ref: run || null,
      },
    });
  }

  selectArtifact(artifact) {
    return this.update({
      artifact_ref: artifact || null,
      side_panel: { type: artifact ? 'artifact' : 'none' },
    });
  }

  #emit() {
    const snapshot = this.getSnapshot();
    for (const listener of [...this.#listeners]) {
      try {
        listener(snapshot);
      } catch {
        // A broken presentation subscriber must not corrupt navigation state.
      }
    }
  }
}
