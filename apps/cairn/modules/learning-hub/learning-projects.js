// Real University OS Learning Projects inside Cairn's unified Learning area.
// All writes go through Cairn's bounded /api/learning bridge.

import { renderLearningMarkdown } from './learning-render.js';

const ASSISTANT_MINIMIZED_KEY = 'cairn-learning-assistant-minimized';

function readAssistantMinimized() {
  try {
    return globalThis.localStorage?.getItem(ASSISTANT_MINIMIZED_KEY) === '1';
  } catch {
    return false;
  }
}

function saveAssistantMinimized(value) {
  try {
    globalThis.localStorage?.setItem(ASSISTANT_MINIMIZED_KEY, value ? '1' : '0');
  } catch {
    // The panel still collapses for this render when storage is unavailable.
  }
}

const S = {
  home: null,
  project: null,
  session: null,
  projectId: '',
  busy: false,
  showCreate: false,
  backLabel: '返回项目列表',
  projectTab: 'overview',
  assistantAnswer: '',
  assistantError: '',
  studyShowHandbook: false,
  selectedHandbookId: '',
  lastAssistantRole: '',
  assistantStatus: '',
  lastTutorMessage: '',
  lastInteractionId: '',
  composerMode: 'auto',
  composerDraft: '',
  examinerQuestion: '',
  examinerQuestionInteractionId: '',
  endSessionOpen: false,
  assessmentOperationId: '',
  assessmentAnswer: '',
  assessmentFeedbackStatus: '',
  assessmentRubricVersion: '',
  assessmentEvaluatorVersion: '',
  assessmentVersionCount: 0,
  adaptation: null,
  handbookPublications: {},
  assistantMinimized: false,
};

let timerHandle = null;

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (char) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[char]));
}

function dateText(value) {
  if (!value) return '未记录';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(date);
}

function elapsedText(startedAt) {
  const started = new Date(startedAt);
  if (Number.isNaN(started.getTime())) return '已开始';
  const seconds = Math.max(0, Math.floor((Date.now() - started.getTime()) / 1000));
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const rest = seconds % 60;
  return hours
    ? `${hours}:${String(minutes).padStart(2, '0')}:${String(rest).padStart(2, '0')}`
    : `${String(minutes).padStart(2, '0')}:${String(rest).padStart(2, '0')}`;
}

