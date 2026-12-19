// Winter Preparation task-first surface.
// Cairn only renders University OS projections and calls the fixed learning bridge.

const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[char]));

const STATUS = {
  AVAILABLE: { label: '现在可做', cls: 'available' },
  AVAILABLE_OPTIONAL: { label: '可选探索', cls: 'optional' },
  IN_PROGRESS: { label: '进行中', cls: 'progress' },
  NEEDS_REVIEW: { label: '需要复习', cls: 'review' },
  COMPLETED: { label: '已完成 · 有证据', cls: 'done' },
  BLOCKED: { label: '等待先修', cls: 'blocked' },
  BLOCKED_OPTIONAL: { label: '可选 · 先修未完成', cls: 'blocked' },
};

const ORIGIN = {
  ORIGINAL_MATERIAL: { label: '原始讲义', cls: 'original' },
  OFFICIAL_SOURCE: { label: '官方课程简介', cls: 'official' },
  PENDING_OFFICIAL_MATERIAL: { label: '官方材料待补充', cls: 'pending' },
};

const EVIDENCE_TYPES = {
  WRITTEN_SOLUTION: '书面解答 · Written solution',
  EXERCISE: '练习结果 · Exercise',
  IMPLEMENTATION: '程序实现 · Implementation',
  EXPLANATION: '概念解释 · Explanation',
  REVIEW: '复习/复盘 · Review',
};

const MASTERY = {
  0: 'L0 · Unseen',
  1: 'L1 · Can explain',
  2: 'L2 · Independent standard problems',
  3: 'L3 · Transfer to unfamiliar problems',
};

export function formatMinutes(minutes) {
  const total = Math.max(0, Math.round(Number(minutes) || 0));
  if (total < 60) return `${total} min`;
  const hours = Math.floor(total / 60);
  const rest = total % 60;
  return rest ? `${hours}h ${String(rest).padStart(2, '0')}m` : `${hours}h`;
}

function trackName(snapshot, trackId) {
  if (trackId === 'integration_project') return 'Integration Project';
  return (snapshot.tracks || []).find((track) => track.id === trackId)?.short_title
    || (snapshot.tracks || []).find((track) => track.id === trackId)?.title
    || trackId;
}

function statusBadge(status) {
  const meta = STATUS[status] || { label: status, cls: 'blocked' };
  return `<span class="wp-status ${meta.cls}">${esc(meta.label)}</span>`;
}

function originBadge(resource) {
  const meta = ORIGIN[resource.origin] || { label: resource.origin, cls: 'pending' };
  return `<span class="wp-origin ${meta.cls}">${esc(meta.label)}</span>`;
}

function masteryBlocks(level, target = 3) {
  return `<span class="wp-levels" aria-label="Mastery L${level}">${[0, 1, 2, 3].map((n) => (
    `<i class="${n <= level ? 'on' : ''} ${n === target ? 'target' : ''}" title="${esc(MASTERY[n])}"></i>`
  )).join('')}</span>`;
}

function taskDuration(task) {
  return formatMinutes(task.estimated_minutes);
}

function statusCount(tasks, status) {
  return tasks.filter((task) => task.derived_status === status).length;
}

export function filterTasks(snapshot, filter = 'focus') {
  const tasks = snapshot.tasks || [];
  if (filter === 'all') return tasks;
  if (filter === 'focus') {
    return tasks.filter((task) => ['AVAILABLE', 'IN_PROGRESS', 'NEEDS_REVIEW'].includes(task.derived_status));
  }
  if (filter === 'review') {
    return tasks.filter((task) => task.derived_status === 'NEEDS_REVIEW' || task.evidence_missing);
  }
  if (filter === 'blocked') {
    return tasks.filter((task) => ['BLOCKED', 'BLOCKED_OPTIONAL'].includes(task.derived_status));
  }
  if (filter === 'completed') return tasks.filter((task) => task.derived_status === 'COMPLETED');
  if (filter === 'optional') return tasks.filter((task) => task.optional);
  return tasks;
}

function ensureActive(snapshot, state) {
  if (!snapshot?.tasks?.length) return;
  if (state.activeTaskId && snapshot.tasks.some((task) => task.id === state.activeTaskId)) return;
  const preferred = snapshot.next_action?.task_id
    || snapshot.tasks.find((task) => task.derived_status === 'AVAILABLE')?.id
    || snapshot.tasks[0].id;
  state.activeTaskId = preferred;
}

function renderHeader(snapshot, state) {
  const progress = snapshot.progress;
  const nav = [
    ['tasks', '任务', '⚑'],
    ['resources', '资源库', '▤'],
    ['concepts', '概念掌握', '◎'],
    ['journey', '六周节奏', '◫'],
  ];
  return `
    <header class="wp-hero">
      <div class="wp-hero-copy">
        <div class="wp-eyebrow">WINTER PREPARATION · FOUNDATIONS ONLY · NO SPRING TIMETABLE</div>
        <h1>${esc(snapshot.project.title)}</h1>
        <p>${esc(snapshot.project.objective)}</p>
        ${state.openFullWorkspace ? '<button type="button" class="wp-btn quiet wp-full-workspace" data-wp-action="open-full-workspace">打开完整 Learning 工作区</button>' : ''}
      </div>
      <div class="wp-hero-stats" aria-label="Winter plan summary">
        <div><b>${esc(snapshot.plan.weeks)}</b><span>flexible weeks</span></div>
        <div><b>8–10h</b><span>target / week</span></div>
        <div><b>${progress.completed_required}/${progress.required_total}</b><span>tasks with evidence</span></div>
        <div><b>${formatMinutes(progress.total_required_minutes)}</b><span>required workload</span></div>
      </div>
    </header>
    <nav class="wp-subnav" aria-label="Winter learning views">
      ${nav.map(([id, label, icon]) => `
        <button type="button" class="${state.view === id ? 'active' : ''}" data-wp-action="view" data-view="${id}">
          <span>${icon}</span><b>${label}</b>
          ${id === 'tasks' ? `<small>${progress.completed_required}/${progress.required_total}</small>` : ''}
          ${id === 'resources' ? `<small>${snapshot.resources.length}</small>` : ''}
          ${id === 'concepts' ? `<small>${snapshot.progress.mastery_distribution.L1 + snapshot.progress.mastery_distribution.L2 + snapshot.progress.mastery_distribution.L3}/${snapshot.concepts.length} seen</small>` : ''}
          ${id === 'journey' ? '<small>W1–W6</small>' : ''}
        </button>`).join('')}
    </nav>`;
}

