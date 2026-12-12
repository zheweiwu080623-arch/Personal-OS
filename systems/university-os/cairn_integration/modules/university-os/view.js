// 模块：University OS（university-os）—— 导航里的一个独立页面（Phase 10A §四）
//
// 四个区（首版就这四个，不做图表 / 拖拽 / 知识图谱）：
//   A Overview            长期目标 / 近期重点 / 风险 / 未解决的未知
//   B Projects & Opportunities  项目与机会 + 与 Cairn 任务的**只读**来源关联
//   C Evidence & Timeline 证据 / 事件 / 完成判据（可追溯）
//   D Data & Agent Health 来源新鲜度 / 最近同步 / 会话 / 待审批 / 未决问题
//
// 全部只读：数据来自 POST /api/capabilities/invoke { id:'uos.read' }。
// 页面里**没有任何写操作**（不批准、不改任务、不发通知）。

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (m) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[m]));
const safeRuntimeText = (s) => String(s ?? '')
  .replace(/[A-Za-z]:\\[^\s"'<>]+/g, '<本机路径>')
  .replace(/(api[_ -]?key|token|password|secret)\s*[:=]\s*\S+/gi, '$1=<已隐藏>');

export const CAPABILITY_ID = 'uos.read';
export const RECOVERY_CAPABILITY_ID = 'uos.workflow.recover';

/** 四个区：id / 标题 / 用哪个只读视图。 */
export const SECTIONS = [
  { id: 'overview', title: '总览', view: 'status_snapshot', icon: '🎯' },
  { id: 'projects', title: '项目与机会', view: 'projects_overview', icon: '📌' },
  { id: 'evidence', title: '证据与时间线', view: 'evidence_list', icon: '🔍' },
  { id: 'health', title: '数据与 Agent 健康', view: 'health_snapshot', icon: '🩺' },
];

export function shortTime(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const p = (n) => String(n).padStart(2, '0');
  return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

/** 页头：来源 / 更新时间 / 新鲜度 / 缺口条数。 */
export function renderHeader(payload) {
  if (!payload) return '';
  const fresh = payload.freshness || {};
  const stale = (fresh.stale_sources || []).length;
  const down = (fresh.unavailable_sources || []).length;
  return `<div class="dim" style="margin:2px 0 10px">
    来源：${esc(payload.source)} · 生成于 ${esc(shortTime(payload.generated_at))} ·
    数据新鲜度 ${esc(fresh.state || '未知')}${stale ? ` · ${stale} 个来源过期` : ''}${down ? ` · ${down} 个来源不可用` : ''}
    · 缺口 ${(payload.unknowns || []).length}
  </div>`;
}

export function renderTabs(active) {
  return `<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px">
    ${SECTIONS.map((s) => `<button class="btn small" data-uos-tab="${s.id}"
      style="${s.id === active ? 'font-weight:600' : ''}">${s.icon} ${esc(s.title)}</button>`).join('')}
  </div>`;
}

export function renderUnknowns(payload) {
  const rows = (payload && payload.unknowns) || [];
  const conflicts = (payload && payload.conflicts) || [];
  if (!rows.length && !conflicts.length) return '';
  return `
    <div class="card mt">
      <h3>❓ 未解决的未知（${rows.length}）与冲突（${conflicts.length}）</h3>
      ${rows.map((u) => `<div class="dim" style="margin:2px 0">· ${esc(u)}</div>`).join('')}
      ${conflicts.map((c) => `<div class="dim" style="margin:2px 0">· ⚔️ ${esc(c.text || c.content || '')}</div>`).join('')}
      <div class="dim" style="margin-top:6px">这些是系统**明确不知道**的事 —— 比编一个答案有用。</div>
    </div>`;
}

/** A · 总览 */
export function renderOverview(payload) {
  const d = (payload && payload.data) || {};
  const goals = d.long_term_goals || [];
  const projects = d.active_projects || [];
  const risks = d.risks || [];
  return `
    <div class="card mt">
      <h3>🎯 长期目标（${goals.length}）</h3>
      ${goals.length ? goals.map((g) => `<div style="margin:3px 0">· ${esc(g.title)}</div>`).join('')
        : '<div class="dim">没有登记长期目标</div>'}
      <div class="dim" style="margin-top:8px">学期：${esc(d.semester || '未设定')} ·
        在做的项目 ${projects.length} · 未完成任务 ${esc((d.counts || {}).open_tasks ?? '-')} ·
        证据 ${esc((d.counts || {}).evidence ?? '-')} 条</div>
    </div>
    <div class="card mt">
      <h3>⚠️ 风险（${risks.length}）</h3>
      ${risks.length ? risks.map((r) => `<div style="margin:3px 0">· ${esc(r.title)}${r.detail ? ` <span class="dim">— ${esc(r.detail)}</span>` : ''}</div>`).join('')
        : '<div class="dim">没有登记在案的风险</div>'}
    </div>`;
}

/** B · 项目与机会 */
export function renderProjects(payload) {
  const d = (payload && payload.data) || {};
  const projects = d.projects || [];
  const opps = d.opportunities || [];
  const sources = d.task_sources || {};
  const local = sources.local || {};
  const ext = sources.external || {};
  return `
    <div class="card mt">
      <h3>📌 项目（${projects.length}）</h3>
      ${projects.length ? projects.map((p) => `
        <div style="margin:6px 0">
          <div><b>${esc(p.title)}</b>
            <span class="pill ${p.status === 'active' ? 'pending' : 'off'}">${esc(p.status || '')}</span>
            <span class="dim">${esc(p.domain || '')}</span></div>
          <div class="dim">任务：未完成 ${esc((p.tasks || {}).open ?? 0)} / 已完成 ${esc((p.tasks || {}).done ?? 0)}${p.last_update ? ` · 最近更新：${esc(p.last_update)}` : ''}</div>
        </div>`).join('') : '<div class="dim">没有项目</div>'}
    </div>
    <div class="card mt">
      <h3>🌟 机会（${opps.length}）</h3>
      ${opps.length ? opps.map((o) => `
        <div style="margin:6px 0">
          <div><b>${esc(o.title)}</b>
            <span class="dim">net=${esc(o.net_estimate ?? '-')}（估计）</span>${o.deadline ? `<span class="dim"> · 截止 ${esc(o.deadline)}</span>` : ''}</div>
          ${o.basis ? `<div class="dim">依据：${esc(o.basis)}</div>` : '<div class="dim">依据栏为空</div>'}
        </div>`).join('') : '<div class="dim">没有机会记录</div>'}
      <div class="dim" style="margin-top:6px">net 是**估计**，不是客观事实${opps.length ? `（公式：${esc(opps[0].formula || '—')}）` : ''}。</div>
    </div>
    <div class="card mt">
      <h3>🔗 任务来源（同一件事不显示成两条）</h3>
      <div>· ${esc(local.label || '本系统任务')}：${esc(local.count ?? 0)} 条</div>
      <div>· ${esc(ext.label || 'Cairn 任务')}：${ext.available === false
        ? `<span class="dim">不可用（${esc(ext.reason || '查询失败')}）—— 不等于「没有任务」</span>`
        : `${esc(ext.count ?? 0)} 条${ext.queried_at ? `（查询于 ${esc(shortTime(ext.queried_at))}）` : ''}`}</div>
      <div class="dim" style="margin-top:6px">Cairn 的任务只读：University OS **不复制、不修改**它们。</div>
    </div>`;
}

/** C · 证据与时间线 */
export function renderEvidence(payload) {
  const d = (payload && payload.data) || {};
  const items = d.items || [];
  const evals = d.evaluations || [];
  return `
    <div class="card mt">
      <h3>🔍 证据（${esc(d.count ?? 0)} 条，显示 ${esc(d.shown ?? 0)}）</h3>
      <div class="dim" style="margin-bottom:6px">每条都能追溯：记录 ID · 来源 · 时间 · 可信度 · 关联对象。</div>
      ${items.length ? items.map((e) => `
        <div class="list-item">
          <span class="pill ${e.confidence === 'CONFIRMED' || e.confidence === 'HIGH' ? 'pending' : 'off'}">${esc(e.confidence || '')}</span>
          <div class="title">${esc(e.event || '')} · ${esc(e.subject || '')}</div>
          <div class="meta">${esc(e.source_type || '')}/${esc(e.source || '')} · ${esc(shortTime(e.timestamp))} · id ${esc(e.id || '')}${e.related_task ? ` · 任务 ${esc(e.related_task)}` : ''}</div>
          <div class="dim">追溯：${esc((e.trace || {}).tool || '')} ${esc(e.id || '')}</div>
        </div>`).join('') : '<div class="dim">没有证据</div>'}
    </div>
    <div class="card mt">
      <h3>✅ 完成判据与评估（${evals.length}）</h3>
      ${evals.length ? evals.map((row) => `
        <div style="margin:6px 0">
          <div><b>${esc(row.task_title || row.task_id)}</b>
            <span class="pill ${row.verdict === 'DONE' ? 'pending' : 'off'}">${esc(row.verdict || '')}</span></div>
          <div class="dim">${esc(row.why || '')}（依据 ${esc(row.evidence_count ?? 0)} 条证据，来源 ${esc((row.sources || []).join('/') || '—')}）</div>
        </div>`).join('') : '<div class="dim">还没有可评估的任务</div>'}
      <div class="dim" style="margin-top:6px">这些是 University OS 的**评估**，不会改变 Cairn 里任何任务的状态。</div>
    </div>`;
}

/** D · 数据与 Agent 健康 */
export function renderHealth(payload) {
  const d = (payload && payload.data) || {};
  const sources = d.sources || [];
  const perms = d.pending_permissions || [];
  const sessions = d.recent_sessions || [];
  const failed = d.failed_sessions || [];
  const open = d.open_sessions || [];
  const conflicts = d.unresolved_conflicts || [];
  const runtime = d.workflow_runtime || {};
  const runtimeStatus = runtime.status || 'IDLE';
  const runtimeLabel = {
    RUNNING: '运行中', RETRY_WAIT: '等待重试', FAILED: '失败',
    INTERRUPTED: '已中断', STALE: '状态过期', CIRCUIT_OPEN: '熔断已打开',
    TERMINATION_UNCONFIRMED: '终止未确认', RECOVERY_PENDING: '恢复中',
    SUCCEEDED: '上次成功', IDLE: '暂无执行',
  }[runtimeStatus] || runtimeStatus;
  const receipt = runtime.last_receipt || {};
  const runtimeCard = `
    <div class="card mt" data-workflow-runtime="${esc(runtimeStatus)}">
      <h3>⚙️ 世界观察运行控制 <span class="pill ${runtimeStatus === 'CIRCUIT_OPEN' ? 'p0' : runtimeStatus === 'RUNNING' ? 'pending' : 'off'}">${esc(runtimeLabel)}</span></h3>
      <div class="dim">状态：<code>${esc(runtimeStatus)}</code>
        · 熔断：${esc(runtime.circuit_state || 'CLOSED')}
        · 连续失败：${esc(runtime.consecutive_failures ?? 0)}
        ${runtime.next_retry_at ? ` · 下次重试：${esc(shortTime(runtime.next_retry_at))}` : ''}
      </div>
      ${runtime.active ? `<div class="dim">当前会话 ${esc(runtime.active.session_ref || '')} · 尝试 ${esc(runtime.active.attempt_ref || '')} · PID ${esc(runtime.active.pid || '—')} · 进程容器 ${esc(runtime.active.containment || '—')}</div>` : ''}
      ${runtime.last_failure_code ? `<div class="dim">上次失败：${esc(runtime.last_failure_code)} · 可重试：${runtime.retryable ? '是' : '否'} · 进程：${esc(runtime.process_termination || '未知')}</div>` : ''}
      ${receipt.receipt_ref ? `<div class="dim">最后 Receipt：<code>${esc(receipt.receipt_ref)}</code> · ${esc(receipt.status || '')} · ${esc(receipt.termination_state || '')}</div>` : ''}
      ${runtime.failure_summary ? `<div class="fn-warn" style="margin-top:6px">${esc(safeRuntimeText(runtime.failure_summary))}</div>` : ''}
      ${runtime.manual_recovery_available ? `<button class="btn primary small" data-uos-runtime-recover type="button">手动恢复世界观察</button><span class="dim" id="uos-runtime-recover-status"></span>` : '<div class="dim" style="margin-top:6px">有运行或终止状态未确认时不会显示恢复按钮。</div>'}
    </div>`;
  const colour = (f) => (f === 'fresh' ? 'pending' : ((f === 'unavailable' || f === 'error') ? 'p0' : 'off'));
  return `
    <div class="card mt">
      <h3>🩺 数据来源（${sources.length}）</h3>
      ${sources.length ? sources.map((s) => `
        <div style="margin:3px 0">
          <span class="pill ${colour(s.freshness)}">${esc(s.freshness || '未知')}</span>
          ${esc(s.id)} <span class="dim">${esc(s.source_type || '')}${s.last_pull ? ` · 上次拉取 ${esc(shortTime(s.last_pull))}` : ' · 从没拉过'}</span>
        </div>`).join('') : '<div class="dim">没有登记的数据来源</div>'}
      <div class="dim" style="margin-top:6px">「不可用」与「过期」是两回事：前者拿不到，后者拿得到但旧了。</div>
    </div>
    <div class="card mt">
      <h3>⏳ 待审批（${perms.length}）</h3>
      ${perms.length ? perms.map((p) => `<div style="margin:3px 0">· [${esc(p.level)}] ${esc(p.tool || '')} ${esc(p.action || '')} <span class="dim">（${esc(shortTime(p.created_at))}）</span></div>`).join('')
        : '<div class="dim">没有等着的审批</div>'}
      <div class="dim" style="margin-top:6px">这里只显示，不批准 —— 批准要走 University OS 原来的权限入口。</div>
    </div>
    <div class="card mt">
      <h3>🤖 最近的 Agent 会话（${sessions.length}）</h3>
      ${sessions.length ? sessions.map((s) => `
        <div style="margin:3px 0">
          <span class="pill ${s.status === 'done' ? 'pending' : 'off'}">${esc(s.status || '')}</span>
          ${esc(s.request || '')}
          <span class="dim">— ${esc(s.agent || '')} · ${esc(shortTime(s.started_at))}${s.unresolved ? ` · 未解决 ${esc(s.unresolved)} 项` : ''}</span>
        </div>`).join('') : '<div class="dim">还没有会话记录</div>'}
      ${open.length ? `<div class="dim" style="margin-top:6px">未结束的会话：${open.length} 个（记到一半，别当成已完成）</div>` : ''}
      ${failed.length ? `<div class="dim" style="margin-top:4px">⚠️ 非正常结束：${failed.map((s) => esc(s.id)).join('、')}</div>` : ''}
    </div>
    ${runtimeCard}
    ${conflicts.length ? `<div class="card mt">
      <h3>⚔️ 未裁决的冲突（${conflicts.length}）</h3>
      ${conflicts.map((c) => `<div class="dim" style="margin:2px 0">· [${esc(c.kind || '')}] ${esc(c.text || '')}</div>`).join('')}
    </div>` : ''}`;
}

export const RENDERERS = {
  overview: renderOverview,
  projects: renderProjects,
  evidence: renderEvidence,
  health: renderHealth,
};

/** 取一个视图（失败不抛）。 */
export async function load(ctx, view, input = {}) {
  try {
    const r = await ctx.api('POST', '/api/capabilities/invoke',
                            { id: CAPABILITY_ID, input: { view, ...input } });
    if (!r || r.ok === false) return { ok: false, error: (r && r.error) || '调用失败' };
    const out = r.output || {};
    if (!out.ok) return { ok: false, error: out.error || 'University OS 没有给出结果', hint: out.hint || '' };
    return { ok: true, payload: out };
  } catch (e) {
    return { ok: false, error: String((e && e.message) || e) };
  }
}

async function startWorkflowRecovery(ctx, button, statusEl) {
  if (!button || button.disabled) return;
  button.disabled = true;
  if (statusEl) statusEl.textContent = '已提交恢复请求，等待后台确认…';
  try {
    const r = await ctx.api('POST', '/api/capabilities/invoke', {
      id: RECOVERY_CAPABILITY_ID,
      input: { workflow_ref: 'world_observation_loop' },
    });
    if (!r || r.ok === false || (r.output && r.output.ok === false)) {
      throw new Error((r && (r.error || (r.output || {}).error)) || '恢复请求未被接受');
    }
    if (statusEl) statusEl.textContent = '恢复已接受；页面会自动刷新运行状态。';
    if (typeof ctx.toast === 'function') ctx.toast('世界观察恢复已接受', 'green');
  } catch (e) {
    if (statusEl) statusEl.textContent = '恢复失败：' + String((e && e.message) || e);
    button.disabled = false;
    if (typeof ctx.toast === 'function') ctx.toast('恢复请求失败：' + String((e && e.message) || e), 'red');
  }
}

export function renderShell(active, body) {
  return `<div class="card mt">
    <h3>🎓 University OS</h3>
    <div class="dim">University OS 对「我现在在哪、什么重要、依据是什么」的理解 —— 只读，不写任何数据。</div>
    ${renderTabs(active)}
    <div id="uos-body">${body}</div>
  </div>`;
}

export async function mount(el, ctx) {
  let active = SECTIONS[0].id;
  const cache = new Map();
  const inflight = new Map();
  const recovering = new Set();
  const drawBody = (html) => { el.querySelector('#uos-body').innerHTML = html; };

  function bindTabs() {
    el.querySelectorAll('[data-uos-tab]').forEach((btn) => {
      btn.onclick = () => show(btn.getAttribute('data-uos-tab'));
    });
  }

  async function show(id, { force = false } = {}) {
    active = id;
    if (inflight.has(id)) return inflight.get(id);
    el.innerHTML = renderShell(active, '<div class="dim">正在读 University OS…</div>');
    bindTabs();
    let entry = !force && cache.get(id);
    if (!entry) {
      const section = SECTIONS.find((s) => s.id === id);
      const request = load(ctx, section.view).then((result) => {
        if (result.ok) cache.set(id, result);
        return result;
      }).finally(() => inflight.delete(id));
      inflight.set(id, request);
      entry = await request;
    }
    if (!entry.ok) {
      drawBody(`<div class="card mt"><div class="dim">⚠️ University OS 不可用：${esc(entry.error)}</div>
        ${entry.hint ? `<div class="dim">${esc(entry.hint)}</div>` : ''}
        <div class="dim" style="margin-top:6px">其它页面与功能不受影响。</div>
        <button class="btn small" data-uos-retry="${esc(id)}" type="button">只重试这一块</button></div>`);
      el.querySelector('[data-uos-retry]')?.addEventListener('click', () => {
        show(id, { force: true });
      });
      return;
    }
    drawBody(renderHeader(entry.payload) + RENDERERS[id](entry.payload)
             + renderUnknowns(entry.payload));
    const recover = el.querySelector('[data-uos-runtime-recover]');
    if (recover) {
      recover.onclick = () => {
        if (recovering.has('world_observation_loop')) return;
        recovering.add('world_observation_loop');
        startWorkflowRecovery(ctx, recover, el.querySelector('#uos-runtime-recover-status'))
          .finally(() => {
            recovering.delete('world_observation_loop');
            cache.delete('health');
            setTimeout(() => show('health', { force: true }), 500);
          });
      };
    }
  }

// ---- 助理对话（Sprint §四）：常驻在页面底部，不随标签切换 ----
//
// 为什么放在这里而不是新开一个页面：产品要求"以用户行动为中心"，对话是**主动作**，
// 而下面的四个区（证据/健康等）是**依据**。两者同页，用户问完能立刻下钻看来源。
// 数据通道：POST /api/capabilities/invoke { id:'uos.read', input:{ view:'ask', message } }
// —— 与只读视图走**同一个白名单适配器**，所以前端依然拿不到任意命令/路径。
function renderAssistantCard() {
  return `<div class="card mt" id="uos-assistant">
    <div style="display:flex;align-items:baseline;gap:8px">
      <b>助理对话</b>
      <span class="dim" id="uos-assist-status">只读 · 不修改任何任务或日历</span>
    </div>
    <div class="dim" style="margin:6px 0">直接问，例如："根据我现在的真实任务、近期截止日期和个人目标，告诉我今天最值得做的三件事，并说明原因。"</div>
    <form id="uos-assist-form" style="display:flex;gap:6px;margin:6px 0">
      <input id="uos-assist-input" type="text" style="flex:1" placeholder="问点你真正关心的…" />
      <button id="uos-assist-send" type="submit">问</button>
    </form>
    <div id="uos-assist-out" class="dim">还没有对话。提交后会显示：回答、来源、证据 id、用的是哪个 Runtime。</div>
  </div>`;
}

function mountAssistant() {
  const host = document.createElement('div');
  host.innerHTML = renderAssistantCard();
  el.appendChild(host);
  const form = host.querySelector('#uos-assist-form');
  const input = host.querySelector('#uos-assist-input');
  const out = host.querySelector('#uos-assist-out');
  const status = host.querySelector('#uos-assist-status');
  const send = host.querySelector('#uos-assist-send');
  let conversationId = '';

  const renderAnswer = (d) => {
    const badge = d.status === 'ok' ? `✅ 模型回答（${esc(d.agent_runtime)}）`
      : d.status === 'deterministic' ? '⚙️ 规则摘要（**非模型输出**）'
      : '❌ Runtime 未连接';
    const lines = [`<div><b>${badge}</b>　<span class="dim">turn ${esc(d.turn_id)}</span></div>`];
    if (d.answer) lines.push(`<div class="mt" style="white-space:pre-wrap">${esc(d.answer)}</div>`);
    if (d.error) lines.push(`<div class="dim mt">${esc(d.error)}</div>`);
    if (d.fallback) {
      lines.push(`<div class="dim mt">Runtime 不可用，下面是**规则摘要**（不当成模型回答）：</div>
        <div class="dim" style="white-space:pre-wrap">${esc(d.fallback.answer || '')}</div>`);
    }
    const src = (d.relevant_sources || []).join('、') || '（无）';
    const evi = (d.evidence_ids || []).join('、') || '（无）';
    lines.push(`<div class="dim mt">来源：${esc(src)}　证据：${esc(evi)}`
      + `　耗时 ${esc(String(d.duration_ms ?? ''))}ms</div>`);
    if (d.unknowns && d.unknowns.length) {
      lines.push(`<div class="dim">未知：${esc(d.unknowns.join('；'))}</div>`);
    }
    return lines.join('');
  };

  form.onsubmit = async (ev) => {
    ev.preventDefault();
    const message = String(input.value || '').trim();
    if (!message) return;
    status.textContent = '正在等 Agent 回答…';
    send.disabled = true;
    out.innerHTML = '<div class="dim">正在读取你的任务与目标，然后交给 Agent…（真实模型调用，可能要十几到几十秒）</div>';
    try {
      const resp = await fetch('/api/capabilities/invoke', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: CAPABILITY_ID,
          input: { view: 'ask', message, conversation_id: conversationId } }),
      });
      const raw = await resp.json();
      const d = (raw && raw.output) || raw || {};
      if (d.conversation_id) conversationId = d.conversation_id;
      if (!d || typeof d !== 'object' || !d.status) {
        out.innerHTML = '<div class="dim">⚠️ 返回结构不对（没有 status）—— 请看 Cairn 日志。</div>';
      } else {
        out.innerHTML = renderAnswer(d);
      }
      status.textContent = d.status === 'ok' ? '只读 · 上次是模型回答'
        : d.status === 'deterministic' ? '只读 · 上次是规则摘要（模型未连接）'
        : '只读 · Runtime 未连接（回答未生成）';
    } catch (err) {
      out.innerHTML = `<div class="dim">⚠️ 请求失败：${esc(String(err))}`
        + '　（University OS 不可用时，这一页其余部分仍然可用）</div>';
      status.textContent = '只读 · 请求失败';
    } finally {
      send.disabled = false;
    }
  };
}

mountAssistant();
  await show(active);
}
