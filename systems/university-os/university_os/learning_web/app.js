'use strict';

const app = document.getElementById('app');
const toastNode = document.getElementById('toast');
const connectionNode = document.getElementById('connection-state');
const themeButton = document.getElementById('theme-toggle');
const homeButton = document.getElementById('home-button');
const navButtons = Array.from(document.querySelectorAll('[data-nav]'));

const state = {
  home: null,
  project: null,
  session: null,
  projectId: '',
  requestInFlight: false,
};

let toastTimer = null;

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (char) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  })[char]);
}

function formatDate(value, withTime = false) {
  if (!value) return '尚未记录';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    ...(withTime ? { hour: '2-digit', minute: '2-digit' } : {}),
  }).format(date);
}

function showToast(message, type = 'info') {
  window.clearTimeout(toastTimer);
  toastNode.textContent = message;
  toastNode.className = `toast show ${type}`;
  toastTimer = window.setTimeout(() => {
    toastNode.className = 'toast';
  }, 4600);
}

function setConnection(label) {
  connectionNode.textContent = label;
}

function setControlBusy(button) {
  if (!button) return;
  button.disabled = true;
  button.setAttribute('aria-busy', 'true');
}

function clearControlBusy(button) {
  if (!button || !button.isConnected) return;
  button.disabled = false;
  button.removeAttribute('aria-busy');
}

async function api(path, options = {}) {
  const timeoutMs = options.timeoutMs || 15000;
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  setConnection('WORKING');
  try {
    const response = await fetch(path, {
      method: options.method || 'GET',
      headers: options.body ? { 'Content-Type': 'application/json' } : {},
      body: options.body ? JSON.stringify(options.body) : undefined,
      signal: controller.signal,
      cache: 'no-store',
    });
    let payload = null;
    try {
      payload = await response.json();
    } catch {
      throw new Error(`服务返回了无法解析的响应（HTTP ${response.status}）`);
    }
    if (!response.ok || payload?.ok === false) {
      const error = new Error(payload?.message || `请求失败（HTTP ${response.status}）`);
      error.code = payload?.code || '';
      error.status = response.status;
      throw error;
    }
    return payload.data;
  } catch (error) {
    if (error.name === 'AbortError') {
      throw new Error('请求超时。本次操作已停止等待，请刷新后确认是否保存。');
    }
    throw error;
  } finally {
    window.clearTimeout(timer);
    setConnection('LOCAL');
  }
}

async function runMutation(button, task) {
  if (state.requestInFlight) {
    showToast('上一项操作仍在处理中，请稍候。');
    return;
  }
  state.requestInFlight = true;
  document.documentElement.dataset.requestInFlight = 'true';
  setControlBusy(button);
  try {
    await task();
  } catch (error) {
    showToast(error.message || '操作失败', 'error');
  } finally {
    state.requestInFlight = false;
    delete document.documentElement.dataset.requestInFlight;
    clearControlBusy(button);
  }
}

function setNavigation(view) {
  navButtons.forEach((button) => {
    button.classList.toggle('active', button.dataset.nav === view);
  });
}