function renderTaskRail(snapshot, state) {
  const progress = snapshot.progress;
  const filters = [
    ['focus', '聚焦', filterTasks(snapshot, 'focus').length],
    ['all', '全部', snapshot.tasks.length],
    ['blocked', '先修未满足', filterTasks(snapshot, 'blocked').length],
    ['review', '需复习/补证据', filterTasks(snapshot, 'review').length],
    ['completed', '已完成', filterTasks(snapshot, 'completed').length],
    ['optional', '可选探索', filterTasks(snapshot, 'optional').length],
  ];
  const rows = filterTasks(snapshot, state.filter)
    .slice()
    .sort((a, b) => a.priority - b.priority);
  return `
    <aside class="wp-task-rail" aria-label="Learning tasks">
      <div class="wp-rail-head">
        <div>
          <span class="wp-kicker">LEARNING TASKS</span>
          <h2>先选一个任务</h2>
        </div>
        <span class="wp-count-pill">${progress.available_required} 可做</span>
      </div>
      <div class="wp-filters" role="group" aria-label="Task filters">
        ${filters.map(([id, label, count]) => `
          <button type="button" class="${state.filter === id ? 'active' : ''}" data-wp-action="filter" data-filter="${id}">
            ${esc(label)} <span>${count}</span>
          </button>`).join('')}
      </div>
      <div class="wp-task-list">
        ${rows.length ? rows.map((task) => `
          <div class="wp-task-row ${task.id === state.activeTaskId ? 'active' : ''} ${task.optional ? 'optional' : ''}">
            <button type="button" class="wp-task-select" data-wp-action="select-task" data-task-id="${esc(task.id)}">
              <span class="wp-task-code">${esc(task.task_key)}</span>
              <span class="wp-task-main">
                <b>${esc(task.title)}</b>
                <small>${esc(trackName(snapshot, task.track_id))} · ${taskDuration(task)}</small>
                ${task.blocked_by_task_keys.length ? `<em>等待 ${esc(task.blocked_by_task_keys.join(' · '))}</em>` : ''}
              </span>
              ${statusBadge(task.derived_status)}
            </button>
            ${task.optional ? '<span class="wp-optional-tag">OPTIONAL</span>' : ''}
          </div>`).join('') : `<div class="wp-empty"><b>这个筛选下没有任务</b><span>换个筛选，或到「六周节奏」查看整体安排。</span></div>`}
      </div>
    </aside>`;
}

function renderEvidenceForm(task) {
  return `
    <form class="wp-evidence-form" id="wp-evidence-form" data-task-id="${esc(task.id)}">
      <div class="wp-form-grid">
        <label>证据类型
          <select name="evidence_type" required>
            ${Object.entries(EVIDENCE_TYPES).map(([value, label]) => `<option value="${value}">${esc(label)}</option>`).join('')}
          </select>
        </label>
        <label>结果
          <select name="outcome" required>
            <option value="SUCCESSFUL">SUCCESSFUL · 已达成</option>
            <option value="NEEDS_REWORK">NEEDS_REWORK · 需要再练</option>
          </select>
        </label>
        <label>问题情境
          <select name="scope" required>
            <option value="STANDARD">STANDARD · 标准题/熟悉情境</option>
            <option value="UNFAMILIAR">UNFAMILIAR · 未见过的新情境</option>
          </select>
        </label>
        <label>证据可支持到
          <select name="target_level" required>
            <option value="1">L1 · 能解释</option>
            <option value="2">L2 · 独立解标准题</option>
            <option value="3">L3 · 迁移到新问题</option>
          </select>
        </label>
        <label>核验方式
          <select name="verification">
            <option value="SELF_CHECK">SELF_CHECK · 我的自检记录</option>
            <option value="PEER_OR_TUTOR_REVIEWED">PEER_OR_TUTOR_REVIEWED · 已由他人复核</option>
          </select>
        </label>
        <label>证据标题（可选）
          <input name="title" maxlength="240" placeholder="例如：归纳法练习 1–3">
        </label>
      </div>
      <fieldset class="wp-concept-checks">
        <legend>这份证据实际证明了哪些概念？ <small>只选真正被这份产出支持的概念</small></legend>
        <div>
          ${task.linked_concepts.map((concept) => `
            <label>
              <input type="checkbox" name="concept_ids" value="${esc(concept.id)}">
              <span>${esc(concept.title)} <small>L${concept.mastery_level} → 目标 L${concept.target_level}</small></span>
            </label>`).join('')}
        </div>
      </fieldset>
      <label class="wp-wide">原始产出 / 证据内容 <span class="wp-required">必填</span>
        <textarea name="content" required minlength="10" rows="7" placeholder="粘贴解答、实现说明、测试结果、解释提纲或复盘要点。这里保存的是你的原始产出，不是自动生成的掌握结论。"></textarea>
      </label>
      <label class="wp-wide">反思 / 仍需复习的点（可选）
        <textarea name="reflection" rows="3" placeholder="写下不确定、易错或下一次要换什么情境验证。"></textarea>
      </label>
      <div class="wp-rule-note">
        <b>证据规则</b>
        <span>L1：解释/书面解答/复习；L2：书面解答/练习/实现/复习，且为标准情境；L3：成功解决未见过的新情境。NEEDS_REWORK 只标需复习，不升级。保存证据不会自动完成任务。</span>
      </div>
      <div class="wp-form-actions">
        <button type="submit" class="wp-btn primary">保存证据并重算掌握度</button>
        <button type="button" class="wp-btn quiet" data-wp-action="cancel-evidence">取消</button>
      </div>
    </form>`;
}

