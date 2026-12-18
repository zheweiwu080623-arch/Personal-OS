import { combineStatus, freshnessFromStatus } from './cache.mjs';
import { entityRef, parseEntityRef, sameRef } from './refs.mjs';

export const DOMAIN_HIERARCHY_SCHEMA = 'personal-os.domain-hierarchy.v1';
export const ACTION_INBOX_SCHEMA = 'personal-os.action-inbox.v1';
export const HIERARCHY_DOMAINS = Object.freeze([
  'research', 'learning', 'code', 'video', 'documents', 'workflows',
]);

function uniqueRefs(values) {
  const out = [];
  for (const value of Array.isArray(values) ? values : []) {
    const ref = value?.ref || value;
    if (!ref?.kind || !ref?.id) continue;
    if (!out.some((item) => sameRef(item, ref))) out.push(ref);
  }
  return out;
}

function refOf(value) {
  if (!value) return null;
  if (value.ref?.kind && value.ref?.id) return value.ref;
  return value.kind && value.id ? entityRef(value.kind, value.id, value.label) : null;
}

function warningKey(warning) {
  return [
    warning?.code || '',
    warning?.source || '',
    warning?.status || '',
    warning?.task_id || '',
    warning?.dependency_id || '',
    warning?.message || '',
  ].join('|');
}

function uniqueWarnings(values) {
  const out = [];
  const seen = new Set();
  for (const warning of Array.isArray(values) ? values : []) {
    if (!warning) continue;
    const key = warningKey(warning);
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(warning);
  }
  return out;
}

function relationKey(edge) {
  return [
    edge?.from_ref?.kind || '',
    edge?.from_ref?.id || '',
    edge?.relation_type || '',
    edge?.to_ref?.kind || '',
    edge?.to_ref?.id || '',
    edge?.confidence || '',
  ].join('|');
}

function uniqueRelations(values) {
  const out = [];
  const seen = new Set();
  for (const edge of Array.isArray(values) ? values : []) {
    if (!edge?.from_ref || !edge?.relation_type) continue;
    const key = relationKey(edge);
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(edge);
  }
  return out;
}

export function hierarchyNode({
  ref,
  domain,
  nodeKind = '',
  parentRef = null,
  contextRefs = [],
  children = [],
  source = 'unknown',
  revision = null,
  updatedAt = null,
  freshness = 'unknown',
  needsContext = false,
  ...metadata
} = {}) {
  if (!ref?.kind || !ref?.id) return null;
  return {
    ...metadata,
    node_ref: ref,
    domain,
    node_kind: nodeKind || ref.kind,
    parent_ref: parentRef || null,
    context_refs: uniqueRefs(contextRefs),
    children: Array.isArray(children) ? children : [],
    source,
    revision: revision ?? null,
    updated_at: updatedAt || null,
    freshness: freshnessFromStatus(freshness),
    needs_context: needsContext === true,
  };
}

function domainEnvelope(domain, {
  generatedAt,
  warnings = [],
  sources = [],
  revision = null,
  status = null,
  freshness = null,
  extra = {},
} = {}) {
  const unique = uniqueWarnings(warnings);
  const computed = status || combineStatus(unique, sources);
  return {
    schema: DOMAIN_HIERARCHY_SCHEMA,
    domain,
    generated_at: generatedAt,
    status: computed,
    freshness: freshness || freshnessFromStatus(computed),
    revision,
    warnings: unique,
    roots: [],
    unassigned: [],
    relations: [],
    ...extra,
  };
}

function taskDomain(task) {
  return task?.hierarchy_domain || (['research', 'learning'].includes(task?.domain) ? task.domain : null);
}

function taskArtifacts(task, artifacts) {
  return (Array.isArray(artifacts) ? artifacts : []).filter((artifact) => (
    artifact.task_id === task.task_id
    || (Array.isArray(artifact.task_ids) && artifact.task_ids.includes(task.task_id))
  ));
}

function artifactNode(artifact, { domain, parentRef = null, contextRefs = [], needsContext = false } = {}) {
  const ref = refOf(artifact);
  if (!ref) return null;
  return hierarchyNode({
    ref,
    domain,
    nodeKind: 'artifact',
    parentRef,
    contextRefs: [
      ...(artifact.task_refs || []),
      artifact.task_ref,
      artifact.project_ref,
      ...contextRefs,
    ],
    children: [],
    source: artifact.source || 'workspace.artifact',
    revision: artifact.source_revision || null,
    updatedAt: artifact.updated_at || artifact.generated_at || null,
    freshness: artifact.freshness || artifact.boundary || 'unknown',
    needsContext,
    title: artifact.label || artifact.title || ref.id,
    task_refs: uniqueRefs(artifact.task_refs || []),
    project_ref: artifact.project_ref || null,
    checksum: artifact.checksum || null,
    stale: artifact.stale === true,
    stale_reason: artifact.stale_reason || null,
  });
}

