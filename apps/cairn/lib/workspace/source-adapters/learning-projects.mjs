import { projectRef } from '../refs.mjs';
import { combineStatus, sourceWarning } from '../cache.mjs';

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
      source_revision: String(state.updated_at || row.updated_at || '') || null,
      updated_at: row.updated_at || state.updated_at || null,
      boundary: source?.status === 'stale' ? 'stale' : 'real_untested',
    });
  }
  return {
    projects,
    warnings,
    status: combineStatus(warnings, [source]),
    revision: String(state?.updated_at || '') || null,
  };
}
