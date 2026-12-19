import { badge, button, element } from './dom.js';
import { buildProjectCatalog } from '/platform/project-catalog.js';

function metricCard(doc, title, value, detail, request, onOpen) {
  const card = element(doc, 'article', { className: 'wb-metric-card' });
  card.append(element(doc, 'p', { className: 'wb-eyebrow', text: title }));
  if (request.status === 'rejected') {
    card.append(
      element(doc, 'strong', { className: 'wb-metric-card__unavailable', text: 'Unavailable' }),
      element(doc, 'p', { text: request.reason?.message || 'Source is not available.' }),
    );
  } else {
    const valueNode = element(doc, 'strong', { className: 'wb-metric-card__value', text: String(value) });
    card.append(valueNode, element(doc, 'p', { text: detail }));
    if (request.value?.status) card.append(badge(doc, request.value.status, 'source'));
  }
  card.append(button(doc, `Open ${title}`, onOpen));
  return card;
}

export function mountHomeView(context) {
  const {
    root, document: doc, signal, router, repositories,
  } = context;
  const view = element(doc, 'div', { className: 'wb-page wb-home-view' });
  const header = element(doc, 'header', { className: 'wb-page-header' });
  header.append(
    element(doc, 'p', { className: 'wb-eyebrow', text: 'Personal OS' }),
    element(doc, 'h1', { text: 'Work overview' }),
    element(doc, 'p', { text: 'Projects organize context. Tasks are the work you choose. Workflow Runs are optional execution context.' }),
  );
  const grid = element(doc, 'div', { className: 'wb-metric-grid' });
  const notice = element(doc, 'div', { className: 'wb-page-notice', attrs: { 'aria-live': 'polite' } });
  view.append(header, notice, grid);
  root.append(view);

  async function load() {
    const [projects, tasks, inbox] = await Promise.allSettled([
      repositories.hierarchies.get({ signal }),
      repositories.tasks.list({ limit: 200, task_status: ['planned', 'ready', 'in_progress', 'blocked', 'waiting_review'] }, { signal }),
      repositories.inbox.get({ signal }),
    ]);
    if (signal?.aborted) return;
    const catalog = projects.status === 'fulfilled'
      ? buildProjectCatalog(projects.value, tasks.status === 'fulfilled' ? tasks.value : null)
      : null;
    grid.replaceChildren(
      metricCard(doc, 'Projects', catalog?.counts.projects ?? 0,
        catalog ? 'Real project roots from the owner hierarchy catalog' : 'Project hierarchy source failed',
        projects, () => router.navigate({ view: 'projects' })),
      metricCard(doc, 'Open Tasks', tasks.value?.total_count ?? 0,
        tasks.value ? 'Formal Tasks only; Intents stay in Inbox' : 'Task source failed',
        tasks, () => router.navigate({ view: 'tasks' })),
      metricCard(doc, 'Inbox', inbox.value
        ? (inbox.value.intents?.length || 0) + (inbox.value.proposals?.length || 0)
        : 0,
      inbox.value ? 'Intents and proposals awaiting an owner decision' : 'Inbox source failed',
      inbox, () => router.navigate({ view: 'inbox' })),
    );
    const unavailable = [projects, tasks, inbox].filter((row) => row.status === 'rejected');
    notice.textContent = unavailable.length
      ? `${unavailable.length} source(s) could not be read. Cards show unavailable rather than zero.`
      : '';
  }
  load();
  return { refresh: load, unmount: () => view.remove() };
}
