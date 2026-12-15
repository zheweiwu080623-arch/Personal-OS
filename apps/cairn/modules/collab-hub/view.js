// Multi-Agent 协作工作台（顶层 view 模块）：
// 直投 / Decision Inbox / Workflow Visualizer（六节点）/ 最近轨迹 / 沙箱自检。
// 读取只走 /api/schedule-loop* 的只读 JSON 投影；人工决策只写决策收件箱。

import {
  buildStageModel, diffRows, diffSummary, esc, postDecision, postEnvelope,
  getWorkspaceSdk, safeJson, shortId, sortedRuns, statusLabel, triggerLabel,
} from './shared.js';

const STYLE = `
  <style>
    .chw { background:#0e1219; border:1px solid #263042; border-radius:12px; padding:14px; color:#e8ecf4; font-size:13px; }
    .chw * { box-sizing:border-box; }
    .chw h2 { margin:0; font-size:17px; color:#a8c1ff; }
    .chw h3 { margin:0 0 8px; font-size:13px; color:#9db8ff; letter-spacing:.02em; }
    .chw-head { display:flex; justify-content:space-between; align-items:flex-start; gap:10px; flex-wrap:wrap; }
    .chw-sub { color:#8b95a8; font-size:11px; margin-top:3px; }
    .chw input, .chw select, .chw textarea { background:#090d14; border:1px solid #2a3446; color:#e8ecf4; border-radius:6px; padding:6px 8px; font-size:12px; }
    .chw textarea { width:100%; min-height:70px; font-family: ui-monospace, Consolas, monospace; }
    .chw .btn { background:#1a2434; color:#e8ecf4; border:1px solid #34425a; border-radius:6px; padding:6px 11px; cursor:pointer; font-size:12px; }
    .chw .btn:hover { border-color:#5d78a8; }
    .chw .btn.primary { background:#7aa2ff; color:#0b1220; border-color:#7aa2ff; font-weight:600; }
    .chw .btn.danger { background:#3a1f27; border-color:#7d3b4a; color:#ffd5dc; }
    .chw .btn.small { padding:3px 8px; font-size:11px; }
    .chw .btn:disabled { opacity:.5; cursor:not-allowed; }
    .chw .dim { color:#8b95a8; font-size:11px; }
    .chw .row { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
    .chw .chip { display:inline-block; padding:2px 8px; border-radius:999px; font-size:11px; border:1px solid #2d3a54; background:#172133; color:#a8c1ff; }
    .chw .chip.wait { background:#3a2f17; color:#f3c46b; border-color:#6f5721; }
    .chw .chip.ok { background:#123326; color:#6ee7a8; border-color:#236b4a; }
    .chw .chip.fail { background:#3a1f27; color:#ff8a8a; border-color:#7d3b4a; }
    .chw .chw-card { background:#111824; border:1px solid #263042; border-radius:10px; padding:12px; margin-top:10px; }
    .chw-grid { display:grid; grid-template-columns: minmax(230px, 290px) 1fr; gap:12px; margin-top:12px; }
    @media (max-width: 900px) { .chw-grid { grid-template-columns: 1fr; } }
    .chw-runs { max-height: 640px; overflow:auto; }
    .chw-run { width:100%; text-align:left; display:block; background:#0b1018; border:1px solid #222c3d; color:#e8ecf4; border-radius:8px; padding:8px 9px; margin-bottom:7px; cursor:pointer; }
    .chw-run.active { border-color:#7aa2ff; background:#131d2f; }
    .chw-run b { font-size:12px; }
    .chw-run .dim { margin-top:3px; }
    .chw-flow { display:flex; flex-direction:column; gap:8px; }
    .chw-node { border:1px solid #263042; background:#0f1622; border-radius:9px; padding:10px 12px; }
    .chw-node.done { border-left:3px solid #3fbf86; }
    .chw-node.waiting { border-left:3px solid #e3ad4c; }
    .chw-node.failed { border-left:3px solid #e56b6b; }
    .chw-node.skipped { border-left:3px solid #3b4659; opacity:.85; }
    .chw-node-head { display:flex; justify-content:space-between; gap:8px; align-items:center; cursor:pointer; }
    .chw-node-title { font-weight:600; color:#cfe0ff; }
    .chw-node-body { margin-top:8px; }
    .chw ul { margin:4px 0 0; padding-left:18px; }
    .chw li { margin:2px 0; }
    .chw .diff-add { color:#6ee7a8; } .chw .diff-del { color:#ff8a8a; } .chw .diff-move { color:#f3c46b; }
    .chw-inbox-item { border:1px solid #2b3447; background:#0f1520; border-radius:9px; padding:10px; margin-top:8px; }
    .chw-edit { margin-top:8px; }
    .chw-msg { margin-top:8px; padding:7px 9px; border-radius:7px; font-size:12px; background:#12202e; color:#b9d2ff; }
    .chw-msg.err { background:#321a20; color:#ffb4be; }
    .chw-msg.ok { background:#123125; color:#a7f3cf; }
    .chw-list { list-style:none; padding:0; margin:0; }
    .chw-list li { border-bottom:1px solid #1b2331; padding:7px 0; }
    .chw-intake-grid { display:grid; grid-template-columns: 1fr 140px auto; gap:8px; align-items:center; }
    @media (max-width: 700px) { .chw-intake-grid { grid-template-columns: 1fr; } }
  </style>`;

