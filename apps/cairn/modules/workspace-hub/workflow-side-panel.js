import { badge, button, element, formatTime, replaceMessage } from './dom.js';

export class WorkflowSidePanel {
  constructor({
    document: doc,
    onRunSelect,
    onReview,
    onAcceptReceipt,
    onRetryRun,
    canRetryRun,
  } = {}) {
    this.doc = doc;
    this.onRunSelect = onRunSelect;
    this.onReview = onReview;
    this.onAcceptReceipt = onAcceptReceipt;
    this.onRetryRun = onRetryRun;
    this.canRetryRun = canRetryRun;
    this.selectedRunId = null;
    this.last = { task: null, workspace: null };
    this.element = element(doc, 'aside', {
      className: 'wb-workflow-side-panel',
      attrs: { 'aria-label': 'Task-scoped workflow' },
    });
    this.update({ task: null, workspace: null });
  }

  #exactRuns(task, workspace) {
    return (workspace?.workflow_runs || []).filter((run) => (
      run.task_ref?.kind === 'task' && run.task_ref?.id === task.task_id
    ));
  }

  #exactReceipts(task, workspace) {
    return (workspace?.receipts || []).filter((receipt) => receipt.task_id === task.task_id);
  }

  update({ task = null, workspace = null } = {}) {
    const doc = this.doc;
    this.last = { task, workspace };
    this.element.replaceChildren();
    const header = element(doc, 'div', { className: 'wb-pane-header' });
    header.append(
      element(doc, 'h2', { text: 'Workflow' }),
      element(doc, 'span', { className: 'wb-help', text: 'Exact TaskRef only' }),
    );
    this.element.append(header);
    this.status = element(doc, 'div', {
      className: 'wb-panel-status',
      attrs: { 'aria-live': 'polite' },
    });
    if (!task) {
      this.element.append(element(doc, 'p', {
        className: 'wb-empty-inline',
        text: 'Select a Task to see its execution context.',
      }));
      return;
    }
    const runs = this.#exactRuns(task, workspace);
    if (!runs.some((run) => run.run_id === this.selectedRunId)) {
      this.selectedRunId = null;
    }
    if (!runs.length) {
      const empty = element(doc, 'div', { className: 'wb-workflow-empty' });
      empty.append(
        element(doc, 'h3', { text: 'No Run linked to this Task yet' }),
        element(doc, 'p', {
          text: 'Task status is independent of workflow execution. No percentage is inferred from Project checks, Runs or failed experiments.',
        }),
      );
      this.element.append(empty, this.status);
      return;
    }
    const runList = element(doc, 'div', { className: 'wb-run-list' });
    for (const run of runs) {
      const row = element(doc, 'button', {
        className: `wb-run-row${run.run_id === this.selectedRunId ? ' is-selected' : ''}`,
        type: 'button',
        dataset: { runId: run.run_id, status: run.run_status },
      });
      row.append(
        element(doc, 'strong', { text: run.run_type || run.task_type || 'Workflow Run' }),
        element(doc, 'span', { text: run.run_id }),
        badge(doc, run.run_status, 'run'),
      );
      row.addEventListener('click', () => {
        this.selectedRunId = run.run_id;
        this.onRunSelect?.(run);
        this.update(this.last);
      });
      runList.append(row);
    }
    this.element.append(runList);
    const selected = runs.find((run) => run.run_id === this.selectedRunId) || runs[0];
    this.selectedRunId = selected.run_id;
    this.element.append(this.#runDetail(selected));

    const receipts = this.#exactReceipts(task, workspace);
    const receiptSection = element(doc, 'section', { className: 'wb-side-section' });
    receiptSection.append(element(doc, 'h3', { text: 'Receipts' }));
    if (!receipts.length) {
      receiptSection.append(element(doc, 'p', {
        className: 'wb-empty-inline',
        text: 'No receipt is linked to this Task.',
      }));
    } else {
      for (const receipt of receipts) {
        const card = element(doc, 'article', {
          className: 'wb-receipt',
          dataset: { receiptId: receipt.receipt_id, acceptance: receipt.acceptance_status },
        });
        card.append(
          element(doc, 'strong', { text: receipt.receipt_id }),
          element(doc, 'p', { text: `${receipt.execution_status} · verification ${receipt.verification_status}` }),
        );
        const controls = element(doc, 'div', { className: 'wb-inline-actions' });
        controls.append(badge(doc, `acceptance: ${receipt.acceptance_status}`, 'acceptance'));
        if (receipt.acceptance_status === 'pending' && receipt.execution_status === 'Succeeded'
          && receipt.verification_status === 'verified' && !receipt.stale) {
          const accept = button(doc, 'Accept receipt', async () => {
            accept.disabled = true;
            try {
              const result = await this.onAcceptReceipt?.(task, receipt);
              replaceMessage(
                doc,
                this.status,
                result?.status === 'accepted'
                  ? 'Receipt is accepted. Task acceptance remains independent.'
                  : `Receipt acceptance ${result?.status || 'queued'} for explicit owner processing.`,
                'success',
              );
            } catch (error) {
              replaceMessage(doc, this.status, error?.message || 'Receipt acceptance was not queued.', 'error');
              accept.disabled = false;
            }
          }, { className: 'wb-button--primary', dataset: { action: 'accept-receipt' } });
          controls.append(accept);
        }
        card.append(controls);
        receiptSection.append(card);
      }
    }
    this.element.append(receiptSection, this.status);
  }

  #runDetail(run) {
    const doc = this.doc;
    const detail = element(doc, 'section', {
      className: 'wb-run-detail',
      dataset: { runId: run.run_id },
    });
    detail.append(element(doc, 'h3', { text: `Run ${run.run_id}` }));
    const axes = element(doc, 'div', { className: 'wb-status-axes' });
    axes.append(
      badge(doc, run.run_status, 'run'),
      badge(doc, run.verification_status, 'verification'),
      badge(doc, `acceptance: ${run.acceptance_status}`, 'acceptance'),
    );
    detail.append(axes);
    if (run.changeset_id) {
      const approval = element(doc, 'div', { className: 'wb-approval' });
      approval.append(element(doc, 'p', {
        text: `ChangeSet ${run.changeset_id} · ${run.run_status === 'waiting_approval' ? 'approval required' : run.run_status}`,
      }));
      if (run.run_status === 'waiting_approval') {
        approval.append(button(doc, 'Review in Inbox', () => this.onReview?.(run), {
          dataset: { action: 'review-proposal' },
        }));
      }
      detail.append(approval);
    }
    const steps = element(doc, 'ol', { className: 'wb-step-list' });
    for (const step of run.steps || []) {
      const item = element(doc, 'li', { dataset: { stepId: step.step_id, status: step.status } });
      const executor = step.executor?.label || step.executor?.kind || 'executor';
      item.append(
        element(doc, 'strong', { text: step.name }),
        element(doc, 'span', { text: ` · ${executor} · ${step.status}` }),
      );
      if (step.attempts || step.max_attempts) {
        item.append(element(doc, 'span', { text: ` · attempt ${step.attempts}/${step.max_attempts}` }));
      }
      if (step.error) item.append(element(doc, 'div', { className: 'wb-error-text', text: step.error }));
      steps.append(item);
    }
    detail.append(steps);
    detail.append(element(doc, 'p', {
      className: 'wb-help',
      text: `Started ${formatTime(run.started_at)} · finished ${formatTime(run.finished_at)}`,
    }));
    if (run.run_status === 'failed') {
      const retryAvailable = Boolean(
        this.onRetryRun && (!this.canRetryRun || this.canRetryRun(run)),
      );
      const retry = button(doc, retryAvailable ? 'Retry Run' : 'Retry unavailable', async () => {
        retry.disabled = true;
        try {
          const result = await this.onRetryRun(run);
          replaceMessage(doc, this.status, result?.message || 'Retry was handed to the domain owner.', 'success');
        } catch (error) {
          replaceMessage(doc, this.status, error?.message || 'Retry was not accepted.', 'error');
          retry.disabled = false;
        }
      }, {
        disabled: !retryAvailable,
        title: retryAvailable ? '' : 'No domain retry adapter is bound to this exact Task and Run.',
        dataset: { action: 'retry-run' },
      });
      detail.append(retry);
    }
    return detail;
  }
}
