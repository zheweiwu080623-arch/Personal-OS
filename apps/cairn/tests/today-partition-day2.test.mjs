// Day 2 canonical Today partition regression.
//   node tests/today-partition-day2.test.mjs

import {
  buildTasksVM,
  partitionOpenTasks,
  todaySelection,
} from '../public/viewmodel.js';

let failures = 0;
const ok = (label, condition, detail = '') => {
  if (condition) console.log(`  PASS ${label}`);
  else {
    failures += 1;
    console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`);
  }
};

const NOW = new Date(2026, 10, 18, 12, 0, 0, 0).getTime(); // 2026-11-18 12:00 local
const DAY = 86400000;
const iso = (ms) => {
  const d = new Date(ms);
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
};
const tasks = [];
for (let i = 0; i < 16; i += 1) {
  tasks.push({ id: `old-${i}`, status: 'todo', title: `逾期 ${i}`, due_at: iso(NOW - DAY + i * 60000) });
}
for (let i = 0; i < 60; i += 1) {
  tasks.push({ id: `future-${i}`, status: 'todo', title: `以后 ${i}`, due_at: iso(NOW + DAY + i * 60000) });
}
for (let i = 0; i < 82; i += 1) {
  tasks.push({
    id: `undated-${i}`, status: i % 2 ? 'doing' : 'todo', title: `无日期 ${i}`, due_at: null,
    stale: i < 82, needs_decision: i < 6,
  });
}
for (let i = 0; i < 10; i += 1) tasks.push({ id: `done-${i}`, status: 'done', due_at: null });
for (let i = 0; i < 2; i += 1) tasks.push({ id: `cancelled-${i}`, status: 'cancelled', due_at: null });

console.log('today-partition-day2.test.mjs');

const partition = partitionOpenTasks(tasks, NOW);
ok('固定夹具正好是 158 个开放任务',
  partition.counts.open === 158, JSON.stringify(partition.counts));
ok('四个主分区严格为 16 / 0 / 60 / 82',
  partition.counts.overdue === 16 && partition.counts.dueToday === 0
  && partition.counts.future === 60 && partition.counts.undated === 82,
  JSON.stringify(partition.counts));
ok('四主分区之和等于开放任务总数',
  partition.counts.overdue + partition.counts.dueToday + partition.counts.future + partition.counts.undated
  === partition.counts.open);
ok('stale / needs_decision 只作为标注，不生成额外分区',
  Object.keys(partition.counts).sort().join(',') === 'dueToday,future,open,overdue,undated');

const selection = todaySelection({ tasks, events: [], notifications: [] }, NOW);
ok('Today 选择器直接暴露同一份 canonical counts',
  JSON.stringify(selection.counts) === JSON.stringify(partition.counts));
ok('已完成和已取消任务都不进入四个主分区',
  ![...selection.overdue, ...selection.dueToday, ...selection.future, ...selection.undated]
    .some((t) => t.status === 'done' || t.status === 'cancelled'));

const boundaryTasks = [
  { id: 'date-only-today', status: 'todo', due_at: '2026-11-18' },
  { id: 'earlier-today', status: 'todo', due_at: '2026-11-18T09:00' },
  { id: 'exact-now', status: 'todo', due_at: '2026-11-18T12:00' },
  { id: 'bad-date', status: 'todo', due_at: 'not-a-date' },
];
const boundary = partitionOpenTasks(boundaryTasks, NOW);
ok('date-only 值按本地自然日结束处理并进入今天截止',
  boundary.dueToday.some((t) => t.id === 'date-only-today'));
ok('今天较早的具体时刻进入逾期，且不再出现在今天截止',
  boundary.overdue.some((t) => t.id === 'earlier-today')
  && !boundary.dueToday.some((t) => t.id === 'earlier-today'));
ok('恰好在 now 的任务不被误标逾期', !boundary.overdue.some((t) => t.id === 'exact-now'));
ok('无法解析的 due_at 不制造日期分区，按无日期处理',
  boundary.undated.some((t) => t.id === 'bad-date'));

const vm = buildTasksVM({ tasks, events: [], notifications: [] }, NOW);
const sectionCount = (id) => vm.sections.find((s) => s.id === id)?.items.length || 0;
ok('任务 ViewModel 也复用四个互斥分区',
  sectionCount('overdue') === 16 && sectionCount('today') === 0
  && sectionCount('soon') === 60 && sectionCount('someday') === 82,
  JSON.stringify(vm.sections.map((s) => [s.id, s.items.length])));

console.log('');
console.log(failures === 0 ? 'today-partition-day2.test: PASS' : `today-partition-day2.test: FAIL (${failures})`);
process.exit(failures === 0 ? 0 : 1);