const state = {
  view: {}, trace: { runs: [] }, selectedRunId: '', lifecycle: null, notice: '', error: '',
  editing: {}, drafts: {}, busy: false, smoke: '', collapsed: {}, objective: '', domain: 'schedule',
  pollActive: false,
};
let root = null;
let timers = new Set();
let mounted = false;

function clearTimers() {
  for (const timer of timers) clearTimeout(timer);
  timers.clear();
}

function later(fn, ms) {
  const timer = setTimeout(() => { timers.delete(timer); fn(); }, ms);
  timers.add(timer);
  return timer;
}

async function getJson(path) {
  const res = await fetch(path);
  const data = await res.json().catch(() => ({}));
  if (!res.ok || data.ok === false) throw new Error(data.error || `请求失败（${res.status}）`);
  return data;
}

async function loadAll(keepNotice = false) {
  if (!mounted || !root) return;
  try {
    const [projection, trace] = await Promise.all([
      getJson('/api/schedule-loop').catch(() => ({ ok: false, view: {} })),
      getJson('/api/schedule-loop/trace?limit=50').catch(() => ({ ok: false, runs: [] })),
    ]);
    if (!mounted) return;
    state.view = (projection && projection.view) || {};
    state.trace = { runs: Array.isArray(trace && trace.runs) ? trace.runs : [] };
    if (!keepNotice) state.error = '';
    const runs = sortedRuns(state.trace, 50);
    if (!state.selectedRunId || !runs.some((run) => run.run_id === state.selectedRunId)) {
      state.selectedRunId = runs[0]?.run_id || '';
    }
    render();
    maybePoll();
  } catch (error) {
    if (!mounted) return;
    state.error = `读取协作状态失败：${error.message || error}`;
    render();
  }
}

function hasPending(run) {
  if (!run) return false;
  return buildStageModel(run).some((entry) => entry.id === 'hitl_gate' && entry.node.status === 'waiting');
}

function maybePoll() {
  if (!mounted) return;
  const pendingRun = sortedRuns(state.trace, 50).some((run) => hasPending(run));
  if (pendingRun && !state.pollActive) {
    state.pollActive = true;
    later(async () => {
      state.pollActive = false;
      await loadAll(true);
    }, 2500);
  }
}

function pendingMap() {
  const map = new Map();
  for (const item of state.view.pending_changesets || []) {
    if (item && item.changeset_id) map.set(item.changeset_id, item);
  }
  return map;
}

