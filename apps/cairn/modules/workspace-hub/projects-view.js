import { badge, button, element, formatTime, replaceMessage } from './dom.js';
import {
  CATALOG_DOMAINS,
  buildProjectCatalog,
  findCatalogProject,
  normalizeCatalogDomain,
} from '/platform/project-catalog.js';
import { PROJECT_ROOT_DOMAIN, sameRef } from '/platform/refs.js';

const LEGACY_PROJECT_KINDS = new Set([
  'research_project',
  'learning_project',
  'engineering_project',
]);

function rootKey(ref) {
  return ref?.kind && ref?.id ? `${ref.kind}:${ref.id}` : '';
}

function rootLabel(ref) {
  return ref ? `${ref.kind}:${ref.id}` : 'no project_ref';
}

function projectQuery(snapshot) {
  const domain = normalizeCatalogDomain(snapshot.domain);
  return domain;
}

function clearProjectSelection() {
  return {
    project_ref: null,
    task_ref: null,
    workflow_run_ref: null,
    artifact_ref: null,
    side_panel: { type: 'workflow', selected_run_ref: null },
  };
}

function renderTaskRow(doc, task, { interactive = false, onOpen } = {}) {
  const tag = interactive ? 'button' : 'div';
  const row = element(doc, tag, {
    className: `wb-project-task-row${interactive ? '' : ' is-readonly'}`,
    dataset: { taskId: task.task_id || task.id || '' },
    attrs: interactive ? { type: 'button' } : { 'aria-readonly': 'true' },
  });
  const main = element(doc, 'span', { className: 'wb-project-task-row__main' });
  main.append(
    element(doc, 'strong', { text: task.title || task.task_id || 'Untitled Task' }),
    element(doc, 'small', {
      text: [
        task.objective,
        task.task_kind,
        task.due_at ? `due ${formatTime(task.due_at)}` : '',
      ].filter(Boolean).join(' · ').slice(0, 260),
    }),
  );
  row.append(main, badge(doc, task.task_status || 'unknown', 'task'));
  if (interactive && typeof onOpen === 'function') {
    row.addEventListener('click', () => onOpen(task));
  }
  return row;
}

function renderFilterRail(doc, root, catalog, { router, snapshot }) {
  root.replaceChildren();
  root.append(
    element(doc, 'p', { className: 'wb-eyebrow', text: 'Domain lens' }),
    element(doc, 'h2', { text: 'Projects by domain' }),
    element(doc, 'p', {
      className: 'wb-help',
      text: 'A domain lens filters the Project Catalog; it does not create a separate task feed.',
    }),
  );
  const list = element(doc, 'div', { className: 'wb-domain-filter-list' });
  const options = [
    { id: '', label: 'All Projects', count: catalog.all_projects.length, available: true },
    ...catalog.domain_groups.map((group) => ({
      id: group.id,
      label: group.label,
      count: group.project_count,
      available: group.available,
    })),
  ];
  const active = normalizeCatalogDomain(snapshot.domain);
  for (const option of options) {
    const selected = option.id ? active === option.id : !active;
    const control = element(doc, 'button', {
      className: `wb-domain-filter${selected ? ' is-active' : ''}${option.available ? '' : ' is-unavailable'}`,
      type: 'button',
      dataset: { domain: option.id || 'all' },
      attrs: { 'aria-pressed': selected },
    });
    control.append(
      element(doc, 'span', { text: option.label }),
      element(doc, 'small', { text: option.available ? String(option.count) : 'Unavailable' }),
    );
    control.addEventListener('click', () => router.navigate({
      view: 'projects',
      domain: option.id || null,
      ...clearProjectSelection(),
    }));
    list.append(control);
  }
  root.append(list);
  const totalUnassigned = catalog.unassigned.count;
  const unassigned = element(doc, 'div', { className: 'wb-catalog-unassigned-link' });
  unassigned.append(
    element(doc, 'strong', { text: `Unassigned / Needs Context · ${totalUnassigned}` }),
    element(doc, 'p', {
      text: 'Tasks and other records without an explicit, resolvable Project Root mapping stay here. They are never assigned by title or tag.',
    }),
  );
  root.append(unassigned);
}

