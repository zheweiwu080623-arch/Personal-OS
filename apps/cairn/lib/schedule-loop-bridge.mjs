// schedule-loop-bridge.mjs —— 把 Cairn 的 DDL / 外部通知推入 Mini Collaboration Loop 的 intake.jsonl。
//
// 开启方式：`SCHEDULE_LOOP_BRIDGE=on`（或 `1`）。不开则完全不影响 Cairn 现有行为。
//
// 数据流：任何经 `store.createNotification` 新建的通知（白名单来源）→
// `data/schedule-loop/intake.jsonl`（JSONL，稳定 id，幂等）→
// relay 侧 `schedule_agents.run_loop` 消费。
//
// 边界：
//   1) 只桥接白名单来源（ddl / mail / rss / ical / canvas / qq / connector:*），
//      Cairn 内部运维类通知（备份、同步失败等）不进学习日程；
//   2) 只写 loop 自己的 intake 文件，不写任何其它存储；
//   3) 日志只记条数，不把通知标题/正文写进日志。

import { createHash } from 'node:crypto';
import { appendFileSync, existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

export const BRIDGE_STATE_SCHEMA = 'personal-os.schedule-loop.bridge-state.v1';
export const INTAKE_SCHEMA = 'personal-os.schedule-loop.intake.v1';
export const BRIDGE_SOURCE_PREFIXES = Object.freeze([
  'ddl', 'mail', 'rss', 'ical', 'canvas', 'qq', 'connector:',
]);

export function bridgeEnabled(env = process.env) {
  const value = String(env.SCHEDULE_LOOP_BRIDGE || '').trim().toLowerCase();
  return value === 'on' || value === '1' || value === 'true';
}

export function isBridgeableSource(source = '') {
  const text = String(source || '').trim().toLowerCase();
  return BRIDGE_SOURCE_PREFIXES.some((prefix) => text.startsWith(prefix));
}

/** 稳定行 id：同一通知重复桥接也不会产生新任务（run_loop 按 id 幂等）。 */
export function intakeIdFor(notification = {}) {
  const source = String(notification.source || 'cairn');
  const anchor = String(notification.external_id || notification.notification_key || notification.title || '');
  const created = String(notification.created_at || '').slice(0, 10);
  const digest = createHash('sha256')
    .update(`${source}\u001f${anchor}\u001f${created}`, 'utf8')
    .digest('hex')
    .slice(0, 24);
  return `it_${digest}`;
}

/** 把一条通知折成 intake 行（纯函数，好测）。 */
export function makeIntakeLine(notification = {}, { now = () => new Date().toISOString() } = {}) {
  const title = String(notification.title || '').slice(0, 240);
  const message = String(notification.message || '').slice(0, 800);
  const text = [title, message].filter(Boolean).join('\n');
  const source = `cairn:${notification.source || 'notification'}`;
  const origin = String(notification.source || '').toLowerCase();
  const canvasOrDdl = origin.includes('canvas') || origin.includes('ddl');
  const line = {
    schema: INTAKE_SCHEMA,
    id: intakeIdFor(notification),
    ts: now(),
    source,
    text,
  };
  if (canvasOrDdl) {
    line.trigger = { kind: 'event', name: 'canvas_ddl' };
    line.payload = { trigger: { kind: 'event', name: 'canvas_ddl' } };
  }
  return line;
}

export function makeLearningIntakeLine(notification = {}, { now = () => new Date().toISOString() } = {}) {
  const title = String(notification.title || '').slice(0, 240);
  const message = String(notification.message || '').slice(0, 800);
  const text = [title, message].filter(Boolean).join('\n');
  if (!text) return null;
  const source = String(notification.source || '').toLowerCase();
  if (!source.includes('canvas')) return null;
  const anchor = String(notification.external_id || notification.notification_key || title);
  const digest = createHash('sha256')
    .update(`learning_canvas_change\u001f${notification.source || ''}\u001f${anchor}`, 'utf8')
    .digest('hex')
    .slice(0, 24);
  const ts = now();
  return {
    schema: INTAKE_SCHEMA,
    id: `trg_evt_learning_canvas_change_${digest}`,
    ts,
    source: `cairn:${notification.source || 'canvas'}`,
    task_type: 'learning',
    text: `学习通知：${text}`.slice(0, 1200),
    trigger: { kind: 'event', name: 'learning_canvas_change' },
    payload: {
      trigger: { kind: 'event', name: 'learning_canvas_change' },
      title: title || 'Canvas 作业 / 课程变化',
      external_id: notification.external_id || notification.notification_key || null,
      course_code: String(notification.course_code || notification.course || '').slice(0, 80) || null,
      due_at: notification.due_at || notification.deadline || null,
      url: notification.url || null,
      source: notification.source || 'canvas',
    },
  };
}

export function bridgeStatePath(dataDir) {
  return join(String(dataDir || ''), 'schedule-loop', 'bridge-state.json');
}

export function defaultIntakePath(dataDir) {
  return process.env.SCHEDULE_LOOP_INTAKE_PATH
    || join(String(dataDir || ''), 'schedule-loop', 'intake.jsonl');
}

export function createScheduleLoopBridge({ dataDir, log = () => {}, now = () => new Date().toISOString() } = {}) {
  if (!bridgeEnabled()) return null;
  const intakePath = defaultIntakePath(dataDir);
  const statePath = bridgeStatePath(dataDir);
  let pushed = 0;
  try {
    mkdirSync(join(dataDir, 'schedule-loop'), { recursive: true });
  } catch (error) {
    log(`[schedule-loop] 建桥接目录失败：${error && error.message}`);
    return null;
  }

  function writeState() {
    const state = {
      schema: BRIDGE_STATE_SCHEMA,
      enabled: true,
      mode: 'in-process',
      intake_path: intakePath,
      pushed_count: pushed,
      last_pushed_at: pushed ? now() : null,
    };
    const tmp = `${statePath}.tmp`;
    try {
      writeFileSync(tmp, `${JSON.stringify(state, null, 2)}\n`, 'utf8');
      renameSync(tmp, statePath);
    } catch { /* 状态文件写不动不阻断桥接 */ }
  }

  writeState();
  return {
    enabled: true,
    mode: 'in-process',
    intakePath,
    pushNotification(notification) {
      if (!notification || !isBridgeableSource(notification.source)) return false;
      const line = makeIntakeLine(notification, { now });
      try {
        appendFileSync(intakePath, `${JSON.stringify(line)}\n`, 'utf8');
        const learningLine = makeLearningIntakeLine(notification, { now });
        if (learningLine) {
          appendFileSync(intakePath, `${JSON.stringify(learningLine)}\n`, 'utf8');
        }
      } catch (error) {
        log(`[schedule-loop] 写 intake 失败：${error && error.message}`);
        return false;
      }
      pushed += 1;
      writeState();
      return true;
    },
    status() {
      return {
        schema: BRIDGE_STATE_SCHEMA,
        enabled: true,
        mode: 'in-process',
        intake_path: intakePath,
        pushed_count: pushed,
      };
    },
  };
}

/** sidecar 复用的持久游标（记录已桥接 id + 已处理到的 created_at 水位）。 */
export function readCursor(cursorPath) {
  try {
    if (!existsSync(cursorPath)) return { watermark: 0, seen: [] };
    const raw = JSON.parse(readFileSync(cursorPath, 'utf8'));
    return {
      watermark: Number(raw.watermark) || 0,
      seen: Array.isArray(raw.seen) ? raw.seen.slice(-500) : [],
    };
  } catch {
    return { watermark: 0, seen: [] };
  }
}

export function writeCursor(cursorPath, cursor) {
  const dir = join(cursorPath, '..');
  mkdirSync(dir, { recursive: true });
  const tmp = `${cursorPath}.tmp`;
  writeFileSync(tmp, `${JSON.stringify(cursor, null, 2)}\n`, 'utf8');
  // Windows 上 replace 偶发被扫描器占用：短重试，失败则等下一轮重写（游标不丢数据，最多重复扫一遍）。
  for (let attempt = 0; attempt < 5; attempt += 1) {
    try {
      renameSync(tmp, cursorPath);
      return true;
    } catch {
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 60 * (attempt + 1));
    }
  }
  return false;
}
