// 模块：University OS 今日摘要（uos-today）—— 挂在「今日」页（Phase 10A §三）
//
// 与其他模块同一套做法：导出**纯函数**（可被测试直接调用）+ `mount()`（交互）。
// 数据只从 University OS 的只读适配器来：POST /api/capabilities/invoke { id:'uos.read' }。
//
// 三条自我约束：
//   * **建议与事实分开**：每条都带 `why`（理由）与 `source`（谁说的）；
//   * **不知道就说不知道**：`unknowns` 直接显示，不编造确定性；
//   * **OS 不在也不能拖累今天页**：失败只影响这一块，给一行原因 + 重试。

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (m) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[m]));

export const VIEW = 'today_summary';
export const CAPABILITY_ID = 'uos.read';

/** 时间戳 → "MM-DD HH:MM"（本地时间；坏值给空串）。 */
export function shortTime(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const p = (n) => String(n).padStart(2, '0');
  return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

/** 还有几天 → 人话。 */
export function whenLabel(days) {
  if (days === null || days === undefined) return '无截止';
  if (days < 0) return `已逾期 ${Math.abs(days)} 天`;
  if (days === 0) return '今天到期';
  if (days === 1) return '明天到期';
  return `${days} 天后`;
}

/** 「今天最值得关注」那几条（含理由）。 */
export function renderFocus(focus = []) {
  if (!focus.length) {
    return '<div class="dim" style="margin:6px 0">今天没有可判断的重点（见下面「不知道的事」）</div>';
  }
  return focus.map((item, i) => `
    <div class="list-item">
      <span class="pill p0">${i + 1}</span>
      <div class="title">${esc(item.title)}</div>
      <div class="meta">${esc(item.why || '')} · 来源 ${esc(item.source || '')}</div>
    </div>`).join('');
}

/** 截止 / 风险 / 缺口 —— 三小块列表。 */
export function renderDeadlines(rows = []) {
  if (!rows.length) return '<div class="dim">近期没有截止</div>';
  return rows.map((row) => `
    <div class="dim" style="margin:3px 0">
      <span class="pill ${row.days_left < 0 ? 'p0' : 'pending'}">${esc(whenLabel(row.days_left))}</span>
      ${esc(row.title)} <span class="dim">（${esc(row.due_at || '')} · ${esc(row.source || '')}）</span>
    </div>`).join('');
}

export function renderRisks(rows = []) {
  if (!rows.length) return '<div class="dim">没有登记在案的风险</div>';
  return rows.map((row) => `
    <div style="margin:3px 0">
      <span class="pill pending">${esc(row.severity || 'risk')}</span>
      ${esc(row.title)}${row.detail ? ` <span class="dim">— ${esc(row.detail)}</span>` : ''}
    </div>`).join('');
}

export function renderUnknowns(rows = []) {
  if (!rows.length) return '';
  return `
    <div class="dim" style="margin-top:8px">
      <b>不知道的事（${rows.length}）</b>
      ${rows.map((u) => `<div style="margin:2px 0">· ${esc(u)}</div>`).join('')}
    </div>`;
}

/** 整张卡片。`model` = { ok, payload, error, fetchedAt }。 */
export function renderCard(model = {}) {
  const head = '<h3>🎓 University OS · 今日摘要</h3>';
  if (!model.ok) {
    return `<div class="card mt" id="uos-today">
      ${head}
      <div class="dim" style="margin:6px 0">⚠️ University OS 不可用：${esc(model.error || '未知原因')}</div>
      <div class="dim">Cairn 原有功能不受影响；这一块只读 University OS 的判断。</div>
      <button class="btn small" style="margin-top:8px" id="uos-today-retry">重试</button>
    </div>`;
  }
  const data = (model.payload && model.payload.data) || {};
  const fresh = (model.payload && model.payload.freshness) || {};
  const ext = (data.task_sources && data.task_sources.external) || {};
  const degraded = ext.available === false;
  return `<div class="card mt" id="uos-today">
    ${head}
    <div class="dim" style="margin:2px 0">
      只读 · 截至 ${esc(shortTime(model.fetchedAt))} · 数据新鲜度 ${esc(fresh.state || '未知')}
      ${degraded ? ' · ⚠️ Cairn 任务快照不可用' : ''}
    </div>
    <div style="margin-top:8px"><b>今天最值得关注</b></div>
    ${renderFocus(data.focus)}
    <div style="margin-top:10px"><b>近期截止</b></div>
    ${renderDeadlines(data.deadlines)}
    <div style="margin-top:10px"><b>风险</b></div>
    ${renderRisks(data.risks)}
    ${renderUnknowns(model.payload && model.payload.unknowns)}
    <div style="margin-top:10px;display:flex;gap:8px;flex-wrap:wrap">
      <button class="btn small" id="uos-today-open">打开 University OS 页</button>
      <button class="btn small" id="uos-today-copy">复制只读命令</button>
    </div>
  </div>`;
}

/** 取一次摘要。**失败不抛**：返回 {ok:false, error}，让 UI 好好显示。 */
export async function load(ctx) {
  try {
    const r = await ctx.api('POST', '/api/capabilities/invoke',
                            { id: CAPABILITY_ID, input: { view: VIEW } });
    if (!r || r.ok === false) return { ok: false, error: (r && r.error) || '调用失败' };
    if (r.requires_confirmation) return { ok: false, error: '这个能力不该需要确认（适配器配置有问题）' };
    const out = r.output || {};
    if (!out.ok) {
      return { ok: false, error: out.error || 'University OS 没有给出结果',
               hint: out.hint || '' };
    }
    return { ok: true, payload: out, fetchedAt: out.fetched_at };
  } catch (e) {
    // ctx.api 在非 2xx 时会抛错：这里把"OS 不可用"变成可显示的状态，而不是让卡片崩掉
    return { ok: false, error: String((e && e.message) || e) };
  }
}

export async function mount(el, ctx) {
  const draw = (model) => {
    el.innerHTML = renderCard(model);
    const retry = el.querySelector('#uos-today-retry');
    if (retry) retry.onclick = () => {
      el.innerHTML = '<div class="card mt" id="uos-today">'
        + '<h3>🎓 University OS · 今日摘要</h3><div class="dim">正在重试…</div></div>';
      refresh();
    };
    const open = el.querySelector('#uos-today-open');
    if (open) open.onclick = () => ctx.nav && ctx.nav('university-os');
    const copy = el.querySelector('#uos-today-copy');
    if (copy) copy.onclick = () => copyCommand(ctx);
  };
  const refresh = async () => draw(await load(ctx));
  el.innerHTML = '<div class="card mt" id="uos-today"><h3>🎓 University OS · 今日摘要</h3>'
    + '<div class="dim">正在读 University OS…</div></div>';
  await refresh();
}

/** 复制一条**只读**命令（用户可以把它交给 Codex；不含任何写操作）。 */
export async function copyCommand(ctx) {
  const text = 'python run.py integration today_summary --json';
  try {
    if (navigator.clipboard) await navigator.clipboard.writeText(text);
    else throw new Error('这个浏览器不支持剪贴板');
    ctx.toast && ctx.toast('已复制只读命令（可以直接交给 Codex）');
  } catch (e) {
    ctx.toast && ctx.toast(`复制失败：${(e && e.message) || e}`, 'warn');
  }
}
