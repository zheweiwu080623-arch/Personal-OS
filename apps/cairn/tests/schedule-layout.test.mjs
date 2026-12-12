// 日程几何布局引擎单测（2026-10-21，Team A / task-1）
//
//   node tests/schedule-layout.test.mjs
//
// 被验对象：public/schedule-layout.js（**经典脚本**，挂 window.ScheduleLayout）。
// 加载方式与 tests/schedule-input.test.mjs 一致：readFileSync + new Function('window','module',SRC)。
//
// 覆盖（对应 AC1 / AC11）：
//   ① 不重叠（顺序相接）   ② 部分重叠   ③ 完全重叠   ④ 嵌套
//   ⑤ 同起止时间          ⑥ 长+短组合   ⑦ 3 个以上并发
//   ⑧ 最小高度扩展后**不制造新重叠**（这是最容易写出 bug 的一条）
//   ⑨ 窗口夹取（07:00–24:00 的周视图约定）+ 窗口外条目不留像素
//   ⑩ 确定性（同输入 → 逐字节相同）与"结果与入参同序"
//   ⑪ 独立函数 cluster / assignLanes 的语义（首尾相接不算重叠；列数 = 最大并发）
//   ⑫ property：200 天 / 500 个区间（固定 seed）：无面积交叠、不越界、不矮于最小高度
//
// 断言方式：几何断言一律用 rectsOverlap()（矩形**面积**相交才叫违规；纵向首尾相接允许）。

import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const SRC = readFileSync(join(ROOT, 'public', 'schedule-layout.js'), 'utf8');
const fakeWindow = {};
// eslint-disable-next-line no-new-func
new Function('window', 'module', SRC)(fakeWindow, { exports: {} });
const L = fakeWindow.ScheduleLayout;

