import {
  PROJECT_ROOT_DOMAIN,
  PROJECT_ROOT_KINDS,
  projectRootRef,
  sameRef,
  taskRef,
} from './refs.js';

export const PROJECT_CATALOG_SCHEMA = 'personal-os.project-catalog.v1';

export const CATALOG_DOMAINS = Object.freeze([
  { id: 'research', label: 'Research', root_kinds: ['research_project'] },
  { id: 'learning', label: 'Learning', root_kinds: ['course', 'learning_project'] },
  { id: 'code', label: 'Code', root_kinds: ['code_repository', 'engineering_project'] },
  { id: 'video', label: 'Video', root_kinds: ['video_project'] },
  { id: 'documents', label: 'Documents', root_kinds: ['document_collection'] },
]);

const DOMAIN_ALIASES = Object.freeze({
  research: 'research',
  learning: 'learning',
  code: 'code',
  engineering: 'code',
  video: 'video',
  doc: 'documents',
  docs: 'documents',
  document: 'documents',
  documents: 'documents',
});

const OWNER_BY_SOURCE = Object.freeze({
  'university-os.research': 'University OS · Research',
  'university-os.learning': 'University OS · Learning',
  'agent-relay.learning-loop': 'Agent Relay · Learning',
  'workspace.code': 'Code owner not connected',
  'workspace.video': 'Video owner not connected',
  'workspace.documents': 'Documents owner not connected',
});

const OWNER_BY_KIND = Object.freeze({
  research_project: 'University OS · Research',
  course: 'University OS · Learning',
  learning_project: 'University OS · Learning',
  code_repository: 'Code owner not connected',
  engineering_project: 'Legacy engineering project',
  video_project: 'Video owner not connected',
  document_collection: 'Documents owner not connected',
});

const DOMAIN_BY_ID = Object.fromEntries(CATALOG_DOMAINS.map((domain) => [domain.id, domain]));

export function normalizeCatalogDomain(value) {
  const raw = String(value || '').trim().toLowerCase();
  if (!raw) return '';
  return DOMAIN_ALIASES[raw] || 'unknown';
}

export function catalogDomainLabel(value) {
  const domain = normalizeCatalogDomain(value);
  return DOMAIN_BY_ID[domain]?.label || (domain === 'unknown' ? 'Unknown domain' : 'All Projects');
}

export function ownerLabelForRoot(kind, source = '') {
  return OWNER_BY_SOURCE[String(source || '')]
    || OWNER_BY_KIND[String(kind || '')]
    || String(source || '') || 'Unknown owner';
}

function statusValue(value, fallback = 'unknown') {
  const raw = String(value || fallback).trim().toLowerCase();
  if (raw === 'ok') return 'available';
  return raw || fallback;
}

function freshnessValue(value, status) {
  const raw = String(value || '').trim().toLowerCase();
  if (['available', 'stale', 'unavailable', 'partial', 'unknown'].includes(raw)) return raw;
  return statusValue(status);
}

function hierarchyDomains(input) {
  if (input?.domains && typeof input.domains === 'object') return input.domains;
  if (input?.domain_hierarchies?.domains && typeof input.domain_hierarchies.domains === 'object') {
    return input.domain_hierarchies.domains;
  }
  return {};
}

function taskItems(input) {
  if (Array.isArray(input)) return input;
  if (Array.isArray(input?.items)) return input.items;
  return [];
}

function taskPageState(input, items) {
  const totalCount = Number(input?.total_count);
  const hasTotal = Number.isInteger(totalCount) && totalCount >= 0;
  const truncated = Boolean(
    input?.truncated === true
    || input?.next_cursor
    || (hasTotal && totalCount > items.length),
  );
  return { truncated, totalCount: hasTotal ? totalCount : null };
}

function nodeTitle(node, ref) {
  return String(
    node.title || node.label || node.objective || (ref ? ref.label : '') || (ref ? ref.id : 'Unresolved project'),
  ).replace(/\s+/g, ' ').trim().slice(0, 300);
}

