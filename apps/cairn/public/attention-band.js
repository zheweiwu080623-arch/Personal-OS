// attention-band.js —— Display Layer 4 · Briefing-first Home（Lead 维护）
//
// 首页顺序（GOAL visible-briefings-and-action-oriented-home-ui §3）：
//   A Briefing 主面板（briefing-panel.js，早/晚切换、状态、Top3、完整简报）
//   B 现在需要你处理（本文件；最多 1–3 条，只收 P0/P1 或 action_required）
//   C 系统刚刚运行 / 替你处理（activity-panel.js；运行记录/观察归并/待批准/回执缺口分开）
//   D 最近发现的变化（activity-panel.js；最多 3 条，低价值折叠）
//   E 接下来一段时间（本文件；today.blocks，承诺/建议/推断分样式）
//   F 晚间复盘（briefing-panel.js；真实晚报结论 + 今日完成/未完成 + 明日风险）
//   G 数据源状态（activity-panel.js；底部一行，异常可见，明细折叠）
//
// 边界：只读现有 API（/api/attention + 面板各自 GET digest/job-runs/pending/status）；
// 不排序、不重算分、不建第二套生命周期/合并；缺失字段由 CairnAttention3 标“未接入”。
(() => {
  const A = window.CairnAttention3;
  const BAND_ID = 'attention-band';
  const VIEW_ID = 'view-today';
  const LAST_VISIT_KEY = 'planner-attn-last-visit';
  const REFRESH_MS = 300000;
  if (!A) { console.error('[home4] CairnAttention3 missing'); return; }

  const esc = A.esc, rel = A.relTime;
  let host = null, timer = null, inflight = null;

  const goTab = (tab) => { try { if (typeof switchTab === 'function') switchTab(tab); } catch { /* ignore */ } };
  const view = () => document.getElementById(VIEW_ID);
  function actionFor(kind) {
    if (kind === 'task') return { label: '去处理', tab: 'tasks' };
    if (kind === 'notification') return { label: '看信息', tab: 'recommend-notifications' };
    if (kind === 'event' || kind === 'course' || kind === 'conflict') return { label: '看日程', tab: 'calendar' };
    if (kind === 'observation') return { label: '去复核', tab: 'recommend-notifications' };
    if (kind === 'approval') return { label: '去确认', tab: 'university-os' };
    return { label: '查看', tab: 'today' };
  }
  const TIER = { p0: 'P0 立即', p1: 'P1 重要', p2: 'P2 普通', p3: 'P3 背景' };
  const tierOf = (it) => String(it && it.tier || 'p2').toLowerCase();
  const tierLabel = (t) => TIER[t] || t || '未定级';
  function minutesNow(nowMs) { const d = new Date(nowMs); return d.getHours() * 60 + d.getMinutes(); }
  function hm(min) { const m = Number(min); if (!Number.isFinite(m)) return ''; return String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(Math.round(m % 60)).padStart(2, '0'); }
  const ORIGIN_META = {
    confirmed: { chip: '你已确认', tone: 'confirmed' },
    external: { chip: '实际日历事实', tone: 'external' },
    inferred: { chip: '系统建议 · 未确认', tone: 'inferred' },
    proposed: { chip: '系统建议 · 未确认', tone: 'inferred' },
    system: { chip: '系统建议 · 未确认', tone: 'inferred' },
  };
  function originMeta(b) { return ORIGIN_META[String(b && b.origin || '')] || { chip: '确认状态未知', tone: 'unknown' }; }

  /* ---------------- 观察/证据索引（按后端稳定引用，不按标题猜） ---------------- */
  function taskIdOfRef(ref) {
    const s = String(ref || '');
    let m = /(?:ext:)?cairn:task:([0-9a-f-]{16,})/i.exec(s);
    if (m) return m[1];
    m = /^task:([0-9a-f-]{16,})$/i.exec(s);
    return m ? m[1] : null;
  }
  function buildObservationIndex(data) {
    const map = new Map();
    const seen = new Set();
    const feed = (data && data.meta && data.meta.observation_feed && data.meta.observation_feed.items) || [];
    const obs = (data && data.observations && data.observations.items) || [];
    const add = (ev) => {
      if (!ev || seen.has(ev.id)) return;
      seen.add(ev.id);
      const ids = new Set();
      const t1 = taskIdOfRef(ev.related_task_ref); if (t1) ids.add(t1);
      for (const s of ev.source_refs || []) { const t = taskIdOfRef(s); if (t) ids.add(t); }
      if (ev.possible_task && ev.possible_task.related_task_ref) { const t = taskIdOfRef(ev.possible_task.related_task_ref); if (t) ids.add(t); }
      for (const id of ids) { if (!map.has(id)) map.set(id, []); map.get(id).push(ev); }
    };
    for (const e of feed) add(e);
    for (const o of obs) add(o);
    return map;
  }
  function itemTaskId(it) {
    if (!it) return null;
    if (it.ref_kind === 'task') return String(it.ref_id || '');
    for (const s of it.source_refs || []) { const t = taskIdOfRef(s); if (t) return t; }
    return taskIdOfRef(it.related_task_ref);
  }
  function attachObservations(items, index) {
    return (items || []).map((it) => {
      const id = itemTaskId(it);
      let events = (id && index.get(id)) ? index.get(id).slice() : [];
      if (!events.length && it.canonical_item_id) {
        for (const list of index.values()) {
          const hit = list.filter((e) => e.canonical_item_id && e.canonical_item_id === it.canonical_item_id);
          if (hit.length) events = events.concat(hit);
        }
      }
      const uniq = []; const seen = new Set();
      for (const e of events) { if (!seen.has(e.id)) { seen.add(e.id); uniq.push(e); } }
      uniq.sort((a, b) => Date.parse(b.observed_at || b.last_changed_at || 0) - Date.parse(a.observed_at || a.last_changed_at || 0));
      return Object.assign({}, it, { __events: uniq });
    });
  }

  /** NOW：P0/P1 或 action_required；同 canonical_item_id 合成一个主对象（后端可靠 ID 才合并）。 */
  function pickNowItems(data, limit) {
    const n = Number(limit) || 2;
    const raw = (data && data.now && Array.isArray(data.now.items)) ? data.now.items : [];
    const eligible = raw.filter((it) => { const t = tierOf(it); return t === 'p0' || t === 'p1' || it.action_required === true; });
    const groups = new Map();
    for (const it of eligible) {
      const key = (typeof it.canonical_item_id === 'string' && it.canonical_item_id) ? ('c:' + it.canonical_item_id) : ('i:' + (it.id || Math.random()));
      if (!groups.has(key)) groups.set(key, { item: it, merged: [] });
      else groups.get(key).merged.push(it);
    }
    const merged = [];
    for (const g of groups.values()) {
      const base = Object.assign({}, g.item);
      if (g.merged.length) base.__merged_count = g.merged.length + 1;
      merged.push(base);
    }
    const index = buildObservationIndex(data);
    const withEvents = attachObservations(merged, index);
    return { items: withEvents.slice(0, n), total: withEvents.length, more: Math.max(0, withEvents.length - n) };
  }

  function pickUpcoming(data, nowMs, limit) {
    const n = Number(limit) || 3;
    const t = (data && data.today) || {};
    const blocks = Array.isArray(t.blocks) ? t.blocks : [];
    const nowMin = minutesNow(nowMs);
    const rows = blocks.filter((b) => !b.all_day && Number.isFinite(Number(b.end_min)) && Number(b.end_min) > nowMin && Number.isFinite(Number(b.start_min)))
      .sort((a, b) => Number(a.start_min) - Number(b.start_min));
    const allDay = Number(t.all_day) || (Array.isArray(t.all_day) ? t.all_day.length : 0);
    const conflicts = Number(t.conflicts) || (Array.isArray(t.conflicts) ? t.conflicts.length : 0);
    return { rows: rows.slice(0, n), remaining: Math.max(0, rows.length - n), allDay, undated: Number(t.undated_count) || 0, conflicts, nowMin };
  }

  function changeLabel(ct) {
    const m = { created: '新增', status_changed: '状态变化', file_modified: '文件修改', file_created: '文件新增', file_deleted: '文件删除', source_created: '来源新增', deadline_changed: '截止变化', reminder: '提醒' };
    return m[String(ct || '')] || String(ct || '变化');
  }
  function observationLine(e) {
    return '<li><b>' + esc(changeLabel(e.change_type)) + '</b> · ' + esc(e.summary || e.title || e.id)
      + ' <span class="dl4-muted">' + esc(e.source || '') + ' · ' + esc(rel(Date.parse(e.observed_at || e.last_changed_at || 0) || 0)) + '</span>'
      + (e.status ? ' <span class="dl2-chip" data-state="' + (String(e.status).toUpperCase() === 'RESOLVED' ? 'resolved' : 'external') + '">' + esc(e.status) + '</span>' : '')
      + '</li>';
  }

  function nowItemHtml(it) {
    const tier = tierOf(it);
    const act = actionFor(it.ref_kind);
    const titleAttr = (it.ref_kind === 'task' && it.ref_id) ? ' data-edit="task" data-id="' + esc(it.ref_id) + '"' : '';
    const why = String(it.why_now || it.why || '').trim();
    const merged = it.__merged_count ? '<span class="dl2-chip" data-state="confirmed">已归并 ' + it.__merged_count + ' 条（后端 canonical）</span>' : '';
    const evHtml = (it.__events && it.__events.length)
      ? '<div class="dl4-muted" style="margin-top:3px">关联来源事件 ' + it.__events.length + '</div><ul class="dl4-events">' + it.__events.slice(0, 6).map(observationLine).join('') + '</ul>'
      : '<div class="dl4-gaps">' + (it.related_task_ref || it.canonical_item_id ? '<span class="dl4-muted">后端未返回关联来源事件</span>' : A.gapChip('canonical_item_id')) + '</div>';
    return '<div class="dl4-now-item" data-tier="' + esc(tier) + '">'
      + '<div class="dl4-now-row1"><span class="dl2-tier" data-tier="' + esc(tier) + '">' + esc(tierLabel(tier)) + '</span>'
      + '<span class="dl4-now-title"' + titleAttr + '>' + esc(it.title || '(未命名事项)') + (it.subtitle ? ' <small class="dl4-muted">' + esc(it.subtitle) + '</small>' : '') + '</span></div>'
      + '<div class="dl4-now-row2"><span><b>为什么现在：</b>' + esc(why || '后端未给 why') + '</span>'
      + (it.due_at ? '<span>截止 ' + esc(it.due_at) + (it.days_left != null ? '（' + (Number(it.days_left) < 0 ? '逾期 ' + Math.abs(Number(it.days_left)) + ' 天' : '还剩 ' + Number(it.days_left) + ' 天') + '）' : '') + '</span>' : '')
      + '<span>来源 ' + esc(it.source || '未接入') + '</span></div>'
      + '<div class="dl4-now-row3"><button class="btn small" data-goto="' + esc(act.tab) + '">' + esc(act.label) + '</button>'
      + (it.ref_kind === 'notification' ? '<button class="btn small" data-goto="recommend-notifications">看信息</button>' : '')
      + '<details class="dl4-now-details"><summary>依据与来源事件</summary>'
      + '<dl class="dl4-detail-grid">'
      + '<dt>权威</dt><dd>' + esc(it.authority || '未接入') + '</dd>'
      + '<dt>置信度</dt><dd>' + (A.stateOf(it, 'confidence').state === 'present' ? esc(it.confidence) : A.gapChip('confidence')) + '</dd>'
      + '<dt>最近变化</dt><dd>' + (A.stateOf(it, 'last_changed_at').state === 'present' ? esc(A.absTime(it.last_changed_at)) : A.gapChip('last_changed_at')) + '</dd>'
      + '<dt>关联任务</dt><dd>' + (it.related_task_ref ? esc(it.related_task_ref) : A.gapChip('related_task_ref')) + '</dd>'
      + '<dt>证据</dt><dd>' + (Array.isArray(it.evidence_refs) && it.evidence_refs.length ? esc(it.evidence_refs.join('、')) : A.gapChip('evidence_refs')) + '</dd>'
      + '</dl>' + evHtml
      + '<div class="dl4-gaps">' + merged + A.gapChip('dedup_reason') + '</div>'
      + '</details></div></div>';
  }

  function renderNow(data, nowMs) {
    const { items, more } = pickNowItems(data, 2);
    if (!items.length) {
      const c = (data && data.counts) || {};
      return '<section class="dl4-sec" data-accent="hot" id="now-actions"><div class="dl4-sec-h"><span class="dl4-kicker">B / NOW</span><h2 class="dl4-h2">现在需要你处理</h2><span class="dl4-meta">只收 P0/P1 或显式需动作</span></div>'
        + '<div class="dl4-empty"><b>当前没有需要你立刻处理的高优先级事项。</b>未完成 ' + (Number(c.undated) || 0) + ' 个无日期事项、' + (Number(c.inbox_active) || 0) + ' 条活动通知；它们不占首屏。'
        + '<div style="margin-top:5px"><button class="btn small" data-goto="recommend-notifications">收件箱</button> <button class="btn small" data-goto="tasks">全部任务</button></div></div></section>';
    }
    return '<section class="dl4-sec" data-accent="hot" id="now-actions"><div class="dl4-sec-h"><span class="dl4-kicker">B / NOW</span><h2 class="dl4-h2">现在需要你处理</h2><span class="dl4-meta">' + items.length + ' 项 · 后端排序' + (more ? ' · 另有 ' + more + ' 项折叠' : '') + '</span></div>'
      + '<div class="dl4-now-list">' + items.map(nowItemHtml).join('') + '</div></section>';
  }

  function renderUpcoming(data, nowMs) {
    const u = pickUpcoming(data, nowMs, 3);
    const rows = u.rows.map((b) => {
      const om = originMeta(b);
      const start = Number.isFinite(Number(b.start_min)) ? hm(b.start_min) : String(b.start || '').slice(11, 16);
      const end = Number.isFinite(Number(b.end_min)) ? hm(b.end_min) : String(b.end || '').slice(11, 16);
      return '<div class="dl4-up-row" data-origin="' + esc(om.tone) + '"><span class="dl4-up-time">' + esc(start) + '–' + esc(end) + '</span><span class="dl4-up-title">' + esc(b.title || '') + '</span><span class="dl2-chip" data-state="' + esc(om.tone) + '">' + esc(om.chip) + '</span></div>';
    }).join('');
    const foot = [];
    if (u.remaining) foot.push('还有 ' + u.remaining + ' 项');
    if (u.allDay) foot.push(u.allDay + ' 个全天');
    if (u.undated) foot.push(u.undated + ' 个无日期');
    if (u.conflicts) foot.push('<b>' + u.conflicts + ' 处冲突</b>');
    return '<section class="dl4-sec" id="upcoming"><div class="dl4-sec-h"><span class="dl4-kicker">E / NEXT</span><h2 class="dl4-h2">接下来一段时间</h2><span class="dl4-meta">只显示未结束、有时间的事项</span></div>'
      + (rows ? '<div class="dl4-up">' + rows + '</div>' : '<div class="dl4-empty">今天剩余时间没有排定的事项（全天/无日期不进时间轴）。</div>')
      + (foot.length ? '<div class="dl4-up-foot">' + foot.join(' · ') + (u.undated ? ' <button class="btn small" data-goto="recommend-notifications">去收件箱</button>' : '') + '</div>' : '')
      + '</section>';
  }

  function panelPlaceholder(text) { return '<div class="dl4-empty" data-tone="bad">' + esc(text) + '</div>'; }

  function mountPanels(data) {
    const B = window.CairnBriefing || {};
    const C = window.CairnActivity || {};
    const hero = document.getElementById('briefing-hero');
    const evening = document.getElementById('evening-review');
    const sys = document.getElementById('system-handled');
    const changes = document.getElementById('recent-changes');
    const sources = document.getElementById('source-strip');
    try {
      if (B && !B.stub && typeof B.mountHero === 'function') B.mountHero(hero, {}); else if (hero) hero.innerHTML = panelPlaceholder('简报面板尚未接入（briefing-panel.js placeholder）');
      if (B && !B.stub && typeof B.mountEvening === 'function') B.mountEvening(evening, {}); else if (evening) evening.innerHTML = panelPlaceholder('晚间复盘面板尚未接入');
      if (C && !C.stub && typeof C.mountSystem === 'function') C.mountSystem(sys, { attention: data }); else if (sys) sys.innerHTML = panelPlaceholder('系统运行记录面板尚未接入');
      if (C && !C.stub && typeof C.mountChanges === 'function') C.mountChanges(changes, { attention: data }); else if (changes) changes.innerHTML = panelPlaceholder('最近变化面板尚未接入');
      if (C && !C.stub && typeof C.mountSources === 'function') C.mountSources(sources, { attention: data }); else if (sources) sources.innerHTML = '';
    } catch (e) { console.error('[home4] panel mount failed', e); }
  }

  function renderFrame() {
    const viewEl = view();
    if (viewEl) { viewEl.classList.add('home-v3'); viewEl.classList.add('home-v4'); }
    const band = document.getElementById(BAND_ID);
    if (!band) return;
    band.innerHTML = '<div class="dl4-home">'
      + '<div class="dl4-main"><div class="dl4-slot" id="briefing-hero"></div><div id="now-actions-slot"></div><div class="dl4-slot" id="system-handled"></div><div class="dl4-slot" id="recent-changes"></div></div>'
      + '<aside class="dl4-side"><div id="upcoming-slot"></div><div class="dl4-slot" id="evening-review"></div>'
      + '<div class="dl4-actions">'
      + '<button class="btn small" data-goto="recommend-notifications">收件箱（生命周期）</button>'
      + '<button class="btn small" data-goto="tasks">全部任务</button>'
      + '<button class="btn small" data-goto="calendar">日程</button>'
      + '<button class="btn small" data-goto="university-os">University OS</button>'
      + '<button class="dl4-legacy-toggle" id="dl4-legacy-toggle">显示旧版首页卡片</button>'
      + '<span class="dl4-muted" id="dl4-generated">只读投影 · 生成中…</span>'
      + '</div></aside>'
      + '<footer class="dl4-source-slot" id="source-strip"></footer></div>';
    if (!band.__dl4GotoBound) {
      band.__dl4GotoBound = true;
      band.addEventListener('click', (e) => {
        const g = e.target.closest && e.target.closest('[data-goto]');
        if (g) { e.preventDefault(); e.stopPropagation(); goTab(g.dataset.goto); }
      }, true);
      band.addEventListener('click', (e) => {
        const ed = e.target.closest && e.target.closest('[data-edit][data-id]');
        if (ed && typeof openEdit === 'function') { e.preventDefault(); try { openEdit(ed.dataset.edit, ed.dataset.id); } catch { /* ignore */ } }
      });
    }
    const legacyBtn = band.querySelector('#dl4-legacy-toggle');
    if (legacyBtn) legacyBtn.onclick = () => {
      const v = view(); if (!v) return;
      const legacy = v.classList.toggle('home-v3-legacy');
      legacyBtn.textContent = legacy ? '收起旧版首页卡片' : '显示旧版首页卡片';
      if (legacy) window.scrollTo({ top: 0, behavior: 'smooth' });
    };
  }

  function fillAttention(data, prevVisit) {
    const nowMs = Date.now();
    const gen = document.getElementById('dl4-generated');
    if (gen) gen.textContent = '只读投影 · 生成于 ' + A.absTime(data.generated_at) + (prevVisit ? ' · 上次看 ' + rel(prevVisit, nowMs) : '');
    const nowSlot = document.getElementById('now-actions-slot'); if (nowSlot) nowSlot.innerHTML = renderNow(data, nowMs);
    const upSlot = document.getElementById('upcoming-slot'); if (upSlot) upSlot.innerHTML = renderUpcoming(data, nowMs);
    try { localStorage.setItem(LAST_VISIT_KEY, String(Date.now())); } catch { /* ignore */ }
  }

  function renderError(err) {
    const gen = document.getElementById('dl4-generated');
    if (gen) gen.textContent = '只读投影不可用：' + String(err && err.message ? err.message : err);
    const nowSlot = document.getElementById('now-actions-slot');
    if (nowSlot) nowSlot.innerHTML = '<section class="dl4-sec" data-accent="hot"><div class="dl4-sec-h"><span class="dl4-kicker">B / NOW</span><h2 class="dl4-h2">注意力投影暂不可用</h2></div><div class="dl4-empty" data-tone="bad"><b>读不到 /api/attention</b>。这不等于“没有事要做”：简报、日程、收件箱仍可用。<div style="margin-top:5px"><button class="btn small" id="dl4-retry">重试</button></div></div></section>';
    const retry = nowSlot && nowSlot.querySelector('#dl4-retry'); if (retry) retry.onclick = () => refresh(true);
  }

  async function refresh() {
    if (inflight) return inflight;
    let prev = null; try { prev = Number(localStorage.getItem(LAST_VISIT_KEY)) || null; } catch { prev = null; }
    inflight = (async () => {
      let data = null;
      try { data = await A.getAttention({ timeoutMs: 10000 }); if (!data || !data.now) throw new Error('payload 缺少 now'); fillAttention(data, prev); }
      catch (e) { renderError(e); }
      mountPanels(data);
    })().finally(() => { inflight = null; });
    return inflight;
  }

  function place() {
    const v = view(); if (!v || !host) return;
    v.classList.add('home-v3'); v.classList.add('home-v4');
    if (host.parentElement !== v) v.insertBefore(host, v.firstChild);
    else if (v.firstElementChild !== host) v.insertBefore(host, v.firstElementChild);
  }

  window.CairnHome4 = { pickNowItems, pickUpcoming, buildObservationIndex, attachObservations, originMeta, tierOf, changeLabel, itemTaskId };
  window.AttentionBand = {
    mount(el) {
      host = (el && el.nodeType === 1) ? el : document.getElementById(BAND_ID);
      if (!host) return;
      renderFrame();
      mountPanels(null); // 简报/运行面板独立取数，不等 attention（简报必须是首屏第一优先）
      place();
      setTimeout(place, 250); setTimeout(place, 1000);
      refresh();
      if (timer) clearInterval(timer);
      timer = setInterval(() => { if (document.visibilityState !== 'hidden') refresh(); }, REFRESH_MS);
    },
    refresh() { return refresh(); },
  };
})();
