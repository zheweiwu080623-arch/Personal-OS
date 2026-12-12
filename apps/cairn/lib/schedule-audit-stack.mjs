// schedule-audit-stack.mjs —— 「课表核对」的接线（对照逻辑在 lib/schedule-audit.mjs）
//
// 为什么要单独一个 stack：主程序有 **2100 行护栏**（它只该留接线）。所以这里装三件事：
//   ① 状态（上次核对时间 / 上次结果）存哪 —— 走 store.getSync('schedule_audit')；
//   ② 什么时候该跑 —— 启动 3 分钟后先查一次，之后每 24 小时一次；
//   ③ 跑一次做什么 —— 见 lib/schedule-audit.mjs 的文件头（缺课 → 通知；新版课表 → 提醒重核）。
// 主程序那边只剩：一行 import、一行建、一行进心跳清单、一行路由。

import { canvasConfigFromStore } from './canvas-check.mjs';
import { resolveCourseDir } from './course-assist.mjs';
import {
  auditSchedule, collectTimetableFiles, fetchCanvasCourses, missingTitle, pickLatestTimetable,
} from './schedule-audit.mjs';

/** 只读接口的路径（界面/脚本可以随时看一次，不写任何东西）。 */
export const AUDIT_PATH = '/api/schedule-audit';

const INTERVAL_MS = 24 * 3600000;      // 一天一次
const FIRST_DELAY_MS = 3 * 60000;      // 启动 3 分钟后先查一次（别和开机那堆活抢）

export function createScheduleAudit({
  store, dataDir = '', startedAt = Date.now(), log = () => {}, warn = () => {},
} = {}) {
  function state() {
    const raw = store.getSync('schedule_audit');
    if (raw) {
      try { return JSON.parse(raw); } catch { /* 坏数据当没有 */ }
    }
    return { at: null, checked: 0, missing: [], orphan: [], error: null, timetable: null };
  }

  function save(patch) {
    const next = { ...state(), ...patch };
    store.setSync('schedule_audit', JSON.stringify(next));
    return next;
  }

  /** 到点没有：第一次在启动 3 分钟后，之后每 24 小时。 */
  function due() {
    const st = state();
    const last = st.at ? new Date(st.at).getTime() : 0;
    if (!last) return Date.now() - startedAt > FIRST_DELAY_MS;
    if (!st.timetable) return true;      // 还没记过"学校课表基线" → 尽快补一次（只补一次）
    return Date.now() - last >= INTERVAL_MS;
  }

  /**
   * 跑一次。`write=false` 只算不写（只读接口用）。
   * 取数失败**如实返回** ok:false —— 不假装查过。
   */
  async function runOnce({ write = true } = {}) {
    const cfg = canvasConfigFromStore(store);
    if (!cfg.ok) {
      if (write) save({ at: new Date().toISOString(), error: cfg.error });
      return { ok: false, error: cfg.error, checked: 0, missing: [], orphan: [] };
    }
    const conf = JSON.parse(store.getConnector('canvas')?.config_json || '{}');
    const got = await fetchCanvasCourses({ config: cfg });
    if (!got.ok) {
      if (write) save({ at: new Date().toISOString(), error: got.error });
      return { ok: false, error: got.error, checked: 0, missing: [], orphan: [] };
    }

    // 「数据源 → Canvas」里被排除掉的课不该再报（用户明确退了 / 不想看）
    const excluded = String(conf.exclude_courses || '').split(/[,，\s]+/).map((s) => s.trim()).filter(Boolean);
    const excludedUpper = new Set(excluded.map((s) => s.toUpperCase()));
    const audit = auditSchedule({ courses: store.listCourses(), canvasCourses: got.courses });
    const missing = audit.missing.filter((m) => !excludedUpper.has(m.code)
      && !excluded.some((x) => String(m.canvas_id) === x || (m.name && m.name.includes(x))));

    const at = new Date().toISOString();
    const prev = state();
    const hadMissing = (prev.missing || []).length > 0;

    // 另一半：学校发了新版课表（`(S-V7).xlsx` 这类）→ 提醒按自己的班号重核一遍。
    // 只比"文件变没变"，不解析内容；第一次见到只记基线（不打扰）。
    let newTimetable = null;
    try {
      const latest = pickLatestTimetable(collectTimetableFiles(resolveCourseDir({ dataDir })));
      if (latest) {
        newTimetable = latest.name;
        const ack = prev.timetable || null;
        const changed = ack && (ack.name !== latest.name || Number(ack.mtime) !== Number(latest.mtime));
        if (write && changed) {
          notifyOnce(`schedule-timetable:${latest.name}`, {
            title: `学院发了新版课表：${latest.name}`,
            message: '按**你自己的班号**核一遍 Cairn 课表 —— 周次和教室会变（2026-10 就出过一回事：学院总表里"1 班"那一行的周次被当成了本人的）。\n核对顺序：① 选课网「我的课表」/ 交我办（个人权威，带班号）→ ② 学院这份表里你那个班号的那一行。有出入以 ① 为准，改完可以让 agent 同步进课表。',
            priority: 0, at,
          });
        }
        if (write) save({ timetable: { name: latest.name, mtime: latest.mtime, at } });
      }
    } catch (e) {
      warn(`[schedule-audit] 查新版课表出错：${(e && e.message) || e}`);
    }

    if (write) {
      save({ at, checked: audit.checked, missing, orphan: audit.orphan, error: null });
      if (missing.length) {
        notifyOnce(`schedule-audit:${missing.map((m) => m.code).sort().join(',')}`, {
          title: missingTitle(missing),
          message: `${missing.map((m) => `· ${m.code} ${m.name}`).join('\n')}\nCanvas 上有这门课，Cairn 课表里却没有 ⇒ 去学校课表 / 选课网「我的课表」核对上课时间，再补进课表（也可以直接让 agent 补）。`,
          url: missing[0].url || null,
          priority: 1,
          at,
        });
      }
    }
    return {
      ok: true,
      checked: audit.checked,
      missing,
      orphan: audit.orphan,
      skipped: audit.skipped,
      recovered: hadMissing && !missing.length,
      new_timetable: newTimetable,
    };
  }

  /** 同一批缺课只报一次（外部 id 去重）；不推手机、不弹窗。 */
  function notifyOnce(externalId, { title, message, priority = 0, url = null, at }) {
    const exists = store.listNotifications().some((n) => n.external_id === externalId);
    if (exists) return false;
    store.createNotification({
      title, message, trigger_at: at, repeat: 'none',
      source: 'processor:schedule-audit', external_id: externalId,
      priority, url, last_fired_at: at,
    });
    return true;
  }

  /** 心跳作业：返回 { note } 才会进 job_runs（没缺课就安静）。 */
  async function run() {
    const r = await runOnce({ write: true });
    if (!r.ok) return { error: `课表核对没跑成：${r.error}` };
    if (r.missing.length) return { note: `课表可能漏了 ${r.missing.map((m) => m.code).join(' / ')}（已写通知）` };
    if (r.recovered) return { note: '课表已补齐：Canvas 上的课现在都在课表里了' };
    return {};
  }

  /** 只读接口：随时看一次核对结果，不写状态。 */
  async function peek() {
    const r = await runOnce({ write: false });
    return { ...r, last: state() };
  }

  const handles = (p, method = 'GET') => p === AUDIT_PATH && method === 'GET';

  async function handle(req, res, sendJson) {
    const r = await peek();
    return sendJson(res, 200, { schema: 'schedule-audit.v1', at: new Date().toISOString(), ...r });
  }

  return { due, run, peek, handles, handle, state, path: AUDIT_PATH };
}
