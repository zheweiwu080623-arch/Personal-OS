// schedule-loop-view.mjs —— Cairn 直接读取已落盘的脱敏 JSON 投影。
//
// runner / writeback 已经把 proposal_view.json 与 schedule_loop_blocks.json
// 写好，因此前端刷新不需要冷启动 Python 子进程：这里按 mtime 缓存读取，
// 命中时是亚毫秒级。uos.read 的 schedule_loop 视图仅作降级备用。

import { existsSync, readFileSync, statSync } from 'node:fs';

const cache = new Map();

export function readJsonCached(path) {
  if (!path || !existsSync(path)) return null;
  const stat = statSync(path, { bigint: true });
  const key = String(path);
  const mtimeNs = stat.mtimeNs.toString();
  const size = stat.size.toString();
  const hit = cache.get(key);
  const mtimeMs = Number(stat.mtimeNs / 1_000_000n);
  const recentWrite = !Number.isFinite(mtimeMs) || Math.abs(Date.now() - mtimeMs) < 100;
  // Windows may keep the same timestamp for two writes inside its clock
  // quantum.  For a just-written file, compare bytes once; older unchanged
  // files stay a pure stat-only cache hit.
  if (hit && hit.mtimeNs === mtimeNs && hit.size === size && !recentWrite) return hit.payload;
  try {
    const raw = readFileSync(path, 'utf8');
    if (hit && hit.mtimeNs === mtimeNs && hit.size === size && hit.raw === raw) return hit.payload;
    const payload = JSON.parse(raw);
    cache.set(key, { mtimeNs, size, raw, payload });
    return payload;
  } catch {
    cache.delete(key);
    return null;
  }
}

/**
 * 把已生效的日程块折成“只读事件条目”供日程聚合层合并展示。
 *
 * writeback 只回写 Applied 之后的当前台账，因此 blocks 文件里的块即是
 * “已审批通过并生效”的结果；这里只排除已移除与人类锁定的块。
 */
export function appliedBlockEntries(blocksPath) {
  const payload = readJsonCached(blocksPath);
  const blocks = (payload && Array.isArray(payload.blocks)) ? payload.blocks : [];
  return blocks
    .filter((block) => block.status !== 'Removed' && !block.is_human_locked)
    .map((block) => ({
      id: `sl-${block.block_id}`,
      start_at: block.start_time || null,
      end_at: block.end_time || null,
      title: block.task_title || block.task_id || '(未命名)',
      source: 'schedule_loop',
      task_kind: block.task_kind || 'general',
      course_ref: block.course_ref || '',
      all_day: false,
      schedule_loop: true,
    }));
}