function statusChip(status) {
  const sdk = getWorkspaceSdk();
  return sdk ? sdk.statusBadgeHtml(status) : esc(statusLabel(status));
}

function nodeChip(status) {
  const sdk = getWorkspaceSdk();
  return sdk ? sdk.statusBadgeHtml(status === 'done' ? 'succeeded' : status) : esc(statusLabel(status));
}

function proposalDomain(item) {
  const diff = item && item.diff && typeof item.diff === 'object' ? item.diff : {};
  if (diff.learning_tasks) return 'learning';
  if (diff.research_decisions || diff.research_memos) return 'research';
  return 'schedule';
}

function proposalCard(item, run = null) {
  const safeItem = item && typeof item === 'object' ? item : {};
  const csId = safeItem.changeset_id || run?.changeset_id || '';
  if (!csId) return '';
  const sdk = getWorkspaceSdk();
  if (!sdk) return `<div class="chw-msg err">Experience Shell SDK 不可用；提案 ${esc(csId)} 暂无法渲染。</div>`;
  return sdk.renderImpactProposal({ ...safeItem, changeset_id: csId }, {
    noStyle: true,
    domain: proposalDomain(safeItem),
    run_id: run?.run_id || safeItem.run_id || null,
    title: `影响分析提案 · ${shortId(csId)}`,
  });
}

function listItems(items, formatter) {
  if (!Array.isArray(items) || !items.length) return '<span class="dim">（无）</span>';
  return `<ul>${items.map((item) => `<li>${formatter(item)}</li>`).join('')}</ul>`;
}

function renderIntakeSummary(summary) {
  if (!summary || typeof summary !== 'object') return '<span class="dim">（无）</span>';
  const rows = [];
  if (summary.source) rows.push(`<div><span class="dim">source：</span>${esc(summary.source)}</div>`);
  if (summary.task_type) rows.push(`<div><span class="dim">task_type：</span>${esc(summary.task_type)}</div>`);
  if (summary.trigger) rows.push(`<div><span class="dim">trigger：</span>${esc(summary.trigger)}</div>`);
  if (summary.text) rows.push(`<div><span class="dim">输入摘要：</span>${esc(summary.text)}</div>`);
  return rows.join('') || '<span class="dim">（无）</span>';
}

function actionBlock(csId, diff, scope) {
  if (!csId) return '';
  const editing = Boolean(state.editing[csId]);
  const draft = state.drafts[csId] !== undefined ? state.drafts[csId] : safeJson(diff || {});
  const buttons = editing
    ? `<div class="row" style="margin-top:6px">
         <button class="btn primary small" data-action="edit-confirm" data-cs="${esc(csId)}" data-scope="${esc(scope)}">确认编辑并批准</button>
         <button class="btn small" data-action="edit-cancel" data-cs="${esc(csId)}">取消</button>
       </div>`
    : `<div class="row" style="margin-top:6px">
         <button class="btn primary small" data-action="approve" data-cs="${esc(csId)}" data-scope="${esc(scope)}">批准</button>
         <button class="btn small" data-action="edit-open" data-cs="${esc(csId)}">编辑后批准</button>
         <button class="btn danger small" data-action="reject" data-cs="${esc(csId)}" data-scope="${esc(scope)}">驳回</button>
       </div>`;
  const editor = editing
    ? `<div class="chw-edit"><div class="dim">可编辑 diff JSON（提交前会经确定性校验；失败会保留在收件箱）</div>
         <textarea data-edit-json="${esc(csId)}">${esc(draft)}</textarea></div>`
    : '';
  return `${buttons}${editor}`;
}

