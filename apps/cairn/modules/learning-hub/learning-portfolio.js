// Simplified Learning portfolio surface for course lifecycle and long-term domains.

import { renderLearningMarkdown } from './learning-render.js';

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
    month: '2-digit', day: '2-digit',
  }).format(date);
}

function statusLabel(value) {
  return {
    PLANNED: '待开始',
    ACTIVE: '进行中',
    AT_RISK: '需关注',
    COMPLETION_PENDING: '待结课',
    COMPLETED: '已完成',
    ARCHIVED: '已归档',
    PAUSED: '已暂停',
  }[value] || value || '待诊断';
}

function labelWorkflow(value) {
  return {
    NOT_STARTED: '未开始',
    IN_PROGRESS: '进行中',
    COMPLETED: '已完成',
    NEEDS_REVIEW: '待复习',
  }[value] || value || '待记录';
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

function resourceLabel(course) {
  if (course.resource_state === 'MAPPED') return '资料已映射到学习单元';
  if (course.resource_state === 'INSPECTED') return '资料已实际读取';
  if (course.resource_state === 'PARSED') return '资料已解析';
  if (course.resource_state === 'RETRIEVED') return '资料已获取';
  if (course.resource_state === 'DISCOVERED') return `已发现 ${course.material_count || 0} 份资料 · 待读取`;
  if (course.resource_state === 'READY') return `已关联 ${course.material_count || 0} 份资料`;
  if (course.resource_state === 'PARTIAL') return '仅有部分资料';
  if (course.resource_state === 'FAILED') return '资料检索失败';
  return '资料待匹配';
}

function courseGroup(course) {
  if (course.status === 'ARCHIVED' || course.status === 'COMPLETED') return 'history';
  if (course.status === 'PLANNED') return 'planned';
  return 'current';
}

function domainForCourse(course) {
  const names = (course.domains || []).map((row) => row.title);
  return names.length ? names.join(' · ') : '尚未关联长期领域';
}

function courseCard(course) {
  const project = course.project || {};
  const action = project.next_action || {};
  const courseName = course.course_name === course.course_code
    ? '课程名称待确认'
    : course.course_name;
  return `
    <article class="lp-course-card" data-status="${esc(course.status)}">
      <div class="lp-card-top">
        <span class="lp-course-icon">${esc((course.course_code || '?').slice(0, 2))}</span>
        <div>
          <b>${esc(course.course_code)}</b>
          <span>${esc(courseName)}</span>
        </div>
        <span class="lp-status ${esc(course.status.toLowerCase())}">${esc(statusLabel(course.status))}</span>
      </div>
      <div class="lp-course-meta">
        <span>${esc(course.semester_label || course.semester)}</span>
        <span>${esc(resourceLabel(course))}</span>
      </div>
      <p>${esc((course.knowledge_topics || []).slice(0, 4).join(' · ') || '主题待识别')}</p>
      ${(course.upcoming_deadlines || []).length ? `<div class="lp-deadline-chip">⏱ ${esc(course.upcoming_deadlines[0].title)} · ${esc(course.upcoming_deadlines[0].countdown)}</div>` : ''}
      <div class="lp-nextline"><b>${esc(action.label || '打开课程开始第一次学习')}</b><small>${esc(basisLabel(action.evidence_basis))} · ${esc(action.reason || '')}</small></div>
      <div class="lp-card-actions">
        <button class="lp-btn primary" data-lp-action="open" data-project="${esc(project.id)}">打开课程</button>
        <button class="lp-btn quiet" data-lp-action="quick" data-project="${esc(project.id)}">快速记录</button>
        ${course.status === 'ARCHIVED' ? '' : `<button class="lp-btn quiet" data-lp-action="review" data-offering="${esc(course.id)}">结课检查</button>`}
      </div>
    </article>`;
}

function domainCard(domain) {
  const project = domain.project || {};
  const actions = project.next_action || {};
  return `
    <article class="lp-domain-card">
      <div class="lp-card-top">
        <span class="lp-domain-icon">◎</span>
        <div><b>${esc(domain.title)}</b><span>${esc(domain.current_focus || '待诊断')}</span></div>
        <span class="lp-status active">长期</span>
      </div>
      <p>${esc(domain.purpose)}</p>
      <div class="lp-tags">${(domain.knowledge_topics || []).slice(0, 5).map((topic) => `<span>${esc(topic)}</span>`).join('')}</div>
      <div class="lp-domain-links">${(domain.courses || []).length
        ? domain.courses.map((course) => `<span>${esc(course.course_code)} · ${esc(course.semester)}</span>`).join('')
        : '<span>尚未关联课程</span>'}</div>
      <div class="lp-nextline"><b>${esc(actions.label || '打开领域开始诊断')}</b><small>${esc(basisLabel(actions.evidence_basis))} · ${esc(actions.reason || '')}</small></div>
      <div class="lp-card-actions"><button class="lp-btn primary" data-lp-action="open" data-project="${esc(project.id)}">进入领域</button><button class="lp-btn quiet" data-lp-action="quick" data-project="${esc(project.id)}">快速记录</button></div>
    </article>`;
}

function nextAction(data) {
  return (data.next_actions || [])[0] || null;
}

function renderOverview(data) {
  const action = nextAction(data);
  const currentCourses = (data.courses || []).filter((row) => courseGroup(row) === 'current');
  const domains = data.domains || [];
  return `
    <section class="lp-hero">
      <div>
        <span class="lp-eyebrow">LEARNING OVERVIEW</span>
        <h1>学习总览</h1>
        <p>从真实课程、长期领域和已保存证据出发，先完成下一件可验证的学习任务。</p>
      </div>
      <div class="lp-overview-stats">
        <div><b>${esc(data.counts?.course_offerings || 0)}</b><span>课程实例</span></div>
        <div><b>${esc(data.counts?.learning_domains || 0)}</b><span>长期领域</span></div>
        <div><b>${esc(data.counts?.activities || 0)}</b><span>学习活动</span></div>
        <div><b>${esc(data.counts?.evidence || 0)}</b><span>学习证据</span></div>
      </div>
    </section>
    <section class="lp-action-card">
      <div class="lp-action-icon">▶</div>
      <div>
        <span>今天从这里继续</span>
        <b>${esc(action?.label || '选择一个课程或长期领域')}</b>
        <small>${esc(action?.project_title || '尚无学习路径')}</small>
      </div>
      ${action ? `<button class="lp-btn primary" data-lp-action="open" data-project="${esc(action.project_id)}">开始学习</button>` : ''}
    </section>
    <section class="lp-section">
      <div class="lp-section-head">
        <div><h2>当前课程</h2><span>FA26 · 学期实例</span></div>
        <button class="lp-link" data-lp-action="go-courses">查看全部 →</button>
      </div>
      <div class="lp-course-grid">${currentCourses.map(courseCard).join('') || '<div class="lp-empty">当前没有进行中的课程。</div>'}</div>
    </section>
    <section class="lp-section">
      <div class="lp-section-head">
        <div><h2>长期学习</h2><span>跨学期持续积累</span></div>
        <button class="lp-link" data-lp-action="go-domains">查看全部 →</button>
      </div>
      <div class="lp-domain-grid">${domains.map(domainCard).join('')}</div>
    </section>
    <section class="lp-section lp-two-col">
      <div class="lp-panel">
        <div class="lp-section-head"><div><h2>最近学习记录</h2><span>一句话记录 · 原文保留</span></div></div>
        ${(data.recent_activities || []).length ? `<div class="lp-activity">${data.recent_activities.slice(0, 6).map((row) => `
          <div><span class="lp-dot"></span><div><b>${esc(row.summary)}</b><small>${esc(row.project_title)} · ${esc(row.unit_title)} · ${esc(row.duration_minutes == null ? '时长未记录' : `${row.duration_minutes} 分钟`)} · ${esc(basisLabel(row.basis || 'USER_REPORTED'))}</small></div></div>`).join('')}</div>`
          : (data.recent_evidence || []).length ? `<div class="lp-activity">${data.recent_evidence.map((row) => `
            <div><span class="lp-dot"></span><div><b>${esc(row.unit_title)}</b><small>${esc(row.project_title)} · ${esc(row.self_assessment)} · ${esc(basisLabel(row.basis || 'USER_REPORTED'))} · ${esc(dateText(row.created_at))}</small></div></div>`).join('')}</div>`
            : '<div class="lp-empty compact">还没有学习记录。点击“快速记录”写一句即可。</div>'}
      </div>
      <div class="lp-panel">
        <div class="lp-section-head"><div><h2>智能学习助手</h2><span>问题、规划或考核</span></div></div>
        <p class="lp-muted">写一句今天学了什么，或先用自然语言说明你要解决的问题。</p>
        <div class="lp-card-actions"><button class="lp-btn primary" data-lp-action="quick">＋ 快速记录</button><button class="lp-btn quiet" data-lp-action="dialogue">打开学习对话</button></div>
      </div>
    </section>
    <section class="lp-panel">
      <div class="lp-section-head"><div><h2>近期学习安排</h2><span>来自 Cairn 已记录的截止日期</span></div></div>
      ${(data.upcoming_deadlines || []).length ? `<div class="lp-activity">${data.upcoming_deadlines.map((row) => `
        <div><span class="lp-dot ${row.level === 'today' ? 'urgent' : ''}"></span><div><b>${esc(row.title)}</b><small>${esc(row.due_at)} · ${esc(row.countdown)}</small></div></div>`).join('')}</div>`
        : '<div class="lp-empty compact">没有可读取的学习截止日期。</div>'}
    </section>`;
}

function renderAddPanel(preview) {
  return `
    <section class="lp-add-panel">
      <div class="lp-add-copy">
        <span class="lp-eyebrow">FAST COURSE ONBOARDING</span>
        <h2>添加课程</h2>
        <p>只需课程代码或名称。资料匹配、主题和关联长期领域会先形成一次预览。</p>
      </div>
      <form class="lp-add-form" data-lp-form="recognize">
        <label>课程代码或名称
          <textarea name="identity" rows="3" required placeholder="ENGR1010J&#10;或一次粘贴多个：STAT1000J, MATH1860J"></textarea>
        </label>
        <div class="lp-form-row">
          <label>学期
            <select name="semester">
              <option value="FA26">2026 Fall</option>
              <option value="SP27">2027 Spring</option>
              <option value="FA27">2027 Fall</option>
              <option value="UNKNOWN">待确认</option>
            </select>
          </label>
          <button class="lp-btn" type="submit">自动识别课程与资料</button>
        </div>
      </form>
      ${preview.length ? `
        <div class="lp-preview-list">
          ${preview.map((row) => `
            <article class="lp-preview-card">
              <div><span class="lp-status ${row.existing ? 'planned' : 'active'}">${row.existing ? '已存在' : '已识别'}</span><b>${esc(row.course_code)}</b><span>${esc(row.name === row.course_code ? '课程名称待确认' : row.name)}</span></div>
              <div class="lp-preview-meta"><span>${esc(row.semester_label)}</span><span>${esc(row.resource_refs.length ? `发现 ${row.resource_refs.length} 份资料` : '资料待补充')}</span><span>${esc(row.topics.join(' · ') || '主题待识别')}</span></div>
            </article>`).join('')}
          <div class="lp-preview-actions">
            <button class="lp-btn quiet" data-lp-action="cancel-add">取消</button>
            <button class="lp-btn primary" data-lp-action="confirm-add">确认并建立课程</button>
          </div>
        </div>` : ''}
    </section>`;
}

function renderCourses(data, state) {
  const query = String(state.search || '').trim().toUpperCase();
  const filtered = (data.courses || []).filter((row) => (
    courseGroup(row) === state.filter
    && (!query || `${row.course_code} ${row.course_name} ${row.semester}`.toUpperCase().includes(query))
  ));
  return `
    <section class="lp-page-head">
      <div><span class="lp-eyebrow">MY COURSES</span><h1>我的课程</h1><p>当前学期、待开始和历史课程分开管理；课程结束后保留全部材料与证据。</p></div>
      <button class="lp-btn primary" data-lp-action="add-course">＋ 添加课程</button>
    </section>
    ${state.addOpen ? renderAddPanel(state.preview) : ''}
    <div class="lp-filterbar">
      ${[
        ['current', '当前学期'],
        ['planned', '待开始'],
        ['history', '历史课程'],
      ].map(([key, label]) => `<button class="${state.filter === key ? 'active' : ''}" data-lp-action="filter" data-filter="${key}">${label} <b>${(data.courses || []).filter((row) => courseGroup(row) === key).length}</b></button>`).join('')}
      <label class="lp-course-search"><span class="sr-only">搜索课程</span><input name="course_search" value="${esc(state.search)}" placeholder="搜索课程代码、名称或学期"></label>
    </div>
    <div class="lp-course-grid">${filtered.map(courseCard).join('') || '<div class="lp-empty">这个分类下还没有课程。</div>'}</div>
    ${state.review ? `
      <section class="lp-review">
        <div><span class="lp-eyebrow">COMPLETION REVIEW</span><h2>${esc(state.review.course_code)} 结课检查</h2></div>
        <p>${esc(state.review.warning)}</p>
        <div class="lp-review-stats">
          <div><b>${esc(state.review.studied_units)}</b><span>已有证据单元</span></div>
          <div><b>${esc(state.review.total_units)}</b><span>全部单元</span></div>
          <div><b>${esc(state.review.evidence_count)}</b><span>Evidence</span></div>
        </div>
        <div class="lp-review-meta"><span>评估信息：${esc(state.review.assessment_summary || 'UNKNOWN')}</span><span>可迁移到长期领域：${esc((state.review.transfer_topics || []).join(' · ') || '待识别')}</span></div>
        ${(state.review.uncertain_units || []).length ? `<div class="lp-warning"><b>仍不确定：</b>${state.review.uncertain_units.map(esc).join('；')}</div>` : ''}
        <div class="lp-preview-actions">
          <button class="lp-btn quiet" data-lp-action="cancel-review">返回</button>
          <button class="lp-btn danger" data-lp-action="archive" data-offering="${esc(state.review.offering_id)}">确认完成并归档</button>
        </div>
      </section>` : ''}`;
}

function renderDomains(data) {
  return `
    <section class="lp-page-head">
      <div><span class="lp-eyebrow">LONG-TERM LEARNING</span><h1>长期学习</h1><p>四个长期领域跨学期保留，课程证据只作为上下文，不自动升级为掌握。</p></div>
      <button class="lp-btn quiet" data-lp-action="open-map">查看完整知识路线</button>
    </section>
    <div class="lp-domain-grid wide">${(data.domains || []).map(domainCard).join('')}</div>`;
}

function catalogGroups(catalog) {
  const groups = new Map();
  for (const material of catalog?.materials || []) {
    const rel = String(material.rel || '');
    const codeMatch = rel.match(/\b([A-Z]{2,}\d{3,4}[A-Z]?)\b/i);
    const key = codeMatch ? codeMatch[1].toUpperCase() : (rel.split('/')[0] || '未分类');
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push({
      name: material.file || rel.split('/').pop(),
      rel,
      kind: material.kind || 'file',
      course: material.course || '',
    });
  }
  return [...groups.entries()].sort((a, b) => b[1].length - a[1].length);
}

function materialSize(value) {
  const bytes = Number(value) || 0;
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${bytes} B`;
}

function pendingMaterials(data, state) {
  const rows = data.pending_materials || [];
  const targets = data.classification_targets || [];
  if (!rows.length) return '<div class="lp-empty compact">外部资料收件箱为空。</div>';
  return `<div class="lp-pending-list">${rows.map((row) => `
    <article class="lp-pending-material" data-material="${esc(row.id)}">
      <div class="lp-card-title"><div><span class="lp-eyebrow">${esc(row.source || 'EXTERNAL')}</span><h3>${esc(row.original_filename)}</h3></div><span class="lp-status planned">待确认</span></div>
      <div class="lp-preview-meta"><span>${esc(materialSize(row.size_bytes))}</span><span>${esc(row.media_type)}</span><span>${esc(dateText(row.received_at))}</span><span>${esc(row.inspection_state)}</span></div>
      ${row.accompanying_text ? `<p class="lp-muted">${esc(row.accompanying_text)}</p>` : ''}
      <div class="lw-muted">Cairn 来源：<code>${esc(row.cairn_ref)}</code> · 只有确认后才会成为正式项目资料</div>
      <form data-lp-form="classify-material" data-material="${esc(row.id)}">
        <div class="lp-form-row">
          <label>归入项目 / 领域
            <select name="project_id" required>
              <option value="">请选择</option>
              ${targets.map((target) => `<option value="${esc(target.project_id)}" data-domain="${esc(target.domain_id || '')}" data-course="${esc(target.course_code || '')}">${esc(target.course_code ? `${target.course_code} · ${target.project_title}` : target.project_title)}</option>`).join('')}
            </select>
          </label>
          <label>关联单元（可选）
            <select name="unit_id"><option value="">不指定单元</option></select>
          </label>
        </div>
        <label class="lp-toefl-skill hidden">TOEFL Skill
          <select name="toefl_skill"><option value="">无关</option><option value="reading">Reading</option><option value="listening">Listening</option><option value="speaking">Speaking</option><option value="writing">Writing</option></select>
        </label>
        <label>确认理由（可选）<input name="reason" maxlength="500" placeholder="例如：这是 TOEFL Speaking 练习材料"></label>
        <div class="lp-preview-actions">
          <button class="lp-btn quiet" type="button" data-lp-action="reject-material" data-material="${esc(row.id)}">暂不接收</button>
          <button class="lp-btn primary" type="submit">确认归类</button>
        </div>
      </form>
    </article>`).join('')}</div>`;
}

function acceptedMaterials(data) {
  const rows = data.accepted_external_materials || [];
  const targets = data.classification_targets || [];
  const projectTitle = (id) => targets.find((row) => row.project_id === id)?.project_title || id || '未指定项目';
  if (!rows.length) return '<div class="lp-empty compact">尚无已归类的 Project 资料。</div>';
  return `<div class="lp-pending-list">${rows.map((row) => `
    <article class="lp-accepted-material" data-material="${esc(row.id)}" data-project="${esc(row.project_id || '')}">
      <div class="lp-card-title"><div><span class="lp-eyebrow">${esc(row.source || 'EXTERNAL')}</span><h3>${esc(row.original_filename)}</h3></div><span class="lp-status active">已归类</span></div>
      <div class="lp-preview-meta"><span>${esc(projectTitle(row.project_id))}</span><span>${esc(materialSize(row.size_bytes))}</span><span>${esc(row.media_type)}</span><span>${esc(row.inspection_state)}</span></div>
      <div class="lw-muted">Cairn 来源：<code>${esc(row.cairn_ref)}</code>${row.toefl_skill ? ` · TOEFL ${esc(row.toefl_skill)}` : ''}</div>
    </article>`).join('')}</div>`;
}

function qqIntakePanel(state) {
  const status = state.qqStatus || {};
  const configured = Boolean(status.configured);
  const paired = Boolean(status.paired);
  return `
    <section class="lp-panel lp-qq-panel">
      <div class="lp-section-head">
        <div><h2>QQ 外部资料接入</h2><span>官方 QQ Bot · 默认拒绝未配对发送者 · 文件先由 Cairn 入库</span></div>
        <span class="pill ${configured ? 'active' : 'planned'}">${configured ? '已配置凭据' : '待配置'}</span>
      </div>
      <div class="lp-review-meta">
        <span>Owner pairing：${paired ? '已绑定' : '未绑定'}</span>
        <span>Live WebSocket：${status.live_socket_connected ? '已连接' : '未启动'}</span>
        <span>支持入站文件：${esc((status.supported_inbound_files || ['pdf', 'doc', 'txt']).join(' / '))}</span>
      </div>
      <div class="lp-warning">个人开发者默认只开放 QQ 频道；QQ 群与消息列表单聊通常需要企业主体或额外资格。当前状态以 QQ 开放平台实际账号为准，不能假设普通单聊可用。</div>
      <div class="lp-card-actions">
        <button class="lp-btn quiet" data-lp-action="qq-pair-start">生成配对码</button>
        <details class="lp-inline-details"><summary>配置官方 Bot</summary>
          <form data-lp-form="qq-setup">
            <label>AppID<input name="app_id" autocomplete="off" required></label>
            <label>AppSecret<input name="app_secret" type="password" autocomplete="new-password" placeholder="首次配置需要；不会写入聊天或仓库"></label>
            <label>可用场景<select name="scenario"><option value="channel">QQ 频道</option><option value="group">QQ 群（若已获批）</option><option value="c2c">消息列表单聊（若已获批）</option></select></label>
            <button class="lp-btn quiet" type="submit">保存到本机安全配置</button>
          </form>
        </details>
      </div>
      ${state.qqPairChallenge ? `<div class="lp-qq-pair"><b>一次性配对码：${esc(state.qqPairChallenge)}</b><span>在官方机器人允许的场景中发送 <code>/pair ${esc(state.qqPairChallenge)}</code>。10 分钟内有效。</span><form data-lp-form="qq-pair-confirm"><label>平台返回的 OpenID<input name="openid" required autocomplete="off"></label><input type="hidden" name="challenge" value="${esc(state.qqPairChallenge)}"><button class="lp-btn quiet" type="submit">完成 Owner 绑定</button></form></div>` : ''}
    </section>`;
}

function renderMaterials(catalog, data, state) {
  const groups = catalogGroups(catalog);
  return `
    <section class="lp-page-head">
      <div><span class="lp-eyebrow">LEARNING MATERIALS</span><h1>学习资料</h1><p>这里只展示 Cairn 已索引的课程资料名称；原始文件仍由 Cairn 与文件系统管理。</p></div>
      <button class="lp-btn quiet" data-lp-action="course-tools">打开课程辅助工具</button>
    </section>
    ${qqIntakePanel(state)}
    <section class="lp-panel lp-pending-panel">
      <div class="lp-section-head"><div><h2>外部资料收件箱</h2><span>来自 QQ / 外部传输 · 确认前不进入任何学习项目</span></div><span class="pill ${data.pending_materials?.length ? 'at-risk' : ''}">${esc(data.pending_materials?.length || 0)} 条待确认</span></div>
      ${pendingMaterials(data, state)}
    </section>
    <section class="lp-panel lp-accepted-panel">
      <div class="lp-section-head"><div><h2>已归类外部资料</h2><span>Owner 确认后的 Project 资料；重新归类会从旧 Project 移出</span></div><span class="pill">${esc(data.accepted_external_materials?.length || 0)} 条</span></div>
      ${acceptedMaterials(data)}
    </section>
    <div class="lp-material-grid">${groups.slice(0, 12).map(([key, rows]) => `
      <details class="lp-material-group">
        <summary><span><b>${esc(key)}</b><small>${esc(rows.length)} 份资料</small></span><span>展开</span></summary>
        <div>${rows.slice(0, 20).map((row) => `<div class="lp-material-row"><span>${esc(row.name)}</span><small>${esc(row.kind)}</small></div>`).join('')}</div>
      </details>`).join('') || '<div class="lp-empty">Cairn 尚未返回课程资料。</div>'}</div>`;
}

function renderHandbookReader(handbook) {
  if (!handbook) return '';
  return `
    <section class="lp-reader">
      <div class="lp-reader-head">
        <div><button class="lp-link" data-lp-action="close-handbook">← 返回讲义库</button><h2>${esc(handbook.title)}</h2><span>v${esc(handbook.version)} · ${esc(dateText(handbook.created_at))}</span></div>
        <div class="lp-preview-actions"><button class="lp-btn quiet" data-lp-action="publish-handbook" data-handbook="${esc(handbook.id)}">发布外部 PDF</button><button class="lp-btn quiet" data-lp-action="print">浏览器打印</button></div>
      </div>
      <article class="lp-markdown">${renderLearningMarkdown(handbook.markdown || '')}</article>
    </section>`;
}

function renderHandbooks(data, selected, state) {
  if (selected) return renderHandbookReader(selected);
  const query = String(state.handbookQuery || '').trim().toUpperCase();
  const filter = state.handbookFilter || '';
  const rows = (data.handbooks || []).filter((row) => {
    const haystack = [row.title, row.project_title, ...(row.domain_titles || [])]
      .join(' ').toUpperCase();
    return (!query || haystack.includes(query))
      && (!filter || haystack.includes(filter.toUpperCase()));
  });
  return `
    <section class="lp-page-head">
      <div><span class="lp-eyebrow">HANDBOOK LIBRARY</span><h1>讲义库</h1><p>版本化学习手册保留历史，不覆盖旧版本。</p></div>
    </section>
    <div class="lp-library-tools">
      <input name="handbook_search" value="${esc(state.handbookQuery)}" placeholder="搜索讲义、课程或长期领域">
      <select name="handbook_filter">
        <option value="">全部课程 / 领域</option>
        ${[...new Set((data.handbooks || []).flatMap((row) => [row.project_title, ...(row.domain_titles || [])]).filter(Boolean))].map((item) => `<option value="${esc(item)}" ${item === filter ? 'selected' : ''}>${esc(item)}</option>`).join('')}
      </select>
    </div>
    <div class="lp-handbook-grid">${rows.length ? rows.map((row) => `
      <button class="lp-handbook-card" data-lp-action="handbook" data-handbook="${esc(row.id)}">
        <span>HANDBOOK · v${esc(row.version)}</span>
        <b>${esc(row.title)}</b>
        <small>${esc(row.project_title || '未关联项目')}${(row.domain_titles || []).length ? ` · ${esc(row.domain_titles.join(' / '))}` : ''} · ${esc(dateText(row.created_at))}</small>
        ${row.source_ref ? `<code>${esc(row.source_ref)}</code>` : ''}
      </button>`).join('') : '<div class="lp-empty">没有匹配的讲义。可从课程项目或“学习对话 → 项目自动构建”生成第一份。</div>'}</div>`;
}

function renderActivityEditor(data, activity) {
  const projects = [
    ...(data.courses || []).map((row) => row.project),
    ...(data.domains || []).map((row) => row.project),
  ].filter(Boolean);
  return `
    <section class="lp-review lq-edit-activity">
      <div><span class="lp-eyebrow">EDIT LEARNING ACTIVITY</span><h2>修正学习记录</h2></div>
      <div class="lp-markdown lr-compact">${renderLearningMarkdown(activity.original_text)}</div>
      <form data-lp-form="activity-edit" data-activity="${esc(activity.id)}">
        <div class="lp-form-row">
          <label>项目<select name="project_id"><option value="">${activity.classification_state === 'INBOX' ? '请选择项目' : '不修改'}</option>${projects.map((project) => `<option value="${esc(project.id)}" ${project.id === activity.project_id ? 'selected' : ''}>${esc(project.title)}</option>`).join('')}</select></label>
          <label>单元<select name="unit_id"><option value="">请选择单元</option>${(activity.available_units || []).map((unit) => `<option value="${esc(unit.id)}" ${unit.id === activity.unit_id ? 'selected' : ''}>${esc(unit.title)}</option>`).join('')}</select></label>
        </div>
        <div class="lp-form-row">
          <label>活动类型<select name="activity_type">${['READ','PRACTICE','PROJECT','REVIEW','ASSESSMENT','OTHER'].map((value) => `<option value="${value}" ${value === activity.activity_type ? 'selected' : ''}>${esc(value)}</option>`).join('')}</select></label>
          <label>流程状态<select name="workflow_state">${['IN_PROGRESS','COMPLETED','NEEDS_REVIEW'].map((value) => `<option value="${value}" ${value === activity.workflow_state ? 'selected' : ''}>${esc(labelWorkflow(value))}</option>`).join('')}</select></label>
        </div>
        <label>时长（分钟）<input name="duration_minutes" type="number" min="0" max="1440" value="${activity.duration_minutes ?? ''}"></label>
        <label>下一步<input name="proposed_next_action" value="${esc(activity.proposed_next_action || '')}"></label>
        <label>待复习主题（每行一个）<textarea name="unresolved_topics">${esc((activity.unresolved_topics || []).join('\n'))}</textarea></label>
        <p class="lw-status" data-lp-status></p>
        <div class="lp-preview-actions">
          <button class="lp-btn quiet" type="button" data-lp-action="close-activity">取消</button>
          <button class="lp-btn danger" type="button" data-lp-action="undo-activity" data-activity="${esc(activity.id)}">撤销状态更新</button>
          <button class="lp-btn primary" type="submit">保存修正</button>
        </div>
      </form>
      <details><summary>变更历史（${(activity.revision_history || []).length}）</summary><pre>${esc(JSON.stringify(activity.revision_history || [], null, 2))}</pre></details>
    </section>`;
}

function renderAssessment(data, state) {
  const inbox = data.inbox_activities || [];
  return `
    <section class="lp-page-head">
      <div><span class="lp-eyebrow">ASSESSMENT & EVIDENCE</span><h1>学习评估</h1><p>这里只显示真实保存的回答、笔记和自评。时间与自评都不能代替独立掌握评估。</p></div>
    </section>
    <div class="lp-assessment-banner"><b>掌握度状态：待评估</b><span>当前系统不会把 READ / FAMILIAR / UNDERSTOOD 自动升级为 VERIFIED 或 RETAINED。</span></div>
    <section class="lp-panel lp-inbox-panel">
      <div class="lp-section-head"><div><h2>待归类学习记录</h2><span>${esc(data.counts?.inbox || 0)} 条 · 原文已保存，可稍后关联</span></div></div>
      ${inbox.length ? `<div class="lp-activity">${inbox.map((row) => `
        <div><span class="lp-dot urgent"></span><div><b>${esc(row.summary)}</b><small>${esc(row.duration_minutes == null ? '时长未记录' : `${row.duration_minutes} 分钟`)} · ${esc(dateText(row.created_at))}</small><button class="lp-link" data-lp-action="edit-activity" data-activity="${esc(row.id)}">归类 / 修正</button></div></div>`).join('')}</div>`
        : '<div class="lp-empty compact">没有待归类记录。在任意页面用一句话记录即可。</div>'}
    </section>
    <div class="lp-assessment-grid">
      <section class="lp-panel">
        <div class="lp-section-head"><div><h2>最近学习活动</h2><span>${esc(data.counts?.activities || 0)} 条</span></div></div>
        ${(data.recent_activities || []).length ? `<div class="lp-activity">${data.recent_activities.map((row) => `
          <div><span class="lp-dot ${row.workflow_state === 'NEEDS_REVIEW' ? 'urgent' : ''}"></span><div><b>${esc(row.summary)}</b><small>${esc(row.project_title)} · ${esc(row.unit_title)} · ${esc(labelWorkflow(row.workflow_state))}</small><button class="lp-link" data-lp-action="edit-activity" data-activity="${esc(row.id)}">查看 / 修正</button></div></div>`).join('')}</div>`
          : '<div class="lp-empty compact">尚无 Quick Capture 活动。</div>'}
      </section>
      <section class="lp-panel">
        <div class="lp-section-head"><div><h2>最近 Evidence</h2><span>${esc(data.counts?.evidence || 0)} 条记录</span></div></div>
        ${(data.recent_evidence || []).length ? `<div class="lp-evidence-list">${data.recent_evidence.map((row) => `
          <article><div><b>${esc(row.unit_title)}</b><span class="lp-status active">${esc(row.self_assessment)}</span></div><small>${esc(row.project_title)} · ${esc(dateText(row.created_at))}</small><p>mastery_effect: ${esc(row.mastery_effect)}</p></article>`).join('')}</div>`
          : '<div class="lp-empty compact">尚无评估记录。</div>'}
      </section>
      <aside class="lp-panel">
        <h2>如何判断是否需要复习</h2>
        <ul class="lp-guidance">
          <li>能否用自己的话解释因果，而不只是复述定义。</li>
          <li>能否在新问题上迁移方法。</li>
          <li>能否指出假设、边界和失败条件。</li>
          <li>没有独立考核时，状态保持为待评估。</li>
        </ul>
      </aside>
    </div>
    ${state.editingActivity ? renderActivityEditor(data, state.editingActivity) : ''}`;
}

function parseIdentities(value) {
  return [...new Set(String(value || '')
    .split(/[\n,，;；]+/)
    .map((item) => item.trim())
    .filter(Boolean))];
}

function lines(value) {
  return String(value || '').split(/\r?\n/).map((item) => item.trim()).filter(Boolean);
}

function inferCode(identity) {
  const match = String(identity || '').match(/\b[A-Z]{2,}\d{3,4}[A-Z]?\b/i);
  return match ? match[0].toUpperCase() : String(identity || '').trim();
}

function materialMatches(catalog, identity) {
  const token = String(identity || '').toLowerCase().replace(/\s+/g, '');
  if (!token) return [];
  return (catalog?.materials || []).filter((row) => {
    const haystack = `${row.course || ''} ${row.rel || ''} ${row.file || ''}`
      .toLowerCase().replace(/\s+/g, '');
    return token.length >= 3 && haystack.includes(token);
  });
}

function knownCourse(data, code) {
  return (data.courses || []).find((row) => (
    row.course_code === code || (row.course_code || '').replace(/J$/, '') === code.replace(/J$/, '')
  ));
}

export async function mountLearningPortfolio(host, ctx = {}, options = {}) {
  const view = options.view || 'overview';
  const request = async (method, path, body) => {
    const response = await ctx.api(method, path, body);
    if (!response || response.ok === false) throw new Error(response?.error || '请求失败');
    return response.data;
  };
  const state = {
    data: null,
    ddl: null,
    catalog: ctx.learningCatalogCache || null,
    filter: 'current',
    search: '',
    addOpen: false,
    preview: [],
    review: null,
    handbook: null,
    handbookQuery: '',
    handbookFilter: '',
    editingActivity: null,
    qqStatus: null,
    qqPairChallenge: '',
    busy: false,
  };
  const toast = ctx.toast || (() => {});

  const load = async () => {
    host.innerHTML = '<div class="lp-loading"><span></span><b>正在读取真实学习组合…</b></div>';
    await request('POST', '/api/learning/portfolio/bootstrap', {});
    const [portfolio, catalog, ddl, qqStatus] = await Promise.all([
      request('GET', '/api/learning/portfolio'),
      request('GET', '/api/course').catch(() => null),
      request('GET', '/api/ddl').catch(() => null),
      request('GET', '/api/learning/qq/status').catch(() => null),
    ]);
    state.ddl = ddl;
    state.qqStatus = qqStatus;
    const learningDeadlines = (ddl?.upcoming || []).filter((row) => (
      /(?:学业|英语|科研|ENGL|STAT|ENGR|MATH|TOEFL|COURSE)/i.test(String(row.title || ''))
    ));
    const decorate = (snapshot) => ({
      ...snapshot,
      upcoming_deadlines: learningDeadlines.slice(0, 6),
      courses: (snapshot.courses || []).map((course) => ({
        ...course,
        upcoming_deadlines: learningDeadlines.filter((row) => (
          String(row.title || '').toUpperCase().includes(String(course.course_code || '').toUpperCase())
        )).slice(0, 2),
      })),
    });
    state.data = decorate(portfolio);
    state.catalog = catalog;
    ctx.learningCatalogCache = catalog;
    const syncRows = (portfolio.courses || []).map((course) => {
      const rows = materialMatches(catalog, course.course_code);
      return {
        current: course,
        course_code: course.course_code,
        semester: course.semester,
        material_count: rows.length,
        resource_refs: rows.slice(0, 80).map((row) => (
          `cairn:course:${course.course_code}:${row.rel || row.file || 'material'}`
        )),
      };
    }).filter((row) => (
      row.material_count > 0
      && (!['READY', 'DISCOVERED', 'INSPECTED', 'MAPPED'].includes(row.current.resource_state)
        || Number(row.current.material_count || 0) !== row.material_count)
    )).map(({ current, ...row }) => row);
    if (syncRows.length) {
      await request('POST', '/api/learning/courses/resources/sync', { resources: syncRows }).catch(() => null);
      state.data = decorate(await request('GET', '/api/learning/portfolio'));
    }
    draw();
  };

  const render = () => {
    if (view === 'overview') return renderOverview(state.data);
    if (view === 'courses') return renderCourses(state.data, state);
    if (view === 'domains') return renderDomains(state.data);
    if (view === 'materials') return renderMaterials(state.catalog, state.data, state);
    if (view === 'handbooks') return renderHandbooks(state.data, state.handbook, state);
    return renderAssessment(state.data, state);
  };

  const draw = () => {
    host.innerHTML = `<div class="lp-page ${host.dataset.printing === 'true' ? 'is-printing' : ''}">${render()}</div>`;
  };

  const recognize = async (form) => {
    const values = Object.fromEntries(new FormData(form).entries());
    const identities = parseIdentities(values.identity);
    if (!identities.length) throw new Error('请至少输入一个课程代码或名称');
    const semester = values.semester || 'UNKNOWN';
    state.preview = identities.map((identity) => {
      const code = inferCode(identity);
      const existing = knownCourse(state.data, code);
      const materials = materialMatches(state.catalog, code);
      const known = existing || knownCourse({
        courses: Object.values((state.data?.courses || []).reduce((result, row) => {
          result[row.course_code] = row;
          return result;
        }, {})),
      }, code);
      const fallbackTopics = materials.slice(0, 6).map((row) => (
        String(row.file || row.rel || '').replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' ')
      ));
      return {
        identity,
        course_code: code,
        name: known?.course_name || identity,
        semester,
        semester_label: semester === 'FA26' ? '2026 Fall' : semester === 'SP27' ? '2027 Spring' : semester,
        existing: Boolean(existing && existing.semester === semester),
        topics: (known?.knowledge_topics || fallbackTopics).slice(0, 8),
        domain_ids: (existing?.domains || []).map((row) => row.id),
        material_count: materials.length,
        resource_state: materials.length ? 'READY' : 'PENDING',
        resource_refs: materials.slice(0, 80).map((row) => (
          `cairn:course:${code}:${row.rel || row.file || 'material'}`
        )),
      };
    });
    draw();
  };

  const run = async (button, task) => {
    if (state.busy) {
      toast('上一项操作仍在处理中', 'warn');
      return;
    }
    state.busy = true;
    if (button) button.disabled = true;
    try {
      await task();
    } catch (error) {
      toast(error.message || 'Learning 操作失败', 'red');
    } finally {
      state.busy = false;
      if (button?.isConnected) button.disabled = false;
    }
  };

  host.onclick = (event) => {
    const button = event.target.closest('[data-lp-action]');
    if (!button) return;
    const action = button.dataset.lpAction;
    if (action === 'open') {
      options.onOpenProject?.(button.dataset.project);
      return;
    }
    if (action === 'dialogue') {
      options.onOpenDialogue?.();
      return;
    }
    if (action === 'quick') {
      options.onQuickCapture?.({ projectId: button.dataset.project });
      return;
    }
    if (action === 'go-courses') {
      options.onNavigate?.('courses');
      return;
    }
    if (action === 'go-domains') {
      options.onNavigate?.('domains');
      return;
    }
    if (action === 'add-course') {
      state.addOpen = !state.addOpen;
      state.preview = [];
      draw();
      host.querySelector('textarea[name="identity"]')?.focus();
      return;
    }
    if (action === 'filter') {
      state.filter = button.dataset.filter;
      state.review = null;
      draw();
      return;
    }
    if (action === 'cancel-add') {
      state.addOpen = false;
      state.preview = [];
      draw();
      return;
    }
    if (action === 'confirm-add') {
      return run(button, async () => {
        const result = await request('POST', '/api/learning/courses/batch', {
          courses: state.preview.map((row) => ({
            course_code: row.course_code,
            name: row.name,
            semester: row.semester,
            topics: row.topics,
            domain_ids: row.domain_ids,
            resource_refs: row.resource_refs,
            resource_state: row.resource_state,
            material_count: row.material_count,
          })),
        });
        if (result.failures?.length) {
          toast(`${result.items.length} 门课程已建立，${result.failures.length} 门需要补充信息`, 'warn');
        } else {
          toast('课程已建立；资料缺失的课程保留为待补充', 'green');
        }
        state.addOpen = false;
        state.preview = [];
        await load();
      });
    }
    if (action === 'review') {
      return run(button, async () => {
        state.review = await request(
          'GET',
          `/api/learning/courses/${encodeURIComponent(button.dataset.offering)}/completion-review`,
        );
        draw();
        host.querySelector('.lp-review')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      });
    }
    if (action === 'cancel-review') {
      state.review = null;
      draw();
      return;
    }
    if (action === 'archive') {
      return run(button, async () => {
        await request('PATCH', `/api/learning/courses/${encodeURIComponent(button.dataset.offering)}`, {
          status: 'ARCHIVED',
          archive_summary: state.review
            ? `用户确认归档。仍有 ${state.review.uncertain_units.length} 个单元缺少证据。`
            : '用户确认课程归档。',
        });
        state.review = null;
        await load();
        toast('课程已归档，历史资料与证据保留', 'green');
      });
    }
    if (action === 'handbook') {
      return run(button, async () => {
        state.handbook = await request(
          'GET',
          `/api/learning/handbooks/${encodeURIComponent(button.dataset.handbook)}`,
        );
        draw();
      });
    }
    if (action === 'close-handbook') {
      state.handbook = null;
      draw();
      return;
    }
    if (action === 'print') {
      window.print();
      return;
    }
    if (action === 'publish-handbook') {
      return run(button, async () => {
        const result = await request(
          'POST',
          `/api/learning/handbooks/${encodeURIComponent(button.dataset.handbook)}/publish`,
          {},
        );
        toast(`PDF 已发布：${result.pdf?.path || '外部目录'}`, 'green');
      });
    }
    if (action === 'course-tools') {
      options.onOpenCourseTools?.();
      return;
    }
    if (action === 'open-map') {
      options.onOpenMap?.();
      return;
    }
    if (action === 'edit-activity') {
      return run(button, async () => {
        state.editingActivity = await request(
          'GET',
          `/api/learning/activities/${encodeURIComponent(button.dataset.activity)}`,
        );
        draw();
      });
    }
    if (action === 'close-activity') {
      state.editingActivity = null;
      draw();
      return;
    }
    if (action === 'undo-activity') {
      return run(button, async () => {
        state.editingActivity = await request(
          'POST',
          `/api/learning/activities/${encodeURIComponent(button.dataset.activity)}/undo-status`,
          {},
        );
        await load();
        toast('已撤销这次学习状态更新；原始记录与证据仍保留', 'green');
      });
    }
    if (action === 'reject-material') {
      return run(button, async () => {
        await request(
          'POST',
          `/api/learning/materials/${encodeURIComponent(button.dataset.material)}/reject`,
          { reason: 'user_deferred' },
        );
        await load();
        toast('资料已移出待确认队列；原始文件与审计记录保留', 'green');
      });
    }
    if (action === 'qq-pair-start') {
      return run(button, async () => {
        const response = await ctx.api('POST', '/api/learning/qq/pair/start', {});
        if (!response || response.ok === false) throw new Error(response?.error || '配对码生成失败');
        state.qqPairChallenge = response.challenge;
        draw();
        toast('一次性配对码已生成', 'green');
      });
    }
  };

  host.oninput = (event) => {
    if (event.target.matches('input[name="course_search"]')) {
      state.search = event.target.value || '';
      draw();
      const input = host.querySelector('input[name="course_search"]');
      if (input) {
        input.focus();
        input.setSelectionRange(input.value.length, input.value.length);
      }
    }
    if (event.target.matches('input[name="handbook_search"]')) {
      state.handbookQuery = event.target.value || '';
      draw();
      const input = host.querySelector('input[name="handbook_search"]');
      if (input) {
        input.focus();
        input.setSelectionRange(input.value.length, input.value.length);
      }
    }
  };

  host.onchange = (event) => {
    if (event.target.matches('select[name="handbook_filter"]')) {
      state.handbookFilter = event.target.value || '';
      draw();
    }
    if (event.target.matches('form[data-lp-form="activity-edit"] select[name="project_id"]')) {
      return run(null, async () => {
        const project = await request(
          'GET',
          `/api/learning/projects/${encodeURIComponent(event.target.value)}`,
        );
        state.editingActivity = {
          ...state.editingActivity,
          project_id: project.id,
          project_title: project.title,
          unit_id: project.units?.[0]?.id || '',
          unit_title: project.units?.[0]?.title || '',
          available_units: (project.units || []).map((unit) => ({ id: unit.id, title: unit.title })),
        };
        draw();
      });
    }
    if (event.target.matches('form[data-lp-form="classify-material"] select[name="project_id"]')) {
      const form = event.target.closest('form');
      const target = (state.data?.classification_targets || [])
        .find((row) => row.project_id === event.target.value);
      const unitSelect = form.querySelector('select[name="unit_id"]');
      unitSelect.innerHTML = '<option value="">不指定单元</option>'
        + (target?.units || []).map((unit) => `<option value="${esc(unit.id)}">${esc(unit.title)}</option>`).join('');
      form.dataset.domainId = target?.domain_id || '';
      form.dataset.courseCode = target?.course_code || '';
      form.dataset.projectTitle = target?.project_title || '';
      const skill = form.querySelector('.lp-toefl-skill');
      if (skill) skill.classList.toggle('hidden', !/英语|TOEFL/i.test(target?.project_title || ''));
    }
  };

  host.onsubmit = (event) => {
    const form = event.target.closest('[data-lp-form]');
    if (!form) return;
    event.preventDefault();
    const button = event.submitter || form.querySelector('button[type="submit"]');
    if (form.dataset.lpForm === 'qq-setup') {
      return run(button, async () => {
        const values = Object.fromEntries(new FormData(form).entries());
        const response = await ctx.api('POST', '/api/learning/qq/setup', {
          app_id: values.app_id || '',
          app_secret: values.app_secret || '',
          scenario: values.scenario || 'channel',
        });
        if (!response || response.ok === false) throw new Error(response?.error || 'QQ 配置失败');
        state.qqStatus = response;
        draw();
        toast('官方 QQ Bot 凭据已保存到本机配置；尚未启动实时连接', 'green');
      });
    }
    if (form.dataset.lpForm === 'qq-pair-confirm') {
      return run(button, async () => {
        const values = Object.fromEntries(new FormData(form).entries());
        const response = await ctx.api('POST', '/api/learning/qq/pair/confirm', {
          openid: values.openid || '',
          challenge: values.challenge || '',
        });
        if (!response || response.ok === false) throw new Error(response?.error || 'Owner 绑定失败');
        state.qqStatus = response;
        state.qqPairChallenge = '';
        draw();
        toast('QQ Owner 已绑定；未配对发送者默认拒绝', 'green');
      });
    }
    if (form.dataset.lpForm === 'classify-material') {
      return run(button, async () => {
        const values = Object.fromEntries(new FormData(form).entries());
        await request(
          'POST',
          `/api/learning/materials/${encodeURIComponent(form.dataset.material)}/classify`,
          {
            project_id: values.project_id,
            domain_id: form.dataset.domainId || '',
            unit_id: values.unit_id || '',
            toefl_skill: values.toefl_skill || '',
            reason: values.reason || 'user_confirmed',
          },
        );
        await load();
        toast('外部资料已并入选定的学习项目 / 领域', 'green');
      });
    }
    if (form.dataset.lpForm === 'activity-edit') {
      return run(button, async () => {
        const values = Object.fromEntries(new FormData(form).entries());
        state.editingActivity = await request(
          'PATCH',
          `/api/learning/activities/${encodeURIComponent(form.dataset.activity)}`,
          {
            project_id: values.project_id,
            unit_id: values.unit_id,
            activity_type: values.activity_type,
            workflow_state: values.workflow_state,
            duration_minutes: values.duration_minutes ? Number(values.duration_minutes) : null,
            unresolved_topics: lines(values.unresolved_topics),
            proposed_next_action: values.proposed_next_action || '',
          },
        );
        await load();
        toast('学习记录修正已保存', 'green');
      });
    }
    run(button, () => recognize(form));
  };

  if (host._lpCaptureHandler) {
    window.removeEventListener('learning:capture-saved', host._lpCaptureHandler);
  }
  host._lpCaptureHandler = () => { load().catch(() => {}); };
  window.addEventListener('learning:capture-saved', host._lpCaptureHandler);

  try {
    await load();
  } catch (error) {
    host.innerHTML = `<div class="lp-error"><b>学习组合暂时无法载入</b><span>${esc(error.message || 'University OS 没有响应')}</span><button class="lp-btn" data-lp-action="retry">重试</button></div>`;
    host.querySelector('[data-lp-action="retry"]')?.addEventListener('click', load);
  }
}
