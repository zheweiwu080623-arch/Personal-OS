// 「推荐通知」标注测试（离线）。
//
//   node tests/recommended.test.mjs
//
// 验证：重要 / 紧急 两维**互相独立**；四象限分档；排序（又急又重要在最前）；计数；形状。
//
// 2026-10-15 收紧口径后补的用例（⑤⑥）：几周前同步进来的旧通知**不再算"紧急"** ——
// 收紧前 371 条里 351 条被判紧急，这一栏就没意义了（见 lib/recommended.mjs 顶部注释）。
import { annotate, annotateAll, OVERDUE_GRACE_DAYS, QUADRANT, RECOMMENDED_SCHEMA, URGENT_DAYS } from '../lib/recommended.mjs';
import { buildPlanContext } from '../lib/priority.mjs';

let failures = 0;
const ok = (label, cond, detail = '') => {
  if (cond) console.log(`  PASS ${label}`);
  else { failures += 1; console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`); }
};

console.log('recommended.test.mjs');

const DAY = 86400000;
const NOW = new Date('2026-10-15T09:00:00+08:00').getTime();
const at = (days) => new Date(NOW + days * DAY).toISOString();
const ctx = {};                        // 空规划上下文也能跑（只是没有"命中规划"加分）
const opts = { now: NOW };
// 真实存在的通知都带 created_at；提醒时间和创建时间差得远 ⇒ 是"真的有截止时间"，不是同步补录
const CREATED = NOW - 3 * DAY;

// ① 又急又重要：报名通知，明天截止
const a = annotate({ id: 'n1', title: '关于2026年12月全国大学英语四、六级考试报名的通知', message: '请于截止前报名', source: 'connector:webpage', trigger_at: at(1), created_at: CREATED }, ctx, opts);
ok('① 判为紧急', a.urgent === true, JSON.stringify(a.days_left));
ok('① 判为重要', a.important === true, `score=${a.score} band=${a.band}`);
ok('① 落在"紧急且重要"', a.quadrant === QUADRANT.BOTH, a.quadrant);
ok('① 带可读理由', typeof a.why === 'string' && a.why.length > 0, a.why);

// ② 只是信息：讲座通知，20 天后
const b = annotate({ id: 'n2', title: '某讲座通知', message: '', source: 'connector:webpage', trigger_at: at(20) }, ctx, opts);
ok('② 不紧急', b.urgent === false);
ok('② 不重要', b.important === false, `score=${b.score}`);
ok('② 落在"一般"', b.quadrant === QUADRANT.OTHER, b.quadrant);

// ③ 重要但不紧急：命中你的规划 + 一周内到期（分数够高，但还没到 3 天内）
const ctx2 = buildPlanContext({ goals: { goals: ['十一月要考托福', '本学期把英语六级考过'] } }, { now: NOW });
const c = annotate({ id: 'n3', title: '关于大学英语六级考试报名与准考证打印的通知', message: '', source: 'connector:email_sjtu', trigger_at: at(5), created_at: CREATED }, ctx2, opts);
ok('③ 重要（命中规划 + 一周内到期，分数进高档）', c.important === true, `score=${c.score} band=${c.band}`);
ok('③ 不紧急（还有 5 天，没到 3 天内）', c.urgent === false && c.days_left === 5, JSON.stringify(c.days_left));
ok('③ 落在"重要"', c.quadrant === QUADRANT.IMPORTANT, c.quadrant);

// ④ 紧急但不重要：逾期未完成的任务
const d = annotate({ id: 'n4', title: '交作业', message: '', source: 'ddl', trigger_at: at(-2), created_at: CREATED }, ctx, opts);
ok('④ 紧急（已逾期）', d.urgent === true, JSON.stringify(d.days_left));
ok('④ 落在"紧急"', d.quadrant === QUADRANT.URGENT, d.quadrant);

// ⑤ 旧通知不算紧急：一个三周前就响过的提醒，今天再挂"紧急"只会让这一栏失去意义
const e = annotate({ id: 'n5', title: '关于XX课程的日常通知', message: '', source: 'connector:canvas', trigger_at: at(-21), created_at: NOW - 40 * DAY }, ctx, opts);
ok('⑤ 三周前的旧通知：不紧急', e.urgent === false, JSON.stringify(e.days_left));
ok('⑤ 旧通知也不会因为"逾期"就加分变重要', e.important === false, `score=${e.score} band=${e.band}`);

// ⑥ 待办逾期超过宽限期：不再天天喊紧急（但还是"没做完"）
const f = annotate({ id: 'n6', title: '交作业', message: '', source: 'ddl', trigger_at: at(-(OVERDUE_GRACE_DAYS + 13)), created_at: NOW - 40 * DAY }, ctx, opts);
ok(`⑥ 待办逾期超过 ${OVERDUE_GRACE_DAYS} 天：不紧急`, f.urgent === false, JSON.stringify(f.days_left));
ok('⑥ 但任务本身仍然算"重要"（已经过期还没做完）', Number.isFinite(f.score) && f.why.includes('过期'));

// ⑦ 「重点来源」不再自动等于「重要」，但那个信号要留着（界面另给一枚小标）
const g = annotate({ id: 'n7', title: '学院年度总结', message: '', source: 'app', trigger_at: null, priority: 1 }, ctx, opts);
ok('⑦ priority=1 但没有分数支撑：不算「重要」', g.important === false, `score=${g.score} band=${g.band}`);
ok('⑦ 但仍然标明"来自重点来源"（不丢信息）', g.priority_source === true);
ok('⑦ 既不急也不重要 → 一般', g.quadrant === QUADRANT.OTHER, g.quadrant);

// ⑧ 界面友好：来源去掉 connector: 前缀，原始来源留着
ok('⑧ source 去掉 connector: 前缀（界面好看）', a.source === 'webpage' && a.source_raw === 'connector:webpage', a.source);
ok('⑧ 常量对外可见（页面/文档要引用）', URGENT_DAYS === 3 && OVERDUE_GRACE_DAYS === 7);

// ⑨ 同步补录型公告：提醒时间就是同步时刻 ⇒ 没有真实截止，一律不算"紧急"
//    （不排掉这一类，教务处一次同步进来的 19 条公告会全部挂上「紧急」）
const h = annotate({ id: 'n8', title: '交大教务处: 关于2026级平台能力测试的通知', message: '', source: 'connector:webpage', trigger_at: at(0), created_at: NOW - 600 }, ctx, opts);
ok('⑨ 补录型公告（提醒时间≈创建时间）：不紧急', h.urgent === false, JSON.stringify(h.days_left));
ok('⑨ 并且如实告诉界面"没有真实截止时间"', h.has_deadline === false);
ok('⑨ 真有截止的条目仍然是 has_deadline=true', a.has_deadline === true && d.has_deadline === true);

// ---------- 批量：排序 + 计数 + 形状 ----------
const all = annotateAll([
  { id: 'n2', title: '某讲座通知', source: 'connector:webpage', trigger_at: at(20), created_at: CREATED },
  { id: 'n4', title: '交作业', source: 'ddl', trigger_at: at(-2), created_at: CREATED },
  { id: 'n1', title: '关于2026年12月全国大学英语四、六级考试报名的通知', source: 'connector:webpage', trigger_at: at(1), created_at: CREATED },
  { id: 'n3', title: '关于大学英语六级考试报名与准考证打印的通知', source: 'connector:email_sjtu', trigger_at: at(5), created_at: CREATED },
], ctx2, opts);
ok('批量：schema 正确', all.schema === RECOMMENDED_SCHEMA);
ok('批量：总数正确', all.total === 4);
ok('批量：排序把"又急又重要"放最前', all.items[0].id === 'n1', all.items.map((x) => x.id).join(','));
ok('批量：四象限计数相加等于总数',
  Object.values(all.counts).reduce((s, n) => s + n, 0) === 4, JSON.stringify(all.counts));
ok('批量：每条都有 important/urgent 两个布尔',
  all.items.every((x) => typeof x.important === 'boolean' && typeof x.urgent === 'boolean'));
ok('批量：每条都带 why',
  all.items.every((x) => typeof x.why === 'string' && x.why.length > 0));

console.log('');
console.log(failures === 0 ? 'recommended.test: PASS' : `recommended.test: FAIL (${failures})`);
process.exit(failures === 0 ? 0 : 1);