function nodeBody(entry, run, pending) {
  const node = entry.node || {};
  const out = node.output && typeof node.output === 'object' ? node.output : {};
  if (entry.id === 'intake') return renderIntakeSummary(node.input_summary);
  if (entry.id === 'decomposer') {
    const tasks = Array.isArray(out.tasks) ? out.tasks : [];
    const subs = Array.isArray(out.subtasks) ? out.subtasks : [];
    if (tasks.length) {
      return listItems(tasks, (task) => `${esc(task.title || '（未命名）')} <span class="dim">${esc(task.deadline || '无 DDL')} · ${esc(task.priority || '—')} · ${esc(task.estimated_minutes || 0)}min</span>`);
    }
    if (subs.length) {
      return listItems(subs, (sub) => `${esc(sub.title || '（未命名子任务）')} <span class="dim">${esc(sub.estimated_minutes || 0)}min</span>`);
    }
    return '<span class="dim">无任务输出</span>';
  }
  if (entry.id === 'domain_solver') {
    const reasons = Array.isArray(out.reasons) ? out.reasons : [];
    const parts = [];
    if (out.agent) parts.push(`<div><span class="dim">执行角色：</span>${esc(out.agent)}</div>`);
    const diff = out.diff_preview || {};
    const counts = diffSummary(diff);
    parts.push(`<div><span class="dim">Diff：</span>＋${counts.added} ↕${counts.moved} －${counts.removed}</div>`);
    if (counts.added || counts.moved || counts.removed) parts.push(`<ul>${diffRows(diff)}</ul>`);
    if (reasons.length) parts.push(`<div><span class="dim">理由：</span>${reasons.map((r) => esc(typeof r === 'string' ? r : (r.title || r.reason || ''))).filter(Boolean).join('；')}</div>`);
    if (out.draft_excerpt) parts.push(`<div><span class="dim">草案摘要：</span>${esc(out.draft_excerpt)}</div>`);
    return parts.join('') || '<span class="dim">无输出</span>';
  }
  if (entry.id === 'critic') {
    if (!out.verdict || out.verdict === 'NotRun') return '<span class="dim">本次运行未执行 Critic 审查（未伪造意见）。</span>';
    const findings = Array.isArray(out.findings) ? out.findings : [];
    return `<div><span class="dim">Verdict：</span>${esc(out.verdict)}${out.fallback_used ? ' <span class="dim">（确定性结构审查）</span>' : ''}</div>` +
      (findings.length ? listItems(findings, (f) => `${esc(f.issue || f.kind || 'finding')} <span class="dim">${esc(f.severity || '')}</span>`) : '<div class="dim">无额外发现。</div>');
  }
  if (entry.id === 'validator') {
    const errors = Array.isArray(out.errors) ? out.errors : [];
    const warnings = Array.isArray(out.warnings) ? out.warnings : [];
    return `<div><span class="dim">校验：</span>${out.ok === false ? '未通过' : '通过'} · <span class="dim">风险：</span>${esc(out.risk_level || '—')}</div>` +
      (errors.length ? `<div class="diff-del">错误：${errors.map((e) => esc(e.kind || JSON.stringify(e))).join('；')}</div>` : '') +
      (warnings.length ? `<div class="diff-move">警告：${warnings.map((w) => esc(w.kind || JSON.stringify(w))).join('；')}</div>` : '');
  }
  if (entry.id === 'hitl_gate') {
    const csId = out.changeset_id || run.changeset_id || '';
    const pendingItem = pending.get(csId);
    const parts = [
      `<div><span class="dim">变更单：</span>${esc(csId || '—')}</div>`,
      out.snapshot_id ? `<div><span class="dim">检查点：</span>${esc(shortId(out.snapshot_id))}</div>` : '',
      out.status ? `<div><span class="dim">状态：</span>${esc(out.status)}${out.decision ? ` · 决策 ${esc(out.decision)}` : ''}</div>` : '',
      out.reason ? `<div class="dim">${esc(out.reason)}</div>` : '',
    ];
    if (pendingItem || (node.status === 'waiting' && csId)) {
      const diff = (pendingItem && pendingItem.diff) || out.diff_preview || {};
      parts.push(actionBlock(csId, diff, 'node'));
    }
    return parts.filter(Boolean).join('');
  }
  return '';
}