function scopeForNode(node, rootRef) {
  const supplied = projectRootRef(
    node?.project_ref?.kind,
    node?.project_ref?.id,
    node?.project_ref?.label,
  );
  if (supplied) return { ref: supplied, source: `${rootRef.kind}.project_ref` };
  if (rootRef.kind !== 'course' && PROJECT_ROOT_KINDS.includes(rootRef.kind)) {
    return { ref: rootRef, source: `${rootRef.kind}.node_ref` };
  }
  return { ref: null, source: null };
}

function emptyTaskCounts(available, state = 'unavailable') {
  return {
    available,
    state,
    total: null,
    open: null,
    blocked: null,
    waiting_review: null,
    done: null,
  };
}

function countTasks(tasks, scopeRef, available, complete = true) {
  if (!available) return emptyTaskCounts(false, 'unavailable');
  if (!scopeRef) return emptyTaskCounts(true, 'no-explicit-scope');
  const matched = tasks.filter((task) => sameRef(task?.project_ref, scopeRef));
  const terminal = (task) => ['done', 'cancelled'].includes(String(task?.task_status || '').toLowerCase());
  return {
    available: true,
    state: complete ? 'exact' : 'partial',
    total: matched.length,
    open: matched.filter((task) => !terminal(task)).length,
    blocked: matched.filter((task) => (
      String(task?.task_status || '').toLowerCase() === 'blocked'
      || task?.is_blocked_by_dependencies === true
    )).length,
    waiting_review: matched.filter((task) => String(task?.task_status || '').toLowerCase() === 'waiting_review').length,
    done: matched.filter((task) => String(task?.task_status || '').toLowerCase() === 'done').length,
  };
}

function unassignedKey(item) {
  const ref = item?.task_ref || item?.ref || item?.node_ref;
  return ref?.kind && ref?.id ? `${ref.kind}:${ref.id}` : `raw:${item?.title || ''}:${item?.reason || ''}`;
}

/**
 * Build a view-only Project Catalog from the Phase 1 hierarchy read model.
 * The model never changes owner kinds or infers a project from title text.
 */
