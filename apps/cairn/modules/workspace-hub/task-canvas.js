import {
  badge,
  button,
  element,
  formatTime,
  replaceMessage,
  section,
} from './dom.js';

const COMMANDS = Object.freeze({
  planned: [['mark_ready', 'Mark ready'], ['cancel', 'Cancel']],
  ready: [['start', 'Start'], ['cancel', 'Cancel']],
  in_progress: [['block', 'Block'], ['request_review', 'Request review'], ['cancel', 'Cancel']],
  blocked: [['unblock', 'Unblock'], ['cancel', 'Cancel']],
  waiting_review: [['complete', 'Complete'], ['cancel', 'Cancel']],
  done: [],
  cancelled: [],
});

function list(doc, items, render, emptyText) {
  if (!Array.isArray(items) || !items.length) {
    return element(doc, 'p', { className: 'wb-empty-inline', text: emptyText });
  }
  const root = element(doc, 'ul', { className: 'wb-detail-list' });
  for (const item of items) {
    const row = element(doc, 'li');
    const rendered = render(item);
    if (rendered instanceof Object && typeof rendered.nodeType === 'number') row.append(rendered);
    else row.textContent = String(rendered);
    root.append(row);
  }
  return root;
}

export class TaskCanvas {
  constructor({ document: doc, onCommand } = {}) {
    this.doc = doc;
    this.onCommand = onCommand;
    this.element = element(doc, 'section', {
      className: 'wb-task-canvas',
      attrs: { 'aria-label': 'Selected Task canvas' },
    });
    this.update({ task: null, workspace: null });
  }

  async #command(task, workspace, command, control) {
    control.disabled = true;
    replaceMessage(this.doc, this.commandStatus, `Queueing ${command.replaceAll('_', ' ')}…`);
    try {
      const result = await this.onCommand?.(task, workspace, command);
      replaceMessage(
        this.doc,
        this.commandStatus,
        `Command ${result?.command_id || ''} is queued. The owner will apply it with revision checks.`,
        'success',
      );
    } catch (error) {
      replaceMessage(this.doc, this.commandStatus, error?.message || 'Command was not queued.', 'error');
    } finally {
      control.disabled = false;
    }
  }

  update({ task = null, workspace = null, domainContent = null } = {}) {
    const doc = this.doc;
    this.task = task;
    this.workspace = workspace;
    this.element.replaceChildren();
    if (!task) {
      const empty = element(doc, 'div', { className: 'wb-canvas-empty' });
      empty.append(
        element(doc, 'p', { className: 'wb-eyebrow', text: 'Task Canvas' }),
        element(doc, 'h2', { text: 'Select a formal Task' }),
        element(doc, 'p', {
          text: 'Choose a Task from the list. Intents and proposals stay in Inbox until approved and entered as Tasks.',
        }),
      );
      this.element.append(empty);
      return;
    }
    const header = element(doc, 'header', { className: 'wb-canvas-header' });
    header.append(
      element(doc, 'p', { className: 'wb-eyebrow', text: `${task.domain} · ${task.task_kind}` }),
      element(doc, 'h2', { text: task.title }),
    );
    const axes = element(doc, 'div', { className: 'wb-status-axes', attrs: { 'aria-label': 'Independent Task status axes' } });
    axes.append(
      badge(doc, task.task_status, 'task'),
      badge(doc, task.verification_status || 'unverified', 'verification'),
      badge(doc, `acceptance: ${task.acceptance_status || 'pending'}`, 'acceptance'),
      badge(doc, task.priority, 'priority'),
    );
    header.append(axes);
    this.commandStatus = element(doc, 'div', {
      className: 'wb-command-status',
      attrs: { 'aria-live': 'polite' },
    });
    const actions = element(doc, 'div', { className: 'wb-command-bar' });
    for (const [command, label] of COMMANDS[task.task_status] || []) {
      const control = button(doc, label, () => this.#command(task, workspace, command, control), {
        className: command === 'cancel' ? 'wb-button--quiet' : 'wb-button--primary',
        dataset: { command },
      });
      actions.append(control);
    }
    this.element.append(header, actions, this.commandStatus);

    const objective = section(doc, 'Objective');
    objective.append(element(doc, 'p', { text: task.objective || 'No objective recorded.' }));
    this.element.append(objective);

    const inputs = section(doc, 'Input');
    const sourceId = task.source_ref?.source_id || 'No source reference recorded.';
    inputs.append(element(doc, 'p', { text: sourceId }));
    if (task.source_ref?.raw_excerpt) {
      inputs.append(element(doc, 'blockquote', { text: task.source_ref.raw_excerpt }));
    }
    this.element.append(inputs);

    const domain = section(doc, 'Domain content');
    if (domainContent && typeof domainContent === 'object' && typeof domainContent.nodeType === 'number') {
      domain.append(domainContent);
    } else if (typeof domainContent === 'string' && domainContent) {
      domain.append(element(doc, 'p', { text: domainContent }));
    } else {
      const payload = workspace?.domain_payload;
      domain.append(element(doc, 'p', {
        text: payload?.boundary === 'unavailable'
          ? 'Domain content is unavailable because this Task has no provable Project reference.'
          : `${task.domain} content is available through the owner; no adapter-specific content is loaded in this view.`,
      }));
    }
    this.element.append(domain);

    const acceptance = section(doc, 'Acceptance criteria');
    const criteria = task.acceptance_criteria || [];
    acceptance.append(criteria.length
      ? list(doc, criteria, (item) => item, '')
      : element(doc, 'p', { className: 'wb-empty-inline', text: 'No acceptance criteria recorded.' }));
    acceptance.append(element(doc, 'p', {
      className: 'wb-help',
      text: 'Verification and acceptance are separate. A successful Run or verified receipt does not mark the Task accepted.',
    }));
    this.element.append(acceptance);

    const artifacts = section(doc, 'Artifacts');
    artifacts.append(list(doc, workspace?.artifacts || [], (artifact) => {
      const row = element(doc, 'span');
      row.append(element(doc, 'strong', { text: artifact.label || artifact.id }));
      row.append(` · ${artifact.source || 'owner reference'}`);
      return row;
    }, 'No Artifact is linked to this Task.'));
    this.element.append(artifacts);

    const evidence = section(doc, 'Evidence references');
    evidence.append(list(doc, task.evidence_refs || [], (ref) => (
      typeof ref === 'string' ? ref : `${ref.kind || 'evidence'}:${ref.id || ref.ref || 'reference'}`
    ), 'No Evidence reference is linked to this Task.'));
    this.element.append(evidence);

    const activity = section(doc, 'Activity');
    activity.append(list(doc, workspace?.activity || [], (event) => {
      const row = element(doc, 'span');
      row.append(
        element(doc, 'strong', { text: event.kind || 'event' }),
        ` · ${event.actor || 'unknown'} · ${formatTime(event.at)}`,
      );
      return row;
    }, 'No activity is recorded for this Task.'));
    this.element.append(activity);
  }
}