function renderFlow(run, pending) {
  if (!run) return '<div class="chw-card dim">暂无运行记录。投递一条任务或等待事件触发后，这里会展示通用 Step + Executor 流水线。</div>';
  const csId = run.changeset_id || '';
  const pendingItem = pending.get(csId);
  const inlineProposal = pendingItem
    ? `<div class="chw-card" style="margin-top:10px"><h3>内联人工审批</h3>${proposalCard(pendingItem, run)}</div>`
    : (csId ? '<div class="chw-msg">运行关联的变更单当前不在待审批队列中；如需继续操作请刷新或到 Decision Inbox 查看。</div>' : '');
  return `<div class="chw-card">
    <div class="row" style="justify-content:space-between">
      <div><h3 style="margin:0">运行 ${esc(run.run_id)}</h3>
        <div class="dim">${esc(run.task_type || 'schedule')} · ${esc(triggerLabel(run))} · ${esc(run.finished_at || run.started_at || '')}</div>
      </div>
      <div class="row">${statusChip(run.status)}<span class="dim">${Number(run.total_ms || 0)} ms</span></div>
    </div>
    <div class="chw-flow" style="margin-top:10px">${getWorkspaceSdk()?.renderWorkflowInspector(run, { noStyle: true, title: `${run.task_type || 'schedule'} · ${shortId(run.run_id)}` }) || '<div class="chw-msg err">Experience Shell SDK 不可用。</div>'}</div>
    ${inlineProposal}
  </div>`;
}

function renderInbox(pending) {
  const items = state.view.pending_changesets || [];
  if (!items.length) return '<div class="dim">当前没有待审批变更单。</div>';
  return items.map((item) => proposalCard(item)).join('');
}

function render() {
  if (!root) return;
  const runs = sortedRuns(state.trace, 50);
  const selected = runs.find((run) => run.run_id === state.selectedRunId) || runs[0] || null;
  const pending = pendingMap();
  const rev = state.view.revision;
  root.innerHTML = `${STYLE}${getWorkspaceSdk()?.SDK_STYLE || ''}
    <div class="chw">
      <div class="chw-head">
        <div>
          <h2>🧭 Multi-Agent 协作工作台</h2>
          <div class="chw-sub">全链路可见：Intake/Trigger → Decomposer → Domain Solver → Critic → Validator → HITL Gate</div>
        </div>
        <div class="row">
          <span class="chip">revision ${esc(rev ?? '—')}</span>
          <span class="chip ${state.view.state === 'PAUSED' ? 'wait' : ''}">${esc(state.view.state || '—')}</span>
          <span class="chip ${(state.view.pending_changesets || []).length ? 'wait' : ''}">待审批 ${(state.view.pending_changesets || []).length}</span>
          <button class="btn small" data-action="refresh">刷新</button>
        </div>
      </div>
      ${state.error ? `<div class="chw-msg err">${esc(state.error)}</div>` : ''}
      ${state.notice ? `<div class="chw-msg ok">${esc(state.notice)}</div>` : ''}
      <div class="chw-card">
        <h3>任务 / 通知直投</h3>
        <div class="chw-intake-grid">
          <input id="chw-objective" type="text" placeholder="投递一条任务 / 通知（如：明天 18:00 前完成英语听力）" value="${esc(state.objective || '')}" />
          <select id="chw-domain">
            <option value="schedule" ${state.domain !== 'research' ? 'selected' : ''}>schedule</option>
            <option value="research" ${state.domain === 'research' ? 'selected' : ''}>research</option>
          </select>
          <button class="btn primary" data-action="intake-submit">投递</button>
        </div>
        <div class="row" style="margin-top:7px">
          <button class="btn small" data-action="smoke">运行沙箱自检</button>
          <span class="dim">${state.smoke ? esc(state.smoke) : '自检离线隔离执行，不写台账'}</span>
        </div>
        ${state.lifecycle ? `<div class="chw-msg">${esc(state.lifecycle)}</div>` : ''}
      </div>
      <div class="chw-grid">
        <aside class="chw-card chw-runs">
          <h3>最近运行（${runs.length}）</h3>
          ${runs.length ? runs.slice(0, 10).map((run) => `
            <button class="chw-run ${run.run_id === state.selectedRunId ? 'active' : ''}" data-run-select="${esc(run.run_id)}">
              <div class="row" style="justify-content:space-between"><b>${esc(run.task_type || 'schedule')}</b>${statusChip(run.status)}</div>
              <div class="dim">${esc(shortId(run.run_id))} · ${esc(triggerLabel(run))}</div>
              <div class="dim">${Number(run.total_ms || 0)} ms · ${esc(run.finished_at || run.started_at || '')}</div>
            </button>`).join('') : '<div class="dim">暂无轨迹。投递一条任务开始。</div>'}
        </aside>
        <main>${renderFlow(selected, pending)}</main>
      </div>
      <div class="chw-card">
        <h3>Decision Inbox · 待人工确认（${(state.view.pending_changesets || []).length}）</h3>
        ${renderInbox(pending)}
      </div>
    </div>`;
  bind();
}