function renderProjectCard(doc, project, selected, onOpen) {
  const card = element(doc, 'button', {
    className: `wb-project-row${selected ? ' is-selected' : ''}`,
    type: 'button',
    dataset: {
      kind: project.root_ref.kind,
      id: project.root_ref.id,
      domain: project.domain,
      status: project.status,
      freshness: project.freshness,
    },
    attrs: { 'aria-label': `Open ${project.domain_label} project ${project.title}` },
  });
  const top = element(doc, 'span', { className: 'wb-project-card__top' });
  top.append(
    element(doc, 'span', { className: 'wb-project-card__domain', text: project.domain_label }),
    badge(doc, project.status, 'project'),
  );
  card.append(
    top,
    element(doc, 'strong', { className: 'wb-project-card__title', text: project.title }),
  );
  if (project.summary) {
    card.append(element(doc, 'span', { className: 'wb-project-card__summary', text: project.summary }));
  }
  const facts = element(doc, 'span', { className: 'wb-project-card__facts' });
  facts.append(
    element(doc, 'span', { text: project.owner }),
    element(doc, 'span', { text: project.root_kind }),
  );
  if (project.current_stage) facts.append(element(doc, 'span', { text: `stage ${project.current_stage}` }));
  if (project.course_code) {
    facts.append(element(doc, 'span', {
      text: [project.course_code, project.semester_label].filter(Boolean).join(' · '),
    }));
  }
  facts.append(element(doc, 'span', { text: `freshness ${project.freshness}` }));
  card.append(facts);
  let taskSummary = 'Task counts unavailable';
  if (project.task_counts?.available && project.task_counts.state === 'exact') {
    taskSummary = `${project.task_counts.total} tasks · ${project.task_counts.open} open · ${project.task_counts.blocked} blocked`;
  } else if (project.task_counts?.state === 'partial') {
    taskSummary = `Task page truncated · ${project.task_counts.total} returned · counts incomplete`;
  } else if (project.task_counts?.state === 'ambiguous') {
    taskSummary = 'Task scope ambiguous; counts withheld';
  } else if (project.task_counts?.state === 'no-explicit-scope') {
    taskSummary = 'No explicit Task scope recorded';
  }
  card.append(element(doc, 'span', { className: 'wb-project-card__tasks', text: taskSummary }));
  card.addEventListener('click', () => onOpen(project));
  return card;
}

function renderUnavailable(doc, group) {
  const box = element(doc, 'div', {
    className: 'wb-domain-unavailable',
    dataset: { domain: group.id, status: group.status },
  });
  box.append(
    element(doc, 'p', { className: 'wb-eyebrow', text: group.label }),
    element(doc, 'h3', { text: `${group.label} owner is not connected` }),
    element(doc, 'p', {
      text: `${group.status} · ${group.freshness}. No authoritative ${group.label} project source is available, so no placeholder project is shown.`,
    }),
  );
  return box;
}

function renderUnassigned(doc, root, unassigned) {
  if (!unassigned?.count) return;
  const box = element(doc, 'section', {
    className: 'wb-unassigned-panel',
    dataset: { bucket: 'unassigned', count: unassigned.count },
  });
  box.append(
    element(doc, 'h3', { text: `Unassigned / Needs Context · ${unassigned.count}` }),
    element(doc, 'p', {
      className: 'wb-help',
      text: 'These records have no explicit Project root mapping. They stay visible without being guessed into a Project.',
    }),
  );
  const list = element(doc, 'ul', { className: 'wb-unassigned-list' });
  for (const item of unassigned.items.slice(0, 8)) {
    const row = element(doc, 'li');
    row.append(
      element(doc, 'strong', { text: item.title || rootLabel(item.task_ref || item.ref) }),
      element(doc, 'span', {
        text: [item.domain, item.reason, item.source].filter(Boolean).join(' · '),
      }),
    );
    list.append(row);
  }
  box.append(list);
  if (unassigned.count > 8) {
    box.append(element(doc, 'p', {
      className: 'wb-help',
      text: `… ${unassigned.count - 8} more unassigned records remain in the owner read model.`,
    }));
  }
  root.append(box);
}

function metadataRow(doc, label, value) {
  const row = element(doc, 'div', { className: 'wb-project-meta-row' });
  row.append(
    element(doc, 'dt', { text: label }),
    element(doc, 'dd', { text: value || 'not recorded' }),
  );
  return row;
}

