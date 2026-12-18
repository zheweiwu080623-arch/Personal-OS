import { statSync } from 'node:fs';
import { readJsonCached } from '../schedule-loop-view.mjs';

export const DEFAULT_STALE_AFTER_MS = 24 * 60 * 60 * 1000;
export const FRESHNESS_VALUES = Object.freeze([
  'available', 'stale', 'unavailable', 'partial', 'unknown',
]);

export function freshnessFromStatus(status) {
  const value = String(status || '').toLowerCase();
  if (value === 'ok' || value === 'available' || value === 'fresh') return 'available';
  if (value === 'stale') return 'stale';
  if (value === 'unavailable') return 'unavailable';
  if (value === 'partial' || value === 'degraded') return 'partial';
  return 'unknown';
}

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
    return {
      source, status: 'unavailable', freshness: 'unknown', data: null, updated_at: null, reason: 'not_configured',
    };
  }
  let stat;
  try {
    stat = statSync(path);
  } catch {
    return {
      source, status: 'unavailable', freshness: 'unavailable', data: null, updated_at: null, reason: 'missing',
    };
  }
  const data = readJsonCached(path);
  if (data === null) {
    return {
      source,
      status: 'unavailable',
      freshness: 'unavailable',
      data: null,
      updated_at: new Date(stat.mtimeMs).toISOString(),
      reason: 'invalid_json',
    };
  }
  const ageMs = Math.max(0, now() - stat.mtimeMs);
  const status = Number.isFinite(maxAgeMs) && ageMs > maxAgeMs ? 'stale' : 'available';
  return {
    source,
    status,
    freshness: freshnessFromStatus(status),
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
  const presentSources = sources.filter(Boolean);
  if (presentSources.length && presentSources.every((source) => source.status === 'unavailable')) return 'unavailable';
  if (warnings.some((warning) => warning?.status === 'unavailable')) return 'partial';
  if (warnings.some((warning) => warning?.status === 'stale') || presentSources.some((source) => source.status === 'stale')) return 'stale';
  if (warnings.length || presentSources.some((source) => source.status !== 'available')) return 'partial';
  return 'ok';
}
