import { badge, button, element, replaceMessage } from './dom.js';

function labelled(doc, labelText, control) {
  const label = element(doc, 'label', { className: 'wb-field' });
  label.append(element(doc, 'span', { text: labelText }), control);
  return label;
}

function defaultId() {
  return globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export class TaskListPane {
  constructor({
    document: doc,
    onSelect,
    onFilter,
    onCreate,
    idFactory = defaultId,
  }) {
    this.doc = doc;
    this.onSelect = onSelect;
    this.onFilter = onFilter;
    this.onCreate = onCreate;
    this.idFactory = idFactory;
    this.projects = [];
    this.items = [];
    this.selectedTaskId = null;
    this.element = element(doc, 'aside', {
      className: 'wb-task-list-pane',
      attrs: { 'aria-label': 'Formal Task list' },
    });
    this.#build();
  }

  #build() {
    const doc = this.doc;
    const header = element(doc, 'div', { className: 'wb-pane-header' });
    header.append(
      element(doc, 'h2', { text: 'Tasks' }),
      button(doc, 'New Task', () => this.#toggleCreate(), {
        className: 'wb-button--primary',
        dataset: { action: 'open-create-task' },
      }),
    );
    this.createForm = element(doc, 'form', {
      className: 'wb-create-form',
      attrs: { 'aria-label': 'Create formal Task intent' },
    });
    this.createForm.hidden = true;
    this.titleInput = element(doc, 'input', {
      attrs: { name: 'title', required: true, maxlength: 240, placeholder: 'What needs to be done?' },
    });
    this.typeSelect = element(doc, 'select', { attrs: { name: 'task_type' } });
    for (const [value, label] of [['research', 'Research'], ['learning', 'Learning'], ['schedule', 'Schedule']]) {
      const option = element(doc, 'option', { text: label });
      option.value = value;
      this.typeSelect.append(option);
    }
    this.projectSelect = element(doc, 'select', { attrs: { name: 'project_ref' } });
    this.objectiveInput = element(doc, 'textarea', {
      attrs: { name: 'objective', rows: 3, required: true, maxlength: 4000, placeholder: 'Objective' },
    });
    this.criteriaInput = element(doc, 'textarea', {
      attrs: { name: 'acceptance_criteria', rows: 2, placeholder: 'Acceptance criteria, one per line' },
    });
    this.createStatus = element(doc, 'div', { className: 'wb-inline-status', attrs: { 'aria-live': 'polite' } });
    const actions = element(doc, 'div', { className: 'wb-form-actions' });
    actions.append(
      button(doc, 'Submit Task', null, {
        type: 'submit',
        className: 'wb-button--primary',
      }),
      button(doc, 'Cancel', () => this.#toggleCreate(false)),
    );
    this.createForm.append(
      labelled(doc, 'Title', this.titleInput),
      labelled(doc, 'Domain', this.typeSelect),
      labelled(doc, 'Project', this.projectSelect),
      labelled(doc, 'Objective', this.objectiveInput),
      labelled(doc, 'Acceptance criteria', this.criteriaInput),
      actions,
      this.createStatus,
    );
    this.createForm.addEventListener('submit', (event) => {
      event.preventDefault();
      this.#submitCreate();
    });
    this.search = element(doc, 'input', {
      attrs: { type: 'search', placeholder: 'Search Tasks', 'aria-label': 'Search Tasks' },
    });
    this.statusSelect = element(doc, 'select', { attrs: { 'aria-label': 'Filter Task status' } });
    for (const [value, label] of [
      ['', 'All statuses'], ['planned', 'Planned'], ['ready', 'Ready'],
      ['in_progress', 'In progress'], ['blocked', 'Blocked'],
      ['waiting_review', 'Waiting review'], ['done', 'Done'], ['cancelled', 'Cancelled'],
    ]) {
      const option = element(doc, 'option', { text: label });
      option.value = value;
      this.statusSelect.append(option);
    }
    this.domainSelect = element(doc, 'select', { attrs: { 'aria-label': 'Filter Task domain' } });
    for (const [value, label] of [['', 'All domains'], ['research', 'Research'], ['learning', 'Learning'], ['schedule', 'Schedule']]) {
      const option = element(doc, 'option', { text: label });
      option.value = value;
      this.domainSelect.append(option);
    }
    this.sortSelect = element(doc, 'select', { attrs: { 'aria-label': 'Sort Tasks' } });
    for (const [value, label] of [
      ['updated_desc', 'Recently updated'], ['due_asc', 'Due date'],
      ['priority_desc', 'Priority'], ['title_asc', 'Title'],
    ]) {
      const option = element(doc, 'option', { text: label });
      option.value = value;
      this.sortSelect.append(option);
    }
    this.search.addEventListener('input', () => this.onFilter?.({ query: this.search.value }));
    this.statusSelect.addEventListener('change', () => this.onFilter?.({
      task_status: this.statusSelect.value ? [this.statusSelect.value] : [],
    }));
    this.domainSelect.addEventListener('change', () => this.onFilter?.({
      domain: this.domainSelect.value ? [this.domainSelect.value] : [],
    }));
    this.sortSelect.addEventListener('change', () => this.onFilter?.({ sort: this.sortSelect.value }));
    const filters = element(doc, 'div', { className: 'wb-list-filters' });
    filters.append(this.search, this.statusSelect, this.domainSelect, this.sortSelect);
    this.summary = element(doc, 'p', { className: 'wb-list-summary', attrs: { 'aria-live': 'polite' } });
    this.list = element(doc, 'div', { className: 'wb-task-list', attrs: { role: 'list' } });
    this.element.append(header, this.createForm, filters, this.summary, this.list);
  }

  #toggleCreate(force) {
    this.createForm.hidden = force === undefined ? !this.createForm.hidden : !force;
    if (!this.createForm.hidden) this.titleInput.focus?.();
  }

  async #submitCreate() {
    const project = this.projects[Number(this.projectSelect.value)];
    const type = this.typeSelect.value;
    const title = this.titleInput.value.trim();
    const objective = this.objectiveInput.value.trim();
    if (!title || !objective) {
      replaceMessage(this.doc, this.createStatus, 'Title and objective are required.', 'error');
      return;
    }
    const projectNote = project && (
      (type === 'learning' && project.ref.kind !== 'learning_project')
      || (type === 'research' && project.ref.kind !== 'research_project')
    ) ? ' The selected Project has a different domain; the owner will validate it.' : '';
    const intent = {
      schema: 'personal-os.task-intent.v1',
      task_type: type,
      source: 'user',
      objective,
      context_refs: project ? [project.ref] : [],
      constraints: [],
      idempotency_key: `workspace-${this.idFactory()}`,
      payload: {
        title,
        task_kind: type,
        ...(project ? { project_id: project.ref.id } : {}),
        acceptance_criteria: this.criteriaInput.value.split(/\r?\n/).map((line) => line.trim()).filter(Boolean),
      },
    };
    replaceMessage(this.doc, this.createStatus, 'Submitting Task intent to the owner…');
    try {
      const result = await this.onCreate(intent);
      replaceMessage(
        this.doc,
        this.createStatus,
        `Queued intent ${result.intent_id}. It will enter the formal Task list only after owner validation.${projectNote}`,
        'success',
      );
      this.titleInput.value = '';
      this.objectiveInput.value = '';
      this.criteriaInput.value = '';
    } catch (error) {
      replaceMessage(this.doc, this.createStatus, error?.message || 'Task intent was not accepted.', 'error');
    }
  }

  update({
    items = [],
    total = items.length,
    projects = this.projects,
    selectedTaskId = null,
    loading = false,
    message = '',
  } = {}) {
    const doc = this.doc;
    this.items = items;
    this.projects = projects;
    this.selectedTaskId = selectedTaskId;
    this.projectSelect.replaceChildren(element(doc, 'option', { text: 'No Project' }));
    this.projectSelect.firstChild.value = '';
    projects.forEach((project, index) => {
      const option = element(doc, 'option', { text: `${project.title} · ${project.ref.kind}` });
      option.value = String(index);
      this.projectSelect.append(option);
    });
    this.summary.textContent = loading
      ? 'Loading formal Tasks…'
      : `${items.length} shown of ${total} formal Tasks`;
    if (message) {
      replaceMessage(doc, this.list, message, 'neutral');
      return;
    }
    if (!items.length) {
      replaceMessage(doc, this.list, 'No formal Task matches these filters.', 'empty');
      return;
    }
    this.list.replaceChildren();
    for (const task of items) {
      const row = element(doc, 'article', {
        className: `wb-task-row${task.task_id === selectedTaskId ? ' is-selected' : ''}`,
        attrs: { role: 'listitem', tabindex: '0' },
        dataset: { taskId: task.task_id, status: task.task_status },
      });
      const title = element(doc, 'button', {
        className: 'wb-task-row__title',
        text: task.title,
        type: 'button',
      });
      title.addEventListener('click', () => this.onSelect?.(task));
      row.addEventListener('keydown', (event) => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          this.onSelect?.(task);
        }
      });
      const meta = element(doc, 'div', { className: 'wb-task-row__meta' });
      meta.append(badge(doc, task.task_status), badge(doc, task.priority, 'priority'));
      if (task.due_at) meta.append(element(doc, 'span', { text: `Due ${task.due_at.slice(0, 10)}` }));
      row.append(title, meta);
      this.list.append(row);
    }
  }
}
