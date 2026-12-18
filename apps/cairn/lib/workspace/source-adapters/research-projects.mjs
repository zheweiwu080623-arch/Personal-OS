import { projectRef } from '../refs.mjs';
import { combineStatus, freshnessFromStatus, sourceWarning } from '../cache.mjs';

function projectState(payload) {
  if (Array.isArray(payload)) {
    return payload.find((row) => row?.id === 'current') || payload[0] || null;
  }
  return payload && typeof payload === 'object' ? payload : null;
}

function projectStatus(value) {
  const normalized = String(value || '').toLowerCase();
  if (['archived', 'closed'].includes(normalized)) return 'archived';
  if (['completed', 'complete'].includes(normalized)) return 'completed';
  if (['paused', 'on_hold'].includes(normalized)) return 'paused';
  return 'active';
}

export function readResearchProjects(source) {
  const state = projectState(source?.data);
  const warnings = [];
  const sourceWarningValue = sourceWarning(source, 'Research project source is unavailable or stale.');
  if (sourceWarningValue) warnings.push(sourceWarningValue);
  if (source?.status !== 'unavailable' && (!state || !Array.isArray(state.projects))) {
    warnings.push({
      code: 'research_projects_invalid_shape',
      source: 'university-os.research',
      status: 'unavailable',
      message: 'Research state does not contain a projects list.',
    });
  }
  const projects = [];
  const revision = String(state?.updated_at || '') || null;
  const freshness = freshnessFromStatus(source?.status);
  for (const row of Array.isArray(state?.projects) ? state.projects : []) {
    const ref = projectRef('research_project', row?.id, row?.title);
    if (!ref) {
      warnings.push({
        code: 'research_project_invalid_id',
        source: 'university-os.research',
        status: 'partial',
        message: 'A Research Project without a valid stable ID was omitted.',
      });
      continue;
    }
    projects.push({
      schema: 'personal-os.project.v1',
      ref,
      domain: 'research',
      title: String(row.title || row.research_area || ref.id).replace(/\s+/g, ' ').trim().slice(0, 300),
      objective: String(row.motivation || row.long_term_goal || row.next_action || '').slice(0, 4000),
      status: projectStatus(row.status || row.stage),
      source: 'university-os.research',
      source_revision: String(row.updated_at || state.updated_at || '') || null,
      updated_at: row.updated_at || state.updated_at || null,
      freshness,
      boundary: source?.status === 'stale' ? 'stale' : 'real_untested',
      stage: row.stage || null,
      current_stage: row.stage || null,
      maturity: row.maturity || null,
    });
  }
  const status = combineStatus(warnings, [source]);
  return {
    projects,
    warnings,
    status,
    freshness: freshnessFromStatus(status),
    revision,
    updated_at: source?.updated_at || state?.updated_at || null,
  };
}
