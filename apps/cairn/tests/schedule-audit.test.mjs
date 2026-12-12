// 课表核对（lib/schedule-audit.mjs）的验证。
//
//   node tests/schedule-audit.test.mjs
//
// 为什么有这条测试：2026-10-12 用户报「大学生心理健康与形势与政策从没出现在 Cairn 上」——
// 真实原因是学校 09-21 给 2026 级配课了 PSY1202，而 Cairn 的课表是手工导入的静态表，没人比对。
// 这条测试锁住三件事：
//   ① 真能抓到"平台上有课、课表没有"（用真实课程代码复现 PSY1202 那个场景）；
//   ② 不误报线上课（PUM1201）和平台级课程（Undergraduate Students）；同一门课的多个 section 只报一次；
//   ③ 边界写死：只报 missing，不改任何东西（纯函数、无副作用）。

import {
  DEFAULT_SKIP_CODES, auditSchedule, codesInSchedule, collectTimetableFiles, extractCodes,
  fetchCanvasCourses, looksLikeTimetable, missingTitle, pickLatestTimetable, timetableVersion,
} from '../lib/schedule-audit.mjs';

import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

let failures = 0;
const ok = (label, cond, detail = '') => {
  if (cond) console.log(`  PASS ${label}`);
  else { failures += 1; console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`); }
};

console.log('schedule-audit.test.mjs');

// ---------------- ① 抠代码 ----------------
{
  ok('从「中文名 · English CODE」里抠出代码',
    JSON.stringify(extractCodes('综合英语 · Academic Writing I ENGL1000J')) === '["ENGL1000J"]');
  ok('一行里多个代码都抠出来', JSON.stringify(extractCodes('ENGR1010J / MATH1860J')) === '["ENGR1010J","MATH1860J"]');
  ok('中文名里没有代码时返回空', extractCodes('🌅 起床 / 洗漱 / 早餐').length === 0);
  ok('大小写混着也能认', extractCodes('psy1202 大学生心理健康')[0] === 'PSY1202');
  ok('教室缩写（DXY311）不会被当成课程代码',
    extractCodes('🚶 转场 → 东下院 DXY311（RC 习题课）').length === 0,
    JSON.stringify(extractCodes('🚶 转场 → 东下院 DXY311（RC 习题课）')));
  const set = codesInSchedule([
    { course: '形势与政策 MARX1205' },
    { course: '数据科学入门(工程) · Data Science for Future Engineers STAT1000J' },
    { course: '🎮 娱乐' },
  ]);
  ok('课表代码集合对得上', set.has('MARX1205') && set.has('STAT1000J') && set.size === 2, [...set].join(','));
}

// ---------------- ② 抓"平台上有课、课表没有"（PSY1202 那个真场景） ----------------
{
  const courses = [
    { course: '高等数学B1 · Honors Mathematics II MATH1860J' },
    { course: '综合英语 · Academic Writing I ENGL1000J' },
    { course: '计算机导论 · Intro to Computers & Programming ENGR1010J' },
    { course: '数据科学入门(工程) · Data Science for Future Engineers STAT1000J' },
    { course: '体育(1) · Physical Education I KE1201' },
    { course: '大学生思想文化素养 MARX1224' },
    { course: '形势与政策 MARX1205' },
  ];
  const canvas = [
    { id: 98969, code: 'PSY1202', name: '大学生心理健康', url: 'https://oc.sjtu.edu.cn/courses/98969' },
    { id: 97692, code: 'PUM1201', name: '国家安全教育' },
    { id: 98439, code: 'MARX1224', name: '思政课（文化）' },
    { id: 97810, code: 'ENGL1000J', name: 'Academic Writing Ⅰ' },
    { id: 98444, code: 'MARX1205', name: 'Circumstance and Policy' },
    { id: 97815, code: 'STAT1000J', name: 'Data Science for Future Engineers' },
    { id: 97780, code: 'MATH1860J', name: 'Honors Mathematics II' },
    { id: 97789, code: 'ENGR1010J', name: 'Intro to Computers & Programming' },
    { id: 79842, code: '', name: 'Undergraduate Students' },
  ];
  const r = auditSchedule({ courses, canvasCourses: canvas });
  ok('抓到了漏掉的那门课（PSY1202）',
    r.missing.length === 1 && r.missing[0].code === 'PSY1202', JSON.stringify(r.missing));
  ok('漏掉的课带着 Canvas 链接（能点进去核对）',
    r.missing[0].url === 'https://oc.sjtu.edu.cn/courses/98969', String(r.missing[0].url));
  ok('线上课 PUM1201 不算漏（进 skipped）', r.skipped.includes('PUM1201'), r.skipped.join(','));
  ok('平台级课程（Undergraduate Students）不参与核对', r.checked === 8, String(r.checked));
  ok('课表里没写代码的作息块不会被当成课程（orphan 只报 KE1201 这类）',
    r.orphan.length === 1 && r.orphan[0].code === 'KE1201', JSON.stringify(r.orphan));
  ok('补上课表后就不再报（同一份 Canvas 数据）', (() => {
    const after = auditSchedule({
      courses: courses.concat([{ course: '大学生心理健康 PSY1202' }]),
      canvasCourses: canvas,
    });
    return after.missing.length === 0;
  })());
  ok('通知标题人话可读', missingTitle(r.missing) === '课表可能漏了一门课：PSY1202', missingTitle(r.missing));
  ok('没有漏课时不产标题', missingTitle([]) === '');
}

// ---------------- ③ 多 section / 纯函数边界 ----------------
{
  const r = auditSchedule({
    courses: [],
    canvasCourses: [
      { id: 1, code: 'PSY1202', name: '大学生心理健康 S1' },
      { id: 2, code: 'PSY1202', name: '大学生心理健康 S2' },
    ],
  });
  ok('同一门课多个 section 只报一条', r.missing.length === 1, JSON.stringify(r.missing));
  ok('课表为空时也不抛，如实报全部为漏', r.ok === true && r.have.length === 0);
  ok('默认跳过清单就是线上课那一门',
    JSON.stringify(DEFAULT_SKIP_CODES) === '["PUM1201"]', JSON.stringify(DEFAULT_SKIP_CODES));
  ok('传空数组不抛', auditSchedule({}).missing.length === 0);
  ok('候选课表里塞垃圾也不抛', auditSchedule({ courses: [null, {}, { course: 123 }] }).ok === true);
}

// ---------------- ④ 取数只读：失败要如实返回，不假装成功 ----------------
{
  const noCfg = await fetchCanvasCourses({ config: {} });
  ok('没配 Canvas 时如实返回失败', noCfg.ok === false && /缺少域名或令牌/.test(noCfg.error), String(noCfg.error));

  const notOk = await fetchCanvasCourses({
    config: { base_url: 'https://example.test', token: 'x' },
    fetchImpl: async () => ({ ok: false, status: 401 }),
  });
  ok('Canvas 报错时如实透出状态码', notOk.ok === false && /401/.test(notOk.error), String(notOk.error));

  const boom = await fetchCanvasCourses({
    config: { base_url: 'https://example.test', token: 'x' },
    fetchImpl: async () => { throw new Error('socket hang up'); },
  });
  ok('网络炸了不抛、返回错误', boom.ok === false && /socket hang up/.test(boom.error), String(boom.error));

  const good = await fetchCanvasCourses({
    config: { base_url: 'https://oc.sjtu.edu.cn/', token: 'x' },
    fetchImpl: async () => ({
      ok: true,
      json: async () => ([
        { id: 98969, course_code: '本-(2026-2027-1)-PSY1202-01-大学生心理健康', name: '大学生心理健康' },
        { id: 79842, course_code: '', name: 'Undergraduate Students' },
      ]),
    }),
  });
  ok('从 Canvas 的 course_code 里取到标准课程代码',
    good.ok === true && good.courses[0].code === 'PSY1202', JSON.stringify(good.courses));
  ok('取到的课带可点链接', good.courses[0].url === 'https://oc.sjtu.edu.cn/courses/98969', String(good.courses[0].url));
}

// ---------------- ⑤ 学校发了新版课表 → 认版本、挑最新那版、扫得到 ----------------
{
  ok('认出版本号 (S-V7)',
    timetableVersion('FA26_学院文件_【26秋】2026-2027-1(Fall)UndergraduateClass (S-V7).xlsx') === 7);
  ok('认出版本号（大小写 / 空格都行）', timetableVersion('UndergraduateClass (s v10).xlsx') === 10);
  ok('认不出就是 0', timetableVersion('说明.md') === 0);
  ok('分得出"像课表"的文件名',
    looksLikeTimetable('FA26_学院文件_【26秋】UndergraduateClass (S-V6) 课程表.xlsx')
    && !looksLikeTimetable('FA26_ENGR1010J_Week3_Lab1.pdf'));

  const latest = pickLatestTimetable([
    { name: 'A (S-V5).xlsx', mtime: 100 },
    { name: 'B (S-V7).xlsx', mtime: 50 },          // 版本更新，但文件更"旧"（拷过来的）
    { name: 'C (S-V6) 课程表.xlsx', mtime: 200 },
    { name: 'ENGR1010J_Week3_Lab1.pdf', mtime: 999 },
  ]);
  ok('挑最新那一版：先比版本号，再比时间', latest && latest.name === 'B (S-V7).xlsx', JSON.stringify(latest));
  ok('一个课表文件都没有时返回 null',
    pickLatestTimetable([{ name: 'a.pdf', mtime: 1 }]) === null);

  const dir = mkdtempSync(join(tmpdir(), 'cairn-timetable-'));
  try {
    mkdirSync(join(dir, '00 学院文件与课程表'));
    writeFileSync(join(dir, '00 学院文件与课程表', 'UndergraduateClass (S-V7).xlsx'), 'x');
    writeFileSync(join(dir, '说明.md'), 'x');
    const found = collectTimetableFiles(dir);
    ok('能扫到子文件夹里的课表文件（说明.md 不算）',
      found.length === 1 && found[0].name.includes('S-V7'), JSON.stringify(found.map((f) => f.name)));
    ok('目录不存在时返回空数组、不抛', collectTimetableFiles(join(dir, 'nope')).length === 0);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

console.log('');
console.log(failures === 0 ? 'schedule-audit.test: PASS' : `schedule-audit.test: FAIL (${failures})`);
process.exit(failures === 0 ? 0 : 1);
