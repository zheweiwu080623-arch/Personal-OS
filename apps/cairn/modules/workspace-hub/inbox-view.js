import { badge, button, element, replaceMessage } from './dom.js';

export function mountInboxView(context) {
  const {
    root, document: doc, repositories,
  } = context;
  const view = element(doc, 'div', { className: 'wb-page wb-inbox-view' });
  const header = element(doc, 'header', { className: 'wb-page-header' });
  header.append(
    element(doc, 'p', { className: 'wb-eyebrow', text: 'Inbox' }),
    element(doc, 'h1', { text: 'Intents, proposals and decisions' }),
    element(doc, 'p', { text: 'Intent IDs, ChangeSet IDs and Task IDs are separate. Nothing enters the formal Task list by appearing here.' }),
  );
  const status = element(doc, 'div', { className: 'wb-page-notice', attrs: { 'aria-live': 'polite' } });
  const grid = element(doc, 'div', { className: 'wb-inbox-grid' });
  view.append(header, status, grid);
  root.append(view);
  let controller = null;
  const timers = new Set();

  async function decide(changesetId, decision) {
    replaceMessage(doc, status, `Queueing ${decision} decision…`);
    try {
      const result = await repositories.inbox.decide(changesetId, { decision });
      replaceMessage(
        doc,
        status,
        `Decision ${result.decision_id || ''} queued for the owner. Refresh after Relay applies it.`,
        'success',
      );
      const timer = setTimeout(() => {
        timers.delete(timer);
        load();
      }, 900);
      timers.add(timer);
    } catch (error) {
      replaceMessage(doc, status, error?.message || 'Decision was not queued.', 'error');
    }
  }

  function intentSection(intents) {
    const box = element(doc, 'section', {
      className: 'wb-inbox-column',
      dataset: { inbox: 'intents' },
    });
    box.append(element(doc, 'h2', { text: `Intents · ${intents.length}` }));
    if (!intents.length) box.append(element(doc, 'p', { className: 'wb-empty-inline', text: 'No queued Intent.' }));
    for (const intent of intents) {
      const card = element(doc, 'article', { className: 'wb-inbox-card', dataset: { intentId: intent.intent_id } });
      card.append(
        badge(doc, intent.source, 'source'),
        badge(doc, intent.status, 'intent'),
        element(doc, 'h3', { text: intent.objective }),
        element(doc, 'p', { text: `${intent.task_type} · ${intent.intent_id}` }),
      );
      box.append(card);
    }
    return box;
  }

  function proposalSection(proposals) {
    const box = element(doc, 'section', {
      className: 'wb-inbox-column',
      dataset: { inbox: 'proposals' },
    });
    box.append(element(doc, 'h2', { text: `Proposals · ${proposals.length}` }));
    if (!proposals.length) box.append(element(doc, 'p', { className: 'wb-empty-inline', text: 'No pending proposal.' }));
    for (const proposal of proposals) {
      const card = element(doc, 'article', {
        className: 'wb-inbox-card',
        dataset: { changesetId: proposal.changeset_id, risk: proposal.risk_level || 'unknown' },
      });
      card.append(
        badge(doc, proposal.risk_level || 'unknown', 'risk'),
        element(doc, 'h3', { text: proposal.summary }),
        element(doc, 'p', { text: `${proposal.changeset_id} · proposed by ${proposal.proposed_by}` }),
        element(doc, 'p', {
          text: `${proposal.changeset.added_blocks} added blocks, ${proposal.changeset.task_changes} Task changes`,
        }),
      );
      const actions = element(doc, 'div', { className: 'wb-inline-actions' });
      const approve = button(doc, 'Approve', async () => {
        approve.disabled = true;
        reject.disabled = true;
        await decide(proposal.changeset_id, 'approve');
      }, { className: 'wb-button--primary', dataset: { decision: 'approve' } });
      const reject = button(doc, 'Reject', async () => {
        approve.disabled = true;
        reject.disabled = true;
        await decide(proposal.changeset_id, 'reject');
      }, { className: 'wb-button--quiet', dataset: { decision: 'reject' } });
      actions.append(approve, reject);
      card.append(actions);
      box.append(card);
    }
    return box;
  }

  function decisionSection(decisions) {
    const box = element(doc, 'section', {
      className: 'wb-inbox-column',
      dataset: { inbox: 'decisions' },
    });
    box.append(element(doc, 'h2', { text: `Recent decisions · ${decisions.length}` }));
    if (!decisions.length) box.append(element(doc, 'p', { className: 'wb-empty-inline', text: 'No recorded decision.' }));
    for (const decision of decisions) {
      box.append(element(doc, 'p', {
        className: 'wb-decision-row',
        text: `${decision.decision} · ${decision.changeset_id || decision.snapshot_id || 'workspace'} · ${decision.actor}`,
      }));
    }
    return box;
  }

  async function load() {
    controller?.abort();
    controller = new AbortController();
    try {
      const data = await repositories.inbox.get({ signal: controller.signal });
      if (controller.signal.aborted) return;
      grid.replaceChildren(
        intentSection(data.intents || []),
        proposalSection(data.proposals || []),
        decisionSection(data.decisions || []),
      );
      const warning = data.warnings?.length
        ? `${data.status || 'partial'}: ${data.warnings.slice(0, 3).map((row) => row.source || row.code).join(', ')}`
        : '';
      if (warning) replaceMessage(doc, status, warning, data.status === 'stale' ? 'warning' : 'neutral');
    } catch (error) {
      if (controller.signal.aborted) return;
      replaceMessage(doc, status, error?.message || 'Inbox could not be loaded.', 'error');
    }
  }
  load();
  return {
    refresh: load,
    unmount() {
      controller?.abort();
      for (const timer of timers) clearTimeout(timer);
      timers.clear();
      view.remove();
    },
  };
}
