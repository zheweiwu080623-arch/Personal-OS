// schedule-layout.js —— 日程几何布局引擎（经典脚本，挂 window.ScheduleLayout）
//
// 单测：tests/schedule-layout.test.mjs          （node tests/schedule-layout.test.mjs）
// 使用方：public/app.js 的 renderWeek() / dayTimelineInto()；University OS 的 TODAY 时间轴。
//
// 为什么单独一个文件：app.js 已经 4800 多行，而"把一组带起止时间的事件摆进一天的时间网格"
// 是**纯几何**（不碰 DOM、不碰数据、不发请求）。单拎出来才能把它当函数测（不重叠 / 分列 /
// 最小高度 / 极短事件折叠），也不会继续把主程序撑大。它与 schedule-input.js 同款：
// **经典脚本**（不是 ESM），必须在 app.js 之前加载。
//
// @contract
//   layout(items, opts) -> results[]
//     items[i] = { key: string, startMs?: number, endMs?: number, startMin?: number, endMin?: number }
//       · key 必填且同一 layout 内唯一；
//       · startMs/endMs = epoch 毫秒（按本地时区换算成"当天第几分钟"）；
//       · startMin/endMin = 当天分钟数（可小数），**有就优先于 startMs/endMs**（免时区换算）；
//       · 其余字段（title/color/origin…）一律忽略、不回传。
//     opts = { startMin=420(07:00), endMin=1440(24:00), hourPx=56, minBlockPx=22,
//              minDurationMin=20, collapseBelowMin=30, laneGapPct=1 }
//       别名（给调用方省事）：dayStartMin=startMin、dayEndMin=endMin、pxPerHour=hourPx。
//     results[i] = { key, top, height, leftPct, widthPct, lane, lanes, collapsed }
//       · top/height 单位 px，top 相对网格顶部 =（当天分钟 - startMin)/60*hourPx；
//       · leftPct/widthPct 单位 %，相对"当天那一列"的宽度；
//       · 容器高度由调用方定：(endMin-startMin)/60*hourPx。
//
// 保证（每一条都有单测）：
//   1) 同一 layout 内任意两项的矩形**面积不相交**（水平或垂直至少一边不重叠；允许纵向首尾相接）；
//   2) 并发（含同起止、完全重叠、嵌套、3+ 并发）必分不同 lane，lane 数 = 该重叠簇的列数；
//   3) 先按 minDurationMin / minBlockPx 扩到"看得见"，**再**分 lane —— 最小高度不会制造新重叠；
//   4) 极短事件 collapsed=true（只显示时间+标题的紧凑样式，由 CSS 处理）；
//   5) 纯函数、无 DOM、无 Date.now / Math.random：相同输入 → 输出逐字节相同。
//
// 诚实边界：这里只管"摆在哪"，不管"该不该摆"。全天 / 没有具体时刻的条目**不能**喂进来
// （它们不该被画成时间块），这一步由调用方（app.js）负责过滤。
(function (global) {
  'use strict';

  var DEFAULTS = {
    startMin: 420,        // 07:00
    endMin: 1440,         // 24:00
    hourPx: 56,
    minBlockPx: 22,
    minDurationMin: 20,
    collapseBelowMin: 30, // 原始时长 < 30 分钟 = 极短事件（折叠成一行）
    laneGapPct: 1,        // 并发列之间的水平缝隙（百分比）
  };

  var MIN_MS = 60000;

  function isFiniteNum(v) { return typeof v === 'number' && isFinite(v); }

  function pick(v, fallback) {
    if (v === null || v === undefined || v === '') return fallback;
    var n = Number(v);
    return isFinite(n) ? n : fallback;
  }

  /** 把用户传的 opts 补全并夹到合理范围（确定性：同样的 opts 永远得到同样的结果）。 */
  function resolveOpts(opts) {
    var o = opts || {};
    var startMin = pick(o.startMin != null ? o.startMin : o.dayStartMin, DEFAULTS.startMin);
    var endMin = pick(o.endMin != null ? o.endMin : o.dayEndMin, DEFAULTS.endMin);
    if (!(endMin > startMin)) endMin = startMin + 60;
    var hourPx = Math.max(1, pick(o.hourPx != null ? o.hourPx : o.pxPerHour, DEFAULTS.hourPx));
    var minBlockPx = Math.max(1, pick(o.minBlockPx, DEFAULTS.minBlockPx));
    var minDurationMin = Math.max(0, pick(o.minDurationMin, DEFAULTS.minDurationMin));
    var collapseBelowMin = Math.max(0, pick(o.collapseBelowMin, DEFAULTS.collapseBelowMin));
    var laneGapPct = Math.max(0, Math.min(50, pick(o.laneGapPct, DEFAULTS.laneGapPct)));
    // 最小显示时长 = max(按分钟定的, 按最小像素高度反推的) —— 两个下限统一成一个。
    var minDisplayMin = Math.max(minDurationMin, (minBlockPx * 60) / hourPx);
    return {
      startMin: startMin, endMin: endMin, hourPx: hourPx,
      minBlockPx: minBlockPx, minDurationMin: minDurationMin,
      collapseBelowMin: collapseBelowMin, laneGapPct: laneGapPct,
      minDisplayMin: minDisplayMin, windowMin: endMin - startMin,
    };
  }

  /** 一条 item → 当天分钟数区间（未扩展、未夹窗口）。 */
  function rawMinutes(item) {
    var it = item || {};
    if (isFiniteNum(it.startMin)) {
      var s0 = it.startMin;
      var e0 = isFiniteNum(it.endMin) ? it.endMin : s0;
      return { start: s0, end: e0 < s0 ? s0 : e0 };
    }
    var sMs = Number(it.startMs);
    if (!isFinite(sMs)) return { start: NaN, end: NaN };
    var d = new Date(sMs);
    // 用"起始那天的 00:00"做基准：跨天的 endMs 会得到 >1440 的分钟数，随后被窗口裁掉。
    var sod = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
    var s = (sMs - sod) / MIN_MS;
    var eMs = Number(it.endMs);
    var e = isFinite(eMs) ? (eMs - sod) / MIN_MS : s;
    if (!(e >= s)) e = s;
    return { start: s, end: e };
  }

  /**
   * 单条 item → 归一化节点：{key, start, end, rawDur, collapsed}
   * 顺序很重要：**先把可见时长扩到最小值，再拿去分 lane**，这样 min-height 不会造出新重叠。
   */
  function normalizeItem(item, index, opts) {
    var it = item || {};
    var key = it.key === undefined || it.key === null ? '#' + index : String(it.key);
    var raw = rawMinutes(it);
    var rawStart = raw.start;
    var rawEnd = raw.end;
    var rawDur = (isFinite(rawStart) && isFinite(rawEnd)) ? Math.max(0, rawEnd - rawStart) : 0;
    if (!isFinite(rawStart)) { rawStart = opts.startMin; rawEnd = opts.startMin; }

    // 先把区间夹进可见窗口；完全在窗口外的条目只留零高度占位（不该被画出来）。
    var st = Math.max(rawStart, opts.startMin);
    var en = Math.min(rawEnd, opts.endMin);
    if (!(en > st)) {
      return {
        key: key, start: Math.min(Math.max(rawStart, opts.startMin), opts.endMin),
        end: Math.min(Math.max(rawStart, opts.startMin), opts.endMin),
        rawDur: rawDur, collapsed: true,
      };
    }
    var dur = Math.max(en - st, opts.minDisplayMin);
    if (dur > opts.windowMin) dur = opts.windowMin;
    if (st + dur > opts.endMin) st = Math.max(opts.startMin, opts.endMin - dur);
    en = st + dur;

    return {
      key: key,
      start: st,
      end: en,
      rawDur: rawDur,
      // 折叠判定看**原始**时长：12 分钟的会扩到看得见，但语义上它仍是个"极短事件"
      collapsed: rawDur < opts.collapseBelowMin,
    };
  }

  /** 按 (start, end, key) 的稳定顺序排下标 —— 保证相同输入永远得到相同输出。 */
  function sortedIndexes(nodes) {
    return nodes.map(function (_, i) { return i; }).sort(function (a, b) {
      var na = nodes[a]; var nb = nodes[b];
      if (na.start !== nb.start) return na.start - nb.start;
      if (na.end !== nb.end) return na.end - nb.end;
      if (na.key !== nb.key) return na.key < nb.key ? -1 : 1;
      return a - b;
    });
  }

  /**
   * 重叠簇（cluster）：把区间按时间扫一遍，连续交叠的归为一簇。
   * 首尾相接（a.end === b.start）**不算**重叠 —— 它们可以共用一列。
   * @param {{start:number,end:number}[]} ranges
   * @returns {number[][]} 每簇是 ranges 的下标数组（簇按时间先后；簇内按开始时间）
   */
  function cluster(ranges) {
    var idx = sortedIndexes(ranges);
    var out = [];
    var cur = null;
    var curEnd = -Infinity;
    for (var i = 0; i < idx.length; i += 1) {
      var k = idx[i];
      var r = ranges[k];
      if (cur && r.start < curEnd) {
        cur.push(k);
        if (r.end > curEnd) curEnd = r.end;
      } else {
        cur = [k];
        out.push(cur);
        curEnd = r.end;
      }
    }
    return out;
  }

  /**
   * 簇内分列（greedy interval partitioning）：按开始时间扫，放进"当前空出来的最左一列"。
   * 开始时间有序时这个贪心是最优的（列数 = 最大并发数）。
   * @param {{start:number,end:number,key?:string}[]} nodes 一般是同一簇的成员
   * @returns {{key:string,lane:number,lanes:number}[]} 与入参**同序**
   */
  function assignLanes(nodes) {
    var list = nodes || [];
    var idx = sortedIndexes(list.map(function (n) { return { start: n.start, end: n.end, key: n.key == null ? '' : String(n.key) }; }));
    var laneEnds = [];
    var laneOf = new Array(list.length);
    for (var i = 0; i < idx.length; i += 1) {
      var k = idx[i];
      var n = list[k];
      var lane = -1;
      for (var j = 0; j < laneEnds.length; j += 1) {
        if (laneEnds[j] <= n.start) { lane = j; break; }
      }
      if (lane < 0) { lane = laneEnds.length; laneEnds.push(n.end); }
      else laneEnds[lane] = n.end;
      laneOf[k] = lane;
    }
    var lanes = laneEnds.length;
    return list.map(function (n, i) {
      return { key: n.key == null ? '' : String(n.key), lane: laneOf[i], lanes: lanes };
    });
  }

  /**
   * 布局入口。
   * @returns {{key,top,height,leftPct,widthPct,lane,lanes,collapsed}[]} 与 items **同序**
   */
  function layout(items, opts) {
    var o = resolveOpts(opts);
    var list = items || [];
    var nodes = list.map(function (it, i) { return normalizeItem(it, i, o); });
    var clusters = cluster(nodes);
    var results = new Array(nodes.length);

    for (var ci = 0; ci < clusters.length; ci += 1) {
      var members = clusters[ci];
      var lanesInfo = assignLanes(members.map(function (i) { return nodes[i]; }));
      var lanes = lanesInfo.length ? lanesInfo[0].lanes : 1;
      var colPct = 100 / lanes;
      // 独占一列时不留缝（整列铺满）；并发时才用 laneGapPct 把相邻块分开。
      var gap = lanes > 1 ? Math.min(o.laneGapPct, colPct * 0.4) : 0;
      for (var mi = 0; mi < members.length; mi += 1) {
        var ni = members[mi];
        var node = nodes[ni];
        var lane = lanesInfo[mi].lane;
        var rawHeight = (node.end - node.start) / 60 * o.hourPx;
        results[ni] = {
          key: node.key,
          top: (node.start - o.startMin) / 60 * o.hourPx,
          // 零高度占位（完全在窗口外的条目）保持 0，否则会被撑成 22px 压到别人身上。
          height: rawHeight > 0 ? Math.max(rawHeight, o.minBlockPx) : 0,
          leftPct: lane * colPct + gap / 2,
          widthPct: colPct - gap,
          lane: lane,
          lanes: lanes,
          collapsed: node.collapsed,
        };
      }
    }

    return results;
  }

  /** 两个矩形（top/height/leftPct/widthPct）是否**有面积**相交。首尾相接返回 false。 */
  function rectsOverlap(a, b, eps) {
    var e = isFinite(eps) ? eps : 1e-9;
    var v = Math.min(a.top + a.height, b.top + b.height) - Math.max(a.top, b.top);
    var h = Math.min(a.leftPct + a.widthPct, b.leftPct + b.widthPct) - Math.max(a.leftPct, b.leftPct);
    return v > e && h > e;
  }

  /** 一天的分钟数（本地时区）；调用方一般不需要，测试与调试用。 */
  function minutesOfDay(ms) {
    var d = new Date(ms);
    return d.getHours() * 60 + d.getMinutes() + d.getSeconds() / 60;
  }

  var api = {
    layout: layout,
    cluster: cluster,
    assignLanes: assignLanes,
    rectsOverlap: rectsOverlap,
    minutesOfDay: minutesOfDay,
    resolveOpts: resolveOpts,
    DEFAULTS: DEFAULTS,
    VERSION: '2026-10-21a',
  };

  global.ScheduleLayout = api;
  if (typeof module !== 'undefined' && module && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : this);