function renderTaskDetail(snapshot, state, task) {
  const completed = task.derived_status === 'COMPLETED';
  const blocked = ['BLOCKED', 'BLOCKED_OPTIONAL'].includes(task.derived_status);
  const successful = task.successful_evidence_count > 0;
  const canStart = !completed && !blocked && task.derived_status !== 'IN_PROGRESS';
  const canReview = task.evidence_count > 0 || ['IN_PROGRESS', 'NEEDS_REVIEW', 'COMPLETED'].includes(task.derived_status);
  const canComplete = !completed && !blocked && successful;

  const resources = task.resources.length ? task.resources.map((resource) => {
    const meta = ORIGIN[resource.origin] || { cls: 'pending' };
    return `
      <article class="wp-resource-link ${meta.cls}">
        <div class="wp-resource-top">
          ${originBadge(resource)}
          <span class="wp-course-code">${esc(resource.course_code || 'REFERENCE')}</span>
          ${resource.status === 'PENDING' ? '<span class="wp-pending">PENDING</span>' : ''}
        </div>
        <b>${esc(resource.title)}</b>
        <div class="wp-location">${esc(resource.location?.label || '位置未指定')}</div>
        <p>${esc(resource.reading_objective || resource.notes || '')}</p>
        ${resource.notes_origin === 'GENERATED_ANNOTATION'
          ? '<small>阅读目标/提示为生成的学习注解，不是原文摘录。</small>' : ''}
      </article>`;
  }).join('') : '<div class="wp-muted">未关联资源</div>';

  const prerequisites = task.prerequisite_tasks.length
    ? task.prerequisite_tasks.map((item) => `
        <button type="button" class="wp-inline-task ${item.completed ? 'done' : ''}" data-wp-action="select-task" data-task-id="${esc(item.id)}">
          <span>${esc(item.task_key)}</span>${esc(item.title)}<i>${item.completed ? '已完成' : '未完成'}</i>
        </button>`).join('')
    : '<span class="wp-muted">无先修任务</span>';
  const prerequisiteConcepts = task.prerequisite_concepts.length
    ? task.prerequisite_concepts.map((concept) => `
        <span class="wp-concept-chip">${esc(concept.title)} · L${concept.mastery_level}</span>`).join('')
    : '<span class="wp-muted">无需预先掌握的概念</span>';

  const linkedConcepts = task.linked_concepts.map((concept) => `
    <div class="wp-concept-line">
      <div><b>${esc(concept.title)}</b><small>目标 L${concept.target_level}${concept.needs_review ? ' · 需要复习' : ''}</small></div>
      ${masteryBlocks(concept.mastery_level, concept.target_level)}
      <span>${esc(MASTERY[concept.mastery_level])}</span>
    </div>`).join('');
  const relatedTasks = task.related_tasks.length ? task.related_tasks.map((item) => `
    <button type="button" class="wp-related" data-wp-action="select-task" data-task-id="${esc(item.id)}">
      <span>${esc(item.task_key)}</span>
      <b>${esc(item.title)}</b>
      <small>${item.relation === 'PREREQUISITE_TASK' ? '先修' : item.relation === 'DEPENDENT_TASK' ? '后续任务' : `共享概念 · ${esc(item.shared_concepts.join(' / '))}`}</small>
    </button>`).join('') : '<span class="wp-muted">暂无关联任务</span>';

  const evidence = task.evidence.length ? task.evidence.map((item) => `
    <article class="wp-evidence-item ${item.outcome === 'NEEDS_REWORK' ? 'rework' : 'success'}">
      <div>
        <span class="wp-evidence-outcome">${item.outcome === 'SUCCESSFUL' ? 'SUCCESSFUL' : 'NEEDS REWORK'}</span>
        <b>${esc(item.title || EVIDENCE_TYPES[item.evidence_type] || item.evidence_type)}</b>
        <small>${esc(item.evidence_type)} · scope ${esc(item.scope)} · target L${item.target_level} · ${esc(item.verification)} · USER_REPORTED</small>
      </div>
      <p>${esc(item.content_excerpt)}${item.content_truncated ? '…' : ''}</p>
      <div class="wp-evidence-concepts">${item.concepts.map((concept) => `<span>${esc(concept.title)}</span>`).join('')}</div>
      ${item.reflection ? `<blockquote>${esc(item.reflection)}</blockquote>` : ''}
    </article>`).join('') : '<div class="wp-empty compact"><b>还没有证据</b><span>先开始任务，再保存一次原始解答、练习、实现、解释或复盘。</span></div>';

  return `
    <section class="wp-detail" aria-label="Selected task detail">
      <div class="wp-detail-head">
        <div class="wp-detail-title">
          <div class="wp-task-ident">
            <span class="wp-task-code large">${esc(task.task_key)}</span>
            ${statusBadge(task.derived_status)}
            ${task.optional ? '<span class="wp-optional-tag static">OPTIONAL EXPLORATION</span>' : ''}
          </div>
          <h2>${esc(task.title)}</h2>
          <div class="wp-detail-meta">
            <span>${esc(trackName(snapshot, task.track_id))}</span>
            <span>${taskDuration(task)}</span>
            <span>${task.suggested_week ? `建议节奏 · Week ${task.suggested_week}` : '可选 · 不占 required workload'}</span>
          </div>
        </div>
        <div class="wp-detail-actions">
          ${task.optional ? '' : `
            <button type="button" class="wp-icon-btn" data-wp-action="move-task" data-direction="up" ${task.can_move_up ? '' : 'disabled'} title="在本 track 中上移" aria-label="Move task up">↑</button>
            <button type="button" class="wp-icon-btn" data-wp-action="move-task" data-direction="down" ${task.can_move_down ? '' : 'disabled'} title="在本 track 中下移" aria-label="Move task down">↓</button>`}
          <button type="button" class="wp-btn primary" data-wp-action="workflow" data-workflow="IN_PROGRESS" ${canStart ? '' : 'disabled'}>
            ${completed ? '已完成' : '开始 / 继续'}
          </button>
          <button type="button" class="wp-btn warn" data-wp-action="workflow" data-workflow="NEEDS_REVIEW" ${canReview && !completed ? '' : 'disabled'}>需要复习</button>
          <button type="button" class="wp-btn success" data-wp-action="workflow" data-workflow="COMPLETED" ${canComplete ? '' : 'disabled'} title="${successful ? '成功证据已存在' : '先保存成功证据'}">
            ${completed ? '已完成 · 有证据' : '完成任务'}
          </button>
        </div>
      </div>
      ${blocked ? `<div class="wp-block-banner"><b>先完成：</b>${task.prerequisite_tasks.filter((item) => !item.completed).map((item) => `${esc(item.task_key)} · ${esc(item.title)}`).join('；')}</div>` : ''}
      ${task.evidence_missing ? '<div class="wp-block-banner"><b>证据缺口：</b>任务已开始但没有成功证据；完成按钮保持锁定。</div>' : ''}

      <div class="wp-detail-grid">
        <div class="wp-detail-main">
          <section class="wp-block"><span class="wp-kicker">01 · LEARNING OBJECTIVE</span><h3>学习目标</h3><p>${esc(task.objective)}</p></section>
          <section class="wp-block why"><span class="wp-kicker">02 · WHY IT MATTERS</span><h3>为什么这个任务重要</h3><p>${esc(task.why_matters)}</p></section>
          <section class="wp-block"><span class="wp-kicker">03 · PREREQUISITES</span><h3>前置概念与先修任务</h3>
            <div class="wp-stack"><div class="wp-label">先修任务</div><div class="wp-task-links">${prerequisites}</div></div>
            <div class="wp-stack"><div class="wp-label">先修概念</div><div class="wp-chip-wrap">${prerequisiteConcepts}</div></div>
          </section>
          <section class="wp-block"><span class="wp-kicker">04 · RESOURCES</span><h3>关联讲义与资源</h3><div class="wp-resource-links">${resources}</div></section>
          <section class="wp-block"><span class="wp-kicker">05 · RECOMMENDED STEPS</span><h3>推荐学习步骤</h3><ol class="wp-steps">${task.steps.map((item) => `<li>${esc(item)}</li>`).join('')}</ol></section>
          <section class="wp-block two-col"><div><span class="wp-kicker">06 · REQUIRED EXERCISES</span><h3>要求练习</h3><ul class="wp-check-list">${task.required_exercises.map((item) => `<li>${esc(item)}</li>`).join('')}</ul></div>
            <div><span class="wp-kicker">07 · EXPECTED OUTPUT</span><h3>预期产出</h3><p class="wp-output">${esc(task.expected_output)}</p></div></section>
          <section class="wp-block"><span class="wp-kicker">08 · ACCEPTANCE CRITERIA</span><h3>完成标准</h3><ul class="wp-accept">${task.acceptance_criteria.map((item) => `<li>${esc(item)}</li>`).join('')}</ul></section>
        </div>
        <aside class="wp-detail-side">
          <section class="wp-block"><span class="wp-kicker">09 · LINKS</span><h3>关联概念与任务</h3><div class="wp-concept-lines">${linkedConcepts}</div><div class="wp-related-list">${relatedTasks}</div></section>
          <section class="wp-block evidence-block"><span class="wp-kicker">10 · PROGRESS &amp; MASTERY EVIDENCE</span><h3>进度与掌握证据</h3>
            <div class="wp-evidence-summary"><div><b>${task.successful_evidence_count}</b><span>成功证据</span></div><div><b>${task.evidence_count}</b><span>全部记录</span></div><div><b>${task.required_exercises.length}</b><span>要求练习</span></div></div>
            <p class="wp-muted small">任务状态只表示 workflow；概念等级只由下方证据与明确选择的概念决定。二者分开计算。</p>
            <button type="button" class="wp-btn primary wide" data-wp-action="toggle-evidence" ${blocked ? 'disabled' : ''}>${state.evidenceOpen ? '收起证据表单' : '＋ 记录掌握证据'}</button>
            ${blocked ? '<p class="wp-muted small">先完成先修任务后才能为它记录新证据。</p>' : ''}
            ${state.evidenceOpen && !blocked ? renderEvidenceForm(task) : ''}
            <div class="wp-evidence-list">${evidence}</div>
          </section>
        </aside>
      </div>
    </section>`;
}

