// schedule-loop-bridge-sidecar.mjs —— 只读 sidecar 桥接器。
//
// 用途：给「已经在运行的 Cairn 实例」（例如托盘守护的老进程、没有
// SCHEDULE_LOOP_BRIDGE 环境变量的实例）接上同一个数据流。它只轮询
// `GET /api/state` 里的 notifications（只读），把白名单来源的新通知折成
// intake 行写进 intake.jsonl —— 与进程内桥接（lib/schedule-loop-bridge.mjs）
// 共用同一套白名单与行构造逻辑。
//
// 环境变量：
//   CAIRN_URL                     默认 http://127.0.0.1:3210
//   SCHEDULE_LOOP_INTAKE_PATH     默认 <cairn>/data/schedule-loop/intake.jsonl
//   SCHEDULE_LOOP_BRIDGE_CURSOR   默认 <intake 同目录>/bridge-cursor.json
//   SCHEDULE_LOOP_BRIDGE_POLL_MS  默认 15000

import { appendFileSync, existsSync, mkdirSync, renameSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  BRIDGE_STATE_SCHEMA, bridgeStatePath, defaultIntakePath, isBridgeableSource,
  makeIntakeLine, readCursor, writeCursor,
} from '../lib/schedule-loop-bridge.mjs';

const CAIRN_DIR = join(dirname(fileURLToPath(import.meta.url)), '..');
const DATA_DIR = process.env.SCHEDULE_LOOP_CAIRN_DATA_DIR || join(CAIRN_DIR, 'data');
const CAIRN_URL = process.env.CAIRN_URL || 'http://127.0.0.1:3210';
const INTAKE_PATH = process.env.SCHEDULE_LOOP_INTAKE_PATH || defaultIntakePath(DATA_DIR);
const CURSOR_PATH = process.env.SCHEDULE_LOOP_BRIDGE_CURSOR
  || join(dirname(INTAKE_PATH), 'bridge-cursor.json');
const STATE_PATH = process.env.SCHEDULE_LOOP_BRIDGE_STATE || bridgeStatePath(DATA_DIR);
const POLL_MS = Math.max(3000, Number(process.env.SCHEDULE_LOOP_BRIDGE_POLL_MS) || 15000);
const FETCH_TIMEOUT_MS = 10000;

mkdirSync(dirname(INTAKE_PATH), { recursive: true });

function log(message) {
  const line = `[schedule-loop-sidecar] ${new Date().toISOString()} ${message}`;
  if (process.env.SCHEDULE_LOOP_BRIDGE_QUIET !== '1') console.log(line);
}

function writeState(pushed, healthy) {
  const payload = {
    schema: BRIDGE_STATE_SCHEMA,
    enabled: true,
    mode: 'sidecar',
    cairn_url: CAIRN_URL,
    intake_path: INTAKE_PATH,
    pushed_count: pushed,
    healthy,
    updated_at: new Date().toISOString(),
  };
  const tmp = `${STATE_PATH}.tmp`;
  try {
    writeFileSync(tmp, `${JSON.stringify(payload, null, 2)}\n`, 'utf8');
    renameSync(tmp, STATE_PATH);
  } catch { /* 状态文件写不动不影响桥接 */ }
}

async function fetchState() {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);
  try {
    const response = await fetch(`${CAIRN_URL}/api/state`, { signal: controller.signal });
    if (!response.ok) return null;
    return await response.json();
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

let pushed = 0;
let lastStateOk = null;

async function tick() {
  const payload = await fetchState();
  if (!payload || !Array.isArray(payload.notifications)) {
    writeState(pushed, false);
    if (lastStateOk !== false) log(`读不到 Cairn（${CAIRN_URL}/api/state），下轮重试`);
    lastStateOk = false;
    return;
  }
  lastStateOk = true;
  // 首次运行建立基线：只接“之后新增”的通知，绝不把历史通知重放进 intake。
  const firstRun = !existsSync(CURSOR_PATH);
  const cursor = readCursor(CURSOR_PATH);
  const created = (n) => Number(n && n.created_at) || 0;
  const candidates = payload.notifications
    .filter((n) => isBridgeableSource(n && n.source))
    .filter((n) => !firstRun && created(n) > cursor.watermark)
    .sort((a, b) => created(a) - created(b));
  let appended = 0;
  for (const notification of candidates) {
    const line = makeIntakeLine(notification);
    if (cursor.seen.includes(line.id)) continue;
    try {
      appendFileSync(INTAKE_PATH, `${JSON.stringify(line)}\n`, 'utf8');
    } catch (error) {
      log(`写 intake 失败：${error && error.message}`);
      break;
    }
    cursor.seen.push(line.id);
    pushed += 1;
    appended += 1;
  }
  if (appended) {
    writeCursor(CURSOR_PATH, { watermark: cursor.watermark, seen: cursor.seen });
    log(`已桥接 ${appended} 条新通知（累计 ${pushed}）`);
  }
  if (firstRun || candidates.length) {
    const all = payload.notifications.filter((n) => isBridgeableSource(n && n.source));
    const maxCreated = all.length ? Math.max(...all.map(created)) : 0;
    cursor.watermark = Math.max(cursor.watermark, maxCreated);
    writeCursor(CURSOR_PATH, { watermark: cursor.watermark, seen: cursor.seen });
  }
  writeState(pushed, true);
}

log(`sidecar 桥接启动：Cairn=${CAIRN_URL} intake=${INTAKE_PATH}`);
await tick().catch((error) => log(`首轮失败：${error && error.message}`));
setInterval(() => { tick().catch(() => {}); }, POLL_MS);