function taskNode(task, artifacts, { domain, parentRef = null, needsContext = false, unassignedReason = null } = {}) {
  const artifactChildren = taskArtifacts(task, artifacts)
    .map((artifact) => artifactNode(artifact, {
      domain,
      parentRef: task.ref,
      contextRefs: task.context_refs,
    }))
    .filter(Boolean);
  return hierarchyNode({
    ref: task.ref,
    domain,
    nodeKind: 'task',
    parentRef,
    contextRefs: task.context_refs,
    children: artifactChildren,
    source: task.source,
    revision: task.source_revision,
    updatedAt: task.updated_at,
    freshness: task.freshness,
    needsContext,
    requested_parent_ref: task.parent_ref || null,
    unassigned_reason: unassignedReason,
    title: task.title,
    objective: task.objective,
    task_kind: task.task_kind,
    task_status: task.task_status,
    verification_status: task.verification_status,
    acceptance_status: task.acceptance_status,
    priority: task.priority,
    due_at: task.due_at,
    requires_user_action: task.requires_user_action ?? null,
    requires_user_action_known: task.requires_user_action_known === true,
    is_blocked_by_dependencies: task.is_blocked_by_dependencies === true,
    dependency_details: task.dependency_details || [],
    project_ref: task.project_ref || null,
  });
}

function relatedTaskWarnings(allWarnings, tasks) {
  const ids = new Set(tasks.map((task) => task.task_id));
  return allWarnings.filter((warning) => (
    warning?.source === 'schedule-loop.tasks'
    && (!warning.task_id || ids.has(warning.task_id))
  ));
}

function artifactRelations(task, artifacts) {
  const relations = [];
  for (const artifact of taskArtifacts(task, artifacts)) {
    const ref = refOf(artifact);
    if (!ref) continue;
    relations.push({
      from_ref: ref,
      to_ref: task.ref,
      relation_type: 'derived_from',
      source: artifact.source || 'workspace.artifact',
      confidence: 'authoritative',
    });
  }
  return relations;
}

function buildResearch({
  generatedAt, projects, tasks, artifacts, warnings, sources, revisions,
}) {
  const researchTasks = tasks.filter((task) => taskDomain(task) === 'research');
  const scopedWarnings = [
    ...warnings.filter((warning) => warning?.source === 'university-os.research'),
    ...relatedTaskWarnings(warnings, researchTasks),
  ];
  const roots = projects.map((project) => hierarchyNode({
    ref: project.ref,
    domain: 'research',
    nodeKind: 'research_project',
    contextRefs: [],
    children: [],
    source: project.source,
    revision: project.source_revision,
    updatedAt: project.updated_at,
    freshness: project.freshness,
    title: project.title,
    objective: project.objective,
    status: project.status,
    current_stage: project.stage ?? project.current_stage ?? null,
    maturity: project.maturity ?? null,
  })).filter(Boolean);

  const unassignedStage = [];
  const relations = [];
  for (const task of researchTasks) {
    const stageParent = task.parent_ref?.kind === 'research_stage' ? task.parent_ref : null;
    const node = taskNode(task, artifacts, {
      domain: 'research',
      parentRef: null,
      needsContext: true,
      unassignedReason: stageParent
        ? 'research_stage_node_not_authoritatively_available'
        : 'no_explicit_research_stage_ref',
    });
    if (node) unassignedStage.push(node);
    relations.push(...(task.relations || []), ...artifactRelations(task, artifacts));
  }

  const researchTaskIds = new Set(researchTasks.map((task) => task.task_id));
  for (const artifact of artifacts) {
    const ref = refOf(artifact);
    if (!ref) continue;
    const linkedToTask = (artifact.task_ids || []).some((id) => researchTaskIds.has(id))
      || researchTaskIds.has(artifact.task_id);
    if (linkedToTask) continue;
    const isResearchArtifact = artifact.project_ref?.kind === 'research_project'
      || artifact.domain === 'research';
    if (!isResearchArtifact) continue;
    const node = artifactNode(artifact, {
      domain: 'research',
      parentRef: null,
      contextRefs: artifact.project_ref ? [artifact.project_ref] : [],
      needsContext: true,
    });
    if (node) {
      node.unassigned_reason = 'no_explicit_research_stage_ref';
      unassignedStage.push(node);
    }
  }

  if (unassignedStage.length) {
    scopedWarnings.push({
      code: 'research_stage_unbound',
      source: 'schedule-loop.tasks',
      status: 'partial',
      message: 'Research Tasks or Artifacts without an authoritative research_stage binding remain in unassigned_stage.',
    });
  }
  const envelope = domainEnvelope('research', {
    generatedAt,
    warnings: scopedWarnings,
    sources,
    revision: revisions.researchState?.revision || null,
    extra: {
      roots,
      unassigned: unassignedStage,
      unassigned_stage: unassignedStage,
      relations: uniqueRelations(relations),
    },
  });
  return envelope;
}