export function buildProjectCatalog(hierarchyInput, taskInput = [], { domain = '' } = {}) {
  const domains = hierarchyDomains(hierarchyInput);
  const tasks = taskItems(taskInput);
  const tasksAvailable = Array.isArray(taskInput) || Array.isArray(taskInput?.items);
  const taskPage = taskPageState(taskInput, tasks);
  const tasksComplete = tasksAvailable && !taskPage.truncated;
  const processingWarnings = [];
  const seenRoots = new Set();
  const allProjects = [];
  const scopeUsage = new Map();

  for (const domainMeta of CATALOG_DOMAINS) {
    const domainHierarchy = domains[domainMeta.id] || null;
    const roots = Array.isArray(domainHierarchy?.roots) ? domainHierarchy.roots : [];
    for (const node of roots) {
      const rawRef = node?.node_ref;
      const rootRef = projectRootRef(rawRef?.kind, rawRef?.id, rawRef?.label || node?.title);
      if (!rootRef) {
        processingWarnings.push({
          code: 'unresolved_project_root_ref',
          source: node?.source || `workspace.${domainMeta.id}`,
          status: 'partial',
          message: 'A hierarchy root had a missing, invalid or unsupported Project Root Ref and was omitted.',
          node_title: String(node?.title || node?.label || '').slice(0, 160),
        });
        continue;
      }
      const key = `${rootRef.kind}:${rootRef.id}`;
      if (seenRoots.has(key)) {
        processingWarnings.push({
          code: 'duplicate_project_root_ref',
          source: node?.source || `workspace.${domainMeta.id}`,
          status: 'partial',
          message: `Duplicate Project Root Ref ${key} was ignored; the first real owner record remains authoritative.`,
          ref_key: key,
        });
        continue;
      }
      seenRoots.add(key);

      const kindDomain = PROJECT_ROOT_DOMAIN[rootRef.kind] || domainMeta.id;
      if (kindDomain !== domainMeta.id) {
        processingWarnings.push({
          code: 'project_root_domain_mismatch',
          source: node?.source || `workspace.${domainMeta.id}`,
          status: 'partial',
          message: `Project Root ${key} is ${rootRef.kind} but appeared under ${domainMeta.id}; its owner-native kind determines its domain.`,
          ref_key: key,
        });
      }

      const scope = scopeForNode(node, rootRef);
      const ownerSource = String(node?.source || '').slice(0, 160);
      const owner = ownerLabelForRoot(rootRef.kind, ownerSource);
      const status = statusValue(node?.status);
      const freshness = freshnessValue(node?.freshness, status);
      const card = {
        schema: 'personal-os.project-card.v1',
        key,
        root_ref: rootRef,
        root_kind: rootRef.kind,
        owner_kind: rootRef.kind,
        domain: kindDomain,
        domain_label: DOMAIN_BY_ID[kindDomain]?.label || kindDomain,
        owner,
        owner_id: ownerSource || 'unknown',
        source: ownerSource || 'unknown',
        title: nodeTitle(node, rootRef),
        summary: String(node?.objective || node?.description || '').replace(/\s+/g, ' ').trim().slice(0, 800),
        status,
        freshness,
        current_stage: node?.current_stage ?? node?.stage ?? null,
        course_code: node?.course_code || null,
        semester_label: node?.semester_label || null,
        maturity: node?.maturity || null,
        revision: node?.revision ?? null,
        updated_at: node?.updated_at || null,
        task_scope_ref: scope.ref,
        task_scope_source: scope.source,
        task_scope_state: scope.ref ? 'exact' : 'missing',
        task_counts: null,
        search_text: '',
      };
      allProjects.push(card);
      if (scope.ref) {
        const scopeKey = `${scope.ref.kind}:${scope.ref.id}`;
        const rows = scopeUsage.get(scopeKey) || [];
        rows.push(key);
        scopeUsage.set(scopeKey, rows);
      } else {
        processingWarnings.push({
          code: 'project_root_missing_task_scope',
          source: card.source,
          status: 'partial',
          message: `${card.title} has no explicit owner-native Task scope; Tasks were not guessed.`,
          ref_key: key,
        });
      }
    }
  }

  for (const card of allProjects) {
    const scopeKey = card.task_scope_ref ? `${card.task_scope_ref.kind}:${card.task_scope_ref.id}` : '';
    const owners = scopeKey ? scopeUsage.get(scopeKey) || [] : [];
    if (owners.length > 1) {
      card.task_scope_state = 'ambiguous';
      card.task_counts = emptyTaskCounts(tasksAvailable, 'ambiguous');
      card.task_scope_owners = [...owners];
      processingWarnings.push({
        code: 'ambiguous_project_task_scope',
        source: card.source,
        status: 'partial',
        message: `Project ${card.key} shares Task scope ${scopeKey} with another root; Tasks were not duplicated into either card.`,
        ref_key: card.key,
      });
    } else {
      card.task_counts = countTasks(tasks, card.task_scope_ref, tasksAvailable, tasksComplete);
    }
    card.search_text = [
      card.title, card.summary, card.domain_label, card.root_kind, card.owner,
      card.current_stage, card.course_code, card.semester_label,
    ].filter(Boolean).join(' ').toLowerCase();
  }

  if (taskPage.truncated) {
    processingWarnings.push({
      code: 'task_source_truncated',
      source: 'workspace.tasks',
      status: 'partial',
      message: `The Task source returned ${tasks.length} of ${taskPage.totalCount ?? 'more'} records; Project task counts are partial.`,
    });
  }

  const uniqueScopes = new Map();
  for (const [scopeKey, owners] of scopeUsage.entries()) {
    if (owners.length === 1) uniqueScopes.set(scopeKey, owners[0]);
  }

  function projectMappingFor(rawProjectRef) {
    if (!rawProjectRef) return { assigned: false, reason: 'missing_project_ref' };
    const mapped = projectRootRef(rawProjectRef.kind, rawProjectRef.id, rawProjectRef.label);
    if (!mapped) return { assigned: false, reason: 'unresolved_project_ref' };
    const scopeKey = `${mapped.kind}:${mapped.id}`;
    if (uniqueScopes.has(scopeKey)) return { assigned: true, reason: null };
    if ((scopeUsage.get(scopeKey) || []).length > 1) {
      return { assigned: false, reason: 'ambiguous_project_scope' };
    }
    return { assigned: false, reason: 'project_root_not_in_catalog' };
  }

  const unassignedItems = [];
  const seenUnassigned = new Set();
  const addUnassigned = (item) => {
    const key = unassignedKey(item);
    if (seenUnassigned.has(key)) return;
    seenUnassigned.add(key);
    unassignedItems.push(item);
  };

  for (const domainMeta of CATALOG_DOMAINS) {
    const domainHierarchy = domains[domainMeta.id] || {};
    for (const node of [
      ...(Array.isArray(domainHierarchy.unassigned) ? domainHierarchy.unassigned : []),
      ...(Array.isArray(domainHierarchy.unassigned_stage) ? domainHierarchy.unassigned_stage : []),
    ]) {
      const ref = taskRef(node?.node_ref?.id || node?.task_id)
        || node?.node_ref
        || null;
      const mapping = projectMappingFor(node?.project_ref);
      if (mapping.assigned) continue;
      const reason = mapping.reason === 'missing_project_ref' && node?.node_kind === 'artifact'
        ? 'artifact_without_explicit_project_root'
        : mapping.reason;
      addUnassigned({
        ref,
        task_ref: ref?.kind === 'task' ? ref : null,
        title: nodeTitle(node, ref),
        domain: domainMeta.id,
        source: node?.source || `workspace.${domainMeta.id}`,
        reason,
        owner_unassigned_reason: node?.unassigned_reason || null,
        needs_context: true,
      });
    }
  }

  for (const task of tasks) {
    const id = String(task?.task_id || '');
    const ref = taskRef(id, task?.title);
    if (!ref) continue;
    const mapping = projectMappingFor(task?.project_ref);
    if (mapping.assigned) continue;
    addUnassigned({
      ref,
      task_ref: ref,
      title: String(task?.title || ref.id).slice(0, 300),
      domain: String(task?.hierarchy_domain || task?.domain || '').toLowerCase() || null,
      source: task?.source || 'workspace.tasks',
      reason: mapping.reason,
      needs_context: true,
    });
  }

  const groups = CATALOG_DOMAINS.map((domainMeta) => {
    const domainHierarchy = domains[domainMeta.id] || null;
    const status = domainHierarchy ? statusValue(domainHierarchy.status) : 'unavailable';
    const projects = allProjects.filter((project) => project.domain === domainMeta.id);
    return {
      id: domainMeta.id,
      label: domainMeta.label,
      root_kinds: [...domainMeta.root_kinds],
      status,
      freshness: domainHierarchy ? freshnessValue(domainHierarchy.freshness, status) : 'unavailable',
      available: status !== 'unavailable' && Boolean(domainHierarchy),
      project_count: projects.length,
      projects,
      warnings: Array.isArray(domainHierarchy?.warnings) ? domainHierarchy.warnings : [],
    };
  });

  const requestedDomain = normalizeCatalogDomain(domain);
  const visibleProjects = requestedDomain === 'unknown'
    ? []
    : requestedDomain
      ? allProjects.filter((project) => project.domain === requestedDomain)
      : allProjects;
  const warnings = [
    ...(Array.isArray(hierarchyInput?.warnings) ? hierarchyInput.warnings : []),
    ...processingWarnings,
  ];

  return {
    schema: PROJECT_CATALOG_SCHEMA,
    generated_at: hierarchyInput?.generated_at || null,
    status: statusValue(hierarchyInput?.status),
    domain: requestedDomain || null,
    projects: visibleProjects,
    all_projects: allProjects,
    domain_groups: groups,
    unassigned: {
      count: unassignedItems.length,
      items: unassignedItems,
      needs_context: true,
    },
    counts: {
      projects: allProjects.length,
      visible_projects: visibleProjects.length,
      unassigned: unassignedItems.length,
      unavailable_domains: groups.filter((group) => !group.available).length,
      duplicate_refs: processingWarnings.filter((warning) => warning.code === 'duplicate_project_root_ref').length,
      unresolved_refs: processingWarnings.filter((warning) => warning.code === 'unresolved_project_root_ref').length,
    },
    warnings,
    processing_warnings: processingWarnings,
    source_revisions: hierarchyInput?.source_revisions || null,
  };
}

export function findCatalogProject(catalog, ref) {
  if (!catalog || !ref) return null;
  return (catalog.all_projects || catalog.projects || []).find((project) => (
    project.root_ref?.kind === ref.kind && project.root_ref?.id === ref.id
  )) || null;
}
