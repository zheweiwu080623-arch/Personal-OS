// Child process used by lib/course-execution.mjs. It reads one JSON envelope,
// runs the existing course-assist processor, and returns raw actions only.
// It must not execute actions: file/notify execution stays in the parent.

import { createCourseStack } from './course-stack.mjs';

const MARKER = '__CAIRN_COURSE_RESULT__ ';
const PROGRESS = '__CAIRN_PROGRESS__ ';

async function readStdin() {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let bytes = 0;
    process.stdin.on('data', (chunk) => {
      bytes += chunk.length;
      if (bytes > 2 * 1024 * 1024) {
        reject(new Error('worker input exceeds 2 MiB'));
        return;
      }
      chunks.push(chunk);
    });
    process.stdin.on('end', () => resolve(Buffer.concat(chunks).toString('utf8')));
    process.stdin.on('error', reject);
  });
}

function progress(stage) {
  process.stdout.write(`${PROGRESS}${String(stage).replace(/\s+/g, ' ').slice(0, 160)}\n`);
}

try {
  const raw = await readStdin();
  const request = JSON.parse(raw || '{}');
  progress('SCAN');
  const stack = createCourseStack({
    dataDir: request.data_dir || '',
    termStart: () => request.term_start || null,
    log: (message) => process.stderr.write(`[course-worker] ${String(message).slice(0, 500)}\n`),
  });
  const impl = await import('../modules/course-assist/run.js');
  const input = request.input && typeof request.input === 'object' ? request.input : {};
  const actions = await impl.run(input, {
    ...stack.extraContext(),
    dryRun: request.dry_run !== false,
    now: Date.now(),
    module: { id: 'course-assist', name: '课程辅助' },
    log: (message) => process.stderr.write(`[course-assist] ${String(message).slice(0, 500)}\n`),
  });
  progress('BUILD_RESULT');
  process.stdout.write(`${MARKER}${JSON.stringify({ ok: true, raw: actions })}\n`);
} catch (error) {
  const message = String((error && error.message) || error || 'unknown worker error').slice(0, 500);
  process.stdout.write(`${MARKER}${JSON.stringify({ ok: false, error: message })}\n`);
  process.exitCode = 1;
}
