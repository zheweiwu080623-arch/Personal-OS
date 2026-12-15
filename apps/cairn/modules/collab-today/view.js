// Today 顶部的紧凑「Agent 实时协作条与待审批卡片」。
// 完整工作流可视化在 /collab-hub（顶层工作台）；这里保证打开首页第一眼能看到并操作。

import {
  buildStageModel, diffRows, diffSummary, esc, postDecision, postEnvelope,
  safeJson, shortId, sortedRuns, statusLabel, triggerLabel,
} from '../collab-hub/shared.js';

const STYLE = `
  <style>
    .cht { background:linear-gradient(135deg,#0d1420,#111b2b); border:1px solid #2b3a55; border-radius:12px; padding:11px 13px; color:#e8ecf4; margin:0 0 12px; font-size:12px; }
    .cht * { box-sizing:border-box; }
    .cht-head { display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap; }
    .cht-title { font-weight:700; color:#a8c1ff; font-size:13px; }
    .cht-dot { display:inline-block; width:8px; height:8px; border-radius:50%; background:#3fbf86; margin-right:6px; box-shadow:0 0 8px #3fbf86; }
    .cht-dot.wait { background:#e3ad4c; box-shadow:0 0 8px #e3ad4c; }
    .cht .btn { background:#1a2434; color:#e8ecf4; border:1px solid #34425a; border-radius:6px; padding:4px 9px; cursor:pointer; font-size:11px; }
    .cht .btn.primary { background:#7aa2ff; color:#0b1220; border-color:#7aa2ff; font-weight:600; }
    .cht .btn.danger { background:#3a1f27; border-color:#7d3b4a; color:#ffd5dc; }
    .cht .dim { color:#8b95a8; font-size:11px; }
    .cht input, .cht select, .cht textarea { background:#090d14; border:1px solid #2a3446; color:#e8ecf4; border-radius:6px; padding:5px 7px; font-size:12px; }
    .cht textarea { width:100%; min-height:64px; font-family:ui-monospace, Consolas, monospace; }
    .cht-row { display:flex; gap:7px; align-items:center; flex-wrap:wrap; }
    .cht-intake { display:grid; grid-template-columns:1fr 112px auto; gap:6px; margin-top:8px; }
    .cht-chips { display:flex; gap:6px; flex-wrap:wrap; margin-top:7px; }
    .cht-chip { padding:2px 7px; border-radius:999px; background:#172133; border:1px solid #2d3a54; color:#a8c1ff; font-size:10px; }
    .cht-chip.wait { background:#3a2f17; color:#f3c46b; border-color:#6f5721; }
    .cht-chip.ok { background:#123326; color:#6ee7a8; border-color:#236b4a; }
    .cht-inbox { margin-top:8px; display:grid; grid-template-columns:repeat(auto-fit,minmax(250px,1fr)); gap:7px; }
    .cht-card { background:#0d131e; border:1px solid #2a3549; border-radius:9px; padding:8px 9px; }
    .cht-card b { font-size:12px; }
    .cht ul { margin:4px 0 0; padding-left:16px; }
    .cht li { margin:1px 0; }
    .cht .diff-add { color:#6ee7a8; } .cht .diff-del { color:#ff8a8a; } .cht .diff-move { color:#f3c46b; }
    .cht-msg { margin-top:6px; padding:5px 8px; border-radius:6px; background:#12202e; color:#b9d2ff; }
    .cht-msg.err { background:#321a20; color:#ffb4be; }
    .cht-edit { margin-top:6px; }
    @media (max-width: 760px) { .cht-intake { grid-template-columns:1fr; } }
  </style>`;

const state = { view: {}, runs: [], notice: '', error: '', editing: {}, drafts: {}, objective: '', domain: 'schedule', busy: false };
let root = null;
let ctxRef = null;
let pollTimer = null;
let mounted = false;
let lastLifecycle = '';

function pendingMap() {
  const map = new Map();
  for (const item of state.view.pending_changesets || []) if (item?.changeset_id) map.set(item.changeset_id, item);
  return map;
}

async function getJson(path) {
  const res = await fetch(path);
  const data = await res.json().catch(() => ({}));
  if (!res.ok || data.ok === false) throw new Error(data.error || `请求失败（${res.status}）`);
  return data;
}