async function submitDecision(cs, action) {
  if (!cs || state.busy) return;
  state.busy = true;
  state.error = '';
  state.notice = '';
  try {
    const data = await postDecision({ decision: action, changeset_id: cs });
    state.notice = data.ok ? '决策已写入收件箱，等待 run_loop 校验/应用后刷新状态。' : '决策提交失败';
    delete state.editing[cs];
    delete state.drafts[cs];
    render();
    later(() => loadAll(true), 1500);
    later(() => loadAll(true), 4000);
  } catch (error) {
    state.error = String(error.message || error);
    render();
  } finally {
    state.busy = false;
  }
}

async function submitEdited(cs) {
  if (!cs || state.busy) return;
  let edited;
  try {
    edited = JSON.parse(state.drafts[cs] || '');
  } catch {
    state.error = 'diff JSON 解析失败，请修正后再提交。';
    render();
    return;
  }
  state.busy = true;
  state.error = '';
  state.notice = '';
  try {
    await postDecision({ decision: 'approve', changeset_id: cs, edited_diff: edited });
    state.notice = '编辑后的变更单已提交；确定性校验在 run_loop 中执行，失败会保留在收件箱。';
    delete state.editing[cs];
    delete state.drafts[cs];
    render();
    later(() => loadAll(true), 1500);
    later(() => loadAll(true), 4000);
  } catch (error) {
    state.error = String(error.message || error);
    render();
  } finally {
    state.busy = false;
  }
}

async function pollRun(runId) {
  state.lifecycle = `已入队 ${runId}，等待 run_loop 处理…`;
  render();
  for (let attempt = 0; attempt < 15; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, 1500));
    if (!mounted) return;
    try {
      const trace = await getJson(`/api/schedule-loop/trace?run=${encodeURIComponent(runId)}`);
      const run = (trace.runs || []).find((item) => item.run_id === runId || item.idempotency_key === runId);
      if (run) {
        state.selectedRunId = run.run_id;
        state.lifecycle = `运行已记录：${statusLabel(run.status)}${hasPending(run) ? ' · 需要人工审批（见 HITL Gate 节点）' : ''}`;
        await loadAll(true);
        return;
      }
    } catch {
      // keep polling briefly
    }
  }
  if (mounted) {
    state.lifecycle = `已入队 ${runId}；run_loop 尚未产出轨迹（请检查常驻进程）。`;
    render();
  }
}

