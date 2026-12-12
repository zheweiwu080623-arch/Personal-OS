import { statSync } from 'node:fs';
import { join } from 'node:path';

/** Build the process/data health envelope from values that were actually read. */
export function buildHealthSnapshot({
  app, pid, port, node, platform, startedAt, logPath, pubDir,
  watch, autostart, store, now = Date.now(),
}) {
  const stateOf = (ok, warn = false, idle = false) => (
    ok ? (warn ? 'warn' : 'ok') : (idle ? 'idle' : 'error')
  );
  let counts = null;
  let databaseError = '';
  try {
    counts = {
      tasks: store.listTasks().length,
      notifications: store.listNotifications().length,
      pending: store.listPending().length,
    };
  } catch (error) {
    databaseError = String((error && error.message) || error);
  }
  const auto = autostart || {};
  const checks = {
    core: 'ok',
    database: databaseError ? 'error' : 'ok',
    canvas_watch: stateOf(Boolean(watch.enabled), Boolean(watch.last_error), !watch.enabled),
    autostart: auto.supported === false ? 'unknown' : (auto.enabled ? 'ok' : 'warn'),
  };
  const interval = Math.max(1, Number(watch.interval_hours) || 3);
  const last = watch.last_run ? new Date(watch.last_run).getTime() : 0;
  return {
    ok: checks.core === 'ok' && checks.database === 'ok',
    checks,
    app,
    pid,
    port,
    node,
    platform,
    started_at: new Date(startedAt).toISOString(),
    uptime_sec: Math.round((now - startedAt) / 1000),
    log_path: logPath,
    canvas_watch: {
      enabled: Boolean(watch.enabled),
      interval_hours: interval,
      last_run: watch.last_run || null,
      next_run: new Date(last ? last + interval * 3600000 : startedAt + 90000).toISOString(),
      last_error: watch.last_error || null,
      last_result: watch.last_result || null,
    },
    autostart: auto,
    counts: counts || { tasks: null, notifications: null, pending: null },
    database_error: databaseError || null,
    ui: {
      version: ['index.html', 'app.js', 'styles.css', 'vm-bridge.js']
        .map((file) => { try { return Math.round(statSync(join(pubDir, file)).mtimeMs); } catch { return 0; } })
        .join('-'),
    },
    server_time: now,
  };
}