async function load() {
  if (!mounted || !root) return;
  try {
    const [projection, trace] = await Promise.all([
      getJson('/api/schedule-loop').catch(() => ({ view: {} })),
      getJson('/api/schedule-loop/trace?limit=10').catch(() => ({ runs: [] })),
    ]);
    if (!mounted) return;
    state.view = projection.view || {};
    state.runs = sortedRuns(trace, 10);
    state.error = '';
    render();
  } catch (error) {
    if (!mounted) return;
    state.error = String(error.message || error);
    render();
  }
}

function scheduleNextPoll() {
  if (pollTimer) clearTimeout(pollTimer);
  pollTimer = null;
  if (!mounted) return;
  pollTimer = setTimeout(async () => {
    if (document.hidden) { scheduleNextPoll(); return; }
    await load();
    scheduleNextPoll();
  }, 2500);
}

function renderCard(item) {
  const cs = item.changeset_id;
  const editing = Boolean(state.editing[cs]);
  const draft = state.drafts[cs] !== undefined ? state.drafts[cs] : safeJson(item.diff || {});
  const counts = diffSummary(item.diff || {});
  return `<div class="cht-card" data-cs="${esc(cs)}">
    <div class="cht-row" style="justify-content:space-between">
      <span class="cht-row"><span class="cht-chip wait">${esc(item.risk_level || '风险')}</span><b>${esc(shortId(cs))}</b></span>
      <span class="dim">${esc(item.proposed_by || '')}</span>
    </div>
    <div class="dim" style="margin-top:4px">＋${counts.added} ↕${counts.moved} －${counts.removed} · ${esc((item.reasons || []).map((r) => r.title || r.reason || '').filter(Boolean).join('；') || '待审批变更')}</div>
    ${counts.added || counts.moved || counts.removed ? `<ul>${diffRows(item.diff || {})}</ul>` : ''}
    <div class="cht-row" style="margin-top:6px">
      <button class="btn primary" data-action="approve" data-cs="${esc(cs)}">批准</button>
      ${editing
        ? `<button class="btn primary" data-action="edit-confirm" data-cs="${esc(cs)}">确认编辑并批准</button><button class="btn" data-action="edit-cancel" data-cs="${esc(cs)}">取消</button>`
        : `<button class="btn" data-action="edit-open" data-cs="${esc(cs)}">编辑后批准</button>`}
      <button class="btn danger" data-action="reject" data-cs="${esc(cs)}">驳回</button>
      <button class="btn" data-action="open-hub">看流水线 →</button>
    </div>
    ${editing ? `<div class="cht-edit"><textarea data-edit-json="${esc(cs)}">${esc(draft)}</textarea></div>` : ''}
  </div>`;
}

function render() {
  if (!root) return;
  const pending = state.view.pending_changesets || [];
  const runs = state.runs.slice(0, 3);
  const latest = runs[0];
  const stateLabel = latest ? statusLabel(latest.status) : '空闲';
  const gateWaiting = latest ? buildStageModel(latest).some((e) => e.id === 'hitl_gate' && e.node.status === 'waiting') : false;
  root.innerHTML = `${STYLE}
    <section class="cht" aria-label="Agent 实时协作">
      <div class="cht-head">
        <div class="cht-row">
          <span class="cht-title"><span class="cht-dot ${pending.length ? 'wait' : ''}"></span>🤝 Agent 实时协作</span>
          <span class="cht-chip">revision ${esc(state.view.revision ?? '—')}</span>
          <span class="cht-chip ${pending.length ? 'wait' : ''}">待审批 ${pending.length}</span>
          <span class="cht-chip ${latest?.status === 'applied' ? 'ok' : gateWaiting ? 'wait' : ''}">最近：${esc(stateLabel)}</span>
        </div>
        <div class="cht-row">
          <button class="btn" data-action="refresh">刷新</button>
          <button class="btn primary" data-action="open-hub">打开协作工作台 →</button>
        </div>
      </div>
      <div class="cht-intake">
        <input id="cht-objective" type="text" placeholder="直投任务 / 通知（如：明天 18:00 前完成英语听力）" value="${esc(state.objective || '')}" />
        <select id="cht-domain">
          <option value="schedule" ${state.domain !== 'research' ? 'selected' : ''}>schedule</option>
          <option value="research" ${state.domain === 'research' ? 'selected' : ''}>research</option>
        </select>
        <button class="btn primary" data-action="send">投递</button>
      </div>
      ${state.notice ? `<div class="cht-msg">${esc(state.notice)}</div>` : ''}
      ${state.error ? `<div class="cht-msg err">${esc(state.error)}</div>` : ''}
      ${pending.length ? `<div class="cht-inbox">${pending.slice(0, 4).map(renderCard).join('')}</div>${pending.length > 4 ? `<div class="dim" style="margin-top:5px">另有 ${pending.length - 4} 条待审批，打开协作工作台查看全部。</div>` : ''}` : '<div class="dim" style="margin-top:7px">当前没有待审批变更单；实时协作流水线就绪。</div>'}
      ${runs.length ? `<div class="cht-chips">${runs.map((run) => `<button class="cht-chip" data-action="open-hub" title="${esc(run.run_id)}">${esc(run.task_type || 'schedule')} · ${esc(statusLabel(run.status))} · ${Number(run.total_ms || 0)}ms · ${esc(triggerLabel(run))}</button>`).join('')}</div>` : ''}
    </section>`;
  bind();
}

