// Canvas 文件夹 → 本地子目录（2026-10-17）。
//
//   node tests/course-folder.test.mjs
//
// 背景：用户报"Canvas 上的 RC1 在 RC Material 文件夹里，本机找不到"。
// 实际文件已经下载了，但落盘只按 WeekNN 分，丢掉了 Canvas 的文件夹名，
// 于是 RC Material / Lab Material 混在一起。这里钉住新的落盘规则。

import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { safeSubFolder, weekDirName } from '../lib/course-sync.mjs';

let failures = 0;
const ok = (label, cond, detail = '') => {
  if (cond) console.log(`  PASS ${label}`);
  else { failures += 1; console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`); }
};

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
console.log('course-folder.test.mjs');

ok('普通文件夹名原样保留', safeSubFolder('RC Material') === 'RC Material', safeSubFolder('RC Material'));
ok('多级路径只取最后一段', safeSubFolder('course files/Intro/RC Material') === 'RC Material');
ok('反斜杠路径也认', safeSubFolder('course files\\Intro\\Lab Material') === 'Lab Material');
ok('目录穿越被剥掉（不会写到课程目录外面）', safeSubFolder('../../etc') === 'etc', safeSubFolder('../../etc'));
ok('非法字符被去掉', safeSubFolder('Lab<>:"|?*Material') === 'LabMaterial', safeSubFolder('Lab<>:"|?*Material'));
ok('空值/点结尾返回空串', safeSubFolder('') === '' && safeSubFolder('..') === '');
ok('周目录名仍是 WeekNN', weekDirName(5) === 'Week05' && weekDirName(0) === '');
ok('组合起来就是 WeekNN\\<Canvas 文件夹>',
  [weekDirName(5), safeSubFolder('RC Material')].filter(Boolean).join('\\') === 'Week05\\RC Material');

// ---- 接线守卫：三处都要带上文件夹 ----
{
  const canvas = readFileSync(join(ROOT, 'lib', 'connectors', 'canvas.mjs'), 'utf8');
  const sync = readFileSync(join(ROOT, 'lib', 'course-sync.mjs'), 'utf8');
  const server = readFileSync(join(ROOT, 'server.mjs'), 'utf8');
  const store = readFileSync(join(ROOT, 'lib', 'store.mjs'), 'utf8');
  ok('连接器把 Canvas 文件夹放进 download 元数据', /folder:\s*relFolder/.test(canvas));
  ok('入队时持久化 canvas_folder', /canvas_folder:\s*safeSubFolder\(folder\)/.test(sync));
  ok('下载时把周目录与 Canvas 文件夹拼起来', /safeSubFolder\(row\.canvas_folder\)/.test(sync));
  ok('台账有这一列', /ensureColumn\(db, 'course_files', 'canvas_folder'/.test(store));
  ok('主程序把 dl.folder 传进入队', /folder:\s*dl\.folder/.test(server));
}

console.log('');
console.log(failures === 0 ? 'course-folder.test: PASS' : `course-folder.test: FAIL (${failures})`);
process.exit(failures === 0 ? 0 : 1);
