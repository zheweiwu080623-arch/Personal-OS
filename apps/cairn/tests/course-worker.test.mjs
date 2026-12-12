// The course worker must return raw actions without executing them.
//   node tests/course-worker.test.mjs

import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { runCourseWorker } from '../lib/course-execution.mjs';

let failures = 0;
const ok = (label, condition, detail = '') => {
  if (condition) console.log(`  PASS ${label}`);
  else {
    failures += 1;
    console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`);
  }
};

const testBase = process.env.PLANNER_TEST_TMP || tmpdir();
mkdirSync(testBase, { recursive: true });
const root = mkdtempSync(join(testBase, 'course-worker-'));
const materials = join(root, 'materials');
const dataDir = join(root, 'data');
mkdirSync(join(materials, 'MATH1010J 高等数学'), { recursive: true });
mkdirSync(dataDir, { recursive: true });
writeFileSync(join(materials, 'MATH1010J 高等数学', 'Week01 笔记.txt'), '极限与连续\n', 'utf8');

const oldDir = process.env.PLANNER_COURSE_DIR;
process.env.PLANNER_COURSE_DIR = materials;
try {
  const raw = await runCourseWorker({
    data_dir: dataDir,
    term_start: '2026-09-07',
    input: { mode: 'index' },
    dry_run: true,
  }, { timeoutMs: 30000 });
  ok('真实 worker 返回 raw actions 而不是自己写文件',
    Array.isArray(raw) && raw.length === 1 && raw[0].type === 'file'
    && raw[0].payload?.text?.includes('MATH1010J'),
    JSON.stringify(raw).slice(0, 500));
  ok('raw action 的目标位于临时数据目录的 study 下',
    String(raw[0]?.target?.path || '').includes(join(dataDir, 'study')));
} finally {
  if (oldDir === undefined) delete process.env.PLANNER_COURSE_DIR;
  else process.env.PLANNER_COURSE_DIR = oldDir;
}

console.log('');
console.log(failures === 0 ? 'course-worker.test: PASS' : `course-worker.test: FAIL (${failures})`);
process.exit(failures === 0 ? 0 : 1);
