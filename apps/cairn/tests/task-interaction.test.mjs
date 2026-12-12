// Focused source-contract checks for the high-impact task controls.
// Browser behavior is exercised separately by day2-browser-acceptance.mjs.
//   node tests/task-interaction.test.mjs

import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const app = readFileSync(join(ROOT, 'public', 'app.js'), 'utf8');
let failures = 0;
const ok = (label, condition, detail = '') => {
  if (condition) console.log(`  PASS ${label}`);
  else {
    failures += 1;
    console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`);
  }
};

console.log('task-interaction.test.mjs');
ok('完成任务写入有按 task id 的单飞锁',
  app.includes('const taskTogglePending = new Set()')
  && app.includes('if (!taskId || taskTogglePending.has(taskId)) return')
  && app.includes('taskTogglePending.add(taskId)'));
ok('完成写入期间控件标记 aria-busy/aria-disabled，结束后恢复',
  app.includes("toggle.setAttribute('aria-busy', 'true')")
  && app.includes("toggle.removeAttribute('aria-busy')")
  && app.includes("toggle.setAttribute('aria-disabled', 'true')"));
ok('任务写入失败会给出可见 toast，而不是吞掉错误',
  /任务没有更新：\$\{err\.message/.test(app));
ok('保存按钮在 POST/PATCH 进行中禁止重复提交',
  app.includes('let modalSavePending = false')
  && app.includes('if (modalSavePending) return')
  && app.includes("saveBtn.setAttribute('aria-busy', 'true')"));
ok('任务创建会拒绝空标题',
  app.includes('ok = !!String(body.title || \'\').trim()'));
ok('保存成功/失败后都会释放保存锁',
  /\.finally\(\(\) => \{\s*modalSavePending = false/.test(app));

console.log('');
console.log(failures === 0 ? 'task-interaction.test: PASS' : `task-interaction.test: FAIL (${failures})`);
process.exit(failures === 0 ? 0 : 1);