function route() {
  const raw = window.location.hash.replace(/^#/, '') || 'home';
  const [view, id] = raw.split('/');
  if (view === 'project' && id) {
    setNavigation('project');
    loadProject(decodeURIComponent(id));
    return;
  }
  if (view === 'study' && id) {
    setNavigation('project');
    loadSession(decodeURIComponent(id));
    return;
  }
  setNavigation('home');
  loadHome();
}

function loadingView(label = '正在读取本地学习记录…') {
  app.innerHTML = `
    <section class="loading" aria-label="${escapeHtml(label)}">
      <div>
        <span class="eyebrow">LOCAL LEARNING RUNTIME</span>
        <h1>${escapeHtml(label)}</h1>
      </div>
    </section>`;
}

function errorView(title, error, retryAction = 'reload-home') {
  app.innerHTML = `
    <section class="empty-state">
      <span class="eyebrow">REQUEST FAILED</span>
      <h1>${escapeHtml(title)}</h1>
      <p class="lead">${escapeHtml(error.message || String(error))}</p>
      <button class="btn primary" type="button" data-action="${escapeHtml(retryAction)}">重新加载</button>
    </section>`;
}

async function loadHome() {
  state.project = null;
  state.session = null;
  loadingView();
  try {
    state.home = await api('/api/learning/home');
    renderHome();
  } catch (error) {
    errorView('学习首页暂时无法加载', error);
  }
}

async function reloadHome() {
  state.home = await api('/api/learning/home');
  renderHome();
}

async function loadProject(projectId) {
  state.projectId = projectId;
  state.session = null;
  loadingView('正在打开学习项目…');
  try {
    state.project = await api(`/api/learning/projects/${encodeURIComponent(projectId)}`);
    renderProject(state.project);
  } catch (error) {
    errorView('学习项目暂时无法打开', error, 'reload-project');
  }
}

async function reloadProject() {
  if (!state.projectId) return;
  state.project = await api(`/api/learning/projects/${encodeURIComponent(state.projectId)}`);
  renderProject(state.project);
}

async function loadSession(sessionId) {
  loadingView('正在进入学习会话…');
  try {
    state.session = await api(`/api/learning/sessions/${encodeURIComponent(sessionId)}`);
    state.projectId = state.session.project.id;
    renderStudy(state.session);
  } catch (error) {
    errorView('学习会话暂时无法打开', error, 'reload-session');
  }
}

async function reloadSession() {
  const current = state.session;
  if (!current) return;
  state.session = await api(`/api/learning/sessions/${encodeURIComponent(current.id)}`);
  state.projectId = state.session.project.id;
  renderStudy(state.session);
}

function lines(items, empty = '未填写') {
  const rows = Array.isArray(items) ? items.filter(Boolean) : [];
  if (!rows.length) return `<span class="muted">${escapeHtml(empty)}</span>`;
  return `<ul>${rows.map((item) => `<li>${escapeHtml(item)}</li>`).join('')}</ul>`;
}

function textBlock(value, empty = '未填写') {
  const text = String(value || '').trim();
  return text
    ? `<p>${escapeHtml(text)}</p>`
    : `<p class="muted">${escapeHtml(empty)}</p>`;
}

function progressBar(percent, label) {
  const value = Math.max(0, Math.min(100, Number(percent) || 0));
  return `
    <progress class="progress" max="100" value="${value}" aria-label="${escapeHtml(label)}">
      ${value}%
    </progress>`;
}

function nextActionButton(project) {
  const action = project.next_action || {};
  if (project.status === 'PAUSED') {
    return `
      <button class="btn primary" type="button" data-action="project-status"
        data-status="ACTIVE">继续项目</button>`;
  }
  if (project.status === 'COMPLETED') {
    return `
      <button class="btn primary" type="button" data-action="project-status"
        data-status="ACTIVE">重新打开项目</button>`;
  }
  if (action.kind === 'RESUME_SESSION' && action.session_id) {
    return `
      <button class="btn primary" type="button" data-action="resume-session"
        data-session-id="${escapeHtml(action.session_id)}">${escapeHtml(action.label)}</button>`;
  }
  if (action.kind === 'START_UNIT' && action.unit_id) {
    return `
      <button class="btn primary" type="button" data-action="start-unit"
        data-unit-id="${escapeHtml(action.unit_id)}">${escapeHtml(action.label)}</button>`;
  }
  if (action.kind === 'ADD_UNIT') {
    return `
      <button class="btn primary" type="button" data-action="open-add-unit"
        data-project-id="${escapeHtml(project.id)}">${escapeHtml(action.label)}</button>`;
  }
  return `
    <button class="btn primary" type="button" data-action="open-project"
      data-project-id="${escapeHtml(project.id)}">继续学习</button>`;
}

function renderHome() {
  const data = state.home;
  if (!data) return;
  const projects = data.projects || [];
  const counts = data.counts || {};
  const projectCards = projects.map((project) => {
    const current = project.current_unit;
    const progress = project.progress || {};
    return `
      <article class="card project">
        <div class="card-top">
          <div>
            <span class="eyebrow">${escapeHtml(project.id)}</span>
            <h2>${escapeHtml(project.title)}</h2>
          </div>
          <span class="pill ${escapeHtml(project.status)}">${escapeHtml(project.status)}</span>
        </div>
        <p class="lead">${escapeHtml(project.objective)}</p>
        <div class="meta-grid">
          <div class="meta">
            <small>当前单元</small>
            <b>${escapeHtml(current?.title || '尚未建立路径')}</b>
          </div>
          <div class="meta">
            <small>证据覆盖</small>
            <b>${escapeHtml(progress.evidence_units || 0)} / ${escapeHtml(progress.total_units || 0)}</b>
          </div>
          <div class="meta">
            <small>最近更新</small>
            <b>${escapeHtml(formatDate(project.updated_at))}</b>
          </div>
        </div>
        ${progressBar(progress.percent || 0, `${project.title} 学习证据进度`)}
        <p class="muted">${escapeHtml(progress.percent || 0)}% · ${escapeHtml(progress.evidence_count || 0)} 条真实 Evidence</p>
        <div class="next-action">${escapeHtml(project.next_action?.label || '打开项目继续学习')}</div>
        <div class="form-actions">
          <button class="btn" type="button" data-action="open-project"
            data-project-id="${escapeHtml(project.id)}">打开项目</button>
          ${nextActionButton(project)}
        </div>
      </article>`;
  }).join('');

  app.innerHTML = `
    <section class="hero">
      <div class="hero-grid">
        <div>
          <span class="eyebrow">LEARNING WORKSPACE / G1-A</span>
          <h1>把学习变成<br>可继续的记录</h1>
          <p class="lead">从一个真实目标出发，建立学习路径，完成一次学习会话，并保存可追溯的 Evidence。这里不会替你伪造掌握程度。</p>
          <div class="form-actions align-left">
            <button class="btn primary" type="button" data-action="toggle-create-project">
              ${projects.length ? '建立新的学习项目' : '建立第一个学习项目'}
            </button>
          </div>
        </div>
        <div class="stat-stack" aria-label="学习数据总览">
          <div class="stat"><b>${escapeHtml(counts.active_projects || 0)}</b><span>ACTIVE PROJECTS</span></div>
          <div class="stat"><b>${escapeHtml(counts.units || 0)}</b><span>LEARNING UNITS</span></div>
          <div class="stat"><b>${escapeHtml(counts.evidence || 0)}</b><span>RECORDED EVIDENCE</span></div>
        </div>
      </div>
    </section>

    <section class="panel hidden" id="create-project-panel">
      <div class="toolbar">
        <div>
          <span class="eyebrow">NEW LEARNING PROJECT</span>
          <h2>定义你真正想学会的东西</h2>
        </div>
        <button class="ghost" type="button" data-action="toggle-create-project">收起</button>
      </div>
      <form data-form="create-project">
        <div class="form-grid">
          <div class="field full">
            <label for="project-title">项目标题</label>
            <input id="project-title" name="title" maxlength="240" required
              placeholder="例如：理解 Transformer 的注意力机制">
          </div>
          <div class="field full">
            <label for="project-objective">学习目标</label>
            <textarea id="project-objective" name="objective" required
              placeholder="完成后，你实际能够解释、判断或做出什么？"></textarea>
          </div>
          <div class="field full">
            <label for="project-motivation">为什么重要</label>
            <textarea id="project-motivation" name="motivation"
              placeholder="它和你更长期的目标、研究或生活有什么关系？"></textarea>
          </div>
          <div class="field">
            <label for="project-resources">外部资源引用（每行一个，只保存引用）</label>
            <textarea id="project-resources" name="resource_refs"
              placeholder="课程名称、论文题名或资源位置引用"></textarea>
          </div>
          <div class="field">
            <label for="project-status">初始状态</label>
            <select id="project-status" name="status">
              <option value="ACTIVE">ACTIVE · 现在开始</option>
              <option value="PAUSED">PAUSED · 稍后开始</option>
            </select>
          </div>
        </div>
        <p class="form-status" data-form-status></p>
        <div class="form-actions">
          <button class="btn primary" type="submit">创建并进入项目</button>
        </div>
      </form>
    </section>

    <div class="toolbar">
      <div>
        <span class="eyebrow">CURRENT PROJECTS</span>
        <h2>当前项目 · 最近更新优先</h2>
      </div>
      <span class="muted">${escapeHtml(counts.projects || 0)} 个项目 / ${escapeHtml(counts.sessions || 0)} 次会话</span>
    </div>

    ${projects.length ? `<section class="project-grid">${projectCards}</section>` : `
      <section class="empty-state">
        <span class="eyebrow">NO LEARNING PROJECT YET</span>
        <h2>先定义一个真实学习目标</h2>
        <p class="lead">空页面不是进度。创建项目之后，再添加单元、开始会话并保存 Evidence。</p>
        <button class="btn primary" type="button" data-action="toggle-create-project">创建学习项目</button>
      </section>`}
  `;

}

function unitReference(project, unitId) {
  return project.units.find((unit) => unit.id === unitId)?.title || unitId;
}

function unitFormFields(project, unit = null) {
  const materials = (unit?.materials || []).join('\n');
  const criteria = (unit?.success_criteria || []).join('\n');
  const selected = new Set(unit?.prerequisite_unit_refs || []);
  const eligible = project.units.filter((candidate) => candidate.id !== unit?.id);
  return `
    <div class="form-grid">
      <div class="field full">
        <label>单元标题</label>
        <input name="title" maxlength="240" required value="${escapeHtml(unit?.title || '')}"
          placeholder="例如：从 Q/K/V 解释注意力分数">
      </div>
      <div class="field full">
        <label>这个单元要学会什么</label>
        <textarea name="objective" required placeholder="用可观察的结果描述本单元目标">${escapeHtml(unit?.objective || '')}</textarea>
      </div>
      <div class="field">
        <label>材料（每行一个）</label>
        <textarea name="materials" placeholder="只记录你准备使用的材料引用">${escapeHtml(materials)}</textarea>
      </div>
      <div class="field">
        <label>练习或输出</label>
        <textarea name="practice" placeholder="学完后你要做什么？">${escapeHtml(unit?.practice || '')}</textarea>
      </div>
      <div class="field full">
        <label>完成证据标准（每行一个）</label>
        <textarea name="success_criteria" placeholder="什么内容能证明你真的理解了？">${escapeHtml(criteria)}</textarea>
      </div>
      <div class="field full">
        <span class="label">前置单元（完成前置单元的 Evidence 后才能开始）</span>
        <div class="check-grid">
          ${eligible.length ? eligible.map((candidate) => `
            <label class="check">
              <input type="checkbox" name="prerequisite" value="${escapeHtml(candidate.id)}"
                ${selected.has(candidate.id) ? 'checked' : ''}>
              <span>${escapeHtml(candidate.title)}</span>
            </label>`).join('') : '<span class="muted">当前没有其他可选单元。</span>'}
        </div>
      </div>
    </div>
    <p class="form-status" data-form-status></p>
    <div class="form-actions">
      <button class="btn primary" type="submit">${unit ? '保存单元' : '添加单元'}</button>
    </div>`;
}

function evidenceCard(item, unit = null) {
  return `
    <article class="evidence">
      <div class="card-top">
        <div>
          <span class="eyebrow">${escapeHtml(item.id)}</span>
          <b>${escapeHtml(unit?.title || item.unit_id)}</b>
        </div>
        <span class="pill">${escapeHtml(item.self_assessment)}</span>
      </div>
      <p class="muted">${escapeHtml(formatDate(item.created_at, true))} · ${escapeHtml(item.status)} · mastery ${escapeHtml(item.mastery_effect)}</p>
      ${item.raw_answer ? `<h3>原始回答</h3><pre>${escapeHtml(item.raw_answer)}</pre>` : ''}
      ${item.notes ? `<h3>学习笔记</h3><pre>${escapeHtml(item.notes)}</pre>` : ''}
    </article>`;
}

function renderProject(project) {
  const units = project.units || [];
  const evidence = project.evidence || [];
  const locked = project.status === 'COMPLETED';
  const paused = project.status === 'PAUSED';
  const unitById = new Map(units.map((unit) => [unit.id, unit]));
  const evidenceCount = new Map();
  evidence.forEach((item) => evidenceCount.set(item.unit_id, (evidenceCount.get(item.unit_id) || 0) + 1));
  const progress = project.progress || {};
  const unitCards = units.map((unit, index) => {
    const prereqs = unit.prerequisite_unit_refs || [];
    return `
      <article class="unit-card">
        <div class="unit-index">${String(index + 1).padStart(2, '0')}</div>
        <div>
          <div class="card-top">
            <div>
              <span class="eyebrow">${escapeHtml(unit.id)}</span>
              <h3>${escapeHtml(unit.title)}</h3>
            </div>
            <span class="pill ${escapeHtml(unit.status)}">${escapeHtml(unit.status)}</span>
          </div>
          <p>${escapeHtml(unit.objective)}</p>
          <div class="unit-meta">
            <span>mastery ${escapeHtml(unit.mastery)}</span>
            <span>${escapeHtml(evidenceCount.get(unit.id) || 0)} 条 Evidence</span>
            <span>${escapeHtml((unit.materials || []).length)} 个材料引用</span>
          </div>
          ${prereqs.length ? `
            <div class="prereqs"><b>前置：</b>${prereqs.map((ref) => escapeHtml(unitReference(project, ref))).join(' / ')}</div>` : ''}
          <details class="unit-detail">
            <summary>查看单元材料、练习和证据标准</summary>
            <div class="detail-list">
              <div><dt>材料</dt><dd>${lines(unit.materials)}</dd></div>
              <div><dt>练习</dt><dd>${textBlock(unit.practice)}</dd></div>
              <div><dt>完成证据标准</dt><dd>${lines(unit.success_criteria)}</dd></div>
            </div>
          </details>
          <div class="unit-editor hidden" data-unit-editor="${escapeHtml(unit.id)}">
            <form data-form="edit-unit" data-unit-id="${escapeHtml(unit.id)}">
              ${unitFormFields(project, unit)}
            </form>
          </div>
        </div>
        <div class="unit-actions">
          ${locked ? '<span class="muted">项目已完成；重新打开后可编辑</span>' : `
            <button class="btn small" type="button" data-action="move-unit"
              data-unit-id="${escapeHtml(unit.id)}" data-direction="up"
              ${index === 0 ? 'disabled' : ''}>上移</button>
            <button class="btn small" type="button" data-action="move-unit"
              data-unit-id="${escapeHtml(unit.id)}" data-direction="down"
              ${index === units.length - 1 ? 'disabled' : ''}>下移</button>
            <button class="btn small" type="button" data-action="toggle-unit-editor"
              data-unit-id="${escapeHtml(unit.id)}">编辑</button>
            ${paused ? '<span class="muted">继续项目后可学习</span>' : `
              <button class="btn small primary" type="button" data-action="start-unit"
                data-unit-id="${escapeHtml(unit.id)}">
                ${unit.status === 'PLANNED' ? '开始学习' : '再学习 / 记录证据'}
              </button>`}
          `}
        </div>
      </article>`;
  }).join('');

  let statusActions = '';
  if (project.status === 'ACTIVE') {
    statusActions += `<button class="btn small" type="button" data-action="project-status"
      data-status="PAUSED">暂停项目</button>`;
  } else {
    statusActions += `<button class="btn small" type="button" data-action="project-status"
      data-status="ACTIVE">${project.status === 'COMPLETED' ? '重新打开' : '继续项目'}</button>`;
  }
  if (project.status !== 'COMPLETED') {
    statusActions += `<button class="btn small" type="button" data-action="project-status"
      data-status="COMPLETED">完成项目</button>`;
  }

  app.innerHTML = `
    <section class="project-header">
      <div class="project-panel">
        <div class="card-top">
          <div>
            <span class="eyebrow">LEARNING PROJECT / ${escapeHtml(project.id)}</span>
            <h1>${escapeHtml(project.title)}</h1>
          </div>
          <span class="pill ${escapeHtml(project.status)}">${escapeHtml(project.status)}</span>
        </div>
        <p class="lead">${escapeHtml(project.objective)}</p>
        <div class="next-action">${escapeHtml(project.next_action?.label || '打开一个单元开始学习')}</div>
        <div class="form-actions align-left">
          <button class="btn" type="button" data-action="open-home">返回学习首页</button>
          ${nextActionButton(project)}
        </div>
      </div>
      <aside class="project-panel">
        <span class="eyebrow">PROJECT TRUTH</span>
        <div class="meta-grid">
          <div class="meta"><small>单元</small><b>${escapeHtml(progress.total_units || 0)}</b></div>
          <div class="meta"><small>已开始</small><b>${escapeHtml(progress.started_units || 0)}</b></div>
          <div class="meta"><small>Evidence</small><b>${escapeHtml(progress.evidence_count || 0)}</b></div>
        </div>
        ${progressBar(progress.percent || 0, `${project.title} 证据覆盖率`)}
        <p class="muted">${escapeHtml(progress.percent || 0)}% 的单元已有 Evidence。该数值只来自已保存记录。</p>
        <div class="form-actions align-left">${statusActions}</div>
      </aside>
    </section>

    <details class="panel">
      <summary>编辑项目定义</summary>
      <form data-form="edit-project" data-project-id="${escapeHtml(project.id)}">
        <div class="form-grid">
          <div class="field full">
            <label>项目标题</label>
            <input name="title" maxlength="240" required value="${escapeHtml(project.title)}">
          </div>
          <div class="field full">
            <label>学习目标</label>
            <textarea name="objective" required>${escapeHtml(project.objective)}</textarea>
          </div>
          <div class="field full">
            <label>为什么重要</label>
            <textarea name="motivation">${escapeHtml(project.motivation || '')}</textarea>
          </div>
          <div class="field full">
            <label>外部资源引用（每行一个）</label>
            <textarea name="resource_refs">${escapeHtml((project.resource_refs || []).join('\n'))}</textarea>
          </div>
        </div>
        <p class="form-status" data-form-status></p>
        <div class="form-actions"><button class="btn primary" type="submit">保存项目定义</button></div>
      </form>
    </details>

    <div class="toolbar">
      <div>
        <span class="eyebrow">LEARNING PATH</span>
        <h2>学习路径与单元</h2>
      </div>
      ${locked ? '<span class="muted">重新打开项目后可编辑学习路径</span>' : `
        <button class="btn primary" type="button" data-action="toggle-add-unit">添加学习单元</button>`}
    </div>

    <section class="unit-list">${unitCards || `
      <div class="empty-state">
        <h2>路径还没有单元</h2>
        <p class="lead">先添加一个可以在一至数次学习中完成的具体单元。</p>
      </div>`}</section>

    ${locked ? '' : `
      <details class="panel" id="add-unit-panel" ${units.length ? '' : 'open'}>
        <summary>添加学习单元</summary>
        <form data-form="add-unit" data-project-id="${escapeHtml(project.id)}">
          ${unitFormFields(project)}
        </form>
      </details>`}

    <div class="toolbar">
      <div>
        <span class="eyebrow">EVIDENCE HISTORY</span>
        <h2>已记录的学习证据</h2>
      </div>
      <span class="muted">${escapeHtml(evidence.length)} 条</span>
    </div>
    <section class="evidence-list">
      ${evidence.length ? evidence.map((item) => evidenceCard(item, unitById.get(item.unit_id))).join('') : `
        <div class="empty-state">
          <p>还没有 Evidence。开始一个单元并记录真实回答或笔记后，记录会出现在这里。</p>
        </div>`}
    </section>
  `;
}

function renderStudy(session) {
  const unit = session.unit || {};
  const project = session.project || {};
  const isOpen = session.status === 'OPEN';
  const evidence = session.evidence || [];
  const evidenceForm = isOpen ? `
    <form data-form="save-evidence" data-session-id="${escapeHtml(session.id)}">
      <div class="form-grid">
        <div class="field full">
          <label>原始回答 / 练习输出</label>
          <textarea name="answer" placeholder="写下你对练习的真实回答。系统会原样保存，不把它自动判成 VERIFIED。"></textarea>
        </div>
        <div class="field full">
          <label>学习笔记</label>
          <textarea name="notes" placeholder="记录关键理解、疑问或下一次要继续的地方。"></textarea>
        </div>
        <div class="field full">
          <span class="label">本次自评（最高只到 UNDERSTOOD）</span>
          <div class="assessment-grid">
            <label class="check"><input type="radio" name="self_assessment" value="READ" checked><span>READ · 只是读过</span></label>
            <label class="check"><input type="radio" name="self_assessment" value="FAMILIAR"><span>FAMILIAR · 大致熟悉</span></label>
            <label class="check"><input type="radio" name="self_assessment" value="UNDERSTOOD"><span>UNDERSTOOD · 能用自己的话解释</span></label>
          </div>
        </div>
      </div>
      <p class="muted">VERIFIED / RETAINED 需要独立评估和后续证据，本切片不会伪造这两个状态。</p>
      <p class="form-status" data-form-status></p>
      <div class="form-actions">
        <button class="btn primary" type="submit">保存 Evidence 并结束本次会话</button>
      </div>
    </form>` : `
    <div class="empty-state">
      <span class="eyebrow">SESSION COMPLETED</span>
      <h2>本次学习已经留下记录</h2>
      <p class="lead">保存完成于 ${escapeHtml(formatDate(session.completed_at, true))}。你可以继续学习同一单元，或返回项目查看全部 Evidence。</p>
      <div class="form-actions align-center">
        <button class="btn" type="button" data-action="open-project" data-project-id="${escapeHtml(project.id)}">返回项目</button>
        <button class="btn primary" type="button" data-action="start-unit" data-unit-id="${escapeHtml(unit.id)}">再学一轮</button>
      </div>
    </div>`;

  app.innerHTML = `
    <div class="toolbar">
      <div>
        <span class="eyebrow">STUDY SESSION / ${escapeHtml(session.id)}</span>
        <h1>${escapeHtml(unit.title || '学习单元')}</h1>
        <p class="muted">${escapeHtml(project.title || '')} · ${escapeHtml(session.status)} · 开始于 ${escapeHtml(formatDate(session.started_at, true))}</p>
      </div>
      <button class="btn" type="button" data-action="open-project" data-project-id="${escapeHtml(project.id)}">返回项目</button>
    </div>
    <section class="study-layout">
      <div class="study-card">
        <span class="eyebrow">WHAT I AM LEARNING</span>
        <h2>本单元目标</h2>
        ${textBlock(unit.objective)}
        ${evidenceForm}
        ${evidence.length ? `
          <div class="toolbar"><h2>本次会话 Evidence</h2><span class="muted">${escapeHtml(evidence.length)} 条</span></div>
          <div class="evidence-list">${evidence.map((item) => evidenceCard(item, unit)).join('')}</div>` : ''}
      </div>
      <aside class="study-aside">
        <span class="eyebrow">MATERIALS</span>
        <h2>课程资料引用</h2>
        ${lines(unit.materials, '尚未记录材料引用')}
        <hr>
        <span class="eyebrow">PRACTICE</span>
        <h2>本单元练习</h2>
        ${textBlock(unit.practice, '尚未记录练习')}
        <hr>
        <span class="eyebrow">SUCCESS CRITERIA</span>
        <h2>完成证据标准</h2>
        <div class="criteria-list">${lines(unit.success_criteria, '尚未记录完成标准')}</div>
      </aside>
    </section>`;
}

function splitLines(value) {
  return String(value || '')
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
}

function setFormStatus(form, message, isError = false) {
  const node = form.querySelector('[data-form-status]');
  if (!node) return;
  node.textContent = message;
  node.classList.toggle('error', isError);
}

function formValues(form) {
  return Object.fromEntries(new FormData(form).entries());
}

async function handleSubmit(form, submitter) {
  const kind = form.dataset.form;
  await runMutation(submitter, async () => {
    setFormStatus(form, '正在保存到本地学习记录…');
    try {
      if (kind === 'create-project') {
        const values = formValues(form);
        const project = await api('/api/learning/projects', {
          method: 'POST',
          body: {
            title: values.title || '',
            objective: values.objective || '',
            motivation: values.motivation || '',
            resource_refs: splitLines(values.resource_refs),
            status: values.status || 'ACTIVE',
          },
        });
        showToast('学习项目已创建。', 'success');
        window.location.hash = `project/${encodeURIComponent(project.id)}`;
        return;
      }

      if (kind === 'edit-project') {
        const values = formValues(form);
        await api(`/api/learning/projects/${encodeURIComponent(form.dataset.projectId)}`, {
          method: 'PATCH',
          body: {
            title: values.title || '',
            objective: values.objective || '',
            motivation: values.motivation || '',
            resource_refs: splitLines(values.resource_refs),
          },
        });
        showToast('项目定义已保存。', 'success');
        await reloadProject();
        return;
      }

      if (kind === 'add-unit' || kind === 'edit-unit') {
        const values = formValues(form);
        const payload = {
          title: values.title || '',
          objective: values.objective || '',
          materials: splitLines(values.materials),
          practice: values.practice || '',
          success_criteria: splitLines(values.success_criteria),
          prerequisite_unit_refs: Array.from(
            form.querySelectorAll('input[name="prerequisite"]:checked'),
          ).map((input) => input.value),
        };
        if (kind === 'add-unit') {
          await api(`/api/learning/projects/${encodeURIComponent(form.dataset.projectId)}/units`, {
            method: 'POST',
            body: payload,
          });
          showToast('学习单元已添加。', 'success');
        } else {
          await api(`/api/learning/units/${encodeURIComponent(form.dataset.unitId)}`, {
            method: 'PATCH',
            body: payload,
          });
          showToast('学习单元已保存。', 'success');
        }
        await reloadProject();
        return;
      }

      if (kind === 'save-evidence') {
        const values = formValues(form);
        await api(`/api/learning/sessions/${encodeURIComponent(form.dataset.sessionId)}/evidence`, {
          method: 'POST',
          body: {
            answer: values.answer || '',
            notes: values.notes || '',
            self_assessment: values.self_assessment || 'READ',
          },
        });
        showToast('Evidence 已保存，本次学习会话完成。', 'success');
        await reloadSession();
      }
    } catch (error) {
      setFormStatus(form, error.message || '保存失败', true);
      throw error;
    }
  });
}

async function handleAction(button) {
  const action = button.dataset.action;
  if (action === 'reload-home') {
    loadHome();
    return;
  }
  if (action === 'reload-project') {
    loadProject(state.projectId);
    return;
  }
  if (action === 'reload-session') {
    reloadSession();
    return;
  }
  if (action === 'open-home') {
    window.location.hash = 'home';
    return;
  }
  if (action === 'open-project') {
    window.location.hash = `project/${encodeURIComponent(button.dataset.projectId)}`;
    return;
  }
  if (action === 'resume-session') {
    window.location.hash = `study/${encodeURIComponent(button.dataset.sessionId)}`;
    return;
  }
  if (action === 'toggle-create-project') {
    const panel = document.getElementById('create-project-panel');
    if (!panel) return;
    panel.classList.toggle('hidden');
    if (!panel.classList.contains('hidden')) {
      panel.querySelector('input')?.focus();
      panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
    return;
  }
  if (action === 'open-add-unit') {
    window.location.hash = `project/${encodeURIComponent(button.dataset.projectId)}`;
    window.setTimeout(() => {
      const panel = document.getElementById('add-unit-panel');
      if (panel) {
        panel.open = true;
        panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    }, 180);
    return;
  }
  if (action === 'toggle-add-unit') {
    const panel = document.getElementById('add-unit-panel');
    if (!panel) return;
    panel.open = !panel.open;
    if (panel.open) panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
    return;
  }
  if (action === 'toggle-unit-editor') {
    const editor = document.querySelector(
      `[data-unit-editor="${CSS.escape(button.dataset.unitId)}"]`,
    );
    if (!editor) return;
    editor.classList.toggle('hidden');
    if (!editor.classList.contains('hidden')) editor.querySelector('input')?.focus();
    return;
  }
  if (action === 'start-unit') {
    await runMutation(button, async () => {
      const session = await api(
        `/api/learning/units/${encodeURIComponent(button.dataset.unitId)}/session`,
        { method: 'POST', body: {} },
      );
      showToast('学习会话已开始，可以记录笔记和回答。', 'success');
      window.location.hash = `study/${encodeURIComponent(session.id)}`;
    });
    return;
  }
  if (action === 'project-status') {
    await runMutation(button, async () => {
      await api(`/api/learning/projects/${encodeURIComponent(state.projectId)}`, {
        method: 'PATCH',
        body: { status: button.dataset.status },
      });
      showToast(`项目状态已更新为 ${button.dataset.status}。`, 'success');
      await reloadProject();
    });
    return;
  }
  if (action === 'move-unit') {
    await runMutation(button, async () => {
      const ids = (state.project?.units || []).map((unit) => unit.id);
      const index = ids.indexOf(button.dataset.unitId);
      const offset = button.dataset.direction === 'up' ? -1 : 1;
      const target = index + offset;
      if (index < 0 || target < 0 || target >= ids.length) return;
      [ids[index], ids[target]] = [ids[target], ids[index]];
      await api(`/api/learning/projects/${encodeURIComponent(state.projectId)}/reorder`, {
        method: 'POST',
        body: { ordered_unit_ids: ids },
      });
      showToast('学习路径顺序已保存。', 'success');
      await reloadProject();
    });
  }
}

app.addEventListener('click', (event) => {
  const button = event.target.closest('button[data-action]');
  if (!button) return;
  handleAction(button).catch((error) => {
    showToast(error.message || '操作失败', 'error');
  });
});

app.addEventListener('submit', (event) => {
  const form = event.target.closest('form[data-form]');
  if (!form) return;
  event.preventDefault();
  const submitter = event.submitter || form.querySelector('button[type="submit"]');
  handleSubmit(form, submitter);
});

function applyTheme(theme) {
  const selected = theme === 'reload' ? 'reload' : 'royal';
  document.documentElement.dataset.theme = selected;
  themeButton.textContent = selected === 'royal' ? 'P3R MODE' : 'P5R MODE';
}

themeButton.addEventListener('click', () => {
  const next = document.documentElement.dataset.theme === 'royal' ? 'reload' : 'royal';
  applyTheme(next);
  try {
    localStorage.setItem('uos-learning-theme', next);
  } catch {
    showToast('主题已切换；浏览器未允许保存主题偏好。');
  }
});

homeButton.addEventListener('click', () => {
  window.location.hash = 'home';
});

navButtons.forEach((button) => {
  button.addEventListener('click', () => {
    if (button.dataset.nav === 'home') {
      window.location.hash = 'home';
      return;
    }
    if (state.projectId) {
      window.location.hash = `project/${encodeURIComponent(state.projectId)}`;
      return;
    }
    showToast('先从学习首页打开一个项目。');
    window.location.hash = 'home';
  });
});

try {
  applyTheme(localStorage.getItem('uos-learning-theme') || 'royal');
} catch {
  applyTheme('royal');
}

window.addEventListener('hashchange', route);
route();
