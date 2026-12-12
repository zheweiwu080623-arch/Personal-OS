// Course-assist execution boundary.
//
// The processor is intentionally allowed to read a lot of course material.  On
// Windows that can include synchronous PDF extraction inside the Node process,
// so course-assist gets one bounded worker process instead of running inline in
// the HTTP server.  This module owns only that course-specific lifecycle:
// idempotency, persisted status, timeout/cancel handling and restart recovery.

import { createHash, randomUUID } from 'node:crypto';
import { spawn } from 'node:child_process';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

export const COURSE_EXECUTIONS_KEY = 'course_assist_executions_v1';
export const COURSE_EXECUTION_SCHEMA = 'course_execution.v1';
export const DEFAULT_COURSE_TIMEOUT_MS = 15 * 60 * 1000;
export const MAX_COURSE_HISTORY = 50;

export const ACTIVE_COURSE_STATES = Object.freeze(['ACCEPTED', 'RUNNING']);
export const TERMINAL_COURSE_STATES = Object.freeze([
  'SUCCEEDED', 'FAILED', 'TIMED_OUT', 'INTERRUPTED',
]);

const TERMINAL = new Set(TERMINAL_COURSE_STATES);
const ACTIVE = new Set(ACTIVE_COURSE_STATES);
const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const DEFAULT_WORKER = join(ROOT, 'lib', 'course-assist-worker.mjs');

const iso = (ms) => new Date(ms).toISOString();
const nowMs = () => Date.now();

function canonical(value) {
  if (value === null || value === undefined) return value;
  if (Array.isArray(value)) return value.map(canonical);
  if (typeof value !== 'object') return value;
  const out = {};
  for (const key of Object.keys(value).sort()) {
    if (value[key] !== undefined) out[key] = canonical(value[key]);
  }
  return out;
}

/** Hash exactly the user-controlled action, not timestamps or process metadata. */
export function coursePayloadSha256({ input = {}, dryRun = true } = {}) {
  return createHash('sha256')
    .update(JSON.stringify(canonical({ input, dry_run: dryRun !== false })))
    .digest('hex');
}