function buildLearning({
  generatedAt, learning, tasks, artifacts, warnings, sources, revisions,
}) {
  const learningTasks = tasks.filter((task) => taskDomain(task) === 'learning');
  const scopedWarnings = [
    ...warnings.filter((warning) => warning?.source === 'university-os.learning'),
    ...relatedTaskWarnings(warnings, learningTasks),
  ];
  scopedWarnings.push({
    code: 'learning_intermediate_objects_not_authoritative',
    source: 'university-os.learning',
    status: 'partial',
    message: 'Topic, Objective, Assignment, Review and Exercise are not first-class authoritative Learning objects and were not fabricated.',
  });

  const roots = [];
  const courseRootsByProject = new Map();
  for (const course of learning.courses || []) {
    const node = hierarchyNode({
      ref: course.ref,
      domain: 'learning',
      nodeKind: 'course',
      contextRefs: course.project_ref ? [course.project_ref] : [],
      children: [],
      source: course.source,
      revision: course.source_revision,
      updatedAt: course.updated_at,
      freshness: course.freshness,
      title: course.title,
      course_code: course.course_code,
      profile_id: course.profile_id,
      project_ref: course.project_ref,
      semester: course.semester,
      semester_label: course.semester_label,
      status: course.status,
      mastery_progress: null,
    });
    if (!node) continue;
    roots.push(node);
    if (course.project_ref) {
      const key = `${course.project_ref.kind}:${course.project_ref.id}`;
      const rows = courseRootsByProject.get(key) || [];
      rows.push(node);
      courseRootsByProject.set(key, rows);
    }
  }

  const projectNodes = new Map();
  for (const project of learning.projects || []) {
    const key = `${project.ref.kind}:${project.ref.id}`;
    if (courseRootsByProject.has(key)) continue;
    const node = hierarchyNode({
      ref: project.ref,
      domain: 'learning',
      nodeKind: project.ref.kind,
      contextRefs: [],
      children: [],
      source: project.source,
      revision: project.source_revision,
      updatedAt: project.updated_at,
      freshness: project.freshness,
      title: project.title,
      objective: project.objective,
      status: project.status,
      mastery_progress: null,
    });
    if (!node) continue;
    roots.push(node);
    projectNodes.set(key, node);
  }

  const unitNodesByKey = new Map();
  const relations = [];
  const unassigned = [];
  const unitIdToKey = new Map();
  for (const unit of learning.units || []) {
    const projectKey = unit.project_ref ? `${unit.project_ref.kind}:${unit.project_ref.id}` : '';
    const parent = courseRootsByProject.get(projectKey)?.[0] || projectNodes.get(projectKey) || null;
    const key = `${unit.ref.kind}:${unit.ref.id}`;
    unitIdToKey.set(unit.ref.id, key);
    const node = hierarchyNode({
      ref: unit.ref,
      domain: 'learning',
      nodeKind: 'learning_unit',
      parentRef: parent?.node_ref || null,
      contextRefs: [
        unit.project_ref,
        ...(courseRootsByProject.get(projectKey) || []).map((row) => row.node_ref),
      ],
      children: [],
      source: unit.source,
      revision: unit.source_revision,
      updatedAt: unit.updated_at,
      freshness: unit.freshness,
      needsContext: !parent,
      title: unit.title,
      objective: unit.objective,
      position: unit.position,
      status: unit.status,
      workflow_state: unit.workflow_state,
      mastery: unit.mastery || null,
      prerequisite_unit_refs: unit.prerequisite_unit_refs || [],
      project_ref: unit.project_ref || null,
    });
    if (!node) continue;
    unitNodesByKey.set(key, node);
    if (parent) parent.children.push(node);
    else unassigned.push(node);
  }

  for (const unit of learning.units || []) {
    const key = `${unit.ref.kind}:${unit.ref.id}`;
    for (const raw of unit.prerequisite_unit_refs || []) {
      const parsed = parseEntityRef(raw);
      const targetId = parsed?.kind === 'learning_unit'
        ? parsed.id
        : (unitIdToKey.has(String(raw).trim()) ? String(raw).trim() : null);
      const targetKey = targetId ? unitIdToKey.get(targetId) : null;
      const target = targetKey ? unitNodesByKey.get(targetKey) : null;
      if (target) {
        relations.push({
          from_ref: unit.ref,
          to_ref: target.node_ref,
          relation_type: 'depends_on',
          source: 'university-os.learning',
          confidence: parsed?.kind === 'learning_unit' ? 'authoritative' : 'explicit_mapping',
        });
      }
    }
  }

  for (const task of learningTasks) {
    const parentKey = task.parent_ref?.kind === 'learning_unit'
      ? `${task.parent_ref.kind}:${task.parent_ref.id}`
      : '';
    const parent = parentKey ? unitNodesByKey.get(parentKey) : null;
    const node = taskNode(task, artifacts, {
      domain: 'learning',
      parentRef: parent?.node_ref || null,
      needsContext: !parent,
      unassignedReason: parent ? null : (
        task.parent_ref ? 'learning_parent_not_authoritative_or_not_found' : 'no_explicit_learning_unit_parent'
      ),
    });
    if (!node) continue;
    if (parent) parent.children.push(node);
    else unassigned.push(node);
    relations.push(...(task.relations || []), ...artifactRelations(task, artifacts));
  }

  const learningTaskIds = new Set(learningTasks.map((task) => task.task_id));
  for (const artifact of artifacts) {
    const ref = refOf(artifact);
    if (!ref) continue;
    const linked = (artifact.task_ids || []).some((id) => learningTaskIds.has(id))
      || learningTaskIds.has(artifact.task_id);
    if (linked) continue;
    const isLearning = artifact.project_ref?.kind === 'learning_project'
      || artifact.source === 'agent-relay.learning-loop';
    if (!isLearning) continue;
    const node = artifactNode(artifact, {
      domain: 'learning',
      parentRef: null,
      contextRefs: artifact.project_ref ? [artifact.project_ref] : [],
      needsContext: true,
    });
    if (node) {
      node.unassigned_reason = 'no_exact_learning_task_link';
      unassigned.push(node);
    }
  }

  if (unassigned.length) {
    scopedWarnings.push({
      code: 'learning_tasks_unassigned',
      source: 'university-os.learning',
      status: 'partial',
      message: 'Learning Tasks or Artifacts without an exact authoritative parent remain unassigned.',
    });
  }

  return domainEnvelope('learning', {
    generatedAt,
    warnings: scopedWarnings,
    sources,
    revision: revisions.learningState?.revision || null,
    extra: {
      roots,
      unassigned,
      relations: uniqueRelations(relations),
      mastery_progress: null,
    },
  });
}