function renderTaskSide(snapshot, state) {
  const p = snapshot.progress;
  const next = snapshot.next_action;
  const weak = (snapshot.weak_concepts || []).slice(0, 6);
  const review = snapshot.review_concepts || [];
  const missing = snapshot.evidence_missing || [];
  return `
    <aside class="wp-task-side" aria-label="Learning process">
      <section class="wp-side-card next">
        <span class="wp-kicker">NEXT USEFUL ACTION</span>
        <h3>${esc(next.title)}</h3>
        <p>${esc(next.reason)}</p>
        ${next.task_id ? `<button type="button" class="wp-btn primary wide" data-wp-action="select-task" data-task-id="${esc(next.task_id)}">打开当前任务 →</button>` : ''}
      </section>
      <section class="wp-side-card">
        <div class="wp-side-title"><span class="wp-kicker">EVIDENCE-BACKED PROGRESS</span><b>${p.completed_required}/${p.required_total}</b></div>
        <div class="wp-progress-track"><i style="width:${p.required_total ? (100 * p.completed_required / p.required_total).toFixed(1) : 0}%"></i></div>
        <div class="wp-mini-stats">
          <div><b>${formatMinutes(p.completed_required_minutes)}</b><span>已完成任务预算</span></div>
          <div><b>${p.evidence_recorded}</b><span>Evidence 记录</span></div>
          <div><b>${p.needs_review_required}</b><span>需复习任务</span></div>
          <div><b>${snapshot.blocked.length}</b><span>先修受阻</span></div>
        </div>
        <p class="wp-muted small">完成进度来自“有成功证据的任务”；不是阅读页数，也不是掌握百分比。</p>
      </section>
      <section class="wp-side-card">
        <span class="wp-kicker">CONCEPT MASTERY · SEPARATE LAYER</span>
        <div class="wp-mastery-bars">
          ${[0, 1, 2, 3].map((level) => `
            <div><span>L${level}</span><i><b style="width:${snapshot.concepts.length ? (100 * p.mastery_distribution[`L${level}`] / snapshot.concepts.length).toFixed(1) : 0}%"></b></i><strong>${p.mastery_distribution[`L${level}`]}</strong></div>`).join('')}
        </div>
        <button type="button" class="wp-text-btn" data-wp-action="view" data-view="concepts">查看全部 ${snapshot.concepts.length} 个概念 →</button>
      </section>
      <section class="wp-side-card">
        <span class="wp-kicker">REVIEW QUEUE</span>
        ${review.length ? `<div class="wp-review-list">${review.slice(0, 4).map((item) => `<button type="button" data-wp-action="view-concept" data-concept-key="${esc(item.concept_key)}"><b>${esc(item.title)}</b><small>${esc(item.last_review_note || '需要新证据')}</small></button>`).join('')}</div>` : '<p class="wp-muted">暂无被标记为 NEEDS_REWORK 的概念。首次证据会从 L0 开始推动。</p>'}
        ${missing.length ? `<div class="wp-missing"><b>证据缺口</b><span>${missing.slice(0, 8).map(esc).join(' · ')}</span></div>` : ''}
      </section>
      <section class="wp-side-card compact-links">
        <button type="button" data-wp-action="view" data-view="resources"><span>▤</span><b>中心资源库</b><small>${snapshot.resources.length} 个来源，含待补充项</small></button>
        <button type="button" data-wp-action="view" data-view="journey"><span>◫</span><b>六周弹性节奏</b><small>不生成每日硬排程</small></button>
      </section>
    </aside>`;
}