function newAssessmentOperationId() {
  if (globalThis.crypto?.randomUUID) return `examiner-${crypto.randomUUID()}`;
  return `examiner-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function lines(value) {
  return String(value || '').split(/\r?\n/).map((x) => x.trim()).filter(Boolean);
}

function list(items, empty = '未填写') {
  const rows = Array.isArray(items) ? items.filter(Boolean) : [];
  return rows.length
    ? `<ul>${rows.map((item) => `<li>${esc(item)}</li>`).join('')}</ul>`
    : `<span class="lw-muted">${esc(empty)}</span>`;
}

function basisLabel(value) {
  return {
    SYSTEM_OBSERVED: '系统观察到',
    USER_REPORTED: '用户报告',
    ASSESSMENT_DERIVED: '评估推导',
    AGENT_PROPOSED: 'Agent 建议',
    HUMAN_CONFIRMED: '人工确认',
    UNKNOWN: '依据不足',
  }[value] || value || '依据未知';
}

function statusLabel(value) {
  return {
    ACTIVE: '进行中',
    PAUSED: '已暂停',
    COMPLETED: '已完成',
    ARCHIVED: '已归档',
    AT_RISK: '需关注',
    COMPLETION_PENDING: '待结课',
    PLANNED: '待开始',
    STUDYING: '学习中',
    PRACTICING: '练习中',
    NEEDS_REVIEW: '待复习',
    VERIFIED: '已验证',
    UNKNOWN: '待评估',
    EMERGING: '形成中',
    UNDERSTOOD: '能解释',
    OPEN: '进行中',
  }[value] || value || '未知';
}

function labelWorkflow(value) {
  return {
    NOT_STARTED: '未开始',
    IN_PROGRESS: '进行中',
    COMPLETED: '已完成',
    NEEDS_REVIEW: '待复习',
  }[value] || value || '待记录';
}

function sourceStateLabel(value) {
  return {
    PENDING: '资料待匹配',
    PARTIAL: '部分资料',
    DISCOVERED: '资料已发现',
    RETRIEVED: '资料已获取',
    PARSED: '资料已解析',
    INSPECTED: '资料已读取',
    MAPPED: '资料已映射',
    FAILED: '资料失败',
  }[value] || '资料状态未知';
}

function counts(data) {
  const c = data?.counts || {};
  return `
    <div class="lw-stats">
      <div><b>${esc(c.active_projects || 0)}</b><span>进行中项目</span></div>
      <div><b>${esc(c.units || 0)}</b><span>学习单元</span></div>
      <div><b>${esc(c.sessions || 0)}</b><span>学习会话</span></div>
      <div><b>${esc(c.evidence || 0)}</b><span>Evidence</span></div>
    </div>`;
}

function openSessionPanel(sessions, currentProjectId = '') {
  if (!sessions?.length) return '';
  return `
    <section class="lw-open-sessions" data-open-session-recovery>
      <div class="lw-open-session-head">
        <div><span>SESSION RECOVERY</span><h3>${sessions.length > 1 ? `有 ${sessions.length} 个未结束的学习会话` : '有一个未结束的学习会话'}</h3><p>系统不会自动结束或删除真实会话。请先继续其中一个，或明确结束旧会话后再开始新的学习。</p></div>
        <b>${sessions.length}</b>
      </div>
      <div class="lw-open-session-list">${sessions.map((session) => `
        <article ${session.project_id === currentProjectId ? 'data-current-project="true"' : ''}>
          <div><b>${esc(session.unit_title)}</b><small>${esc(session.project_title)} · 开始于 ${esc(dateText(session.started_at))}</small></div>
          <div class="lw-open-session-actions">
            <button class="btn small primary" data-lw-action="study" data-session="${esc(session.id)}">继续这个会话</button>
            <button class="btn small" data-lw-action="end-open-session" data-session="${esc(session.id)}">结束并保留记录</button>
          </div>
        </article>
      `).join('')}</div>
    </section>`;
}

function nextButton(project) {
  if (project.status === 'PAUSED') {
    return `<button class="btn small primary" data-lw-action="status" data-status="ACTIVE">继续项目</button>`;
  }
  if (project.status === 'COMPLETED') {
    return `<button class="btn small primary" data-lw-action="status" data-status="ACTIVE">重新打开</button>`;
  }
  const action = project.next_action || {};
  if (action.kind === 'RESUME_SESSION' && action.session_id) {
    return `<button class="btn small primary" data-lw-action="study" data-session="${esc(action.session_id)}">${esc(action.label)}</button>`;
  }
  if (action.kind === 'START_UNIT' && action.unit_id) {
    return `<button class="btn small primary" data-lw-action="start" data-unit="${esc(action.unit_id)}">${esc(action.label)}</button>`;
  }
  if (action.kind === 'ADD_UNIT') {
    return `<button class="btn small primary" data-lw-action="open" data-project="${esc(project.id)}">添加学习单元</button>`;
  }
  return `<button class="btn small" data-lw-action="open" data-project="${esc(project.id)}">打开项目</button>`;
}

function renderHome() {
  const projects = S.home?.projects || [];
  return `
    <section class="lw-head">
      <div>
        <div class="lw-kicker">UNIVERSITY OS · LEARNING PROJECTS</div>
        <h2>真实学习项目</h2>
        <p>创建项目、组织单元、开始学习并保存 Evidence。这里只显示 University OS 中真实持久化的记录。</p>
      </div>
      <button class="btn primary" data-lw-action="new">新建学习项目</button>
    </section>
    ${counts(S.home)}
    ${openSessionPanel(S.home?.open_sessions || [])}
    <div class="card lw-create ${S.showCreate ? '' : 'hidden'}">
      <div class="lw-card-title"><h3>定义学习项目</h3><button class="btn small" data-lw-action="new">收起</button></div>
      <form data-lw-form="create">
        <label>项目标题<input name="title" maxlength="240" required placeholder="例如：理解 Transformer 注意力机制"></label>
        <label>学习目标<textarea name="objective" required placeholder="完成后实际能解释、判断或做出什么"></textarea></label>
        <label>为什么重要<textarea name="motivation" placeholder="与长期研究、课程或项目的关系"></textarea></label>
        <label>资源引用（每行一个）<textarea name="resource_refs" placeholder="课程、论文或本地资料引用"></textarea></label>
        <label>初始状态<select name="status"><option value="ACTIVE">ACTIVE</option><option value="PAUSED">PAUSED</option></select></label>
        <p class="lw-status" data-lw-status></p>
        <button class="btn primary" type="submit">创建并打开</button>
      </form>
    </div>
    <div class="lw-section-title">
      <div><div class="lw-kicker">CURRENT PROJECTS</div><h3>最近更新</h3></div>
      <span class="lw-muted">${esc(S.home?.counts?.projects || 0)} 个项目</span>
    </div>
    ${projects.length ? `<div class="lw-project-grid">${projects.map((project) => `
      <article class="card lw-project">
        <div class="lw-card-title">
          <div><span class="pill ${esc(project.status)}">${esc(project.status)}</span><h3>${esc(project.title)}</h3></div>
          <span class="lw-muted">${esc(dateText(project.updated_at))}</span>
        </div>
        <p>${esc(project.objective)}</p>
        <div class="lw-mini">
          <span>当前单元 <b>${esc(project.current_unit?.title || '尚未建立路径')}</b></span>
          <span>活动状态 <b>${esc(labelWorkflow(project.state_summary?.activity_state || 'NOT_STARTED'))}</b></span>
          <span>掌握状态 <b>${esc(statusLabel(project.state_summary?.mastery_state || 'UNKNOWN'))}</b></span>
          <span>Evidence <b>${esc(project.progress?.evidence_units || 0)} / ${esc(project.progress?.total_units || 0)}</b></span>
          <span>实际计时 <b>${esc(project.state_summary?.actual_time_minutes || 0)} 分钟</b></span>
        </div>
        <div class="lw-progress-basis">
          <b>${esc(project.progress?.label || '有 Evidence 的 Unit 覆盖率')}</b>
          <span>${esc(project.progress?.coverage_numerator || 0)} / ${esc(project.progress?.coverage_denominator || 0)} · ${esc(project.progress?.explanation || '不是掌握度百分比。')}</span>
        </div>
        <div class="lw-next"><b>${esc(project.next_action?.label || '打开项目继续学习')}</b><small>${esc(basisLabel(project.next_action?.evidence_basis))} · ${esc(project.next_action?.reason || '')}</small></div>
        <div class="lw-actions">
          <button class="btn small" data-lw-action="open" data-project="${esc(project.id)}">打开项目</button>
          ${nextButton(project)}
        </div>
      </article>`).join('')}</div>` : `
      <div class="empty lw-empty">
        <h3>还没有学习项目</h3>
        <p>空状态不是进度。先建立一个可以真实完成的项目。</p>
        <button class="btn primary" data-lw-action="new">建立第一个项目</button>
      </div>`}`;
}

function unitFields(project, unit = null) {
  const eligible = (project.units || []).filter((candidate) => candidate.id !== unit?.id);
  const selected = new Set(unit?.prerequisite_unit_refs || []);
  return `
    <div class="lw-form-grid">
      <label>单元标题<input name="title" maxlength="240" required value="${esc(unit?.title || '')}"></label>
      <label class="wide">单元目标<textarea name="objective" required>${esc(unit?.objective || '')}</textarea></label>
      <label>材料引用（每行一个）<textarea name="materials">${esc((unit?.materials || []).join('\n'))}</textarea></label>
      <label>练习 / 输出<textarea name="practice">${esc(unit?.practice || '')}</textarea></label>
      <label class="wide">完成证据标准（每行一个）<textarea name="success_criteria">${esc((unit?.success_criteria || []).join('\n'))}</textarea></label>
      <div class="wide"><span class="lw-label">前置单元</span><div class="lw-checks">${eligible.length
        ? eligible.map((candidate) => `<label class="lw-check"><input type="checkbox" name="prerequisite" value="${esc(candidate.id)}" ${selected.has(candidate.id) ? 'checked' : ''}><span>${esc(candidate.title)}</span></label>`).join('')
        : '<span class="lw-muted">没有其他可选单元</span>'}</div></div>
    </div>
    <p class="lw-status" data-lw-status></p>
    <button class="btn primary" type="submit">${unit ? '保存单元' : '添加单元'}</button>`;
}

function evidenceCard(item, units) {
  const unit = units.find((row) => row.id === item.unit_id);
  return `
    <article class="lw-evidence">
      <div class="lw-card-title"><div><b>${esc(unit?.title || item.unit_id)}</b><div class="lw-muted">${esc(dateText(item.created_at))}</div></div><span class="pill">${esc(item.self_assessment)}</span></div>
      ${item.raw_answer ? `<h4>原始回答</h4><div class="lp-markdown lr-compact">${renderLearningMarkdown(item.raw_answer)}</div>` : ''}
      ${item.notes ? `<h4>学习笔记</h4><div class="lp-markdown lr-compact">${renderLearningMarkdown(item.notes)}</div>` : ''}
      <div class="lw-evidence-basis"><span>${esc(basisLabel(item.basis || 'USER_REPORTED'))}</span><small>${esc(item.status)} · mastery effect ${esc(item.mastery_effect)} · 原始回答不等于独立 VERIFIED</small></div>
    </article>`;
}

function feedbackLabel(value) {
  return {
    WAITING: '等待 Agent',
    PENDING: '等待 Agent',
    RECEIVED: '已收到回答',
    COMPLETED: '反馈已完成',
    FAILED: '生成失败，可重试',
    UNAVAILABLE: 'Agent 暂不可用',
  }[value] || '暂无反馈';
}

function renderAssistantReading() {
  const status = S.assistantStatus;
  if (!status && !S.assistantAnswer && !S.assistantError) return '';
  const role = S.lastAssistantRole === 'examiner' ? 'EXAMINER' : 'TUTOR';
  const waiting = status === 'WAITING';
  return `
    <section class="lp-assistant-reading" aria-live="polite">
      <header>
        <div>
          <span class="lp-eyebrow">${esc(role)} · MAIN READING</span>
          <h2>${esc(role === 'EXAMINER' ? '独立检查与反馈' : 'Tutor 回答')}</h2>
        </div>
        <span class="lp-response-state ${waiting ? 'waiting' : S.assistantAnswer ? 'ready' : 'failed'}">${esc(feedbackLabel(status))}</span>
      </header>
      ${waiting ? '<div class="lp-response-wait"><span></span><b>正在等待 Agent 返回完整回答…</b><small>已保存的答案与任务状态可以恢复；失败后不会重复创建 Evidence。</small></div>' : ''}
      ${S.assistantAnswer ? `<div class="lp-markdown lp-response-markdown">${renderLearningMarkdown(S.assistantAnswer)}</div>` : ''}
      ${S.assistantError ? `<div class="lp-response-error"><b>${esc(feedbackLabel(status))}</b><p>${esc(S.assistantError)}</p><button class="lp-btn quiet" data-lw-action="assistant-retry">重试本次请求</button></div>` : ''}
      ${role === 'EXAMINER' && S.assessmentVersionCount ? `<footer class="lp-response-version">反馈版本 v${esc(S.assessmentVersionCount)} · rubric ${esc(S.assessmentRubricVersion || '未记录')} · evaluator ${esc(S.assessmentEvaluatorVersion || '未记录')}</footer>` : ''}
      ${S.assistantAnswer ? `<div class="lp-response-actions">
        ${role === 'TUTOR' ? `
          <button class="lp-btn quiet" data-lw-action="add-to-handbook" ${(S.project?.handbooks || []).length && S.lastInteractionId ? '' : 'disabled'}>加入讲义</button>
          <button class="lp-btn quiet" data-lw-action="response-to-note">记录为学习笔记</button>
          <button class="lp-btn quiet" data-lw-action="ask-examiner">检查我是否理解</button>
        ` : ''}
        ${role === 'EXAMINER' && S.examinerQuestion && !S.assessmentOperationId ? '<span class="lp-muted">请在右下同一个输入框中提交你的独立答案。</span>' : ''}
      </div>` : ''}
    </section>`;
}

function renderAdaptation() {
  const item = S.adaptation;
  if (!item || !item.kind) return '';
  const decided = item.decision === 'ACCEPTED' || item.decision === 'REJECTED';
  return `
    <section class="lp-adaptation ${item.decision === 'ACCEPTED' ? 'accepted' : ''}">
      <div class="lp-adaptation-head">
        <div><span class="lp-eyebrow">ADAPTIVE NEXT ACTION</span><h3>${esc(item.proposed_action)}</h3></div>
        <span class="lp-status ${decided ? 'active' : 'planned'}">${esc(item.decision || 'PROPOSED')}</span>
      </div>
      <p>${esc(item.detected_issue_or_capability)}</p>
      <details><summary>为什么这样建议</summary>
        <div class="lp-adaptation-details">
          <div><b>依据</b><span>${esc(item.rationale)}</span></div>
          <div><b>预期效果</b><span>${esc(item.expected_effect)}</span></div>
          <div><b>触发证据</b><span>${esc((item.triggering_evidence_refs || []).join(' · ') || '尚无 Evidence，按 UNKNOWN 处理')}</span></div>
          <div><b>审批</b><span>需要你明确接受；不会自动改日历或静默重排课程</span></div>
        </div>
      </details>
      ${decided ? '' : `<div class="lp-preview-actions"><button class="lp-btn quiet" data-lw-action="adaptation-decision" data-decision="REJECTED">暂不采纳</button><button class="lp-btn primary" data-lw-action="adaptation-decision" data-decision="ACCEPTED">接受建议</button></div>`}
    </section>`;
}

function unitCards(project, locked, paused) {
  const units = project.units || [];
  const prerequisites = new Map(units.map((unit) => [unit.id, unit.title]));
  if (!units.length) {
    return '<div class="empty lw-empty"><h3>路径还没有单元</h3><p>先定义一个可以真实完成的具体单元。</p></div>';
  }
  return `<div class="lw-units">${units.map((unit, index) => `
    <article class="card lw-unit">
      <div class="lw-unit-n">${String(index + 1).padStart(2, '0')}</div>
      <div>
          <div class="lw-card-title"><div><span class="pill ${esc(unit.status)}">${esc(statusLabel(unit.status))}</span><h3>${esc(unit.title)}</h3></div><span class="lw-muted">${esc(labelWorkflow(unit.activity_state || unit.workflow_state))} · ${esc(statusLabel(unit.mastery_state || unit.mastery))} · ${esc(basisLabel(unit.mastery_basis))}</span></div>
        <p>${esc(unit.objective)}</p>
        <div class="lw-meta">${(unit.prerequisite_unit_refs || []).length ? `<span>前置：${unit.prerequisite_unit_refs.map((id) => esc(prerequisites.get(id) || '未知单元')).join(' / ')}</span>` : '<span>前置：无</span>'}<span>${esc(unit.evidence_count || 0)} 条 Evidence</span><span>完成建议：${esc(unit.completion_proposal || 'UNKNOWN')}</span></div>
        <details class="lw-details"><summary>为什么是 ${esc(statusLabel(unit.mastery_state || unit.mastery))}</summary>
          <div class="lp-state-evidence">
            <p>${esc(unit.mastery_uncertainty || '尚无掌握依据。')}</p>
            <div class="lp-condition-list">${(unit.completion_conditions || []).map((item) => `<div data-satisfied="${item.satisfied}"><span>${item.satisfied ? '✓' : '○'}</span><div><b>${esc(item.label)}</b><small>${esc(basisLabel(item.basis))}</small></div></div>`).join('')}</div>
            ${(unit.evidence || []).length ? `<div class="lw-evidence-list">${unit.evidence.map((item) => evidenceCard(item, units)).join('')}</div>` : '<div class="lp-empty compact">没有 Evidence；活动时间不足以证明掌握。</div>'}
          </div>
        </details>
        <details class="lw-details"><summary>材料、练习与完成标准</summary><div class="lw-three"><div><b>材料</b>${list(unit.materials)}</div><div><b>练习</b><p>${esc(unit.practice || '未填写')}</p></div><div><b>Evidence 标准</b>${list(unit.success_criteria)}</div></div></details>
        ${locked ? '' : `
          <details class="lw-details"><summary>编辑单元</summary><form data-lw-form="edit-unit" data-unit="${esc(unit.id)}">${unitFields(project, unit)}</form></details>
          <div class="lw-actions">
            <button class="btn small" data-lw-action="move" data-unit="${esc(unit.id)}" data-dir="up" ${index === 0 ? 'disabled' : ''}>上移</button>
            <button class="btn small" data-lw-action="move" data-unit="${esc(unit.id)}" data-dir="down" ${index === units.length - 1 ? 'disabled' : ''}>下移</button>
            ${paused ? '<span class="lw-muted">继续项目后可学习</span>' : `<button class="btn small primary" data-lw-action="start" data-unit="${esc(unit.id)}">${unit.status === 'PLANNED' ? '开始学习' : '继续学习'}</button>`}
          </div>`}
      </div>
    </article>`).join('')}</div>`;
}

function renderProject() {
  const project = S.project;
  const units = project.units || [];
  const offering = project.portfolio_context?.course_offering || null;
  const domain = project.portfolio_context?.learning_domain || null;
  const preparationPack = (project.preparation_packs || [])[0] || null;
  const lifecycle = offering?.status || project.status;
  const locked = lifecycle === 'COMPLETED' || lifecycle === 'ARCHIVED'
    || project.status === 'COMPLETED';
  const paused = project.status === 'PAUSED';
  const tab = S.projectTab || 'overview';
  const materials = [...new Set([
    ...(project.resource_refs || []),
    ...units.flatMap((unit) => unit.materials || []),
  ])];
  const tabs = [
    ['overview', '概览'],
    ['plan', '学习计划'],
    ['materials', '课程资料'],
    ['handbook', '讲义'],
    ['assessment', '作业与评估'],
    ['history', '学习历史'],
  ];
  if (preparationPack) tabs.splice(4, 0, ['toefl', 'TOEFL 备考']);
  const projectAction = locked
    ? '<span class="lw-muted">只读历史记录</span>'
    : project.status === 'ACTIVE'
      ? '<button class="btn small primary" data-lw-action="quick-capture">快速记录</button><button class="btn small" data-lw-action="status" data-status="PAUSED">暂停项目</button>'
      : `<button class="btn small primary" data-lw-action="quick-capture">快速记录</button><button class="btn small" data-lw-action="status" data-status="ACTIVE">${project.status === 'COMPLETED' ? '重新打开' : '继续项目'}</button>`;
  let body = '';
  if (tab === 'overview') {
    const summary = project.state_summary || {};
    const currentUnit = project.current_unit || {};
    body = `
      <section class="lp-action-card">
        <div class="lp-action-icon">▶</div>
        <div><span>${lifecycle === 'ARCHIVED' ? '历史课程' : '唯一下一步'}</span><b>${esc(lifecycle === 'ARCHIVED' ? '课程已归档，资料与证据保持只读可查' : (project.next_action?.label || '打开学习计划'))}</b><small>${esc(project.next_action?.reason || '')}</small></div>
        ${project.current_unit && !locked ? `<button class="lp-btn primary" data-lw-action="start" data-unit="${esc(project.current_unit.id)}">开始学习</button>` : ''}
      </section>
      <div class="lp-assessment-grid">
        <section class="lp-panel"><h2>学习目标</h2><p class="lp-muted">${esc(project.objective)}</p><h3>为什么现在学</h3><p class="lp-muted">${esc(project.motivation || '尚未记录理由')}</p>
          <div class="lp-state-layers">
            <div><span>活动状态</span><b>${esc(labelWorkflow(summary.activity_state || 'NOT_STARTED'))}</b><small>你做了什么</small></div>
            <div><span>掌握状态</span><b>${esc(statusLabel(summary.mastery_state || 'UNKNOWN'))}</b><small>${esc(basisLabel(summary.mastery_basis))}</small></div>
            <div><span>Evidence</span><b>${esc(summary.evidence_count || 0)} 条</b><small>回答、笔记或评估输出</small></div>
            <div><span>实际计时</span><b>${esc(summary.actual_time_minutes || 0)} 分钟</b><small>只证明投入，不证明掌握</small></div>
          </div>
        </section>
        <aside class="lp-panel"><h2>为什么这样显示</h2>
          <div class="lp-detail-list">
            <div><span>最近真实活动</span><b>${esc(summary.last_meaningful_activity?.summary || '尚无')}</b></div>
            <div><span>最近评估</span><b>${esc(summary.latest_assessment?.summary || '尚无独立评估')}</b></div>
            <div><span>已展示的知识</span><b>${esc((summary.demonstrated_topics || []).join(' · ') || 'UNKNOWN')}</b></div>
            <div><span>尚未测试</span><b>${esc((summary.unknown_topics || []).slice(0, 4).join(' · ') || '无记录')}</b></div>
            <div><span>需要复习</span><b>${esc((summary.needs_review_topics || []).join(' · ') || '无')}</b></div>
          </div>
          <div class="lp-progress-basis">
            <b>${esc(project.progress?.label || 'Evidence 覆盖率')}</b>
            <span>${esc(project.progress?.coverage_numerator || 0)} / ${esc(project.progress?.coverage_denominator || 0)} Units</span>
            <small>${esc(project.progress?.explanation || '不是掌握度百分比。')}</small>
          </div>
        </aside>
      </div>
      ${currentUnit.id ? `<section class="lp-panel lp-completion-panel">
        <div class="lp-section-head"><div><h3>当前 Unit 完成条件</h3><span>${esc(currentUnit.title)} · ${esc(currentUnit.completion_proposal || 'UNKNOWN')}</span></div></div>
        <div class="lp-condition-list">${(currentUnit.completion_conditions || []).map((item) => `<div data-satisfied="${item.satisfied}"><span>${item.satisfied ? '✓' : '○'}</span><div><b>${esc(item.label)}</b><small>${esc(basisLabel(item.basis))}</small></div></div>`).join('')}</div>
        <p class="lp-muted">Unit 完成不等于 VERIFIED/RETAINED；掌握依据：${esc(basisLabel(currentUnit.mastery_basis))}。${esc(currentUnit.mastery_uncertainty || '')}</p>
      </section>` : ''}
      <details class="card lw-details"><summary>编辑项目定义</summary><form data-lw-form="edit-project">
        <label>标题<input name="title" required value="${esc(project.title)}"></label>
        <label>学习目标<textarea name="objective" required>${esc(project.objective)}</textarea></label>
        <label>为什么重要<textarea name="motivation">${esc(project.motivation || '')}</textarea></label>
        <label>资源引用（每行一个）<textarea name="resource_refs">${esc((project.resource_refs || []).join('\n'))}</textarea></label>
        <p class="lw-status" data-lw-status></p><button class="btn primary" type="submit">保存</button>
      </form></details>`;
  } else if (tab === 'plan') {
    body = `
      <div class="lw-section-title"><div><h2>学习计划</h2><span class="lw-muted">${units.length} 个单元</span></div>${locked ? '' : '<button class="btn primary" data-lw-action="toggle-add">添加学习单元</button>'}</div>
      ${unitCards(project, locked, paused)}
      ${locked ? '' : `<details class="card lw-details" id="lw-add-unit"><summary>添加学习单元</summary><form data-lw-form="add-unit">${unitFields(project)}</form></details>`}`;
  } else if (tab === 'materials') {
    body = `<section class="lp-panel"><h2>课程资料</h2><p class="lp-muted">资料引用来自 University OS 学习单元；原始文件仍由 Cairn 和文件系统管理。共 ${esc(materials.length)} 份，页面只列前 20 份稳定引用。</p>${list(materials.slice(0, 20), '尚未关联课程资料')}</section>`;
  } else if (tab === 'handbook') {
    const selected = (project.handbooks || []).find((row) => row.id === S.selectedHandbookId)
      || (project.handbooks || [])[0];
    const publication = selected ? S.handbookPublications[selected.id] : null;
    body = (project.handbooks || []).length
      ? `<div class="lp-handbook-grid">${project.handbooks.map((handbook) => `<button class="lp-handbook-card ${handbook.id === selected.id ? 'selected' : ''}" data-lw-action="project-handbook" data-handbook="${esc(handbook.id)}"><span>HANDBOOK · v${esc(handbook.version)}</span><b>${esc(handbook.title)}</b><small>${esc(dateText(handbook.created_at))}</small></button>`).join('')}</div>
         <section class="lp-reader"><div class="lp-reader-head"><div><h2>${esc(selected.title)}</h2><span>当前版本 v${esc(selected.version)} · 外部状态 ${esc(publication?.status || 'NOT_EXPORTED')}</span></div><div class="lp-preview-actions">${publication?.latest?.external_file_exists ? `<button class="lp-btn quiet" data-lw-action="open-export-folder" data-path="${esc(publication.latest.folder)}">打开 PDF 目录</button><button class="lp-btn quiet" data-lw-action="open-export-file" data-path="${esc(publication.latest.path)}">打开最新 PDF</button>` : ''}<button class="lp-btn quiet" data-lw-action="publish-handbook" data-handbook="${esc(selected.id)}">${publication?.status === 'UPDATE_AVAILABLE' ? '更新外部 PDF' : publication?.status === 'PUBLISHED' ? '重新检查 PDF' : '发布外部 PDF'}</button><button class="lp-btn quiet" data-lw-action="print">浏览器打印</button></div></div><div class="lp-print-meta"><b>学习讲义 · 版本 v${esc(selected.version)}</b><span>${esc(project.title)}</span></div><article class="lp-markdown">${renderLearningMarkdown(selected.markdown || '')}</article></section>`
      : '<div class="lp-empty">这个项目还没有生成讲义。</div>';
  } else if (tab === 'toefl') {
    const pack = preparationPack;
    const profile = pack.profile || {};
    const coverage = pack.source_coverage || {};
    const skills = pack.skills || {};
    const sourceRows = pack.sources || [];
    const skillUnit = (skill) => units.find((unit) => unit.id === skills[skill]?.unit_id);
    body = `
      <section class="lp-toefl-hero">
        <div><span class="lp-eyebrow">TOEFL PREPARATION PACK</span><h2>${esc(pack.stage || 'SOURCE_ORIENTED_BASELINE_PENDING')}</h2><p>属于「英语与 TOEFL」长期领域，不新增第九个项目。当前资料来源 ${esc(coverage.inspected || 0)} / ${esc(coverage.total || 0)} 已检查。</p></div>
        <div class="lp-toefl-actions">
          ${pack.handbook_id ? `<button class="lp-btn primary" data-lw-action="toefl-handbook" data-handbook="${esc(pack.handbook_id)}">打开 TOEFL 讲义</button><button class="lp-btn quiet" data-lw-action="publish-handbook" data-handbook="${esc(pack.handbook_id)}">发布外部 PDF</button>` : ''}
          <button class="lp-btn quiet" data-lw-action="choose-export-dir">选择 PDF 目录</button>
        </div>
      </section>
      <div class="lp-toefl-grid">
        <section class="lp-panel">
          <h3>准备档案</h3>
          <div class="lp-detail-list">
            <div><span>考试格式</span><b>${esc(profile.exam_format || 'UNKNOWN')}</b></div>
            <div><span>计划日期</span><b>${esc(profile.intended_test_date || 'UNKNOWN')}</b></div>
            <div><span>日期状态</span><b>${esc(profile.test_date_status || 'UNKNOWN')}</b></div>
            <div><span>目标总分</span><b>${esc(profile.target_overall || 'UNKNOWN')}</b></div>
            <div><span>旧版官方成绩</span><b>${esc(profile.prior_official_score_summary || 'UNKNOWN')}</b></div>
            <div><span>报名状态</span><b>${esc(profile.registration_status || 'UNKNOWN')}</b></div>
          </div>
        </section>
        <section class="lp-panel">
          <h3>四科基线</h3>
          <div class="lp-toefl-skills">${['reading', 'listening', 'speaking', 'writing'].map((skill) => {
            const row = skills[skill] || {};
            const target = skillUnit(skill);
            return `<div><b>${esc(skill[0].toUpperCase() + skill.slice(1))}</b><span class="lp-status ${row.baseline_state === 'NOT_ASSESSED' ? 'planned' : 'active'}">${esc(row.baseline_state || 'NOT_ASSESSED')}</span><small>${esc(row.next_action || '安排一次短基线')}</small>${target ? `<button class="lp-link" data-lw-action="start" data-unit="${esc(target.id)}">打开 ${esc(target.title)}</button>` : ''}</div>`;
          }).join('')}</div>
        </section>
        <section class="lp-panel">
          <h3>下一步</h3>
          <p class="lp-toefl-next">${esc(pack.plan?.next_action || '先完成一次分科短基线。')}</p>
          <div class="lp-review-meta"><span>题库记录：${esc(pack.question_bank?.records?.length || 0)}</span><span>葡萄 2026 后记录：${esc(pack.question_bank?.post_2026_grape_records || 0)}</span></div>
          <div class="lp-warning">没有可验证的葡萄后改革题目时，不生成“真题趋势”。当前限制：${esc(pack.question_bank?.limitation || 'UNKNOWN')}</div>
        </section>
      </div>
      <section class="lp-panel">
        <div class="lp-section-head"><div><h3>来源与覆盖</h3><span>官方 ETS ${esc(coverage.official_ets || 0)} · 公共教育 ${esc(coverage.public_educational || 0)} · 已检查 ${esc(coverage.inspected || 0)}</span></div></div>
        <div class="lp-source-list">${sourceRows.map((row) => `<div><span class="lp-dot ${row.inspection_state === 'INSPECTED' ? '' : 'urgent'}"></span><div><b>${esc(row.title)}</b><small>${esc(row.authority)} · ${esc(row.resource_type)} · ${esc(row.inspection_state)}</small></div></div>`).join('') || '<div class="lp-empty compact">尚无可显示来源。</div>'}</div>
      </section>`;
  } else if (tab === 'assessment') {
    body = `<section class="lp-panel"><h2>作业与评估</h2><p class="lp-muted">这里只显示真实保存的 Evidence；自评不会自动变成掌握。</p>
      <div class="lw-evidence-list">${(project.evidence || []).length ? project.evidence.map((item) => evidenceCard(item, units)).join('') : '<div class="empty">还没有 Evidence。开始一个单元并记录真实回答或笔记。</div>'}</div></section>`;
  } else {
    body = `<section class="lp-panel"><h2>学习历史</h2>
      <div class="lp-activity"><div><span class="lp-dot"></span><div><b>项目建立</b><small>${esc(dateText(project.created_at))}</small></div></div>
      ${(project.timeline || []).slice(0, 30).map((row) => `<div><span class="lp-dot ${row.assessment ? 'urgent' : ''}"></span><div><b>${esc(row.summary)}</b><small>${esc(basisLabel(row.basis))} · ${esc(dateText(row.at))} · ${esc(units.find((unit) => unit.id === row.unit_id)?.title || '学习单元')}</small></div></div>`).join('') || '<div class="lp-empty compact">尚无真实学习时间线。</div>'}</div>
    </section>`;
  }
  return `
    <section class="lw-head">
      <div>
        <button class="btn small" data-lw-action="home">← ${esc(S.backLabel)}</button>
        <div class="lw-kicker">${offering ? `${esc(offering.semester_label || offering.semester)} · COURSE` : domain ? 'LONG-TERM DOMAIN' : 'LEARNING PROJECT'}</div>
        <h2>${esc(project.title)}</h2>
        <p>${esc(project.objective)}</p>
      </div>
      <div class="lw-project-side card">
        <span class="pill ${esc(lifecycle)}">${esc(statusLabel(lifecycle))}</span>
        <div class="lw-mini"><span>活动 <b>${esc(labelWorkflow(project.state_summary?.activity_state || 'NOT_STARTED'))}</b></span><span>掌握 <b>${esc(statusLabel(project.state_summary?.mastery_state || 'UNKNOWN'))}</b></span><span>Evidence <b>${esc(project.state_summary?.evidence_count || 0)}</b></span></div>
        <div class="lw-actions">${projectAction}</div>
      </div>
    </section>
    ${openSessionPanel(S.home?.open_sessions || [], project.id)}
    <nav class="lp-project-tabs">${tabs.map(([id, label]) => `<button class="${tab === id ? 'active' : ''}" data-lw-action="project-tab" data-tab="${id}">${label}</button>`).join('')}</nav>
    <div class="lp-page">${body}</div>`;
}

function renderStudy() {
  const session = S.session;
  const unit = session.unit || {};
  const project = session.project || {};
  const evidence = session.evidence || [];
  const activities = session.activities || [];
  const units = project.units || [];
  const handbook = (project.handbooks || [])[0];
  const materials = [...new Set([
    ...(unit.materials || []),
    ...(project.resource_refs || []),
  ])];
  const isOpen = session.status === 'OPEN';
  const reading = S.studyShowHandbook && handbook
    ? `<div class="lp-reader"><div class="lp-reader-head"><div><span class="lp-eyebrow">STUDY HANDBOOK</span><h2>${esc(handbook.title)}</h2><span>v${esc(handbook.version)}</span></div><button class="lp-btn quiet" data-lw-action="print">打印 / 导出 PDF</button></div><div class="lp-print-meta"><b>学习讲义 · 版本 v${esc(handbook.version)}</b><span>${esc(project.title)}</span></div><article class="lp-markdown">${renderLearningMarkdown(handbook.markdown || '')}</article></div>`
    : `<article class="lp-panel lp-lesson">
        <span class="lp-eyebrow">CURRENT UNIT</span>
        <h2>${esc(unit.title)}</h2>
        <p class="lp-muted">${esc(unit.objective)}</p>
        <div class="lp-lesson-grid">
          <section><h3>关联资料</h3>${list(materials, '尚未关联资料')}</section>
          <section><h3>实践任务</h3><p>${esc(unit.practice || '尚未记录练习')}</p></section>
          <section><h3>完成证据</h3>${list(unit.success_criteria, '尚未记录标准')}</section>
        </div>
      </article>`;
  return `
    <section class="lw-head">
      <div>
        <button class="btn small" data-lw-action="back-project">← 返回项目</button>
        <div class="lw-kicker">STUDY WORKSPACE</div>
        <h2>${esc(unit.title)}</h2>
        <p>${esc(project.title)} · ${esc(statusLabel(session.status))}</p>
        ${isOpen ? `<div class="lp-active-session" data-lw-session-elapsed data-start="${esc(session.started_at)}"><span></span><b>计时中</b><strong>${esc(elapsedText(session.started_at))}</strong><small>${esc(dateText(session.started_at))}</small></div>` : `<div class="lp-session-ended">已结束 · ${session.duration_minutes == null ? '时长未记录' : `${esc(session.duration_minutes)} 分钟`}</div>`}
      </div>
      <div class="lp-study-actions">
        <button class="lp-btn quiet" data-lw-action="study-handbook" ${handbook ? '' : 'disabled'}>${S.studyShowHandbook ? '返回学习内容' : '查看完整讲义'}</button>
        <button class="lp-btn quiet" data-lw-action="quick-capture">快速记录</button>
        ${isOpen ? '<button class="lp-btn primary" data-lw-action="end-session-toggle">结束并记录</button>' : ''}
      </div>
    </section>
    <div class="lp-study-shell${S.assistantMinimized ? ' assistant-minimized' : ''}">
      <aside class="lp-study-path">
        <span class="lp-eyebrow">LEARNING PATH</span>
        <h3>${esc(project.title)}</h3>
        <div>${units.map((row, index) => `<button class="${row.id === unit.id ? 'active' : ''}" data-lw-action="study-unit" data-unit="${esc(row.id)}"><span>${String(index + 1).padStart(2, '0')}</span><b>${esc(row.title)}</b><small>${esc(statusLabel(row.status))}</small></button>`).join('')}</div>
      </aside>
      <section class="lp-study-center">
        ${reading}
        ${renderAssistantReading()}
        ${renderAdaptation()}
        ${isOpen ? `
          <form class="lp-evidence-form lp-panel" data-lw-form="evidence">
            <div class="lp-form-heading"><div><span class="lp-eyebrow">LEARNING EVIDENCE</span><h2>保存本次学习证据</h2></div><span class="lp-muted">这会结束当前计时，但不会自动完成整个单元</span></div>
            <label>原始回答 / 练习输出<textarea name="answer" placeholder="原样保存，不会自动判成 VERIFIED"></textarea></label>
            <label>学习笔记<textarea name="notes" placeholder="理解、疑问或下次继续的位置"></textarea></label>
            <div class="lw-label">本次自评</div>
            <div class="lw-checks">
              <label class="lw-check"><input type="radio" name="self_assessment" value="READ" checked><span>读过</span></label>
              <label class="lw-check"><input type="radio" name="self_assessment" value="FAMILIAR"><span>熟悉</span></label>
              <label class="lw-check"><input type="radio" name="self_assessment" value="UNDERSTOOD"><span>能解释</span></label>
            </div>
            <p class="lw-muted">VERIFIED / RETAINED 需要独立评估器；当前不会伪造。</p>
            <p class="lw-status" data-lw-status></p>
            <button class="btn primary" type="submit">保存 Evidence 并结束计时</button>
          </form>` : `
          <div class="lp-panel lp-session-summary"><h3>本次学习已结束</h3><p>结束计时不会自动完成单元。若已准备好，请使用右侧明确的“标记单元完成”。</p><button class="btn" data-lw-action="back-project">返回项目</button></div>`}
        ${evidence.length ? `<div class="lw-evidence-list">${evidence.map((item) => evidenceCard(item, [unit])).join('')}</div>` : ''}
      </section>
      <aside class="lp-tutor-panel${S.assistantMinimized ? ' minimized' : ''}" aria-label="学习助手">
        ${S.assistantMinimized ? `
        <button class="lp-tutor-expand" type="button" data-lw-action="toggle-assistant" aria-expanded="false" title="展开学习助手">
          <span>AI</span><b>学习助手</b><small>展开</small>
        </button>` : `
        <div class="lp-tutor-head">
          <span>AI</span><div><b>学习助手</b><small>回答显示在中央阅读区</small></div>
          <button class="lp-tutor-toggle" type="button" data-lw-action="toggle-assistant" aria-expanded="true" title="收起学习助手">收起 <span aria-hidden="true">›</span></button>
        </div>
        <div class="lp-tutor-content">
        <div class="lp-study-context">
          <div><span>当前目标</span><b>${esc(unit.objective)}</b></div>
          <div><span>下一步</span><b>${esc(project.next_action?.label || '保存一次真实学习证据')}</b></div>
          <div><span>Evidence</span><b>${esc(evidence.length)} 条 · ${esc(statusLabel(unit.mastery))}</b></div>
        </div>
        <form class="lp-contextual-composer" data-lw-form="contextual-composer">
          ${S.examinerQuestion ? `<div class="lp-examiner-prompt"><span>EXAMINER 等待你的答案</span><div class="lp-markdown lr-compact">${renderLearningMarkdown(S.examinerQuestion)}</div></div>` : ''}
          <label>问当前单元，或直接提交 Examiner 答案
            <textarea name="message" required placeholder="${S.examinerQuestion ? '直接输入你的独立答案；不要只复述问题。' : '问什么都可以。路由、上下文和角色由系统自动判断。'}">${esc(S.composerDraft || '')}</textarea>
          </label>
          <div class="lp-composer-footer">
            <label>角色
              <select name="mode">
                <option value="auto" ${S.composerMode === 'auto' ? 'selected' : ''}>自动</option>
                <option value="tutor" ${S.composerMode === 'tutor' ? 'selected' : ''}>Tutor</option>
                <option value="examiner" ${S.composerMode === 'examiner' ? 'selected' : ''}>Examiner</option>
                <option value="mapper" ${S.composerMode === 'mapper' ? 'selected' : ''}>Mapper</option>
              </select>
            </label>
            <button class="lp-btn primary" type="submit">${S.examinerQuestion ? '提交答案' : '发送'}</button>
          </div>
          <div class="lp-assessment-state">
            <span>${S.examinerQuestion ? '当前处于独立作答阶段' : '一句话即可，无需手写 Prompt'}${S.assessmentOperationId ? ` · 操作 ${esc(String(S.assessmentOperationId).slice(-8))}` : ''}</span>
            ${S.assessmentFeedbackStatus === 'FAILED' ? '<button class="lp-link" type="button" data-lw-action="assessment-retry">重试反馈生成</button>' : ''}
          </div>
        </form>
        ${S.endSessionOpen && isOpen ? `
          <form class="lp-end-session" data-lw-form="end-session">
            <div><b>结束并记录</b><small>结束时间与真实经过时长会持久化，但不会完成单元。</small></div>
            <textarea name="note" placeholder="可选：一句话记录刚才学了什么"></textarea>
            <div class="lw-checks">
              <label class="lw-check"><input type="radio" name="self_assessment" value="READ" checked><span>读过</span></label>
              <label class="lw-check"><input type="radio" name="self_assessment" value="FAMILIAR"><span>熟悉</span></label>
              <label class="lw-check"><input type="radio" name="self_assessment" value="UNDERSTOOD"><span>能解释</span></label>
            </div>
            <p class="lw-status" data-lw-status></p>
            <div class="lp-preview-actions"><button class="lp-btn quiet" type="button" data-lw-action="end-session-toggle">取消</button><button class="lp-btn primary" type="submit">结束计时</button></div>
          </form>` : ''}
        <div class="lp-workflow-actions">
          <button class="lp-btn quiet" data-lw-action="workflow" data-state="NEEDS_REVIEW">标记待复习</button>
          <button class="lp-btn danger" data-lw-action="workflow" data-state="COMPLETED">标记单元完成</button>
        </div>
        <details class="lp-real-agent-guide"><summary>真实 Agent 验证</summary>
          <ol><li>在下方唯一输入框输入一个真实问题。</li><li>确认页面显示“等待 Agent”，成功后阅读中央回答。</li><li>失败时检查失败原因并重试；不会自动新增 Evidence。</li><li>只有你主动提交答案或记录笔记时才保存学习证据。</li></ol>
          <small>自动测试使用隔离模型夹具；正常页面使用现有 Agent Gateway。是否产生费用取决于当前本机 provider 配置。</small>
        </details>
        ${activities.some((row) => row.activity_type === 'ASSESSMENT') ? '<span class="lw-muted">评估答案已保存；重试只重跑反馈，不新增 Evidence。</span>' : ''}
        </div>`}
      </aside>
    </div>`;
}

function draw(host) {
  clearInterval(timerHandle);
  if (S.session) host.innerHTML = renderStudy();
  else if (S.project) host.innerHTML = renderProject();
  else host.innerHTML = renderHome();
  const timer = host.querySelector('[data-lw-session-elapsed]');
  if (timer) {
    timerHandle = setInterval(() => {
      if (!timer.isConnected) {
        clearInterval(timerHandle);
        timerHandle = null;
        return;
      }
      const value = timer.querySelector('strong');
      if (value) value.textContent = elapsedText(timer.dataset.start);
    }, 1000);
  }
}

function formStatus(form, text, bad = false) {
  const node = form?.querySelector('[data-lw-status]');
  if (!node) return;
  node.textContent = text || '';
  node.classList.toggle('bad', !!bad);
}

export async function mountLearningProjects(host, ctx = {}) {
  const api = ctx.api;
  const toast = ctx.toast || (() => {});
  S.backLabel = ctx.onBack ? '返回我的课程' : '返回项目列表';
  S.assistantMinimized = readAssistantMinimized();
  const request = async (method, path, body) => {
    const response = await api(method, path, body);
    if (!response || response.ok === false) throw new Error(response?.error || '请求失败');
    return response.data;
  };
  const run = async (button, task) => {
    if (S.busy) {
      toast('上一项 Learning 操作仍在处理中', 'warn');
      return;
    }
    S.busy = true;
    host.dataset.busy = 'true';
    if (button) button.disabled = true;
    try { await task(); }
    catch (error) { toast(error.message || 'Learning 操作失败', 'red'); }
    finally {
      S.busy = false;
      delete host.dataset.busy;
      if (button?.isConnected) button.disabled = false;
    }
  };
  const loadHome = async () => {
    S.home = await request('GET', '/api/learning/home');
    S.project = null; S.session = null; S.projectId = '';
    draw(host);
  };
  const loadPublications = async (handbooks = []) => {
    const pairs = await Promise.all(
      handbooks.slice(0, 12).map(async (handbook) => [
        handbook.id,
        await request(
          'GET',
          `/api/learning/handbooks/${encodeURIComponent(handbook.id)}/publication`,
        ).catch(() => null),
      ]),
    );
    S.handbookPublications = Object.fromEntries(pairs);
  };
  const loadProject = async (id) => {
    S.project = await request('GET', `/api/learning/projects/${encodeURIComponent(id)}`);
    S.projectId = id;
    S.session = null;
    S.projectTab = 'overview';
    S.selectedHandbookId = S.project.handbooks?.[0]?.id || '';
    S.assistantAnswer = '';
    S.assistantError = '';
    S.assistantStatus = '';
    S.lastTutorMessage = '';
    S.endSessionOpen = false;
    S.assessmentOperationId = '';
    S.assessmentAnswer = '';
    S.assessmentFeedbackStatus = '';
    S.assessmentRubricVersion = '';
    S.assessmentEvaluatorVersion = '';
    S.assessmentVersionCount = 0;
    S.examinerQuestion = '';
    S.examinerQuestionInteractionId = '';
    S.lastInteractionId = '';
    S.composerMode = 'auto';
    S.composerDraft = '';
    S.adaptation = null;
    S.handbookPublications = {};
    await loadPublications(S.project.handbooks || []);
    window.__cairnLearningCurrentContext = { projectId: id, unitId: '' };
    draw(host);
  };
  const loadSession = async (id, options = {}) => {
    const previousAnswer = options.preserveAssistant ? S.assistantAnswer : '';
    const previousError = options.preserveAssistant ? S.assistantError : '';
    const previousRole = options.preserveAssistant ? S.lastAssistantRole : '';
    const previousStatus = options.preserveAssistant ? S.assistantStatus : '';
    const session = await request('GET', `/api/learning/sessions/${encodeURIComponent(id)}`);
    const project = await request('GET', `/api/learning/projects/${encodeURIComponent(session.project.id)}`);
    const adaptation = await request(
      'GET',
      `/api/learning/units/${encodeURIComponent(session.unit.id)}/adaptation`,
    ).catch(() => null);
    session.project = project;
    await loadPublications(project.handbooks || []);
    const assessments = (session.activities || [])
      .filter((row) => row.activity_type === 'ASSESSMENT');
    const latestAssessment = assessments[assessments.length - 1] || null;
    S.session = session;
    S.project = project;
    S.projectId = project.id;
    S.studyShowHandbook = false;
    S.assistantAnswer = previousAnswer;
    S.assistantError = previousError;
    S.lastAssistantRole = previousRole;
    S.assistantStatus = previousStatus;
    if (latestAssessment) {
      S.assessmentOperationId = latestAssessment.source_context?.assessment_operation_id || '';
      S.assessmentAnswer = latestAssessment.original_text || '';
      S.examinerQuestion = latestAssessment.assessment_question || '';
      S.lastInteractionId = latestAssessment.assessment_interaction_id || '';
      S.assessmentFeedbackStatus = latestAssessment.feedback_status || '';
      S.assessmentRubricVersion = latestAssessment.assessment_rubric_version || '';
      S.assessmentEvaluatorVersion = latestAssessment.assessment_evaluator_version || '';
      S.assessmentVersionCount = (latestAssessment.feedback_versions || []).length;
      if (!options.preserveAssistant && !S.assistantAnswer) {
        S.assistantAnswer = latestAssessment.current_feedback || '';
        S.assistantError = latestAssessment.feedback_error || '';
        S.lastAssistantRole = 'examiner';
        S.assistantStatus = latestAssessment.feedback_status || '';
      }
    } else if (!options.preserveAssistant) {
      S.assessmentOperationId = '';
      S.assessmentAnswer = '';
      S.assessmentFeedbackStatus = '';
      S.assessmentRubricVersion = '';
      S.assessmentEvaluatorVersion = '';
      S.assessmentVersionCount = 0;
    }
    S.adaptation = adaptation;
    S.endSessionOpen = false;
    window.__cairnLearningCurrentContext = { projectId: project.id, unitId: session.unit.id };
    draw(host);
  };

  const executeAssistant = async (message, requestedMode = 'auto') => {
    S.lastTutorMessage = message;
    S.assistantAnswer = '';
    S.assistantError = '';
    S.assistantStatus = 'WAITING';
    draw(host);
    try {
      const correction = requestedMode === 'examiner'
        ? { task_type: 'ASSESS_MASTERY' }
        : requestedMode === 'mapper'
          ? { task_type: 'BUILD_LEARNING_PATH' }
          : requestedMode === 'tutor'
            ? { selected_agent_role: 'tutor' }
            : {};
      const interaction = await request('POST', '/api/learning/compiler/compile', {
        message,
        project_id: S.projectId,
        unit_id: S.session.unit.id,
        correction,
      });
      const role = interaction.task_spec?.selected_agent_role || 'tutor';
      S.lastAssistantRole = role.includes('examiner')
        ? 'examiner'
        : role.includes('mapper') ? 'mapper' : 'tutor';
      S.lastInteractionId = interaction.id;
      const completed = await request(
        'POST',
        `/api/learning/compiler/interactions/${encodeURIComponent(interaction.id)}/execute`,
        {},
      );
      S.assistantAnswer = completed.result?.answer || '';
      S.assistantStatus = S.assistantAnswer ? 'COMPLETED' : (
        completed.result?.status === 'unavailable' ? 'UNAVAILABLE' : 'FAILED'
      );
      S.assistantError = S.assistantAnswer
        ? ''
        : (completed.result?.error || 'Runtime 未返回可用回答');
      if (S.assistantAnswer && S.lastAssistantRole === 'examiner') {
        S.examinerQuestion = S.assistantAnswer;
        S.examinerQuestionInteractionId = interaction.id;
        S.assessmentOperationId = '';
        S.assessmentAnswer = '';
        S.assessmentFeedbackStatus = '';
        S.assessmentVersionCount = 0;
      }
      draw(host);
      toast(S.assistantAnswer ? '学习助手已返回' : '学习助手未完成，已保留失败状态',
        S.assistantAnswer ? 'green' : 'red');
    } catch (error) {
      S.assistantStatus = 'FAILED';
      S.assistantError = error.message || 'Agent 请求失败';
      draw(host);
      throw error;
    }
  };

  const executeAssessment = async (answer, force = false) => {
    const value = String(answer || '').trim();
    if (!value) throw new Error('请先填写要提交的答案');
    if (!S.assessmentOperationId) S.assessmentOperationId = newAssessmentOperationId();
    S.assessmentAnswer = value;
    S.assessmentFeedbackStatus = 'PENDING';
    S.assistantAnswer = '';
    S.assistantError = '';
    S.assistantStatus = 'WAITING';
    S.lastAssistantRole = 'examiner';
    draw(host);
    try {
      const assessment = await request('POST', '/api/learning/assessments', {
        session_id: S.session.id,
        answer: value,
        assessment_operation_id: S.assessmentOperationId,
        assessment_question: S.examinerQuestion || '',
        message: [
          '请独立评估以下学习单元答案。',
          S.examinerQuestion ? `Examiner 问题：\n${S.examinerQuestion}` : '',
          `学习者原始答案：\n${value}`,
        ].filter(Boolean).join('\n\n'),
        proposed_next_action: '根据 Examiner 反馈修正薄弱点，然后再独立重测。',
      });
      const completed = await request(
        'POST',
        `/api/learning/assessments/${encodeURIComponent(assessment.id)}/execute`,
        { force },
      );
      S.assessmentFeedbackStatus = completed.feedback_status || 'FAILED';
      S.assistantAnswer = completed.current_feedback || '';
      S.assistantError = completed.feedback_error || '';
      S.assistantStatus = completed.feedback_status || 'FAILED';
      S.assessmentRubricVersion = completed.assessment_rubric_version || '';
      S.assessmentEvaluatorVersion = completed.assessment_evaluator_version || '';
      S.assessmentVersionCount = (completed.feedback_versions || []).length;
      await loadSession(S.session.id, { preserveAssistant: true });
      toast(
        completed.feedback_status === 'COMPLETED'
          ? '答案已保存，Examiner 反馈已写入主阅读区'
          : '答案已保存；反馈失败可重试且不会新增 Evidence',
        completed.feedback_status === 'COMPLETED' ? 'green' : 'red',
      );
    } catch (error) {
      S.assessmentFeedbackStatus = 'FAILED';
      S.assistantStatus = 'FAILED';
      S.assistantError = error.message || 'Examiner 请求失败';
      draw(host);
      throw error;
    }
  };

  host.onclick = async (event) => {
    const button = event.target.closest('[data-lw-action]');
    if (!button) return;
    const action = button.dataset.lwAction;
    if (action === 'new') {
      S.showCreate = !S.showCreate;
      draw(host);
      if (S.showCreate) host.querySelector('input[name="title"]')?.focus();
      return;
    }
    if (action === 'home') {
      if (typeof ctx.onBack === 'function') {
        ctx.onBack();
        return;
      }
      return run(button, loadHome);
    }
    if (action === 'project-tab') {
      S.projectTab = button.dataset.tab || 'overview';
      draw(host);
      return;
    }
    if (action === 'quick-capture') {
      ctx.openQuickCapture?.({
        projectId: S.projectId,
        unitId: S.session?.unit?.id || '',
        surface: S.session ? 'study' : 'course',
      });
      return;
    }
    if (action === 'end-session-toggle') {
      S.endSessionOpen = !S.endSessionOpen;
      draw(host);
      return;
    }
    if (action === 'toggle-assistant') {
      S.assistantMinimized = !S.assistantMinimized;
      saveAssistantMinimized(S.assistantMinimized);
      draw(host);
      requestAnimationFrame(() => {
        host.querySelector(S.assistantMinimized ? '.lp-tutor-expand' : '.lp-tutor-toggle')?.focus();
      });
      return;
    }
    if (action === 'assistant-retry') {
      return run(button, () => executeAssistant(
        S.lastTutorMessage || '请解释当前学习单元的核心概念，并给出例子和下一步。',
        S.lastAssistantRole || 'auto',
      ));
    }
    if (action === 'assessment-retry') {
      return run(button, () => executeAssessment(S.assessmentAnswer, true));
    }
    if (action === 'add-to-handbook') {
      return run(button, async () => {
        const handbook = S.project?.handbooks?.find((row) => row.id === S.selectedHandbookId)
          || S.project?.handbooks?.[0];
        if (!handbook || !S.lastInteractionId) throw new Error('当前讲义或 Tutor 回答不可用');
        await request(
          'POST',
          `/api/learning/handbooks/${encodeURIComponent(handbook.id)}/add-tutor`,
          {
            interaction_id: S.lastInteractionId,
            section_title: S.session?.unit?.title || '',
          },
        );
        await loadSession(S.session.id, { preserveAssistant: true });
        toast('Tutor 解释已加入新讲义版本；旧版本保留', 'green');
      });
    }
    if (action === 'response-to-note') {
      ctx.openQuickCapture?.({
        projectId: S.projectId,
        unitId: S.session?.unit?.id || '',
        surface: 'study',
        initialText: `学习笔记：${String(S.assistantAnswer || '').slice(0, 1200)}`,
      });
      return;
    }
    if (action === 'ask-examiner') {
      S.examinerQuestion = '';
      S.examinerQuestionInteractionId = '';
      S.assessmentOperationId = '';
      S.composerMode = 'examiner';
      S.composerDraft = '请基于当前单元目标和刚才的解释，独立出一道检查题。先不要给答案。';
      draw(host);
      requestAnimationFrame(() => host.querySelector('textarea[name="message"]')?.focus());
      return;
    }
    if (action === 'adaptation-decision') {
      return run(button, async () => {
        if (!S.adaptation) return;
        S.adaptation = await request(
          'POST',
          `/api/learning/units/${encodeURIComponent(S.session.unit.id)}/adaptation/decide`,
          {
            proposal: S.adaptation,
            decision: button.dataset.decision,
          },
        );
        draw(host);
        toast(
          button.dataset.decision === 'ACCEPTED'
            ? '建议已接受；没有自动修改日历或学习历史'
            : '建议已暂不采纳；依据与历史仍保留',
          'green',
        );
      });
    }
    if (action === 'workflow') {
      return run(button, async () => {
        const unitId = S.session?.unit?.id || S.project?.current_unit?.id;
        if (!unitId) return;
        await request('POST', `/api/learning/units/${encodeURIComponent(unitId)}/workflow`, {
          workflow_state: button.dataset.state,
        });
        if (S.session) await loadSession(S.session.id, { preserveAssistant: true });
        else await loadProject(S.projectId);
        toast(
          button.dataset.state === 'COMPLETED'
            ? '你已明确标记单元完成；掌握度仍不会被自动升级'
            : '学习状态已更新',
          'green',
        );
      });
    }
    if (action === 'toefl-handbook') {
      S.selectedHandbookId = button.dataset.handbook || '';
      S.projectTab = 'handbook';
      draw(host);
      return;
    }
    if (action === 'publish-handbook') {
      return run(button, async () => {
        const result = await request(
          'POST',
          `/api/learning/handbooks/${encodeURIComponent(button.dataset.handbook)}/publish`,
          {},
        );
        if (result.publication) {
          S.handbookPublications = {
            ...S.handbookPublications,
            [button.dataset.handbook]: {
              status: 'PUBLISHED',
              latest: result.publication,
            },
          };
          draw(host);
        }
        toast(`PDF 已发布：${result.pdf?.path || '外部目录'}`, 'green');
      });
    }
    if (action === 'open-export-folder' || action === 'open-export-file') {
      return run(button, async () => {
        await request('POST', '/api/learning/exports/open', {
          path: button.dataset.path || '',
        });
      });
    }
    if (action === 'choose-export-dir') {
      return run(button, async () => {
        const picked = await ctx.api('POST', '/api/localdirs/pick', {
          key: 'learning_exports',
          title: '选择 Learning PDF 发布目录',
        });
        if (picked?.cancelled) return;
        if (!picked?.ok || !picked?.pending_ref) {
          throw new Error(picked?.error || '没有选择目录');
        }
        const saved = await ctx.api('POST', '/api/localdirs', {
          key: 'learning_exports',
          pending_ref: picked.pending_ref,
        });
        if (!saved || saved.ok === false) throw new Error(saved?.error || '目录保存失败');
        toast('Learning PDF 发布目录已保存', 'green');
      });
    }
    if (action === 'project-handbook') {
      S.selectedHandbookId = button.dataset.handbook || '';
      draw(host);
      return;
    }
    if (action === 'study-unit') {
      return run(button, async () => {
        const session = await request('POST',
          `/api/learning/units/${encodeURIComponent(button.dataset.unit)}/start`, {});
        await loadSession(session.id);
      });
    }
    if (action === 'study-handbook') {
      S.studyShowHandbook = !S.studyShowHandbook;
      draw(host);
      return;
    }
    if (action === 'print') {
      window.print();
      return;
    }
    if (action === 'open') return run(button, () => loadProject(button.dataset.project));
    if (action === 'study') return run(button, () => loadSession(button.dataset.session));
    if (action === 'back-project') return run(button, () => loadProject(S.projectId));
    if (action === 'toggle-add') {
      const details = host.querySelector('#lw-add-unit');
      if (details) {
        details.open = !details.open;
        if (details.open) details.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
      return;
    }
    if (action === 'start') {
      const openSessions = S.home?.open_sessions || [];
      const sameSession = openSessions.find((session) => session.unit_id === button.dataset.unit);
      if (sameSession) {
        return run(button, () => loadSession(sameSession.id));
      }
      if (openSessions.length) {
        const current = openSessions[0];
        toast(`已有未结束会话：${current.project_title} · ${current.unit_title}。请先继续或结束它。`, 'warn');
        if (S.project) draw(host);
        else await loadHome();
        host.querySelector('[data-open-session-recovery]')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
        return;
      }
      return run(button, async () => {
        const session = await request('POST',
          `/api/learning/units/${encodeURIComponent(button.dataset.unit)}/start`, {});
        await loadSession(session.id);
        toast('学习会话已开始', 'green');
      });
    }
    if (action === 'end-open-session') {
      return run(button, async () => {
        const ended = await request('POST', `/api/learning/sessions/${encodeURIComponent(button.dataset.session)}/end`, {});
        if (S.projectId) await loadProject(S.projectId);
        else await loadHome();
        toast(
          ended.ended_session?.status === 'CANCELLED'
            ? '遗留会话已标记为中断并保留历史；跨日 wall-clock 时间未计作学习时长。'
            : '旧学习会话已结束并保留历史；没有生成新的掌握状态。',
          'green',
        );
      });
    }
    if (action === 'status') {
      return run(button, async () => {
        await request('PATCH', `/api/learning/projects/${encodeURIComponent(S.projectId)}`,
          { status: button.dataset.status });
        await loadProject(S.projectId);
        toast(`项目状态已更新为 ${button.dataset.status}`, 'green');
      });
    }
    if (action === 'move') {
      return run(button, async () => {
        const ids = (S.project.units || []).map((unit) => unit.id);
        const index = ids.indexOf(button.dataset.unit);
        const target = index + (button.dataset.dir === 'up' ? -1 : 1);
        if (index < 0 || target < 0 || target >= ids.length) return;
        [ids[index], ids[target]] = [ids[target], ids[index]];
        await request('POST',
          `/api/learning/projects/${encodeURIComponent(S.projectId)}/reorder`,
          { ordered_unit_ids: ids });
        await loadProject(S.projectId);
        toast('学习路径顺序已保存', 'green');
      });
    }
  };

  if (host._lwCaptureHandler) {
    window.removeEventListener('learning:capture-saved', host._lwCaptureHandler);
  }
  host._lwCaptureHandler = async (event) => {
    if (event.detail?.project_id !== S.projectId) return;
    if (S.session) await loadSession(S.session.id, { preserveAssistant: true });
    else if (S.projectId) await loadProject(S.projectId);
  };
  window.addEventListener('learning:capture-saved', host._lwCaptureHandler);

  host.oninput = (event) => {
    if (event.target.matches('form[data-lw-form="contextual-composer"] textarea[name="message"]')) {
      S.composerDraft = event.target.value;
    }
  };

  host.onchange = (event) => {
    if (event.target.matches('form[data-lw-form="contextual-composer"] select[name="mode"]')) {
      S.composerMode = event.target.value || 'auto';
    }
  };

  host.onsubmit = async (event) => {
    const form = event.target.closest('[data-lw-form]');
    if (!form) return;
    event.preventDefault();
    const submitter = event.submitter || form.querySelector('button[type="submit"]');
    await run(submitter, async () => {
      const values = Object.fromEntries(new FormData(form).entries());
      formStatus(form, '正在保存到 University OS…');
      try {
        if (form.dataset.lwForm === 'create') {
          const project = await request('POST', '/api/learning/projects', {
            title: values.title || '',
            objective: values.objective || '',
            motivation: values.motivation || '',
            resource_refs: lines(values.resource_refs),
            status: values.status || 'ACTIVE',
          });
          S.showCreate = false;
          await loadProject(project.id);
          toast('学习项目已创建', 'green');
          return;
        }
        if (form.dataset.lwForm === 'edit-project') {
          await request('PATCH', `/api/learning/projects/${encodeURIComponent(S.projectId)}`, {
            title: values.title || '',
            objective: values.objective || '',
            motivation: values.motivation || '',
            resource_refs: lines(values.resource_refs),
          });
          await loadProject(S.projectId);
          toast('项目定义已保存', 'green');
          return;
        }
        if (form.dataset.lwForm === 'add-unit' || form.dataset.lwForm === 'edit-unit') {
          const payload = {
            title: values.title || '',
            objective: values.objective || '',
            materials: lines(values.materials),
            practice: values.practice || '',
            success_criteria: lines(values.success_criteria),
            prerequisite_unit_refs: Array.from(
              form.querySelectorAll('input[name="prerequisite"]:checked'),
            ).map((input) => input.value),
          };
          if (form.dataset.lwForm === 'add-unit') {
            await request('POST',
              `/api/learning/projects/${encodeURIComponent(S.projectId)}/units`, payload);
          } else {
            await request('PATCH',
              `/api/learning/units/${encodeURIComponent(form.dataset.unit)}`, payload);
          }
          await loadProject(S.projectId);
          toast('学习单元已保存', 'green');
          return;
        }
        if (form.dataset.lwForm === 'contextual-composer') {
          const message = String(values.message || '').trim();
          const mode = String(values.mode || 'auto');
          S.composerMode = mode;
          S.composerDraft = '';
          if (S.examinerQuestion && (mode === 'auto' || mode === 'examiner')) {
            await executeAssessment(message);
          } else {
            await executeAssistant(message, mode);
          }
          return;
        }
        if (form.dataset.lwForm === 'end-session') {
          const ended = await request(
            'POST',
            `/api/learning/sessions/${encodeURIComponent(S.session.id)}/end`,
            {
              note: values.note || '',
              self_assessment: values.self_assessment || 'READ',
            },
          );
          await loadSession(ended.id);
          toast(
            ended.duration_minutes == null
              ? '学习会话已结束；未编造时长'
              : `学习会话已结束，记录时长 ${ended.duration_minutes} 分钟`,
            'green',
          );
          return;
        }
        if (form.dataset.lwForm === 'evidence') {
          const evidence = await request('POST',
            `/api/learning/sessions/${encodeURIComponent(S.session.id)}/evidence`, {
              answer: values.answer || '',
              notes: values.notes || '',
              self_assessment: values.self_assessment || 'READ',
            });
          await loadSession(evidence.session_id);
          toast('Evidence 已保存，本次学习完成', 'green');
        }
      } catch (error) {
        formStatus(form, error.message || '保存失败', true);
        throw error;
      }
    });
  };

  draw(host);
  try {
    await loadHome();
    if (ctx.initialProjectId && ctx.initialProjectId !== S.projectId) {
      await loadProject(ctx.initialProjectId);
    }
  } catch (error) {
    host.innerHTML = `<div class="card lw-unavailable"><h3>Learning 暂时不可用</h3>
      <p>${esc(error.message || 'University OS 没有响应')}</p>
      <button class="btn small" data-lw-action="home">重新读取</button></div>`;
  }
}