function buildUnavailableDomain(domain, {
  generatedAt, tasks, warnings,
}) {
  const domainTasks = tasks.filter((task) => taskDomain(task) === domain);
  const unassigned = domainTasks.map((task) => taskNode(task, [], {
    domain,
    parentRef: task.parent_ref || null,
    needsContext: true,
    unassignedReason: `${domain}_domain_owner_unavailable`,
  })).filter(Boolean);
  return domainEnvelope(domain, {
    generatedAt,
    warnings: [{
      code: `${domain}_domain_owner_unavailable`,
      source: `workspace.${domain}`,
      status: 'unavailable',
      message: `No authoritative ${domain} owner source is available; no Project, Repository, Stage or Collection objects were fabricated.`,
    }, ...relatedTaskWarnings(warnings, domainTasks)],
    status: 'unavailable',
    freshness: 'unavailable',
    extra: {
      unassigned,
      relations: uniqueRelations(domainTasks.flatMap((task) => task.relations || [])),
    },
  });
}

function buildWorkflows({
  generatedAt, runs, warnings, sources, revisions,
}) {
  const scopedWarnings = [
    ...warnings.filter((warning) => warning?.source === 'agent-relay.trace'),
    {
      code: 'workflow_definitions_source_unavailable',
      source: 'workspace.workflows',
      status: 'partial',
      message: 'No authoritative Workflow Definition source is available; Run types and templates were not promoted into definitions.',
    },
  ];
  const runNodes = [];
  const relations = [];
  for (const run of runs) {
    if (!run?.ref) continue;
    const contextRefs = [run.task_ref, run.project_ref].filter(Boolean);
    runNodes.push(hierarchyNode({
      ref: run.ref,
      domain: 'workflows',
      nodeKind: 'workflow_run',
      contextRefs,
      children: [],
      source: run.source,
      revision: run.source_revision,
      updatedAt: run.updated_at,
      freshness: run.freshness,
      needsContext: run.link_state !== 'linked',
      title: run.task_type,
      task_type: run.task_type,
      task_ref: run.task_ref || null,
      project_ref: run.project_ref || null,
      link_state: run.link_state,
      run_status: run.run_status,
      verification_status: run.verification_status,
      acceptance_status: run.acceptance_status,
      started_at: run.started_at,
      finished_at: run.finished_at,
      steps: run.steps,
    }));
    if (run.task_ref) {
      relations.push({
        from_ref: run.ref,
        to_ref: run.task_ref,
        relation_type: 'references',
        source: run.source,
        confidence: 'authoritative',
      });
    }
    if (run.project_ref) {
      relations.push({
        from_ref: run.ref,
        to_ref: run.project_ref,
        relation_type: 'belongs_to',
        source: run.source,
        confidence: 'authoritative',
      });
    }
  }
  return domainEnvelope('workflows', {
    generatedAt,
    warnings: scopedWarnings,
    sources,
    revision: revisions.runs?.revision || null,
    extra: {
      workflow_definitions: [],
      definitions: [],
      workflow_runs: runNodes,
      relations: uniqueRelations(relations),
    },
  });
}