function renderTasksView(snapshot, state) {
  ensureActive(snapshot, state);
  const task = snapshot.tasks.find((item) => item.id === state.activeTaskId) || snapshot.tasks[0];
  return `<div class="wp-workspace">${renderTaskRail(snapshot, state)}${renderTaskDetail(snapshot, state, task)}${renderTaskSide(snapshot, state)}</div>`;
}

function renderResources(snapshot, state) {
  const filters = [
    ['all', '全部'],
    ['ORIGINAL_MATERIAL', '原始讲义'],
    ['OFFICIAL_SOURCE', '官方课程简介'],
    ['PENDING', '待补充'],
  ];
  const rows = snapshot.resources.filter((resource) => (
    state.resourceFilter === 'all'
    || resource.origin === state.resourceFilter
    || (state.resourceFilter === 'PENDING' && resource.status === 'PENDING')
  ));
  return `
    <section class="wp-page">
      <div class="wp-page-head">
        <div><span class="wp-kicker">CENTRAL RESOURCE LIBRARY</span><h2>一个来源，多个任务引用</h2><p>原始讲义、官方课程简介和生成的学习提示严格分开。MATH1860J 原始 PDF 只有一条 Resource 记录；缺失的官方材料保持 PENDING，不伪造文件或链接。</p></div>
        <div class="wp-filter-pills">${filters.map(([id, label]) => `<button type="button" class="${state.resourceFilter === id ? 'active' : ''}" data-wp-action="resource-filter" data-filter="${id}">${label}</button>`).join('')}</div>
      </div>
      <div class="wp-resource-grid">
        ${rows.map((resource) => `
          <article class="wp-resource-card ${resource.status === 'PENDING' ? 'pending' : ''}">
            <div class="wp-resource-top">${originBadge(resource)}<span class="wp-course-code">${esc(resource.course_code)}</span><span class="wp-resource-type">${esc(resource.resource_type)}</span></div>
            <h3>${esc(resource.title)}</h3>
            <div class="wp-source-line"><b>来源</b><span>${esc(resource.source_name || '未提供官方来源')}</span></div>
            ${resource.source_url ? `<a class="wp-source-url" href="${esc(resource.source_url)}" target="_blank" rel="noopener">打开官方课程简介 ↗</a>` : ''}
            ${resource.file_name ? `<div class="wp-file-proof"><span>${esc(resource.file_name)}</span><small>${Number(resource.size_bytes || 0).toLocaleString()} bytes · SHA-256 ${esc(resource.sha256 || '')}</small></div>` : ''}
            <div class="wp-bindings">
              ${(resource.bindings || []).map((binding) => `
                <div class="wp-binding">
                  <div><span class="wp-location">${esc(binding.location?.label || '位置未指定')}</span><span class="wp-task-codes">${(binding.task_keys || []).map((key) => `<button type="button" data-wp-action="select-key" data-task-key="${esc(key)}">${esc(key)}</button>`).join('')}</span></div>
                  <p><b>阅读目标 · 生成注解</b> ${esc(binding.reading_objective)}</p>
                </div>`).join('')}
            </div>
            <div class="wp-origin-note"><b>来源说明</b><p>${esc(resource.availability_note || '')}</p></div>
            <div class="wp-generated-note"><b>生成的学习提示 · 非原文</b><p>${esc(resource.notes || '')}</p></div>
          </article>`).join('')}
      </div>
    </section>`;
}

