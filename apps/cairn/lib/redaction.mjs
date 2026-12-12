// Small shared redaction boundary for Cairn's API, notifications and diagnostics.

import { basename } from 'node:path';

const REDACTED = '[REDACTED]';
const LOCAL_PATH_REDACTED = '[LOCAL_PATH_REDACTED]';
const SECRET_KEY_RE = /(api[_-]?key|access[_-]?token|refresh[_-]?token|developer[_-]?token|user[_-]?token|token|password|passwd|authorization|session[_-]?cookie|secret|key)$/i;
const PATH_KEY_RE = /(path|file|filename|attachment|outbox|directory|dir)$/i;
const URL_KEY_RE = /(url|uri|endpoint|href)$/i;
const SECRET_QUERY_RE = /^(token|access_token|refresh_token|api_key|apikey|key|secret|password|signature|sig|auth|authorization|x-amz-signature)$/i;

export function redactUrl(value) {
  const raw = String(value ?? '');
  try {
    const u = new URL(raw);
    if (u.username || u.password) {
      u.username = '[REDACTED]';
      u.password = '';
    }
    for (const key of [...u.searchParams.keys()]) {
      if (SECRET_QUERY_RE.test(key)) u.searchParams.set(key, REDACTED);
    }
    return u.toString();
  } catch {
    return raw.replace(/(\b[a-z][a-z0-9+.-]*:\/\/)([^/\s@]+)@/gi, '$1[REDACTED]@');
  }
}

export function redactText(value) {
  let text = String(value ?? '');
  text = text.replace(/(File\s+")[^"]+(",\s*line\s+\d+)/gi, `$1${LOCAL_PATH_REDACTED}$2`);
  text = text.replace(/\b(authorization\s*[:=]\s*)(?:bearer\s+)?[^\s,;]+/gi, `$1${REDACTED}`);
  text = text.replace(/\bBearer\s+[A-Za-z0-9._~+/=-]+/gi, `Bearer ${REDACTED}`);
  text = text.replace(/\b(api[_-]?key|access[_-]?token|refresh[_-]?token|developer[_-]?token|user[_-]?token|token|password|passwd|secret|authorization)\s*[:=]\s*(?:"[^"]*"|'[^']*'|[^\s,;&]+)/gi, '$1=[REDACTED]');
  text = text.replace(/(\b[a-z][a-z0-9+.-]*:\/\/)([^/\s@]+)@/gi, '$1[REDACTED]@');
  text = text.replace(/([?&](?:token|access_token|refresh_token|api_key|apikey|key|secret|password|signature|sig|auth|authorization|x-amz-signature)=)[^&\s]+/gi, '$1[REDACTED]');
  text = text.replace(/(?:[A-Za-z]:\\Users\\|\/Users\/|\/home\/)[^\s"'<>]+/gi, LOCAL_PATH_REDACTED);
  text = text.replace(/\b[A-Za-z]:\\[^\s"'<>]+/g, LOCAL_PATH_REDACTED);
  return text;
}

export function redactHeaders(headers) {
  const out = {};
  for (const [key, value] of Object.entries(headers || {})) {
    out[key] = SECRET_KEY_RE.test(key) ? REDACTED : redactText(value);
  }
  return out;
}

export function redactObject(value, depth = 0, maxDepth = 8) {
  if (depth >= maxDepth) return REDACTED;
  if (Array.isArray(value)) return value.map((v) => redactObject(v, depth + 1, maxDepth));
  if (value && typeof value === 'object') {
    const out = {};
    for (const [key, item] of Object.entries(value)) {
      if (SECRET_KEY_RE.test(key)) out[key] = REDACTED;
      else if (PATH_KEY_RE.test(key) && typeof item === 'string') out[key] = LOCAL_PATH_REDACTED;
      else if (URL_KEY_RE.test(key) && typeof item === 'string') out[key] = redactUrl(item);
      else out[key] = redactObject(item, depth + 1, maxDepth);
    }
    return out;
  }
  return typeof value === 'string' ? redactText(value) : value;
}

export function redactError(error, limit = 300) {
  return redactText(error instanceof Error ? `${error.name}: ${error.message}` : error).slice(0, limit);
}

export function publicCodexSnapshot(snapshot = {}) {
  const { home: _home, automations = [], error, ...safe } = snapshot;
  return {
    ...safe,
    home_configured: Boolean(snapshot.home),
    automations: automations.map(({ path: _path, prompt, ...item }) => ({
      ...item, prompt: prompt ? redactText(prompt) : prompt,
    })),
    error: error ? redactText(error) : error,
  };
}

export function publicPlanExport(value) {
  if (!value) return value;
  const names = (items) => (Array.isArray(items) ? items : [])
    .map((item) => basename(String(item || ''))).filter(Boolean);
  return { ...value, paths: names(value.paths), exports: names(value.exports) };
}

export function installConsoleRedaction(target = console) {
  for (const method of ['log', 'info', 'warn', 'error', 'debug']) {
    const original = target[method]?.bind(target);
    if (!original) continue;
    target[method] = (...args) => original(...args.map((value) => {
      if (typeof value === 'string') return redactText(value);
      if (value instanceof Error) return redactError(value);
      return redactObject(value);
    }));
  }
}

export { REDACTED, LOCAL_PATH_REDACTED };