export function buildDomainHierarchies({
  generatedAt,
  research = {},
  learning = {},
  tasks = [],
  runs = [],
  artifacts = [],
  warnings = [],
  sources = {},
  revisions = {},
} = {}) {
  const inputWarnings = Array.isArray(warnings) ? warnings : [];
  const domains = {
    research: buildResearch({
      generatedAt,
      projects: research.projects || [],
      tasks,
      artifacts,
      warnings: inputWarnings,
      sources: [sources.researchState, sources.tasks],
      revisions,
    }),
    learning: buildLearning({
      generatedAt,
      learning,
      tasks,
      artifacts,
      warnings: inputWarnings,
      sources: [sources.learningState, sources.learningIndex, sources.tasks],
      revisions,
    }),
    code: buildUnavailableDomain('code', { generatedAt, tasks, warnings: inputWarnings }),
    video: buildUnavailableDomain('video', { generatedAt, tasks, warnings: inputWarnings }),
    documents: buildUnavailableDomain('documents', { generatedAt, tasks, warnings: inputWarnings }),
    workflows: buildWorkflows({
      generatedAt,
      runs,
      warnings: inputWarnings,
      sources: [sources.runs],
      revisions,
    }),
  };

  const flattenedWarnings = uniqueWarnings(
    HIERARCHY_DOMAINS.flatMap((domain) => domains[domain].warnings || []),
  );
  const flattenedRelations = uniqueRelations(
    HIERARCHY_DOMAINS.flatMap((domain) => domains[domain].relations || []),
  );
  return {
    schema: 'personal-os.domain-hierarchies.v1',
    generated_at: generatedAt,
    domains,
    ...domains,
    warnings: flattenedWarnings,
    relations: flattenedRelations,
  };
}

export function buildActionInbox({
  tasks = [],
  proposals = [],
} = {}) {
  const items = [];
  for (const task of tasks) {
    if (task?.requires_user_action !== true || !task.ref) continue;
    items.push({
      schema: 'personal-os.action-inbox-item.v1',
      action_id: `task:${task.task_id}:requires_user_action`,
      kind: 'task_user_action',
      requires_user_action: true,
      source: 'schedule-loop.tasks',
      source_ref: task.ref,
      task_ref: task.ref,
      project_ref: task.project_ref || null,
      title: task.title,
      required_action: task.required_action || null,
      reason: task.user_action_reason || null,
      source_revision: task.source_revision ?? null,
      updated_at: task.updated_at || null,
      freshness: task.freshness || 'unknown',
    });
  }
  for (const proposal of proposals) {
    if (String(proposal?.status || '').toLowerCase() !== 'awaitingapproval') continue;
    const sourceRef = entityRef('changeset', proposal.changeset_id);
    if (!sourceRef) continue;
    items.push({
      schema: 'personal-os.action-inbox-item.v1',
      action_id: `approval:${proposal.changeset_id}`,
      kind: 'approval',
      requires_user_action: true,
      source: 'schedule-loop.projection',
      source_ref: sourceRef,
      task_ref: proposal.task_ref || null,
      project_ref: proposal.project_ref || null,
      title: proposal.summary,
      required_action: 'review_proposal',
      reason: `risk:${proposal.risk_level || 'unknown'}`,
      source_revision: proposal.source_revision ?? null,
      updated_at: proposal.created_at || null,
      freshness: proposal.freshness || 'unknown',
    });
  }
  return items;
}
