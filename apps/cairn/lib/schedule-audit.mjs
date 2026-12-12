import { readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';

// schedule-audit.mjs —— 课表核对：**平台上有这门课，课表里就必须有**（全程只读）
//
// 起因（2026-10-12 用户报的）：学校 2026-09-21 给 2026 级「配课」了 PSY1202 大学生心理健康，
// Canvas 上当天就有这门课了，但 Cairn 的课表是 09-13 手工导入的**静态表** —— 没人比过，
// 于是这门课在 Cairn 上"从来没出现过"，一直到用户自己撞见。同一次核对还发现
// MARX1205 形势与政策的周次被写成了另一个教学班（S1 的 5/8/11/14，而本人是 S2 的 6/9/12/14）。
//
// 这个模块只做一件事：把「Canvas 上有课的课程代码」和「课表里出现过的课程代码」对一遍。
//   * Canvas 有、课表没有 → **missing**（要报：可能是配课/选课变了而课表没跟上）
//   * 课表有、Canvas 没有 → **orphan**（只记进结果，不打扰：体育课这类本来就不在 Canvas 上）
// 边界写清楚：它**不猜时间、不改课表**。上课时间只能以学校课表 / 选课网「我的课表」为准，
// 机器猜不出来 —— 猜错的代价是漏课，比不报还糟。

/** 课程代码长这样：MATH1860J / ENGR1010J / PSY1202 / KE1201 / AI3602 / CHN0410J。 */
export const COURSE_CODE_RE = /\b([A-Z]{2,6}\d{3,4}[A-Z]?)\b/g;

// 教室缩写（SY 上院 / DXY 东下院 …，见学院课表的 Navigation 页）长得也像课程代码
// （DXY311 这种），课表里"转场 → 东下院 DXY311"这类行会被误认成课程 —— 先抠掉再找课程代码。
export const VENUE_CODE_RE = /\b(SY|ZY|XY|DSY|DZY|DXY|CRQ|LBL)\s?-?\d{2,4}\b/g;

/** 线上课：Canvas 上有，但本来就不排固定时间（所以课表里没有也不算漏）。 */
export const DEFAULT_SKIP_CODES = ['PUM1201'];

/** 平台级"课程"（不是学生自己的课），按名字排掉。 */
export const DEFAULT_SKIP_NAME_RE = /undergraduate students|^students$/i;

/**
 * 从任意文本里抠出课程代码（去重、保持出现顺序）。
 * @param {string} text
 * @returns {string[]}
 */
export function extractCodes(text) {
  const out = [];
  const s = String(text || '').toUpperCase().replace(VENUE_CODE_RE, ' ');
  for (const m of s.matchAll(COURSE_CODE_RE)) {
    const code = m[1];
    if (!out.includes(code)) out.push(code);
  }
  return out;
}

/**
 * 课表里出现过的全部课程代码（课表行里课名常写成「中文名 · English Name CODE」）。
 * @param {Array<{course?:string}>} rows
 * @returns {Set<string>}
 */
export function codesInSchedule(rows = []) {
  const set = new Set();
  for (const r of Array.isArray(rows) ? rows : []) {
    for (const code of extractCodes(r && r.course)) set.add(code);
  }
  return set;
}

/**
 * 核对课表。
 * @param {{
 *   courses?: Array<{course?:string, id?:string}>,
 *   canvasCourses?: Array<{id?:number|string, code?:string, name?:string, url?:string}>,
 *   skipCodes?: string[],
 *   skipNameRe?: RegExp,
 * }} opts
 * @returns {{ok:boolean, checked:number, have:string[], missing:Array<object>, orphan:Array<object>, skipped:string[]}}
 */
export function auditSchedule({
  courses = [],
  canvasCourses = [],
  skipCodes = DEFAULT_SKIP_CODES,
  skipNameRe = DEFAULT_SKIP_NAME_RE,
} = {}) {
  const inSchedule = codesInSchedule(courses);
  const skip = new Set((skipCodes || []).map((c) => String(c).toUpperCase()));
  const missing = [];
  const skipped = [];
  const seen = new Set();

  for (const c of Array.isArray(canvasCourses) ? canvasCourses : []) {
    const name = String((c && c.name) || '');
    const code = String((c && c.code) || '').toUpperCase() || (extractCodes(name)[0] || '');
    if (!code) continue;                                    // 抠不出代码的平台课，不参与核对
    if (skipNameRe && skipNameRe.test(name)) continue;
    if (skip.has(code)) { skipped.push(code); continue; }
    if (seen.has(code)) continue;                            // 同一门课多个 section 只报一次
    seen.add(code);
    if (!inSchedule.has(code)) {
      missing.push({
        code,
        name: name || code,
        canvas_id: (c && c.id) != null ? c.id : null,
        url: (c && c.url) || null,
      });
    }
  }

  const canvasCodes = new Set(
    (Array.isArray(canvasCourses) ? canvasCourses : [])
      .map((c) => String((c && c.code) || '').toUpperCase() || (extractCodes((c && c.name) || '')[0] || ''))
      .filter(Boolean),
  );
  const orphan = [];
  for (const code of inSchedule) {
    if (!canvasCodes.has(code) && !skip.has(code)) {
      orphan.push({ code, rows: (Array.isArray(courses) ? courses : [])
        .filter((r) => extractCodes(r && r.course).includes(code)).length });
    }
  }

  return {
    ok: true,
    checked: canvasCodes.size,
    have: [...inSchedule].sort(),
    missing,
    orphan: orphan.sort((a, b) => a.code.localeCompare(b.code)),
    skipped,
  };
}

/** 一句话标题（给通知用）。 */
export function missingTitle(missing = []) {
  const codes = missing.map((m) => m.code);
  if (!codes.length) return '';
  if (codes.length === 1) return `课表可能漏了一门课：${codes[0]}`;
  return `课表可能漏了 ${codes.length} 门课：${codes.join(' / ')}`;
}

// ---------- 另一半：学校发了新版课表 = 该按班号重核一遍 ----------
// 上面那半能抓"平台上有课、课表没有"（PSY1202 那种），但抓不到**周次/教室被写错**
// （MARX1205 那种：拿学院总表里"1 班"那一行覆盖了本人选课网的数据）。
// 这一半只做一件很便宜的判断：课程资料目录里有没有**比上次更晚出现**的学校课表文件
// （`(S-V7).xlsx` / `课表.xlsx` 这类）。有 → 提醒按班号核一遍。不解析内容、不猜。

/** 从文件名里读学校课表的版本号：`(S-V7)` / `S-V10` / `V6` 都能认；认不出返回 0。 */
export function timetableVersion(name) {
  const m = /(?:S\s?[-\s]?V|V)\s?(\d{1,2})(?!\d)/i.exec(String(name || ''));
  return m ? Number(m[1]) : 0;
}

/** 名字像不像"学校课表"（学院每学期都发同一套文件名，只是版本号在变）。 */
export function looksLikeTimetable(name) {
  // 两种都认：① 名字里写着「课表 / UndergraduateClass / Course List」；
  // ② 带学院那套版本号标记（`(S-V7)` / `S-V10`）—— 学院发课表就长这样。
  return /课表|UndergraduateClass|Course\s*List|S\s?[-\s]?V\s?\d{1,2}/i.test(String(name || ''));
}

/**
 * 从 [{name, mtime}] 里挑"最新那一版"学校课表：先比版本号，再比修改时间。
 * @param {Array<{name:string, mtime:number}>} entries
 * @returns {{name:string, mtime:number, version:number}|null}
 */
export function pickLatestTimetable(entries = []) {
  const cands = (Array.isArray(entries) ? entries : [])
    .filter((e) => e && looksLikeTimetable(e.name))
    .map((e) => ({ name: String(e.name), mtime: Number(e.mtime) || 0, version: timetableVersion(e.name) }));
  if (!cands.length) return null;
  cands.sort((a, b) => (b.version - a.version) || (b.mtime - a.mtime) || b.name.localeCompare(a.name));
  return cands[0];
}

/** 课程资料目录里，像学校课表的文件（浅扫 maxDepth 层，跳过隐藏目录）。 */
export function collectTimetableFiles(root, { maxDepth = 3 } = {}) {
  const out = [];
  const step = (dir, depth) => {
    let items = [];
    try { items = readdirSync(dir, { withFileTypes: true }); } catch { return; }
    for (const it of items) {
      if (String(it.name).startsWith('.')) continue;
      const full = join(dir, it.name);
      if (it.isDirectory()) {
        if (depth < maxDepth) step(full, depth + 1);
      } else if (looksLikeTimetable(it.name)) {
        try { out.push({ name: it.name, path: full, mtime: statSync(full).mtimeMs }); } catch { /* ignore */ }
      }
    }
  };
  if (root) step(root, 1);
  return out;
}

/**
 * 拉一次 Canvas 的"我在上的课"（只读 GET，一次请求）。
 * @param {{config:object, fetchImpl?:Function, timeoutMs?:number, exclude?:string[]}} opts
 */
export async function fetchCanvasCourses({
  config = {}, fetchImpl = fetch, timeoutMs = 20000, exclude = [],
} = {}) {
  const base = String(config.base_url || '').replace(/\/$/, '');
  const token = String(config.token || '');
  if (!base || !token) return { ok: false, error: 'Canvas 配置里缺少域名或令牌' };
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await fetchImpl(`${base}/api/v1/courses?enrollment_state=active&per_page=100`, {
      headers: { Authorization: `Bearer ${token}` },
      signal: ctrl.signal,
    });
    if (!res.ok) return { ok: false, error: `Canvas 返回 ${res.status}` };
    const raw = await res.json();
    const skip = (exclude || []).map((x) => String(x).toLowerCase());
    const list = (Array.isArray(raw) ? raw : [])
      .filter((c) => {
        const code = String(c.course_code || '').toLowerCase();
        const name = String(c.name || '').toLowerCase();
        return !skip.some((s) => s && (code.includes(s) || name.includes(s)));
      })
      .map((c) => ({
        id: c.id,
        // Canvas 的 course_code 形如「本-(2026-2027-1)-PSY1202-01-大学生心理健康」：取其中的课程代码
        code: extractCodes(c.course_code || '')[0] || '',
        name: c.name || '',
        url: base && c.id ? `${base}/courses/${c.id}` : null,
      }));
    return { ok: true, courses: list };
  } catch (e) {
    return { ok: false, error: (e && e.message) || String(e) };
  } finally {
    clearTimeout(timer);
  }
}
