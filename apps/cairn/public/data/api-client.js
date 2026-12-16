export class ApiError extends Error {
  constructor(status, message, payload = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.payload = payload;
  }
}

function queryString(query = {}) {
  const params = new URLSearchParams();
  for (const [key, raw] of Object.entries(query || {})) {
    if (raw === undefined || raw === null || raw === '') continue;
    const value = Array.isArray(raw) ? raw.filter(Boolean).join(',') : String(raw);
    if (value) params.set(key, value);
  }
  const encoded = params.toString();
  return encoded ? `?${encoded}` : '';
}

export class ApiClient {
  #baseUrl;
  #fetch;
  #headers;

  constructor({
    baseUrl = '',
    fetchImpl = globalThis.fetch?.bind(globalThis),
    headers = {},
  } = {}) {
    if (typeof fetchImpl !== 'function') throw new TypeError('ApiClient requires fetch');
    this.#baseUrl = String(baseUrl || '').replace(/\/$/, '');
    this.#fetch = fetchImpl;
    this.#headers = { Accept: 'application/json', ...headers };
  }

  async request(path, {
    method = 'GET',
    body,
    query,
    signal,
    headers = {},
  } = {}) {
    const cleanPath = String(path || '');
    if (!cleanPath.startsWith('/api/')) throw new TypeError('ApiClient only accepts /api/* paths');
    const url = `${this.#baseUrl}${cleanPath}${queryString(query)}`;
    const init = {
      method: String(method).toUpperCase(),
      headers: { ...this.#headers, ...headers },
      ...(signal ? { signal } : {}),
    };
    if (body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(body);
    }
    const response = await this.#fetch(url, init);
    const contentType = response.headers?.get?.('content-type') || '';
    const payload = response.status === 204
      ? null
      : contentType.includes('json')
        ? await response.json()
        : await response.text();
    if (!response.ok) {
      const message = payload && typeof payload === 'object'
        ? payload.error || payload.message
        : String(payload || '').slice(0, 500);
      throw new ApiError(response.status, message || `Request failed (${response.status})`, payload);
    }
    return payload;
  }

  get(path, options = {}) {
    return this.request(path, { ...options, method: 'GET' });
  }

  post(path, body = {}, options = {}) {
    return this.request(path, { ...options, method: 'POST', body });
  }
}