function safeMessage(value, dataDir = '') {
  let text = String((value && value.message) || value || '未知错误').replace(/\s+/g, ' ').trim();
  if (text.length > 500) text = text.slice(0, 500) + '…';
  if (dataDir) text = text.split(String(dataDir)).join('<本地数据目录>');
  // Keep exception text useful without leaking an absolute personal path into
  // the status surface.  This is deliberately a display-layer guard only.
  text = text.replace(/[A-Za-z]:\\[^\s"'<>]+/g, '<本机路径>');
  return text;
}

function publicRecord(record, now = nowMs()) {
  if (!record) return null;
  const copy = {
    schema: COURSE_EXECUTION_SCHEMA,
    run_id: record.run_id,
    idempotency_key: record.idempotency_key,
    payload_sha256: record.payload_sha256,
    dry_run: record.dry_run !== false,
    status: record.status,
    stage: record.stage || record.status,
    accepted_at: record.accepted_at || null,
    started_at: record.started_at || null,
    updated_at: record.updated_at || null,
    finished_at: record.finished_at || null,
    elapsed_ms: record.started_at
      ? Math.max(0, now - (Date.parse(record.started_at) || now))
      : 0,
    progress_at: record.progress_at || null,
    result: record.result || null,
    error: record.error || null,
  };
  if (!TERMINAL.has(record.status)) {
    copy.active = true;
  } else {
    copy.active = false;
  }
  return copy;
}

function compactResult(out) {
  if (!out || typeof out !== 'object') return null;
  const actions = Array.isArray(out.actions) ? out.actions : [];
  return {
    ok: out.ok !== false,
    at: out.at || null,
    dry_run: out.dry_run !== false,
    ms: Number(out.ms) || 0,
    summary: out.summary || '',
    actions: actions.slice(0, 50).map((a) => ({
      type: a.type || '',
      status: a.status || '',
      summary: a.summary || '',
      target: a.target && a.target.path ? { kind: a.target.kind || 'file', path: a.target.path } : null,
    })),
  };
}

function parseState(raw) {
  try {
    const parsed = typeof raw === 'string' ? JSON.parse(raw) : raw;
    if (!parsed || !Array.isArray(parsed.records)) return { schema: COURSE_EXECUTION_SCHEMA, records: [] };
    return { schema: COURSE_EXECUTION_SCHEMA, records: parsed.records.filter((r) => r && r.run_id) };
  } catch {
    return { schema: COURSE_EXECUTION_SCHEMA, records: [] };
  }
}

/**
 * Create the course-only execution manager.
 *
 * `runWorker(payload, options)` must resolve to the raw actions returned by
 * modules/course-assist/run.js. `executeRaw(raw, options)` normalizes and, for
 * a real run, executes the actions through the existing processor executors.
 */
export function createCourseExecutionManager({
  store,
  runWorker,
  executeRaw,
  dataDir = '',
  workerPath = DEFAULT_WORKER,
  timeoutMs = DEFAULT_COURSE_TIMEOUT_MS,
  log = () => {},
  now = nowMs,
  randomId = randomUUID,
} = {}) {
  if (!store || typeof store.getSync !== 'function' || typeof store.setSync !== 'function') {
    throw new Error('course execution manager requires store.getSync/setSync');
  }
  if (typeof runWorker !== 'function') throw new Error('course execution manager requires runWorker');
  if (typeof executeRaw !== 'function') throw new Error('course execution manager requires executeRaw');

  const bootId = `${process.pid}:${now()}:${randomId()}`;
  const state = parseState(store.getSync(COURSE_EXECUTIONS_KEY, null));
  /** @type {Map<string, {controller: object, promise: Promise<object>}>} */
  const active = new Map();
  const lastOutputs = new Map();
  let initialized = false;

  function save() {
    state.records = state.records
      .slice()
      .sort((a, b) => String(b.accepted_at || '').localeCompare(String(a.accepted_at || '')))
      .slice(0, MAX_COURSE_HISTORY);
    store.setSync(COURSE_EXECUTIONS_KEY, JSON.stringify(state));
  }

  function findById(id) {
    return state.records.find((r) => r.run_id === id) || null;
  }

  function findByKey(key) {
    return state.records.find((r) => r.idempotency_key === key) || null;
  }

  function activeRecord() {
    return state.records.find((r) => ACTIVE.has(r.status)) || null;
  }

  function recoverInterrupted() {
    if (initialized) return;
    initialized = true;
    let changed = false;
    const at = now();
    for (const record of state.records) {
      if (!ACTIVE.has(record.status)) continue;
      if (record.owner_boot_id === bootId) continue;
      record.status = 'INTERRUPTED';
      record.stage = 'INTERRUPTED';
      record.updated_at = iso(at);
      record.finished_at = iso(at);
      record.error = {
        code: 'RESTARTED',
        message: 'Cairn 在执行期间重启；未自动重跑，请确认结果后重新发起。',
      };
      changed = true;
      log(`[course-execution] ${record.run_id} -> INTERRUPTED`);
    }
    if (changed) save();
  }
  recoverInterrupted();

  function update(record, patch) {
    Object.assign(record, patch || {});
    record.updated_at = iso(now());
    save();
  }

  function finish(record, status, { result = null, error = null } = {}) {
    if (!record || TERMINAL.has(record.status)) return;
    record.status = status;
    record.stage = status;
    record.finished_at = iso(now());
    record.result = result ? compactResult(result) : record.result || null;
    record.error = error ? {
      code: String(error.code || 'EXECUTION_FAILED'),
      message: safeMessage(error, dataDir),
    } : null;
    update(record, {});
  }

  function makeRecord(key, payload, hash) {
    const at = now();
    return {
      schema: COURSE_EXECUTION_SCHEMA,
      run_id: randomId(),
      idempotency_key: key,
      payload_sha256: hash,
      dry_run: payload.dryRun !== false,
      status: 'ACCEPTED',
      stage: 'ACCEPTED',
      accepted_at: iso(at),
      started_at: null,
      updated_at: iso(at),
      finished_at: null,
      progress_at: null,
      owner_pid: process.pid,
      owner_boot_id: bootId,
      result: null,
      error: null,
    };
  }

  function conflict(record, payloadHash) {
    return {
      ok: false,
      httpStatus: 409,
      error: '同一个幂等键对应了不同的执行参数；不会启动第二个任务。',
      execution: publicRecord(record, now()),
      conflict: {
        code: 'IDEMPOTENCY_PAYLOAD_MISMATCH',
        expected_payload_sha256: record.payload_sha256,
        actual_payload_sha256: payloadHash,
      },
    };
  }

  async function runRecord(record, payload, module) {
    const controller = {
      cancelled: false,
      timedOut: false,
      abort: null,
      child: null,
    };
    let timer = null;
    active.set(record.run_id, { controller, promise: null });
    update(record, {
      status: 'RUNNING',
      stage: 'RUNNING',
      started_at: iso(now()),
    });

    const promise = (async () => {
      try {
        const raw = await runWorker(payload, {
          record,
          workerPath,
          timeoutMs,
          onProgress: (stage) => {
            if (!TERMINAL.has(record.status)) {
              update(record, { stage: String(stage || 'RUNNING'), progress_at: iso(now()) });
            }
          },
          onProcess: (child) => { controller.child = child; },
          signal: {
            get aborted() { return controller.cancelled || controller.timedOut; },
            addEventListener: (type, fn) => {
              if (type !== 'abort') return;
              controller.abort = fn;
            },
          },
        });
        if (controller.timedOut) {
          finish(record, 'TIMED_OUT', { error: { code: 'TIMEOUT', message: '执行超过时间上限，已终止；未自动重跑。' } });
          return;
        }
        if (controller.cancelled) {
          finish(record, 'INTERRUPTED', { error: { code: 'CANCELLED', message: '执行已由用户停止；未自动重跑。' } });
          return;
        }
        const out = await executeRaw(raw, {
          dryRun: payload.dryRun !== false,
          module,
          startedAt: record.started_at ? Date.parse(record.started_at) : now(),
        });
        lastOutputs.set(record.run_id, out);
        if (out && out.ok === false) {
          finish(record, 'FAILED', {
            result: out,
            error: { code: 'PROCESSOR_FAILED', message: out.error || '课程辅助没有完成。' },
          });
        } else {
          finish(record, 'SUCCEEDED', { result: out });
          log(`[course-execution] ${record.run_id} SUCCEEDED ${record.result?.summary || ''}`);
        }
      } catch (e) {
        if (controller.timedOut) {
          finish(record, 'TIMED_OUT', { error: { code: 'TIMEOUT', message: '执行超过时间上限，已终止；未自动重跑。' } });
        } else if (controller.cancelled) {
          finish(record, 'INTERRUPTED', { error: { code: 'CANCELLED', message: '执行已由用户停止；未自动重跑。' } });
        } else {
          finish(record, 'FAILED', {
            error: { code: 'WORKER_FAILED', message: safeMessage(e, dataDir) },
          });
        }
      } finally {
        if (timer) clearTimeout(timer);
        active.delete(record.run_id);
      }
      return record;
    })();

    const activeEntry = active.get(record.run_id);
    if (activeEntry) activeEntry.promise = promise;
    timer = setTimeout(() => {
      if (TERMINAL.has(record.status)) return;
      controller.timedOut = true;
      try { controller.abort && controller.abort(); } catch { /* ignore */ }
      // A test worker or a platform-level kill failure must still yield a
      // terminal record; the process runner also receives the same signal.
      finish(record, 'TIMED_OUT', {
        error: { code: 'TIMEOUT', message: '执行超过时间上限，已终止；未自动重跑。' },
      });
    }, Math.max(20, Number(timeoutMs) || DEFAULT_COURSE_TIMEOUT_MS));

    return promise;
  }

  async function start({
    idempotencyKey = '',
    input = {},
    dryRun = true,
    background = false,
    module = null,
  } = {}) {
    const key = String(idempotencyKey || '').trim();
    const payload = { input: canonical(input || {}), dryRun: dryRun !== false };
    const hash = coursePayloadSha256(payload);
    // Internal callers (for example the daily scheduler) do not have a browser
    // key. Give each such invocation a fresh key; same-payload active dedupe
    // below still prevents a second concurrent execution.
    const generatedKey = `internal:${randomId()}`;
    const effectiveKey = key || generatedKey;
    const existingByKey = findByKey(effectiveKey);

    if (existingByKey && existingByKey.payload_sha256 !== hash) {
      return conflict(existingByKey, hash);
    }
    if (existingByKey) {
      const entry = active.get(existingByKey.run_id);
      const output = lastOutputs.get(existingByKey.run_id) || null;
      if (background || !entry || TERMINAL.has(existingByKey.status)) {
        return {
          ok: !TERMINAL.has(existingByKey.status) || existingByKey.status === 'SUCCEEDED',
          httpStatus: background && ACTIVE.has(existingByKey.status) ? 202 : 200,
          replayed: true,
          execution: publicRecord(existingByKey, now()),
          output,
        };
      }
      await entry.promise;
      return {
        ok: existingByKey.status === 'SUCCEEDED',
        httpStatus: existingByKey.status === 'SUCCEEDED' ? 200 : 400,
        replayed: true,
        execution: publicRecord(existingByKey, now()),
        output: lastOutputs.get(existingByKey.run_id) || null,
        error: existingByKey.error || null,
      };
    }

    // Different key, same action, while the action is active: the backend
    // still returns the original execution. A new key is only able to start
    // another operation after the original reaches a terminal state.
    const duplicateActive = state.records.find((r) => ACTIVE.has(r.status) && r.payload_sha256 === hash);
    if (duplicateActive) {
      const entry = active.get(duplicateActive.run_id);
      if (background || !entry) {
        return {
          ok: true,
          httpStatus: 202,
          replayed: true,
          execution: publicRecord(duplicateActive, now()),
          output: lastOutputs.get(duplicateActive.run_id) || null,
        };
      }
      await entry.promise;
      return {
        ok: duplicateActive.status === 'SUCCEEDED',
        httpStatus: duplicateActive.status === 'SUCCEEDED' ? 200 : 400,
        replayed: true,
        execution: publicRecord(duplicateActive, now()),
        output: lastOutputs.get(duplicateActive.run_id) || null,
        error: duplicateActive.error || null,
      };
    }

    const record = makeRecord(effectiveKey, payload, hash);
    state.records.unshift(record);
    save();
    const promise = runRecord(record, payload, module);
    if (background) {
      // Do not surface a rejected promise to the HTTP handler. The record is
      // the durable source of truth for later polling.
      promise.catch((e) => log(`[course-execution] background error: ${safeMessage(e, dataDir)}`));
      return {
        ok: true,
        httpStatus: 202,
        accepted: true,
        execution: publicRecord(record, now()),
      };
    }
    await promise;
    return {
      ok: record.status === 'SUCCEEDED',
      httpStatus: record.status === 'SUCCEEDED' ? 200 : 400,
      execution: publicRecord(record, now()),
      output: lastOutputs.get(record.run_id) || null,
      error: record.error || null,
    };
  }

  function current({ includeTerminal = true } = {}) {
    recoverInterrupted();
    const record = activeRecord()
      || (includeTerminal
        ? state.records.find((r) => TERMINAL.has(r.status)) || null
        : null);
    return publicRecord(record, now());
  }

  function get(runId) {
    recoverInterrupted();
    return publicRecord(findById(String(runId || '')), now());
  }

  function cancel(runId) {
    recoverInterrupted();
    const record = findById(String(runId || ''));
    if (!record) return { ok: false, httpStatus: 404, error: '没有这个执行记录。' };
    if (TERMINAL.has(record.status)) {
      return { ok: false, httpStatus: 409, error: '执行已经结束，不能再停止。', execution: publicRecord(record, now()) };
    }
    const entry = active.get(record.run_id);
    if (entry) {
      entry.controller.cancelled = true;
      try { entry.controller.abort && entry.controller.abort(); } catch { /* ignore */ }
    }
    update(record, { stage: 'INTERRUPTED_REQUESTED' });
    // The worker's close handler normally finishes the record. Mark it now so
    // the UI never keeps a spinner forever if a platform kill is unavailable.
    finish(record, 'INTERRUPTED', { error: { code: 'CANCELLED', message: '执行已由用户停止；未自动重跑。' } });
    return { ok: true, httpStatus: 200, execution: publicRecord(record, now()) };
  }

  function history(limit = 20) {
    recoverInterrupted();
    return state.records.slice(0, Math.max(1, Math.min(MAX_COURSE_HISTORY, Number(limit) || 20)))
      .map((r) => publicRecord(r, now()));
  }

  return { start, current, get, cancel, history };
}

/**
 * Launch the course worker and collect one bounded JSON result.
 *
 * The worker gets a JSON envelope on stdin.  stdout/stderr are accumulated
 * with hard byte caps; a timeout or abort kills the process tree.  Keeping this
 * helper separate makes the manager testable with an in-memory worker.
 */
export function runCourseWorker(payload, {
  workerPath = DEFAULT_WORKER,
  timeoutMs = DEFAULT_COURSE_TIMEOUT_MS,
  signal = null,
  onProgress = null,
  onProcess = null,
  maxOutputBytes = 8 * 1024 * 1024,
} = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, [workerPath], {
      cwd: ROOT,
      windowsHide: true,
      stdio: ['pipe', 'pipe', 'pipe'],
      env: process.env,
    });
    if (onProcess) onProcess(child);
    let stdout = '';
    let stderr = '';
    let settled = false;
    let timer = null;

    const killTree = () => {
      if (!child.pid || child.killed) return;
      if (process.platform === 'win32') {
        const killer = spawn('taskkill.exe', ['/PID', String(child.pid), '/T', '/F'], {
          windowsHide: true, stdio: 'ignore',
        });
        killer.on('error', () => { try { child.kill(); } catch { /* ignore */ } });
      } else {
        try { child.kill('SIGKILL'); } catch { /* ignore */ }
      }
    };
    const stop = () => {
      if (timer) clearTimeout(timer);
      killTree();
    };
    const onAbort = () => {
      if (settled) return;
      settled = true;
      stop();
      reject(Object.assign(new Error('课程辅助执行已停止'), { code: 'ABORTED' }));
    };
    if (signal && typeof signal.addEventListener === 'function') {
      signal.addEventListener('abort', onAbort);
    }
    timer = setTimeout(() => {
      if (settled) return;
      settled = true;
      stop();
      reject(Object.assign(new Error('课程辅助执行超时'), { code: 'TIMEOUT' }));
    }, Math.max(20, Number(timeoutMs) || DEFAULT_COURSE_TIMEOUT_MS));

    const push = (which, chunk) => {
      if (settled) return;
      const text = String(chunk);
      if (which === 'out') stdout += text; else stderr += text;
      if (Buffer.byteLength(stdout) + Buffer.byteLength(stderr) > maxOutputBytes) {
        settled = true;
        stop();
        reject(Object.assign(new Error('课程辅助输出超过安全上限'), { code: 'OUTPUT_LIMIT' }));
      } else if (which === 'out' && onProgress) {
        for (const line of text.split(/\r?\n/)) {
          const m = /^__CAIRN_PROGRESS__\s+(.+)$/.exec(line);
          if (m) onProgress(m[1]);
        }
      }
    };
    child.stdout.on('data', (chunk) => push('out', chunk));
    child.stderr.on('data', (chunk) => push('err', chunk));
    child.on('error', (e) => {
      if (settled) return;
      settled = true;
      stop();
      reject(e);
    });
    child.on('close', (code, sig) => {
      if (settled) return;
      settled = true;
      if (timer) clearTimeout(timer);
      const marker = stdout.split(/\r?\n/).find((line) => line.startsWith('__CAIRN_COURSE_RESULT__ '));
      if (!marker) {
        reject(new Error(`课程辅助子进程没有返回结果（exit=${code ?? '?'} signal=${sig || ''}）`));
        return;
      }
      try {
        const parsed = JSON.parse(marker.slice('__CAIRN_COURSE_RESULT__ '.length));
        if (!parsed || parsed.ok !== true) {
          reject(new Error((parsed && parsed.error) || '课程辅助子进程失败'));
        } else {
          resolve(parsed.raw);
        }
      } catch (e) {
        reject(new Error(`课程辅助子进程结果无法解析：${safeMessage(e)}`));
      }
    });
    try {
      child.stdin.end(JSON.stringify(payload));
    } catch (e) {
      if (!settled) {
        settled = true;
        stop();
        reject(e);
      }
    }
  });
}
