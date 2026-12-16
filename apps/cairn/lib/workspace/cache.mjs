import { statSync } from 'node:fs';
import { readJsonCached } from '../schedule-loop-view.mjs';

export const DEFAULT_STALE_AFTER_MS = 24 * 60 * 60 * 1000;

/**
 * File-only source read. Missing, invalid and stale are different states; a
 * stale readable projection is returned with its state rather than hidden.
 */
export function readJsonSource(path, {
  source,
  now = () => Date.now(),
  maxAgeMs = DEFAULT_STALE_AFTER_MS,
} = {}) {
  if (!path) {
    return { source, status: 'unavailable', data: null, updated_at: null, reason: 'not_configured' };
  }
  let stat;
  try {
    stat = statSync(path);
  } catch {
    return { source, status: 'unavailable', data: null, updated_at: null, reason: 'missing' };
  }
  const data = readJsonCached(path);
  if (data === null) {
    return {
      source,
      status: 'unavailable',
      data: null,
      updated_at: new Date(stat.mtimeMs).toISOString(),
      reason: 'invalid_json',
    };
  }
  const ageMs = Math.max(0, now() - stat.mtimeMs);
  return {
    source,
    status: Number.isFinite(maxAgeMs) && ageMs > maxAgeMs ? 'stale' : 'available',
    data,
    updated_at: new Date(stat.mtimeMs).toISOString(),
    age_ms: ageMs,
  };
}

export function sourceWarning(state, message) {
  if (!state || state.status === 'available') return null;
  return {
    code: `source_${state.status}`,
    source: state.source,
    status: state.status,
    message: message || `Source is ${state.status}${state.reason ? ` (${state.reason})` : ''}.`,
  };
}

export function combineStatus(warnings = [], sources = []) {
  if (sources.length && sources.every((source) => source.status === 'unavailable')) return 'unavailable';
  if (warnings.some((warning) => warning?.status === 'unavailable')) return 'partial';
  if (warnings.some((warning) => warning?.status === 'stale') || sources.some((source) => source.status === 'stale')) return 'stale';
  if (warnings.length || sources.some((source) => source.status !== 'available')) return 'partial';
  return 'ok';
}