async function decide(cs, action) {
  if (!cs || state.busy) return;
  state.busy = true;
  state.error = '';
  state.notice = '';
  try {
    await postDecision({ decision: action, changeset_id: cs });
    state.notice = '决策已写入收件箱，等待 run_loop 消费并刷新。';
    delete state.editing[cs];
    delete state.drafts[cs];
    render();
    setTimeout(() => { load(); }, 1800);
  } catch (error) {
    state.error = String(error.message || error);
    render();
  } finally {
    state.busy = false;
  }
}

async function decideEdited(cs) {
  if (!cs || state.busy) return;
  let edited;
  try { edited = JSON.parse(state.drafts[cs] || ''); }
  catch { state.error = 'diff JSON 解析失败，请修正后再提交。'; render(); return; }
  state.busy = true;
  state.error = '';
  state.notice = '';
  try {
    await postDecision({ decision: 'approve', changeset_id: cs, edited_diff: edited });
    state.notice = '编辑后的变更单已提交，等待校验与审批消费。';
    delete state.editing[cs];
    delete state.drafts[cs];
    render();
    setTimeout(() => { load(); }, 1800);
  } catch (error) {
    state.error = String(error.message || error);
    render();
  } finally {
    state.busy = false;
  }
}

function bind() {
  if (!root) return;
  root.querySelectorAll('[data-edit-json]').forEach((area) => {
    area.addEventListener('input', () => { state.drafts[area.getAttribute('data-edit-json')] = area.value; });
  });
  root.querySelectorAll('[data-action]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const action = btn.getAttribute('data-action');
      const cs = btn.getAttribute('data-cs') || '';
      if (action === 'open-hub') {
        if (ctxRef && typeof ctxRef.nav === 'function') ctxRef.nav('collab-hub');
        return;
      }
      if (action === 'refresh') { await load(); return; }
      if (action === 'send') {
        const objectiveEl = root.querySelector('#cht-objective');
        const domainEl = root.querySelector('#cht-domain');
        const objective = objectiveEl ? objectiveEl.value.trim() : '';
        const domain = domainEl ? domainEl.value : 'schedule';
        state.objective = objective;
        state.domain = domain;
        if (!objective) { state.error = '请先输入任务或通知内容。'; render(); return; }
        state.busy = true; state.error = ''; state.notice = '';
        try {
          const data = await postEnvelope({ objective, task_type: domain });
          state.notice = `已投递：run_id=${data.run_id}（${data.task_type}）`;
          state.objective = '';
          state.busy = false;
          render();
          setTimeout(() => { load(); }, 1600);
          setTimeout(() => { load(); }, 3500);
        } catch (error) { state.busy = false; state.error = String(error.message || error); render(); }
        return;
      }
      if (action === 'approve' || action === 'reject') { await decide(cs, action); return; }
      if (action === 'edit-open') {
        state.editing[cs] = true;
        const item = pendingMap().get(cs);
        if (!state.drafts[cs]) state.drafts[cs] = safeJson((item && item.diff) || {});
        render();
        return;
      }
      if (action === 'edit-cancel') { delete state.editing[cs]; render(); return; }
      if (action === 'edit-confirm') { await decideEdited(cs); }
    });
  });
  const objectiveEl = root.querySelector('#cht-objective');
  if (objectiveEl) objectiveEl.addEventListener('input', () => { state.objective = objectiveEl.value; });
  const domainEl = root.querySelector('#cht-domain');
  if (domainEl) domainEl.addEventListener('change', () => { state.domain = domainEl.value; });
}

export async function mount(el, ctx) {
  if (pollTimer) clearTimeout(pollTimer);
  root = el;
  ctxRef = ctx || null;
  mounted = true;
  el.innerHTML = `${STYLE}<section class="cht"><div class="dim">读取协作状态…</div></section>`;
  await load();
  scheduleNextPoll();
}