function renderSelectedHeader(doc, detailRoot, card) {
  detailRoot.replaceChildren();
  detailRoot.dataset.rootKind = card.root_kind;
  detailRoot.dataset.rootId = card.root_ref.id;
  detailRoot.append(
    element(doc, 'p', {
      className: 'wb-eyebrow',
      text: `${card.domain_label} · ${card.root_kind}`,
    }),
    element(doc, 'div', { className: 'wb-project-detail__title-row' }),
  );
  const titleRow = detailRoot.querySelector('.wb-project-detail__title-row');
  titleRow.append(
    element(doc, 'h2', { text: card.title }),
    badge(doc, card.status, 'project'),
    badge(doc, card.freshness, 'source'),
  );
  if (card.summary) {
    detailRoot.append(element(doc, 'p', { className: 'wb-project-detail__summary', text: card.summary }));
  }
  const meta = element(doc, 'dl', { className: 'wb-project-meta' });
  meta.append(
    metadataRow(doc, 'Project Root Ref', rootLabel(card.root_ref)),
    metadataRow(doc, 'Owner', `${card.owner} (${card.owner_id})`),
    metadataRow(doc, 'Source', card.source),
    metadataRow(doc, 'Freshness', card.freshness),
    metadataRow(doc, 'Revision', card.revision == null ? 'not recorded' : String(card.revision)),
    metadataRow(doc, 'Updated', formatTime(card.updated_at)),
  );
  if (card.current_stage) meta.append(metadataRow(doc, 'Current stage', card.current_stage));
  if (card.course_code || card.semester_label) {
    meta.append(metadataRow(doc, 'Course Offering', [card.course_code, card.semester_label].filter(Boolean).join(' · ')));
  }
  detailRoot.append(meta);
}

function renderScopedTasks(doc, detailRoot, card, tasks, { router, interactive }) {
  const section = element(doc, 'section', {
    className: 'wb-side-section wb-project-scoped-tasks',
    dataset: { scopeState: card.task_scope_state },
  });
  const counts = card.task_counts;
  const title = counts?.available && counts.state === 'exact'
    ? `Tasks in this Project · ${counts.total}`
    : 'Tasks in this Project';
  section.append(element(doc, 'h3', { text: title }));
  if (!counts?.available) {
    section.append(element(doc, 'p', {
      className: 'wb-help',
      text: 'Task source is unavailable; the Project remains visible without guessing task counts.',
    }));
    detailRoot.append(section);
    return;
  }
  if (counts.state === 'ambiguous') {
    section.append(element(doc, 'p', {
      className: 'wb-message wb-message--warning',
      text: 'Multiple Project roots share this explicit Task scope. Tasks are not duplicated into either Project.',
    }));
    detailRoot.append(section);
    return;
  }
  if (counts.state === 'partial') {
    section.append(element(doc, 'p', {
      className: 'wb-message wb-message--warning',
      text: 'The Task page is truncated. Counts and the list below may omit records; no completeness is inferred.',
    }));
  }
  if (counts.state === 'no-explicit-scope') {
    section.append(element(doc, 'p', {
      className: 'wb-message wb-message--warning',
      text: 'This root has no explicit owner-native Task scope; no Tasks are inferred.',
    }));
    detailRoot.append(section);
    return;
  }
  if (!tasks.length) {
    section.append(element(doc, 'p', {
      className: 'wb-empty-inline',
      text: 'No formal Task belongs to this Project through the explicit Project scope.',
    }));
    detailRoot.append(section);
    return;
  }
  const list = element(doc, 'div', { className: 'wb-project-task-list' });
  for (const task of tasks) {
    list.append(renderTaskRow(doc, task, {
      interactive,
      onOpen: (row) => router.navigate({
        view: 'task-workbench',
        domain: row.domain || card.domain,
        project_ref: card.root_ref,
        task_ref: row.ref,
        workflow_run_ref: null,
        artifact_ref: null,
      }),
    }));
  }
  section.append(list);
  detailRoot.append(section);
}