function renderConcepts(snapshot, state) {
  let rows = snapshot.concepts.slice();
  if (state.conceptFilter === 'weak') rows = rows.filter((item) => item.is_weak);
  if (state.conceptFilter === 'review') rows = rows.filter((item) => item.needs_review);
  if (state.conceptFilter === 'evidence') rows = rows.filter((item) => item.evidence_count > 0);
  const filters = [
    ['all', '全部', snapshot.concepts.length],
    ['weak', '低于目标', snapshot.concepts.filter((item) => item.is_weak).length],
    ['review', '需要复习', snapshot.concepts.filter((item) => item.needs_review).length],
    ['evidence', '已有证据', snapshot.concepts.filter((item) => item.evidence_count > 0).length],
  ];
  return `
    <section class="wp-page">
      <div class="wp-page-head">
        <div><span class="wp-kicker">KNOWLEDGE CONCEPTS · L0 → L3</span><h2>概念层独立于任务</h2><p>Task 完成不会自动升级概念。每一条升级都必须指向原始 Evidence，并记录它支持的概念、证据类型、标准/新情境范围和目标等级。</p></div>
        <div class="wp-filter-pills">${filters.map(([id, label, count]) => `<button type="button" class="${state.conceptFilter === id ? 'active' : ''}" data-wp-action="concept-filter" data-filter="${id}">${label} <span>${count}</span></button>`).join('')}</div>
      </div>
      <div class="wp-mastery-legend">
        ${[0, 1, 2, 3].map((level) => `<div><i class="wp-level-dot l${level}"></i><b>${esc(MASTERY[level])}</b><span>${snapshot.progress.mastery_distribution[`L${level}`]} concepts</span></div>`).join('')}
      </div>
      <div class="wp-concept-grid">
        ${rows.map((concept) => `
          <article class="wp-concept-card ${concept.needs_review ? 'review' : ''} ${concept.is_weak ? 'weak' : ''}" data-concept-key="${esc(concept.concept_key)}">
            <div class="wp-concept-head">
              <div><span class="wp-kicker">${esc(concept.concept_key)}</span><h3>${esc(concept.title)}</h3></div>
              <div class="wp-level-label"><b>${esc(MASTERY[concept.mastery_level])}</b><small>目标 L${concept.target_level}</small></div>
            </div>
            <p>${esc(concept.summary)}</p>
            <div class="wp-concept-progress">${masteryBlocks(concept.mastery_level, concept.target_level)}<span>${concept.evidence_count} 条证据${concept.needs_review ? ' · NEEDS REVIEW' : ''}</span></div>
            ${concept.last_review_note ? `<div class="wp-review-note"><b>复习提示</b>${esc(concept.last_review_note)}</div>` : ''}
            ${concept.mastery_history.length ? `<div class="wp-history"><b>升级轨迹</b>${concept.mastery_history.slice(-3).map((item) => `<span>L${item.from} → L${item.to} · ${esc(item.verification)} · ${esc(item.recorded_at.slice(0, 10))}</span>`).join('')}</div>` : ''}
            <div class="wp-concept-tasks"><span>关联任务</span>${(concept.linked_task_keys || []).map((key) => `<button type="button" data-wp-action="select-key" data-task-key="${esc(key)}">${esc(key)}</button>`).join('')}</div>
          </article>`).join('') || '<div class="wp-empty"><b>没有符合条件的概念</b><span>记录一次证据后再回来查看。</span></div>'}
      </div>
    </section>`;
}

function renderJourney(snapshot, state) {
  const taskById = Object.fromEntries(snapshot.tasks.map((task) => [task.id, task]));
  return `
    <section class="wp-page">
      <div class="wp-page-head">
        <div><span class="wp-kicker">FLEXIBLE SIX-WEEK FRAMEWORK</span><h2>有节奏，没有每日硬排程</h2><p>每周只给 8–10 小时的目标带和一个建议任务组合。任务可依据先修与精力在 track 内调整顺序；系统不写 Calendar，也不生成春季课表。</p></div>
        <div class="wp-scope-seal"><b>WINTER ONLY</b><span>spring_timetable_created = false</span></div>
      </div>
      <div class="wp-week-grid">
        ${snapshot.journey.map((week) => `
          <article class="wp-week-card ${week.mostly_completed ? 'done' : ''}">
            <div class="wp-week-head"><span class="wp-kicker">${esc(week.label)}</span><b>${formatMinutes(week.planned_minutes)}</b><small>target ${formatMinutes(week.target_min_minutes)}–${formatMinutes(week.target_max_minutes)}</small></div>
            <div class="wp-progress-track"><i style="width:${week.planned_minutes ? (100 * week.completed_minutes / week.planned_minutes).toFixed(1) : 0}%"></i></div>
            <div class="wp-week-tasks">
              ${week.task_ids.map((id) => {
                const task = taskById[id];
                return `<button type="button" class="${task.derived_status === 'COMPLETED' ? 'done' : ''}" data-wp-action="select-task" data-task-id="${esc(id)}">
                  <span>${esc(task.task_key)}</span><b>${esc(task.title)}</b><small>${taskDuration(task)} · ${esc(STATUS[task.derived_status]?.label || task.derived_status)}</small>
                </button>`;
              }).join('')}
            </div>
          </article>`).join('')}
      </div>
      <div class="wp-journey-lower">
        <section class="wp-track-summary">
          <span class="wp-kicker">FOUR LEARNING TRACKS</span>
          <h2>四条基础线汇入一个小项目</h2>
          <div class="wp-track-grid">
            ${snapshot.tracks.map((track) => `
              <article>
                <span class="wp-track-icon">${esc(track.icon)}</span>
                <div><h3>${esc(track.title)}</h3><p>${esc(track.purpose)}</p><small>${track.completed_count}/${track.required_count} tasks · ${formatMinutes(track.required_minutes)}</small></div>
              </article>`).join('')}
          </div>
        </section>
        <section class="wp-integration-card">
          <span class="wp-kicker">ONE SMALL INTEGRATION PROJECT</span>
          <h2>${esc(snapshot.integration_project.title)}</h2>
          <p>${esc(snapshot.integration_project.description)}</p>
          <div class="wp-integration-tasks">
            ${snapshot.integration_project.tasks.map((task) => `<button type="button" data-wp-action="select-task" data-task-id="${esc(task.id)}"><span>${esc(task.task_key)}</span><b>${esc(task.title)}</b><small>${taskDuration(task)} · ${esc(STATUS[task.derived_status]?.label || task.derived_status)}</small></button>`).join('')}
          </div>
          <div class="wp-boundary"><b>明确不做</b><span>AVL / 红黑树、进阶图算法、哈希策略与动态规划不进入 winter core；只保留前面的基础任务。</span></div>
        </section>
      </div>
    </section>`;
}

