// routes/schedule-loop.mjs —— Mini Collaboration Loop 的人机接管界面
//
//   GET  /api/schedule-loop             → UOS 侧导出的脱敏投影（只读）
//   GET  /api/schedule-loop/blocks      → 已生效日程块的只读事件条目（毫秒级文件直读）
//   POST /api/schedule-loop/decision    → 人类决策（approve / reject / rollback）写入 inbox
//   POST /api/schedule-loop/completion  → 完成 / 延期事件写入 inbox，回流给循环
//   POST /api/schedule-loop/envelope    → TaskEnvelope 直投，追加到 intake.jsonl
//
// 边界纪律：
//   1) Cairn 只读投影、只写 inbox 决策文件，绝不直接改动 UOS 的台账；
//   2) 投影缺失时报 os_available:false，不伪造数据；
//   3) 决策内容只允许白名单字段，超限即拒绝。

import { createHash, randomUUID } from 'node:crypto';
import { appendFileSync, existsSync, mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

import { appliedBlockEntries, readJsonCached } from '../schedule-loop-view.mjs';

const ALLOWED_DECISIONS = Object.freeze(['approve', 'reject', 'rollback']);
const ALLOWED_COMPLETION_ACTIONS = Object.freeze(['complete', 'postpone']);
const TASK_ID_RE = /^task_[A-Za-z0-9]{4,64}$/;

export function createScheduleLoopRoutes({ sendJson, sendError, readBody, dataDir }) {
  function projectionPath() {
    return (
      process.env.SCHEDULE_LOOP_PROJECTION_PATH
      || join(
        dataDir,
        '..',
        '..',
        'systems',
        'university-os',
        'personal',
        'schedule_loop',
        'proposal_view.json',
      )
    );
  }

  function blocksPath() {
    return (
      process.env.SCHEDULE_LOOP_BLOCKS_PATH
      || join(
        dataDir,
        '..',
        '..',
        'systems',
        'university-os',
        'personal',
        'schedule_loop',
        'schedule_loop_blocks.json',
      )
    );
  }

  function intakePath() {
    return process.env.SCHEDULE_LOOP_INTAKE_PATH || join(dataDir, 'schedule-loop', 'intake.jsonl');
  }

  function inboxDir() {
    return process.env.SCHEDULE_LOOP_INBOX_DIR || join(dataDir, 'schedule-loop-inbox');
  }

  function readProjection() {
    const path = projectionPath();
    const view = readJsonCached(path);
    if (!view) {
      return { ok: false, os_available: false, error: 'schedule-loop projection not available' };
    }
    if (view.schema !== 'personal-os.schedule-loop.view.v1') {
      return { ok: false, os_available: false, error: 'schedule-loop projection schema mismatch' };
    }
    return { ok: true, os_available: true, view };
  }

  function readBlocks() {
    const entries = appliedBlockEntries(blocksPath());
    return { ok: true, blocks: entries };
  }

  async function recordDecision(req, res) {
    const body = await readBody(req);
    const decision = String(body?.decision || '').trim();
    if (!ALLOWED_DECISIONS.includes(decision)) {
      return sendJson(res, 400, { ok: false, error: 'decision must be approve | reject | rollback' });
    }
    const changesetId = String(body?.changeset_id || '').trim();
    const snapshotId = String(body?.snapshot_id || '').trim();
    if (decision !== 'rollback' && !changesetId) {
      return sendJson(res, 400, { ok: false, error: 'changeset_id is required' });
    }
    if (decision === 'rollback' && !snapshotId) {
      return sendJson(res, 400, { ok: false, error: 'snapshot_id is required' });
    }
    const payload = {
      schema: 'personal-os.schedule-loop.decision.v1',
      ts: new Date().toISOString(),
      decision,
      changeset_id: changesetId || null,
      snapshot_id: snapshotId || null,
      note: String(body?.note || '').slice(0, 500),
      edited_diff: body?.edited_diff || null,
    };
    const dir = inboxDir();
    mkdirSync(dir, { recursive: true });
    const file = join(dir, `${Date.now()}-${randomUUID()}.json`);
    writeFileSync(file, `${JSON.stringify(payload, null, 2)}\n`, 'utf8');
    return sendJson(res, 200, { ok: true, inbox_file: file });
  }

  async function recordCompletion(req, res) {
    const body = await readBody(req);
    const action = String(body?.action || '').trim();
    if (!ALLOWED_COMPLETION_ACTIONS.includes(action)) {
      return sendJson(res, 400, { ok: false, error: 'action must be complete | postpone' });
    }
    const taskId = String(body?.task_id || '').trim();
    if (!TASK_ID_RE.test(taskId)) {
      return sendJson(res, 400, { ok: false, error: 'task_id 形状不对（应该形如 task_xxxxxxxx）' });
    }
    const payload = {
      schema: 'personal-os.schedule-loop.completion.v1',
      ts: new Date().toISOString(),
      action,
      task_id: taskId,
      note: String(body?.note || '').slice(0, 500),
      source: 'cairn',
    };
    const dir = inboxDir();
    mkdirSync(dir, { recursive: true });
    const file = join(dir, `${Date.now()}-${randomUUID()}.json`);
    writeFileSync(file, `${JSON.stringify(payload, null, 2)}\n`, 'utf8');
    return sendJson(res, 200, { ok: true, inbox_file: file });
  }

  async function recordEnvelope(req, res) {
    const body = await readBody(req);
    const text = String(body?.objective || body?.text || '').trim();
    if (!text) {
      return sendJson(res, 400, { ok: false, error: 'objective 不能为空' });
    }
    if (text.length > 2000) {
      return sendJson(res, 400, { ok: false, error: 'objective 过长（上限 2000 字）' });
    }
    const idempotencyKey = body?.idempotency_key
      ? String(body.idempotency_key).slice(0, 64)
      : `it_${createHash('sha256').update(text, 'utf8').digest('hex').slice(0, 24)}`;
    const line = {
      schema: 'personal-os.schedule-loop.intake.v1',
      id: idempotencyKey,
      ts: new Date().toISOString(),
      source: body?.source || 'cairn',
      text,
    };
    appendFileSync(intakePath(), `${JSON.stringify(line)}\n`, 'utf8');
    return sendJson(res, 200, { ok: true, idempotency_key: idempotencyKey });
  }

  return {
    handle(req, res, url) {
      if (url.pathname === '/api/schedule-loop' && req.method === 'GET') {
        return sendJson(res, 200, readProjection());
      }
      if (url.pathname === '/api/schedule-loop/blocks' && req.method === 'GET') {
        return sendJson(res, 200, readBlocks());
      }
      if (url.pathname === '/api/schedule-loop/decision' && req.method === 'POST') {
        return recordDecision(req, res);
      }
      if (url.pathname === '/api/schedule-loop/completion' && req.method === 'POST') {
        return recordCompletion(req, res);
      }
      if (url.pathname === '/api/schedule-loop/envelope' && req.method === 'POST') {
        return recordEnvelope(req, res);
      }
      return sendError(res, 404, 'schedule-loop route not found');
    },
  };
}