let failures = 0;
const ok = (label, cond, detail = '') => {
  if (cond) console.log(`  PASS ${label}`);
  else { failures += 1; console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`); }
};

console.log('schedule-layout.test.mjs');
ok('window.ScheduleLayout 已挂载，layout/cluster/assignLanes 都在',
  Boolean(L) && typeof L.layout === 'function'
  && typeof L.cluster === 'function' && typeof L.assignLanes === 'function');

const hm = (s) => { const [h, m] = String(s).split(':').map(Number); return h * 60 + (m || 0); };
const D = { startMin: 0, endMin: 1440, hourPx: 56, minBlockPx: 22, minDurationMin: 20 };
const mk = (pairs, opts) => pairs.map(([key, s, e]) => ({ key, startMin: hm(s), endMin: hm(e), opts }));

/** 两两求交面积，返回违规描述数组。 */
function violations(results) {
  const out = [];
  for (let i = 0; i < results.length; i += 1) {
    for (let j = i + 1; j < results.length; j += 1) {
      if (L.rectsOverlap(results[i], results[j])) {
        out.push(`${results[i].key} × ${results[j].key}`);
      }
    }
  }
  return out;
}
const noOverlap = (label, results) => {
  const v = violations(results);
  ok(label, v.length === 0, `${v.length} 处面积交叠：${v.slice(0, 6).join(', ')}`);
};
const byKey = (results) => Object.fromEntries(results.map((r) => [r.key, r]));

// ---------------- ① 不重叠（顺序相接） ----------------
{
  const res = L.layout(mk([
    ['a', '09:00', '10:00'],
    ['b', '10:00', '11:00'],
    ['c', '11:00', '12:00'],
  ]), D);
  const g = byKey(res);
  ok('① 顺序相接的三块各占整列（lanes=1 / lane=0 / width=100%）',
    res.every((r) => r.lanes === 1 && r.lane === 0 && r.widthPct === 100),
    JSON.stringify(res));
  ok('① top = (当天分钟 - 窗口起点)/60*hourPx（09:00 → 504px）', g.a.top === 504, String(g.a.top));
  ok('① height = 时长/60*hourPx（1 小时 → 56px）', g.a.height === 56, String(g.a.height));
  ok('① 首尾相接不算重叠（10:00 结束 / 10:00 开始可以共用一列）',
    byKey(res).b.top === g.a.top + g.a.height);
  noOverlap('① 不重叠：无面积交叠', res);
}

// ---------------- ② 部分重叠 ----------------
{
  const res = L.layout(mk([
    ['a', '09:00', '10:00'],
    ['b', '09:30', '10:30'],
    ['c', '10:00', '11:00'],
  ]), D);
  const g = byKey(res);
  ok('② 部分重叠 → 一簇 2 列', g.a.lanes === 2 && g.b.lanes === 2 && g.c.lanes === 2,
    JSON.stringify(res.map((r) => [r.key, r.lane, r.lanes])));
  ok('② a/b 时间重叠 → 落在不同 lane', g.a.lane !== g.b.lane, `a=${g.a.lane} b=${g.b.lane}`);
  ok('② c 在 a 结束后开始 → 复用 lane 0（列数不涨）', g.c.lane === g.a.lane, `c=${g.c.lane} a=${g.a.lane}`);
  noOverlap('② 部分重叠：无面积交叠', res);
}

// ---------------- ③ 完全重叠 ----------------
{
  const res = L.layout(mk([
    ['a', '09:00', '10:00'],
    ['b', '09:00', '10:00'],
    ['c', '09:00', '10:00'],
  ]), D);
  ok('③ 三块完全重叠 → 3 列，lane 0/1/2 各一个',
    res.every((r) => r.lanes === 3)
    && new Set(res.map((r) => r.lane)).size === 3,
    JSON.stringify(res.map((r) => [r.key, r.lane, r.lanes])));
  noOverlap('③ 完全重叠：无面积交叠', res);
}

// ---------------- ④ 嵌套 ----------------
{
  const res = L.layout(mk([
    ['outer', '09:00', '12:00'],
    ['mid', '09:30', '10:00'],
    ['inner', '10:30', '11:00'],
  ]), D);
  const g = byKey(res);
  ok('④ 嵌套 → 外层占 lane 0，内部两块共用 lane 1（mid 10:00 结束，inner 10:30 才开始）',
    g.outer.lane === 0 && g.mid.lane === 1 && g.inner.lane === 1 && g.outer.lanes === 2,
    JSON.stringify(res.map((r) => [r.key, r.lane, r.lanes])));
  ok('④ 外层高度 = 3 小时 → 168px', g.outer.height === 168, String(g.outer.height));
  noOverlap('④ 嵌套：无面积交叠', res);
}

// ---------------- ⑤ 同起止时间 ----------------
{
  const res = L.layout(mk([
    ['a', '09:00', '10:00'],
    ['b', '09:00', '10:00'],
  ]), D);
  ok('⑤ 同起止（两块）→ 不同 lane，且各占一半宽',
    res[0].lane !== res[1].lane && res[0].lanes === 2
    && Math.abs(res[0].widthPct - 49) < 1e-9,
    JSON.stringify(res));
  noOverlap('⑤ 同起止：无面积交叠', res);
}

// ---------------- ⑥ 长 + 短组合 ----------------
{
  const res = L.layout(mk([
    ['long', '09:00', '12:00'],
    ['short', '09:05', '09:15'],
  ]), D);
  const g = byKey(res);
  ok('⑥ 长+短：短事件被标 collapsed', g.short.collapsed === true, JSON.stringify(g.short));
  ok('⑥ 长事件不折叠', g.long.collapsed === false);
  ok('⑥ 短事件被扩到"看得见"（height >= minBlockPx=22）', g.short.height >= 22 - 1e-9,
    String(g.short.height));
  ok('⑥ 长+短分两列（lanes=2，lane 不同）', g.long.lanes === 2 && g.long.lane !== g.short.lane);
  ok('⑥ 短事件仍在原时刻附近（top 落在 long 的范围内）',
    g.short.top > g.long.top && g.short.top < g.long.top + g.long.height);
  noOverlap('⑥ 长+短：无面积交叠', res);
}

// ---------------- ⑦ 3 个以上并发 ----------------
{
  const res = L.layout(mk([
    ['a', '09:00', '10:00'],
    ['b', '09:10', '10:10'],
    ['c', '09:20', '10:20'],
    ['d', '09:30', '10:30'],
    ['e', '09:40', '10:40'],
  ]), D);
  ok('⑦ 5 块交错重叠 → 5 列，lane 互不相同', res.every((r) => r.lanes === 5)
    && new Set(res.map((r) => r.lane)).size === 5, JSON.stringify(res.map((r) => [r.key, r.lane])));
  const maxRight = Math.max(...res.map((r) => r.leftPct + r.widthPct));
  ok('⑦ 所有块都在列内（left+width <= 100）', maxRight <= 100 + 1e-9, String(maxRight));
  ok('⑦ 每块都比最小高度高/相等', res.every((r) => r.height >= 22 - 1e-9));
  noOverlap('⑦ 5 路并发：无面积交叠', res);
}

// ---------------- ⑧ 最小高度扩展不得制造新重叠 ----------------
{
  // 原始区间 09:00–09:02 与 09:10–09:12 **不重叠**；但扩到 20 分钟后会重叠。
  // 引擎必须"先扩再分列"，否则这两块会画在同一列里互相压住。
  const res = L.layout(mk([
    ['tiny-a', '09:00', '09:02'],
    ['tiny-b', '09:10', '09:12'],
  ]), D);
  ok('⑧ 原始不重叠、扩展后重叠的两块被分到不同 lane',
    res[0].lane !== res[1].lane && res[0].lanes === 2,
    JSON.stringify(res.map((r) => [r.key, r.lane, r.lanes])));
  ok('⑧ 两块都折叠（原始时长 < 30 分钟）', res.every((r) => r.collapsed));
  noOverlap('⑧ 最小高度扩展后：无面积交叠', res);

  // 反向用例：扩展后仍然不重叠的两块应该允许共用一列（否则白白浪费宽度）
  const res2 = L.layout(mk([
    ['t1', '09:00', '09:02'],
    ['t2', '09:40', '09:42'],
  ]), D);
  ok('⑧ 扩展后仍不重叠 → 共用一列（lanes=1）', res2.every((r) => r.lanes === 1),
    JSON.stringify(res2.map((r) => [r.key, r.lane, r.lanes])));
  noOverlap('⑧ 远距离极短事件：无面积交叠', res2);
}

// ---------------- ⑨ 窗口夹取（周视图 07:00–24:00 约定） ----------------
{
  const WEEK = { startMin: 420, endMin: 1440, hourPx: 56 };
  const res = L.layout(mk([
    ['course', '07:30', '08:10'],
    ['early', '06:00', '06:30'],     // 完全在窗口之前 → 不该占像素
    ['late', '23:30', '24:30'],      // 跨过窗口末端 → 裁到 24:00 并向上扩
  ]), WEEK);
  const g = byKey(res);
  ok('⑨ 07:30 的课 → top=(450-420)/60*56=28px', g.course.top === 28, String(g.course.top));
  ok('⑨ 07:30–08:10 的课 → height≈37.33px', Math.abs(g.course.height - (40 / 60) * 56) < 1e-9,
    String(g.course.height));
  ok('⑨ 06:00 的条目（窗口外）高度 0，不占网格', g.early.height === 0, JSON.stringify(g.early));
  ok('⑨ 23:30–24:30 的条目被裁到 24:00 且向上扩到 >=22px',
    Math.abs(g.late.top + g.late.height - (1440 - 420) / 60 * 56) < 1e-6 && g.late.height >= 22,
    JSON.stringify(g.late));
  ok('⑨ 容器高度约定 = (endMin-startMin)/60*hourPx = 952px',
    Math.abs((1440 - 420) / 60 * 56 - 952) < 1e-9);
  noOverlap('⑨ 窗口夹取：无面积交叠', res);

  const zero = L.layout([], WEEK);
  ok('⑨ 空输入 → 空结果', Array.isArray(zero) && zero.length === 0);
}

// ---------------- ⑩ 确定性 + 结果与入参同序 ----------------
{
  const items = [
    { key: 'late', startMin: 600, endMin: 660 },
    { key: 'early', startMin: 540, endMin: 600 },
    { key: 'mid', startMin: 585, endMin: 645 },
  ];
  const a = L.layout(items, D);
  const b = L.layout(items, D);
  ok('⑩ 相同输入 → 输出逐字节相同（确定性）', JSON.stringify(a) === JSON.stringify(b));
  ok('⑩ 结果与入参同序（results[i].key === items[i].key）',
    a.map((r) => r.key).join(',') === 'late,early,mid', a.map((r) => r.key).join(','));
  ok('⑩ 不修改入参', JSON.stringify(items) === JSON.stringify([
    { key: 'late', startMin: 600, endMin: 660 },
    { key: 'early', startMin: 540, endMin: 600 },
    { key: 'mid', startMin: 585, endMin: 645 },
  ]));
  // epoch 毫秒路径（app.js 传的是 Date）与分钟路径必须算得一样
  const y = 2026, mo = 9, d = 21;
  const ms = (h, mi) => new Date(y, mo, d, h, mi, 0, 0).getTime();
  const byMs = L.layout([
    { key: 'x', startMs: ms(9, 0), endMs: ms(10, 0) },
    { key: 'y', startMs: ms(9, 30), endMs: ms(10, 30) },
  ], D);
  const byMin = L.layout([
    { key: 'x', startMin: 540, endMin: 600 },
    { key: 'y', startMin: 570, endMin: 630 },
  ], D);
  ok('⑩ startMs/endMs 与 startMin/endMin 两条输入路径结果一致',
    JSON.stringify(byMs) === JSON.stringify(byMin), JSON.stringify(byMs));
}

// ---------------- ⑪ cluster / assignLanes 独立函数 ----------------
{
  const ranges = [
    { start: 540, end: 600 },   // 0
    { start: 600, end: 660 },   // 1（与 0 首尾相接 → 另一簇）
    { start: 570, end: 630 },   // 2（与 0、1 都重叠 → 把两簇连起来）
    { start: 700, end: 720 },   // 3（孤立）
  ];
  const cl = L.cluster(ranges);
  ok('⑪ 首尾相接不算重叠，但中间有一块把两边连起来 → 2 簇',
    cl.length === 2 && cl[0].length === 3 && cl[1].length === 1,
    JSON.stringify(cl));
  ok('⑪ cluster 按时间先后来（簇内也是）', JSON.stringify(cl[0]) === JSON.stringify([0, 2, 1]), JSON.stringify(cl[0]));

  const lanes = L.assignLanes([
    { key: 'a', start: 540, end: 600 },
    { key: 'b', start: 570, end: 630 },
    { key: 'c', start: 600, end: 660 },
  ]);
  ok('⑪ assignLanes：a/c 共用 lane 0，b 在 lane 1，列数 2',
    lanes[0].lane === 0 && lanes[1].lane === 1 && lanes[2].lane === 0
    && lanes.every((x) => x.lanes === 2), JSON.stringify(lanes));
  ok('⑪ assignLanes 与入参同序', lanes.map((x) => x.key).join(',') === 'a,b,c');
}

// ---------------- ⑫ property：200 天 / 500 个区间（固定 seed） ----------------
{
  // mulberry32：确定性 PRNG（不依赖 Math.random，跑多少次都一样）
  const mulberry32 = (seed) => {
    let s = seed >>> 0;
    return () => {
      s = (s + 0x6D2B79F5) >>> 0;
      let t = s;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  };
  const rand = mulberry32(0x5EEDCA1);
  const DURS = [1, 2, 5, 10, 15, 25, 30, 45, 60, 90, 120, 180, 240];
  const WINDOWS = [
    { startMin: 0, endMin: 1440, hourPx: 56 },
    { startMin: 420, endMin: 1440, hourPx: 56 },
    { startMin: 480, endMin: 1200, hourPx: 48, minBlockPx: 24, minDurationMin: 15 },
  ];

  let total = 0;
  let overlapFails = 0;
  let boundsFails = 0;
  let heightFails = 0;
  let laneFails = 0;
  let detFails = 0;
  const firstFail = [];

  for (let day = 0; day < 200; day += 1) {
    const n = day < 100 ? 3 : 2;          // 100*3 + 100*2 = 500
    const opts = WINDOWS[day % WINDOWS.length];
    const items = [];
    for (let k = 0; k < n; k += 1) {
      const start = Math.floor(rand() * 1440);
      const dur = DURS[Math.floor(rand() * DURS.length)];
      items.push({ key: `d${day}-${k}`, startMin: start, endMin: start + dur });  // 允许跨 24:00
    }
    total += items.length;
    const res = L.layout(items, opts);
    const win = L.resolveOpts(opts);
    const containerH = (win.endMin - win.startMin) / 60 * win.hourPx;

    // 1) 无面积交叠
    const v = violations(res);
    if (v.length) { overlapFails += 1; if (firstFail.length < 3) firstFail.push(`day${day} ${v.join(',')}`); }

    // 2) 不越界
    for (let i = 0; i < res.length; i += 1) {
      const r = res[i];
      if (r.top < -1e-9 || r.top + r.height > containerH + 1e-6) {
        boundsFails += 1;
        if (firstFail.length < 6) firstFail.push(`day${day} ${r.key} top=${r.top} h=${r.height}`);
        break;
      }
    }

    // 3) 可见块不矮于最小高度
    for (let i = 0; i < items.length; i += 1) {
      const rawStart = items[i].startMin;
      const rawEnd = items[i].endMin;
      const visible = Math.min(rawEnd, win.endMin) > Math.max(rawStart, win.startMin);
      if (visible && res[i].height < win.minBlockPx - 1e-6) {
        heightFails += 1;
        if (firstFail.length < 9) firstFail.push(`day${day} ${res[i].key} h=${res[i].height}`);
        break;
      }
    }

    // 4) 并发块的 lane 必须互不相同（用扩展后的可见区间判断）
    for (let i = 0; i < res.length; i += 1) {
      for (let j = i + 1; j < res.length; j += 1) {
        if (res[i].lanes > 1 && res[i].lane === res[j].lane
          && Math.min(res[i].top + res[i].height, res[j].top + res[j].height) > Math.max(res[i].top, res[j].top) + 1e-9) {
          laneFails += 1;
          if (firstFail.length < 12) firstFail.push(`day${day} lane ${res[i].key}/${res[j].key}`);
        }
      }
    }

    // 5) 确定性
    if (JSON.stringify(L.layout(items, opts)) !== JSON.stringify(res)) detFails += 1;
  }

  ok(`⑫ property：共布了 ${total} 个区间（目标 500）`, total === 500, String(total));
  ok(`⑫ property：200 天里没有任何一天出现面积交叠（${overlapFails} 天违规）`,
    overlapFails === 0, firstFail.join(' | '));
  ok(`⑫ property：没有任何块跑到容器外（${boundsFails} 次）`, boundsFails === 0, firstFail.join(' | '));
  ok(`⑫ property：可见块都不矮于最小高度（${heightFails} 次）`, heightFails === 0, firstFail.join(' | '));
  ok(`⑫ property：同一 lane 内没有上下压住的块（${laneFails} 次）`, laneFails === 0, firstFail.join(' | '));
  ok(`⑫ property：同一天重画两次结果完全一致（${detFails} 次不一致）`, detFails === 0);
}

// ---------------- ⑬ 契约自检 ----------------
{
  const res = L.layout([{ key: 'x', startMin: 540, endMin: 600 }], D);
  const keys = Object.keys(res[0]).sort().join(',');
  ok('⑬ 返回字段就是契约里的八个（没有偷偷多出来的字段）',
    keys === 'collapsed,height,key,lane,lanes,leftPct,top,widthPct', keys);
  ok('⑬ 默认 opts（不传第二参）也是 07:00–24:00 / 56px/h',
    Math.abs(L.layout([{ key: 'c', startMin: 450, endMin: 490 }])[0].top - 28) < 1e-9);
  ok('⑬ 别名可用：dayStartMin / dayEndMin / pxPerHour',
    Math.abs(L.layout([{ key: 'c', startMin: 450, endMin: 490 }],
      { dayStartMin: 420, dayEndMin: 1440, pxPerHour: 56 })[0].top - 28) < 1e-9);
}

// ---------------- ⑭ L3 时间轴（2026-10-23）：短事件折叠但可见、并发分列、边界不越界 ----------------
{
  const WEEK = { startMin: 420, endMin: 1440, hourPx: 56 };
  // 12 分钟的短事件与 60 分钟的长事件相交：短事件必须折叠（只显示一行）但仍能被看见（>= 最小高度），
  // 且两者必须分列 —— 这是 L3「事件矩形不重叠 / 时间相交分 lane / 短事件折叠但可查看」的几何前提。
  const res = L.layout(mk([
    ['short', '09:00', '09:12'],
    ['long', '09:05', '10:05'],
  ]), WEEK);
  const g = byKey(res);
  ok('⑭ 短事件（12 分钟）collapsed=true，且高度 >= minBlockPx（折叠但看得见）',
    g.short.collapsed === true && g.short.height >= 22, JSON.stringify(g.short));
  ok('⑭ 长事件（60 分钟）不折叠', g.long.collapsed === false, JSON.stringify(g.long));
  ok('⑭ 相交的短/长事件分到不同 lane，列宽 < 50%',
    g.short.lanes === 2 && g.short.lane !== g.long.lane && g.short.widthPct < 50,
    JSON.stringify({ s: [g.short.lane, g.short.lanes, g.short.widthPct], l: [g.long.lane, g.long.lanes, g.long.widthPct] }));
  noOverlap('⑭ 短+长并发：无面积交叠', res);

  // 0 分钟区间（全天 / 无具体时刻的条目误入）不得抛错、不得占像素 —— 调用方必须过滤，但引擎要稳。
  const zero = L.layout([{ key: 'notime', startMin: 600, endMin: 600 }], WEEK);
  ok('⑭ 0 分钟区间不抛错、高度为 0（调用方不应把它喂给时间网格）',
    zero.length === 1 && zero[0].height === 0 && zero[0].collapsed === true, JSON.stringify(zero[0]));

  // 23:59–24:00 的 1 分钟条目：向上扩到最小高度后仍不得越过 24:00（容器 952px）。
  const last = L.layout([{ key: 'last', startMin: 1439, endMin: 1440 }], WEEK)[0];
  ok('⑭ 23:59–24:00 的极短条目：可见且 top+height 不越过容器底部（952px）',
    last.height >= 22 && last.top + last.height <= 952 + 1e-6, JSON.stringify(last));

  // 窗口外（06:00，早于 07:00）的条目高度 0，不进网格也不制造重叠。
  const early = L.layout(mk([['early', '06:00', '06:30'], ['first', '07:00', '08:00']]), WEEK);
  ok('⑭ 窗口外条目高度 0、窗口内条目正常（不会因为窗口外条目被推挤）',
    byKey(early).early.height === 0 && byKey(early).first.height === 56,
    JSON.stringify(early));
  noOverlap('⑭ 窗口外 + 窗口内：无面积交叠', early);
}

console.log('');
console.log(failures === 0 ? 'schedule-layout.test: PASS' : `schedule-layout.test: FAIL (${failures})`);
process.exit(failures === 0 ? 0 : 1);