export function renderWinterApp(snapshot, state = {}) {
  const normalized = {
    view: 'tasks', filter: 'focus', activeTaskId: '', evidenceOpen: false,
    resourceFilter: 'all', conceptFilter: 'all', notice: null, busy: false,
    ...state,
  };
  if (!snapshot?.initialized) {
    const preview = snapshot?.preview || {};
    return `
      <div class="wp-shell wp-init">
        <div class="wp-eyebrow">WINTER PREPARATION · FOUNDATIONS ONLY</div>
        <h1>${esc(preview.title || 'Winter Preparation')}</h1>
        <p>建立一个任务优先的六周冬备学习环境：四 tracks、中心资源库、独立概念层和 Evidence-based mastery。初始化不会创建任何 Evidence 或完成任何任务。</p>
        <div class="wp-init-stats"><div><b>${preview.tasks || 43}</b><span>learning tasks</span></div><div><b>${preview.resources || 9}</b><span>resources</span></div><div><b>${preview.concepts || 45}</b><span>concepts</span></div><div><b>${preview.weeks || 6}</b><span>flexible weeks</span></div></div>
        <button type="button" class="wp-btn primary xl" data-wp-action="initialize" ${normalized.busy ? 'disabled' : ''}>初始化 Winter Preparation</button>
        ${normalized.openFullWorkspace ? '<button type="button" class="wp-btn quiet xl wp-full-workspace" data-wp-action="open-full-workspace">打开完整 Learning 工作区</button>' : ''}
      </div>`;
  }
  const body = normalized.view === 'resources' ? renderResources(snapshot, normalized)
    : normalized.view === 'concepts' ? renderConcepts(snapshot, normalized)
      : normalized.view === 'journey' ? renderJourney(snapshot, normalized)
        : renderTasksView(snapshot, normalized);
  return `
    <div class="wp-shell ${normalized.busy ? 'is-busy' : ''}" data-wp-view="${normalized.view}">
      ${renderHeader(snapshot, normalized)}
      ${normalized.notice ? `<div class="wp-notice ${normalized.notice.kind || 'info'}" role="status"><span>${esc(normalized.notice.text)}</span><button type="button" aria-label="Dismiss" data-wp-action="dismiss-notice">×</button></div>` : ''}
      ${body}
    </div>`;
}

