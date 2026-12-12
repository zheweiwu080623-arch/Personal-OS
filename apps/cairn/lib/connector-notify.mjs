// connector-notify.mjs —— 外部同步进来的通知，**时间语义**上的那一条判据。
//
// 为什么单独一个文件：同一条判据过去只写在 server.mjs 的通知调度里（server.mjs:717），
// 现在「推荐通知」页判断"急不急"也要用它 —— 一处一 owner，别再抄第二份。
//
// 判据本身：「补录型」条目 = 来源是外部同步，且**提醒时间 ≈ 创建时间**。
// 也就是说这个提醒时间是同步那一刻顺手填的，不是别人真的给了你一个截止时间。
// 这类条目不该被当成"紧急"（否则一次同步进来的几十条公告会全部挂上紧急）。
const TOLERANCE_MS = 3600000;   // 1 小时，与 server.mjs 原先的取值一致

/** @param {{source?:string, trigger_at?:string|number, created_at?:number|string}} n */
export function isBackfilledConnectorNotification(n = {}) {
  if (!String(n.source || '').startsWith('connector:')) return false;
  const t = new Date(n.trigger_at).getTime();
  const c = Number(n.created_at) || 0;
  if (!t || !c) return true;
  return Math.abs(t - c) < TOLERANCE_MS;
}
