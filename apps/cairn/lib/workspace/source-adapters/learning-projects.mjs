import { entityRef, projectRef } from '../refs.mjs';
import { combineStatus, freshnessFromStatus, sourceWarning } from '../cache.mjs';

function projectState(payload) {
  if (Array.isArray(payload)) {
    return payload.find((row) => row?.id === 'current') || payload[0] || null;
  }
  return payload && typeof payload === 'object' ? payload : null;
}

function projectStatus(value) {
  return {
    ACTIVE: 'active',
    PAUSED: 'paused',
    COMPLETED: 'completed',
    ARCHIVED: 'archived',
  }[String(value || 'ACTIVE').toUpperCase()] || 'active';
}

export function readLearningProjects(source) {
  const state = projectState(source?.data);
  const warnings = [];
  const warning = sourceWarning(source, 'Learning project source is unavailable or stale.');
  if (warning) warnings.push(warning);
  if (source?.status !== 'unavailable' && (!state || !Array.isArray(state.projects))) {
    warnings.push({
      code: 'learning_projects_invalid_shape',
      source: 'university-os.learning',
      status: 'unavailable',
      message: 'Learning state does not contain a projects list.',
    });
  }
  const revision = String(state?.updated_at || '') || null;
  const freshness = freshnessFromStatus(source?.status);
  const projects = [];
  for (const row of Array.isArray(state?.projects) ? state.projects : []) {
    const ref = projectRef('learning_project', row?.id, row?.title);
    if (!ref) {
      warnings.push({
        code: 'learning_project_invalid_id',
        source: 'university-os.learning',
        status: 'partial',
        message: 'A Learning Project without a valid stable ID was omitted.',
      });
      continue;
    }
    projects.push({
      schema: 'personal-os.project.v1',
      ref,
      domain: 'learning',
      title: String(row.title || ref.id).replace(/\s+/g, ' ').trim().slice(0, 300),
      objective: String(row.objective || row.motivation || '').slice(0, 4000),
      status: projectStatus(row.status),
      source: 'university-os.learning',
      source_revision: String(row.updated_at || state.updated_at || '') || null,
      updated_at: row.updated_at || state.updated_at || null,
      freshness,
      mastery_progress: null,
      boundary: source?.status === 'stale' ? 'stale' : 'real_untested',
    });
  }
  if (projects.length) {
    warnings.push({
      code: 'learning_mastery_progress_unavailable',
      source: 'university-os.learning',
      status: 'partial',
      message: 'No authoritative aggregate mastery_progress is provided by the Learning owner; task completion is never substituted.',
    });
  }

  const profiles = new Map(
    (Array.isArray(state?.course_profiles) ? state.course_profiles : [])
      .filter((row) => row && typeof row === 'object' && row.id)
      .map((row) => [String(row.id), row]),
  );
  const courses = [];
  for (const row of Array.isArray(state?.course_offerings) ? state.course_offerings : []) {
    const profile = profiles.get(String(row?.profile_id || ''));
    const ref = entityRef(
      'course',
      row?.id,
      row?.course_code || profile?.canonical_name || profile?.code || row?.semester_label,
    );
    if (!ref) {
      if (row) warnings.push({
        code: 'learning_course_invalid_id',
        source: 'university-os.learning',
        status: 'partial',
        message: 'A Course Offering without a valid stable ID was omitted.',
      });
      continue;
    }
    courses.push({
      schema: 'personal-os.course.v1',
      ref,
      domain: 'learning',
      title: String(
        row.course_code || profile?.canonical_name || profile?.code || row.semester_label || ref.id,
      ).replace(/\s+/g, ' ').trim().slice(0, 300),
      course_code: row.course_code || profile?.code || null,
      profile_id: row.profile_id || null,
      project_ref: projectRef('learning_project', row.project_id),
      semester: row.semester || null,
      semester_label: row.semester_label || null,
      status: String(row.status || 'ACTIVE'),
      resource_state: String(row.resource_state || ''),
      source: 'university-os.learning',
      source_revision: String(row.updated_at || state?.updated_at || '') || null,
      updated_at: row.updated_at || state?.updated_at || null,
      freshness,
    });
  }

  const units = [];
  for (const row of Array.isArray(state?.units) ? state.units : []) {
    const ref = entityRef('learning_unit', row?.id, row?.title);
    if (!ref) {
      if (row) warnings.push({
        code: 'learning_unit_invalid_id',
        source: 'university-os.learning',
        status: 'partial',
        message: 'A Learning Unit without a valid stable ID was omitted.',
      });
      continue;
    }
    units.push({
      schema: 'personal-os.learning-unit.v1',
      ref,
      domain: 'learning',
      title: String(row.title || ref.id).replace(/\s+/g, ' ').trim().slice(0, 300),
      objective: String(row.objective || '').slice(0, 4000),
      project_ref: projectRef('learning_project', row.project_id),
      position: Number.isInteger(row.position) ? row.position : null,
      status: String(row.status || 'PLANNED'),
      workflow_state: String(row.workflow_state || ''),
      mastery: row.mastery || null,
      prerequisite_unit_refs: Array.isArray(row.prerequisite_unit_refs)
        ? row.prerequisite_unit_refs.map(String)
        : [],
      source: 'university-os.learning',
      source_revision: String(row.updated_at || state?.updated_at || '') || null,
      updated_at: row.updated_at || state?.updated_at || null,
      freshness,
    });
  }
  const status = combineStatus(warnings, [source]);
  return {
    projects,
    courses,
    units,
    warnings,
    status,
    freshness: freshnessFromStatus(status),
    revision,
    updated_at: source?.updated_at || state?.updated_at || null,
    mastery_progress: null,
  };
}