export async function mountLearningWinter(host, ctx = {}) {
  if (!host) return;
  if (host.__winterCleanup) host.__winterCleanup();
  const state = {
    view: 'tasks',
    filter: 'focus',
    activeTaskId: '',
    evidenceOpen: false,
    resourceFilter: 'all',
    conceptFilter: 'all',
    notice: null,
    busy: false,
    snapshot: null,
    openFullWorkspace: typeof ctx.openFullWorkspace === 'function' ? ctx.openFullWorkspace : null,
  };
  const toast = typeof ctx.toast === 'function' ? ctx.toast : () => {};
  const api = ctx.api;

  async function request(method, path, body) {
    if (typeof api !== 'function') throw new Error('Cairn API 不可用');
    const response = await api(method, path, body);
    if (!response || response.ok === false) {
      throw new Error(response?.error || 'University OS Learning 请求失败');
    }
    return response.data;
  }

  function render() {
    if (!state.snapshot) return;
    host.innerHTML = renderWinterApp(state.snapshot, state);
  }

  function setBusy(value) {
    state.busy = value;
    host.dataset.busy = value ? 'true' : 'false';
    host.querySelectorAll('button, select, input, textarea').forEach((node) => {
      if (value) {
        if (!node.disabled) node.dataset.wpWasEnabled = 'true';
        node.disabled = true;
      } else if (node.dataset.wpWasEnabled === 'true') {
        node.disabled = false;
        delete node.dataset.wpWasEnabled;
      }
    });
  }

  async function runAction(task, successText) {
    if (state.busy) return;
    setBusy(true);
    try {
      state.snapshot = await task();
      ensureActive(state.snapshot, state);
      state.notice = { kind: 'success', text: typeof successText === 'function' ? successText(state.snapshot) : successText };
      if (state.notice.text) toast(state.notice.text, 'green');
    } catch (error) {
      state.notice = { kind: 'error', text: error.message || '操作失败' };
      toast(state.notice.text, 'red');
    } finally {
      state.busy = false;
      delete host.dataset.busy;
      render();
    }
  }

  async function load() {
    try {
      state.snapshot = await request('GET', '/api/learning/winter');
      ensureActive(state.snapshot, state);
    } catch (error) {
      state.snapshot = {
        initialized: false,
        preview: {},
        load_error: error.message || '读取 Winter Preparation 失败',
      };
      state.notice = { kind: 'error', text: state.snapshot.load_error };
    }
    render();
  }

  const onClick = (event) => {
    const target = event.target.closest?.('[data-wp-action]');
    if (!target || state.busy) return;
    const action = target.dataset.wpAction;
    if (action === 'open-full-workspace') {
      state.openFullWorkspace?.();
      return;
    }
    if (action === 'initialize') {
      runAction(() => request('POST', '/api/learning/winter/bootstrap'), 'Winter Preparation 已初始化；尚无 Evidence 或已完成任务。');
      return;
    }
    if (action === 'dismiss-notice') {
      state.notice = null;
      render();
      return;
    }
    if (action === 'view') {
      state.view = target.dataset.view;
      state.evidenceOpen = false;
      state.notice = null;
      render();
      return;
    }
    if (action === 'filter') {
      state.filter = target.dataset.filter;
      state.evidenceOpen = false;
      render();
      return;
    }
    if (action === 'resource-filter') {
      state.resourceFilter = target.dataset.filter;
      render();
      return;
    }
    if (action === 'concept-filter') {
      state.conceptFilter = target.dataset.filter;
      render();
      return;
    }
    if (action === 'view-concept') {
      state.view = 'concepts';
      state.conceptFilter = 'review';
      state.notice = null;
      render();
      const node = Array.from(host.querySelectorAll('[data-concept-key]'))
        .find((item) => item.dataset.conceptKey === target.dataset.conceptKey);
      node?.scrollIntoView?.({ block: 'center', behavior: 'smooth' });
      return;
    }
    if (action === 'select-task' || action === 'select-key') {
      const task = action === 'select-task'
        ? state.snapshot.tasks.find((item) => item.id === target.dataset.taskId)
        : state.snapshot.tasks.find((item) => item.task_key === target.dataset.taskKey);
      if (!task) return;
      state.activeTaskId = task.id;
      state.view = 'tasks';
      state.evidenceOpen = false;
      state.notice = null;
      render();
      host.querySelector('.wp-detail-head')?.scrollIntoView?.({ block: 'start', behavior: 'smooth' });
      return;
    }
    if (action === 'toggle-evidence') {
      state.evidenceOpen = !state.evidenceOpen;
      render();
      host.querySelector(state.evidenceOpen ? '#wp-evidence-form textarea' : '.wp-detail-head')
        ?.scrollIntoView?.({ block: 'center', behavior: 'smooth' });
      return;
    }
    if (action === 'cancel-evidence') {
      state.evidenceOpen = false;
      render();
      return;
    }
    if (action === 'workflow') {
      const taskId = state.activeTaskId;
      const workflow = target.dataset.workflow;
      const success = workflow === 'COMPLETED'
        ? '任务已完成；概念掌握度没有被自动改写。'
        : workflow === 'NEEDS_REVIEW' ? '任务已标记为需要复习。' : '任务已进入进行中。';
      runAction(
        () => request('POST', `/api/learning/winter/tasks/${encodeURIComponent(taskId)}/workflow`, { workflow_state: workflow }),
        success,
      );
      return;
    }
    if (action === 'move-task') {
      const task = state.snapshot.tasks.find((item) => item.id === state.activeTaskId);
      if (!task) return;
      const movable = state.snapshot.tasks
        .filter((item) => item.track_id === task.track_id && !item.optional)
        .slice()
        .sort((a, b) => a.order - b.order);
      const index = movable.findIndex((item) => item.id === task.id);
      const other = target.dataset.direction === 'up' ? index - 1 : index + 1;
      if (index < 0 || other < 0 || other >= movable.length) return;
      [movable[index], movable[other]] = [movable[other], movable[index]];
      runAction(
        () => request('POST', `/api/learning/winter/tracks/${encodeURIComponent(task.track_id)}/reorder`, {
          ordered_task_ids: movable.map((item) => item.id),
        }),
        '推荐顺序已保存；先修依赖仍然有效。',
      );
    }
  };

  const onSubmit = (event) => {
    if (event.target?.id !== 'wp-evidence-form') return;
    event.preventDefault();
    if (state.busy) return;
    const form = event.target;
    const data = new FormData(form);
    const conceptIds = data.getAll('concept_ids');
    if (!conceptIds.length) {
      state.notice = { kind: 'error', text: '请至少选择一个这份证据真正支持的概念。' };
      render();
      return;
    }
    const payload = {
      task_id: form.dataset.taskId,
      evidence_type: data.get('evidence_type'),
      outcome: data.get('outcome'),
      scope: data.get('scope'),
      target_level: Number(data.get('target_level')),
      verification: data.get('verification'),
      title: data.get('title') || '',
      content: data.get('content') || '',
      reflection: data.get('reflection') || '',
      concept_ids: conceptIds,
    };
    setBusy(true);
    request('POST', '/api/learning/winter/evidence', payload)
      .then((snapshot) => {
        state.snapshot = snapshot;
        state.evidenceOpen = false;
        const action = snapshot.last_action || {};
        const changes = (action.concept_changes || [])
          .map((item) => `${item.concept_key}: L${item.from}→L${item.to}`)
          .join('，');
        state.notice = {
          kind: 'success',
          text: `证据已写入 University OS（${action.evidence_id || 'saved'}）。${changes || '未产生等级变化'}；任务仍未自动完成。`,
        };
        toast(state.notice.text, 'green');
      })
      .catch((error) => {
        state.notice = { kind: 'error', text: error.message || '证据保存失败' };
        toast(state.notice.text, 'red');
      })
      .finally(() => {
        state.busy = false;
        delete host.dataset.busy;
        render();
      });
  };

  host.addEventListener('click', onClick);
  host.addEventListener('submit', onSubmit);
  host.__winterCleanup = () => {
    host.removeEventListener('click', onClick);
    host.removeEventListener('submit', onSubmit);
  };
  await load();
  if (state.snapshot?.load_error) {
    host.querySelector('.wp-shell')?.insertAdjacentHTML('beforeend', `<div class="wp-load-error">${esc(state.snapshot.load_error)}</div>`);
  }
}