function bind() {
  if (!root) return;
  root.querySelectorAll('[data-impact-action]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const action = btn.getAttribute('data-impact-action');
      const cs = btn.getAttribute('data-changeset') || '';
      if (action === 'approve' || action === 'reject') {
        await submitDecision(cs, action);
        return;
      }
      if (action === 'edit-approve') {
        const card = btn.closest('[data-ws-proposal]');
        const area = card?.querySelector('[data-impact-diff]');
        if (!area) { state.error = '没有找到可编辑的 Diff JSON。'; render(); return; }
        state.drafts[cs] = area.value;
        await submitEdited(cs);
      }
    });
  });
  root.querySelectorAll('[data-run-select]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.selectedRunId = btn.getAttribute('data-run-select') || '';
      state.notice = '';
      state.error = '';
      render();
    });
  });
  root.querySelectorAll('[data-edit-json]').forEach((area) => {
    area.addEventListener('input', () => {
      state.drafts[area.getAttribute('data-edit-json')] = area.value;
    });
  });
  root.querySelectorAll('[data-action]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const action = btn.getAttribute('data-action');
      const cs = btn.getAttribute('data-cs') || '';
      if (action === 'toggle-node') {
        const key = btn.getAttribute('data-key') || '';
        state.collapsed[key] = !state.collapsed[key];
        render();
        return;
      }
      if (action === 'refresh') { await loadAll(false); return; }
      if (action === 'smoke') {
        state.smoke = '自检中…';
        render();
        try {
          const data = await (await fetch('/api/schedule-loop/smoke', { method: 'POST' })).json();
          const rows = (data.stages || []).map((s) => `${s.ok ? '✔' : '✘'} ${s.stage} ${s.duration_ms}ms`).join(' · ');
          state.smoke = `${data.ok ? 'PASS' : 'FAIL'}：${rows || data.error || ''}`;
        } catch (error) { state.smoke = `自检失败：${error.message}`; }
        render();
        return;
      }
      if (action === 'intake-submit') {
        const objectiveEl = root.querySelector('#chw-objective');
        const domainEl = root.querySelector('#chw-domain');
        const objective = objectiveEl ? objectiveEl.value.trim() : '';
        const domain = domainEl ? domainEl.value : 'schedule';
        state.objective = objective;
        state.domain = domain;
        if (!objective) { state.error = '请先输入任务或通知内容。'; render(); return; }
        state.error = '';
        try {
          const data = await postEnvelope({ objective, task_type: domain });
          state.notice = `已投递：run_id=${data.run_id}（${data.task_type}）`;
          await pollRun(data.run_id);
        } catch (error) { state.error = String(error.message || error); render(); }
        return;
      }
      if (action === 'approve' || action === 'reject') { await submitDecision(cs, action); return; }
      if (action === 'edit-open') {
        state.editing[cs] = true;
        const pending = pendingMap().get(cs);
        if (!state.drafts[cs]) {
          const run = sortedRuns(state.trace, 50).find((item) => item.changeset_id === cs);
          const nodeDiff = run ? buildStageModel(run).find((entry) => entry.id === 'domain_solver')?.node?.output?.diff_preview : null;
          state.drafts[cs] = safeJson((pending && pending.diff) || nodeDiff || {});
        }
        render();
        return;
      }
      if (action === 'edit-cancel') { delete state.editing[cs]; render(); return; }
      if (action === 'edit-confirm') { await submitEdited(cs); }
    });
  });
  const objectiveEl = root.querySelector('#chw-objective');
  if (objectiveEl) objectiveEl.addEventListener('input', () => { state.objective = objectiveEl.value; });
  const domainEl = root.querySelector('#chw-domain');
  if (domainEl) domainEl.addEventListener('change', () => { state.domain = domainEl.value; });
}

export async function mount(el) {
  clearTimers();
  root = el;
  mounted = true;
  state.collapsed = {};
  el.innerHTML = `${STYLE}<div class="chw"><div class="dim">读取协作状态…</div></div>`;
  await loadAll(false);
}

export function unmount() {
  mounted = false;
  clearTimers();
}
