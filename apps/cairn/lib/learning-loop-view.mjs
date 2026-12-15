// File-only, mtime-cached Learning loop projection for Today/Learning views.

import { dirname, join } from 'node:path';
import { readJsonCached } from './schedule-loop-view.mjs';

export const LEARNING_LOOP_VIEW_SCHEMA = 'personal-os.learning-loop-state.v1';

export function resolveLearningDataDir({ dataDir = '', env = process.env } = {}) {
  for (const key of ['UNIVERSITY_OS_DATA', 'UOS_DATA_DIR', 'SCHEDULE_LOOP_WRITEBACK_DIR']) {
    const value = String(env[key] || '').trim();
    if (value) return value;
  }
  const projection = String(env.SCHEDULE_LOOP_PROJECTION_PATH || '').trim();
  if (projection) return dirname(dirname(projection));
  return join(String(dataDir || ''), '..', '..', '..', 'systems', 'university-os', 'personal');
}

function proposalProject(item) {
  const rows = item?.diff?.learning_tasks?.added || [];
  return String(rows[0]?.project_ref || item?.project_id || '');
}

export function readLearningLoopView({ dataDir = '', projectId = '', env = process.env } = {}) {
  const root = resolveLearningDataDir({ dataDir, env });
  const index = readJsonCached(join(root, 'learning_loop', 'index.json')) || {};
  const projectionPath = String(env.SCHEDULE_LOOP_PROJECTION_PATH || join(root, 'schedule_loop', 'proposal_view.json'));
  const projection = readJsonCached(projectionPath) || {};
  const wanted = String(projectId || '').trim();
  const tasks = (Array.isArray(index.tasks) ? index.tasks : [])
    .filter((task) => !wanted || String(task.project_ref || '') === wanted);
  const taskIds = new Set(tasks.map((task) => task.task_id));
  const blocks = (Array.isArray(index.blocks) ? index.blocks : [])
    .filter((block) => !wanted || taskIds.has(block.task_id));
  const artifacts = (Array.isArray(index.artifacts) ? index.artifacts : [])
    .filter((artifact) => !wanted || artifact.project_ref?.id === wanted
      || (Array.isArray(artifact.tasks) && artifact.tasks.some((task) => taskIds.has(task.task_id))));
  const receipts = (Array.isArray(index.receipts) ? index.receipts : [])
    .filter((receipt) => !wanted || receipt.project_ref?.id === wanted || taskIds.has(receipt.task_id));
  const pending = (Array.isArray(projection.pending_changesets) ? projection.pending_changesets : [])
    .filter((item) => item?.diff && typeof item.diff === 'object' && 'learning_tasks' in item.diff)
    .filter((item) => !wanted || proposalProject(item) === wanted);
  const runs = (Array.isArray(index.runs) ? index.runs : [])
    .filter((run) => !wanted || !run.project_id || run.project_id === wanted);
  return {
    schema: LEARNING_LOOP_VIEW_SCHEMA,
    generated_at: index.generated_at || '',
    revision: Number(projection.revision ?? index.revision ?? 0),
    project_id: wanted,
    tasks,
    blocks,
    pending_proposals: pending,
    artifacts,
    receipts,
    runs,
    counts: {
      tasks: tasks.length,
      blocks: blocks.length,
      pending_proposals: pending.length,
      artifacts: artifacts.length,
      receipts: receipts.length,
    },
  };
}

