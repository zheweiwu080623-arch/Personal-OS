import { badge, element } from './dom.js';

export function mountProjectsView(context) {
  const {
    root, document: doc, router, store, repositories,
  } = context;
  const view = element(doc, 'div', { className: 'wb-page wb-projects-view' });
  const header = element(doc, 'header', { className: 'wb-page-header' });
  header.append(
    element(doc, 'p', { className: 'wb-eyebrow', text: 'Projects' }),
    element(doc, 'h1', { text: 'Research and Learning context' }),
    element(doc, 'p', { text: 'Each domain remains the authority. ProjectRef always keeps its kind and ID.' }),
  );
  const layout = element(doc, 'div', { className: 'wb-projects-layout' });
  const listRoot = element(doc, 'div', { className: 'wb-project-list' });
  const detailRoot = element(doc, 'section', { className: 'wb-project-detail' });
  layout.append(listRoot, detailRoot);
  view.append(header, layout);
  root.append(view);
  let generation = 0;
  let controller = null;

  async function load() {
    controller?.abort();
    controller = new AbortController();
    generation += 1;
    const current = generation;
    const snapshot = store.getSnapshot();
    const query = snapshot.domain ? { domain: snapshot.domain, limit: 200 } : { limit: 200 };
    try {
      const result = await repositories.projects.list(query, { signal: controller.signal });
      if (controller.signal.aborted || current !== generation) return;
      listRoot.replaceChildren();
      if (!result.items.length) {
        listRoot.append(element(doc, 'p', { className: 'wb-empty-inline', text: 'No Project in this view.' }));
      }
      for (const project of result.items) {
        const selected = snapshot.project_ref?.kind === project.ref.kind
          && snapshot.project_ref?.id === project.ref.id;
        const row = element(doc, 'button', {
          className: `wb-project-row${selected ? ' is-selected' : ''}`,
          type: 'button',
          dataset: { kind: project.ref.kind, id: project.ref.id },
        });
        row.append(
          element(doc, 'strong', { text: project.title }),
          element(doc, 'span', { text: `${project.ref.kind}:${project.ref.id}` }),
          badge(doc, project.status, 'project'),
        );
        row.addEventListener('click', () => {
          router.navigate({
            domain: project.domain,
            project_ref: project.ref,
            task_ref: null,
            workflow_run_ref: null,
            artifact_ref: null,
            view: 'projects',
          });
        });
        listRoot.append(row);
      }
      if (!snapshot.project_ref) {
        detailRoot.replaceChildren(element(doc, 'p', {
          className: 'wb-empty-inline',
          text: 'Select a Project to see its formal Tasks and unlinked activity.',
        }));
        return;
      }
      const detail = await repositories.projects.get(snapshot.project_ref, { signal: controller.signal });
      if (controller.signal.aborted || current !== generation) return;
      detailRoot.replaceChildren();
      detailRoot.append(
        element(doc, 'p', { className: 'wb-eyebrow', text: `${detail.project.ref.kind}:${detail.project.ref.id}` }),
        element(doc, 'h2', { text: detail.project.title }),
        element(doc, 'p', { text: detail.project.objective || 'No objective recorded.' }),
        badge(doc, detail.status, 'source'),
      );
      const taskSection = element(doc, 'section', { className: 'wb-side-section' });
      taskSection.append(element(doc, 'h3', { text: `Tasks · ${detail.task_counts.total}` }));
      if (!detail.tasks.length) {
        taskSection.append(element(doc, 'p', { className: 'wb-empty-inline', text: 'No formal Task belongs to this Project yet.' }));
      }
      for (const task of detail.tasks) {
        const row = element(doc, 'button', {
          className: 'wb-project-task-row',
          type: 'button',
          dataset: { taskId: task.task_id },
        });
        row.append(element(doc, 'span', { text: task.title }), badge(doc, task.task_status, 'task'));
        row.addEventListener('click', () => router.navigate({
          domain: task.domain,
          project_ref: detail.project.ref,
          task_ref: task.ref,
          workflow_run_ref: null,
          view: 'task-workbench',
        }));
        taskSection.append(row);
      }
      detailRoot.append(taskSection);
      const unlinked = element(doc, 'section', { className: 'wb-side-section' });
      unlinked.append(element(doc, 'h3', { text: `Unlinked project activity · ${detail.unlinked_runs.length}` }));
      if (!detail.unlinked_runs.length) {
        unlinked.append(element(doc, 'p', { className: 'wb-empty-inline', text: 'No unlinked Run in Project activity.' }));
      }
      for (const run of detail.unlinked_runs) {
        unlinked.append(element(doc, 'p', {
          text: `${run.run_id} · ${run.run_status} · Unlinked: no exact TaskRef`,
        }));
      }
      unlinked.append(element(doc, 'p', {
        className: 'wb-help',
        text: 'Unlinked Runs stay in Project activity and never appear in a Task workflow.',
      }));
      detailRoot.append(unlinked);
    } catch (error) {
      if (controller.signal.aborted) return;
      detailRoot.replaceChildren(element(doc, 'p', { className: 'wb-message wb-message--error', text: error?.message || 'Project source unavailable.' }));
    }
  }
  const unsubscribe = store.subscribe(load);
  load();
  return {
    refresh: load,
    unmount() {
      unsubscribe();
      controller?.abort();
      view.remove();
    },
  };
}