export function mountProjectsView(context) {
  const {
    root, document: doc, signal, router, store, repositories,
  } = context;
  const view = element(doc, 'div', { className: 'wb-page wb-projects-view' });
  const header = element(doc, 'header', { className: 'wb-page-header' });
  header.append(
    element(doc, 'p', { className: 'wb-eyebrow', text: 'Personal OS · Project-First' }),
    element(doc, 'h1', { text: 'Project Catalog' }),
    element(doc, 'p', {
      text: 'Start with a Project. Each card keeps its real owner-native kind and ID; Tasks live inside that Project context. All Tasks remains a secondary view.',
    }),
  );
  const notice = element(doc, 'div', {
    className: 'wb-page-notice',
    attrs: { 'aria-live': 'polite' },
  });
  const layout = element(doc, 'div', { className: 'wb-projects-layout' });
  const filterRoot = element(doc, 'aside', {
    className: 'wb-catalog-filters',
    attrs: { 'aria-label': 'Project domains' },
  });
  const listRoot = element(doc, 'div', { className: 'wb-project-list' });
  const detailRoot = element(doc, 'section', { className: 'wb-project-detail' });
  layout.append(filterRoot, listRoot, detailRoot);
  view.append(header, notice, layout);
  root.append(view);

  let generation = 0;
  let controller = null;

  function setNotice(text = '', tone = 'neutral') {
    if (!text) {
      notice.replaceChildren();
      return;
    }
    replaceMessage(doc, notice, text, tone);
  }

  async function load() {
    controller?.abort();
    controller = new AbortController();
    const activeController = controller;
    generation += 1;
    const current = generation;
    const snapshot = store.getSnapshot();
    const domain = projectQuery(snapshot);
    setNotice('');
    replaceMessage(doc, detailRoot, 'Loading the real Project Catalog…');
    const [hierarchyResult, taskResult] = await Promise.allSettled([
      repositories.hierarchies.get({ signal: activeController.signal }),
      repositories.tasks.list({ limit: 200 }, { signal: activeController.signal }),
    ]);
    if (activeController.signal.aborted || signal?.aborted || current !== generation) return;
    if (hierarchyResult.status === 'rejected') {
      filterRoot.replaceChildren();
      listRoot.replaceChildren();
      setNotice(
        `Project Catalog unavailable: ${hierarchyResult.reason?.message || 'hierarchy source failed'}. No empty project list is inferred.`,
        'error',
      );
      replaceMessage(doc, detailRoot, 'Selecting a Project is unavailable until the hierarchy source recovers.', 'error');
      return;
    }

    const tasks = taskResult.status === 'fulfilled' ? taskResult.value : null;
    const catalog = buildProjectCatalog(hierarchyResult.value, tasks, { domain });
    renderFilterRail(doc, filterRoot, catalog, { router, snapshot });
    listRoot.replaceChildren();

    const selected = findCatalogProject(catalog, snapshot.project_ref);
    const visibleGroup = domain ? catalog.domain_groups.find((group) => group.id === domain) : null;
    if (domain === 'unknown') {
      setNotice('Unknown domain filter; showing no Projects rather than guessing a domain. Any selected Project remains an explicit route context.', 'warning');
    } else if (selected && domain && selected.domain !== domain) {
      setNotice(
        `Selected Project belongs to ${selected.domain_label}, while this Catalog is filtered to ${visibleGroup?.label || domain}.`,
        'warning',
      );
    } else if (taskResult.status === 'rejected') {
      setNotice('Task source is unavailable; Project cards show real owner data without task counts.', 'warning');
    } else if (catalog.processing_warnings.length) {
      setNotice(`${catalog.processing_warnings.length} Project reference warning(s): duplicate, unresolved or ambiguous refs were kept explicit.`, 'warning');
    } else if (catalog.status === 'stale' || catalog.status === 'partial') {
      setNotice(`Project hierarchy status: ${catalog.status}. Real source freshness is shown on each card.`, 'warning');
    }

    if (visibleGroup && !visibleGroup.available) {
      listRoot.append(renderUnavailable(doc, visibleGroup));
    } else if (!catalog.projects.length) {
      const label = visibleGroup?.label || 'all connected domains';
      listRoot.append(
        element(doc, 'div', { className: 'wb-catalog-empty' }),
      );
      listRoot.lastChild.append(
        element(doc, 'h2', { text: `No Projects in ${label}` }),
        element(doc, 'p', {
          text: 'The connected owner sources returned no Projects for this lens. No placeholder Project is generated.',
        }),
      );
    } else {
      const summary = element(doc, 'div', { className: 'wb-catalog-summary' });
      summary.append(
        element(doc, 'strong', { text: visibleGroup ? `${visibleGroup.label} Projects` : 'All Projects' }),
        element(doc, 'span', { text: `${catalog.projects.length} shown · ${catalog.counts.unavailable_domains} domains unavailable` }),
      );
      listRoot.append(summary);
      for (const project of catalog.projects) {
        listRoot.append(renderProjectCard(doc, project, Boolean(
          snapshot.project_ref
          && sameRef(snapshot.project_ref, project.root_ref)
        ), (selectedProject) => router.navigate({
          view: 'projects',
          domain: selectedProject.domain,
          project_ref: selectedProject.root_ref,
          task_ref: null,
          workflow_run_ref: null,
          artifact_ref: null,
          side_panel: { type: 'workflow', selected_run_ref: null },
        })));
      }
    }
    renderUnassigned(doc, listRoot, catalog.unassigned);

    if (!snapshot.project_ref) {
      detailRoot.replaceChildren();
      detailRoot.append(
        element(doc, 'div', { className: 'wb-project-detail-empty' }),
      );
      detailRoot.lastChild.append(
        element(doc, 'p', { className: 'wb-eyebrow', text: 'Project context' }),
        element(doc, 'h2', { text: 'Choose a Project to enter its workspace context' }),
        element(doc, 'p', {
          text: 'The selected Project keeps its real kind and ID in the route. B1 opens the available project context; full Project Workspace resources and Task embedding are the next approved stage.',
        }),
      );
      return;
    }

    if (!selected) {
      detailRoot.replaceChildren();
      detailRoot.append(
        element(doc, 'div', { className: 'wb-project-stale' }),
      );
      detailRoot.lastChild.append(
        element(doc, 'p', { className: 'wb-eyebrow', text: 'Unresolved Project context' }),
        element(doc, 'h2', { text: 'This Project Root Ref is not in the current owner catalog' }),
        element(doc, 'p', { text: rootLabel(snapshot.project_ref) }),
        element(doc, 'p', {
          text: 'The route retained the exact reference, but it was not resolved. No Project was substituted.',
        }),
        button(doc, 'Back to Project Catalog', () => router.navigate({
          view: 'projects',
          project_ref: null,
          ...clearProjectSelection(),
        })),
      );
      return;
    }

    renderSelectedHeader(doc, detailRoot, selected);
    if (LEGACY_PROJECT_KINDS.has(selected.root_kind)) {
      try {
        const detail = await repositories.projects.get(selected.root_ref, {
          signal: activeController.signal,
        });
        if (activeController.signal.aborted || current !== generation) return;
        renderScopedTasks(doc, detailRoot, selected, detail.tasks || [], {
          router,
          interactive: true,
        });
        const unlinked = element(doc, 'section', {
          className: 'wb-side-section wb-project-activity',
        });
        unlinked.append(element(doc, 'h3', {
          text: `Unlinked project activity · ${detail.unlinked_runs?.length || 0}`,
        }));
        if (!detail.unlinked_runs?.length) {
          unlinked.append(element(doc, 'p', {
            className: 'wb-empty-inline',
            text: 'No unlinked Run in Project activity.',
          }));
        }
        for (const run of detail.unlinked_runs || []) {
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
        if (activeController.signal.aborted) return;
        detailRoot.append(element(doc, 'p', {
          className: 'wb-message wb-message--error',
          text: `Project detail source unavailable: ${error?.message || 'request failed'}`,
        }));
      }
      return;
    }

    if (selected.root_kind === 'course') {
      const relatedTasks = Array.isArray(tasks?.items)
        ? tasks.items.filter((task) => sameRef(task.project_ref, selected.task_scope_ref))
        : [];
      renderScopedTasks(doc, detailRoot, selected, relatedTasks, {
        router,
        interactive: false,
      });
      const phaseNote = element(doc, 'div', {
        className: 'wb-stage-placeholder',
        dataset: { stage: 'B2' },
      });
      phaseNote.append(
        element(doc, 'strong', { text: 'Course Project context is connected' }),
        element(doc, 'p', {
          text: selected.task_scope_ref
            ? `Owner-explicit mapping: ${rootLabel(selected.root_ref)} → ${rootLabel(selected.task_scope_ref)}. Course resources, Units, Sessions and embedded Task Workspace belong to B2.`
            : 'No explicit owner project_id was recorded for this Course Offering; Tasks are not inferred.',
        }),
      );
      detailRoot.append(phaseNote);
      return;
    }

    renderScopedTasks(doc, detailRoot, selected, [], { router, interactive: false });
    detailRoot.append(element(doc, 'p', {
      className: 'wb-message',
      text: `${selected.domain_label} Project Workspace resources are not connected yet. The real root identity and status remain visible without placeholder data.`,
    }));
  }

  const unsubscribe = store.subscribe(() => {
    load().catch((error) => {
      if (!signal?.aborted) {
        setNotice(error?.message || 'Project Catalog failed to load.', 'error');
      }
    });
  });
  load().catch((error) => {
    if (!signal?.aborted) setNotice(error?.message || 'Project Catalog failed to load.', 'error');
  });
  return {
    refresh: load,
    unmount() {
      unsubscribe();
      controller?.abort();
      view.remove();
    },
  };
}
