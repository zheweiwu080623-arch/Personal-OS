// Natural-language Learning Prompt Compiler UI.
// Compilation is deterministic and local; only "Send to Agent" invokes the
// existing University OS Agent Gateway once.

import { renderLearningInline, renderLearningMarkdown } from './learning-render.js';

const TASK_TYPES = [
  'EXPLAIN_CONCEPT',
  'DERIVE_MATHEMATICS',
  'SOLVE_PROBLEM',
  'DEBUG_CODE',
  'ANALYZE_SYSTEM',
  'CREATE_EXERCISE',
  'ASSESS_MASTERY',
  'BUILD_LEARNING_PATH',
  'MAP_KNOWLEDGE',
  'FIND_LEARNING_RESOURCES',
  'RESEARCH_GUIDANCE',
  'REVIEW_LEARNING_EVIDENCE',
  'TEACH_THEN_ASSESS',
];

const ROLE_BY_TASK = {
  EXPLAIN_CONCEPT: 'tutor',
  DERIVE_MATHEMATICS: 'tutor',
  SOLVE_PROBLEM: 'tutor',
  DEBUG_CODE: 'tutor',
  ANALYZE_SYSTEM: 'tutor',
  CREATE_EXERCISE: 'examiner',
  ASSESS_MASTERY: 'examiner',
  BUILD_LEARNING_PATH: 'mapper',
  MAP_KNOWLEDGE: 'mapper',
  FIND_LEARNING_RESOURCES: 'mapper',
  RESEARCH_GUIDANCE: 'mapper',
  REVIEW_LEARNING_EVIDENCE: 'examiner',
  TEACH_THEN_ASSESS: 'tutor_then_examiner',
};

const state = {
  home: null,
  interaction: null,
  history: [],
  proposals: [],
  proposal: null,
  busy: false,
};

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (char) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[char]));
}

function roleLabel(role) {
  return {
    tutor: 'Tutor · 教学',
    examiner: 'Examiner · 独立考核',
    mapper: 'Mapper · 知识地图',
    tutor_then_examiner: 'Tutor → Examiner · 先教后考',
    mapper_then_tutor: 'Mapper → Tutor · 先建项再写手册',
  }[role] || role || 'UNKNOWN';
}

function projectOptions(home, selected) {
  return (home?.projects || []).map((project) => (
    `<option value="${esc(project.id)}" ${project.id === selected ? 'selected' : ''}>${esc(project.title)}</option>`
  )).join('');
}

function unitOptions(projects, projectId, selected) {
  const project = (projects || []).find((row) => row.id === projectId);
  return (project?.units || []).map((unit) => (
    `<option value="${esc(unit.id)}" ${unit.id === selected ? 'selected' : ''}>${esc(unit.title)}</option>`
  )).join('');
}

function interpretationCard(interaction) {
  if (!interaction) return '';
  const spec = interaction.task_spec || {};
  const view = interaction.interpretation || {
    task_type: spec.task_type,
    selected_agent_role: spec.selected_agent_role,
    learning_objective: spec.learning_objective,
    context_used: [],
    unknowns: spec.unresolved_questions || [],
  };
  const result = interaction.result;
  const autoBuild = ['CREATE_LEARNING_PROJECT', 'REVISE_LEARNING_PROJECT'].includes(spec.task_type);
  return `
    <section class="card ld-interpretation">
      <div class="ld-card-head">
        <div>
          <div class="lw-kicker">INTERPRETATION</div>
          <h3>${esc(view.task_type)} · ${esc(roleLabel(view.selected_agent_role))}</h3>
        </div>
        <span class="pill ${esc(interaction.status)}">${esc(interaction.status)}</span>
      </div>
      <div class="ld-summary-grid">
        <div><span>学习目标</span><b>${esc(view.learning_objective || 'UNKNOWN')}</b></div>
        <div><span>要求深度</span><b>${esc(spec.requested_depth || 'UNKNOWN')}</b></div>
        <div><span>学习者水平</span><b>${esc(spec.learner_level || 'UNKNOWN')}</b></div>
      </div>
      <div class="ld-context">
        <span>使用的上下文</span>
        ${(view.context_used || []).length
          ? `<ul>${view.context_used.map((ref) => `<li><code>${esc(ref)}</code></li>`).join('')}</ul>`
          : '<div class="lw-muted">没有匹配到具体 Learning Project / Unit；不会猜你的水平。</div>'}
      </div>
      ${(spec.unresolved_questions || []).length ? `<div class="fn-warn">
        <b>UNKNOWN / 需要补充：</b>${spec.unresolved_questions.map((item) => esc(item)).join('；')}
      </div>` : ''}
      <form class="ld-correction" data-ld-form="correct">
        <div class="ld-form-row">
          <label>任务类型
            <select name="task_type">
              ${TASK_TYPES.map((type) => `<option value="${type}" ${type === spec.task_type ? 'selected' : ''}>${type}</option>`).join('')}
            </select>
          </label>
          <label>目标主题
            <input name="target_topic" value="${esc(spec.target_topic || '')}">
          </label>
          <label>深度
            <select name="requested_depth">
              <option value="quick" ${spec.requested_depth === 'quick' ? 'selected' : ''}>快速</option>
              <option value="standard" ${spec.requested_depth === 'standard' ? 'selected' : ''}>标准</option>
              <option value="deep" ${spec.requested_depth === 'deep' ? 'selected' : ''}>深入</option>
            </select>
          </label>
        </div>
        <button class="btn small" type="submit">应用修正</button>
      </form>
      <div class="ld-actions">
        ${autoBuild
          ? '<button class="btn primary" data-ld-action="auto-build">启动项目自动构建</button><span class="lw-muted">Mapper → 实际资源检索 → Tutor 手册；分阶段保存，可恢复。</span>'
          : '<button class="btn primary" data-ld-action="execute">发送给 Agent</button><span class="lw-muted">只调用现有 Agent Gateway 一次；不会先额外调用模型扩写。</span>'}
      </div>
      ${!autoBuild && result ? `<div class="ld-result ${result.status === 'ok' ? 'ok' : 'bad'}">
        <div class="ld-card-head"><b>${result.status === 'ok' ? 'Agent 回答' : 'Agent 未完成'}</b><span>${esc(result.agent_runtime || '')}</span></div>
        ${result.answer ? `<div class="ld-answer lp-markdown lr-compact">${renderLearningMarkdown(result.answer)}</div>` : `<div>${esc(result.error || 'Runtime 不可用')}</div>`}
      </div>` : ''}
    </section>`;
}

function renderProposal(proposal) {
  if (!proposal) return '';
  const blueprint = proposal.blueprint || {};
  const context = proposal.context || {};
  const resources = proposal.resources || [];
  const stage = proposal.stage || 'UNKNOWN';
  const stageText = {
    CONTEXT_READY: '上下文已收集',
    MAPPER_RUNNING: 'Mapper 正在生成蓝图',
    MAPPER_READY: '蓝图已完成，等待资源检索',
    RESOURCES_RUNNING: '正在检索实际课程资源',
    RESOURCES_READY: '资源检索完成，等待手册生成',
    HANDBOOK_RUNNING: 'Tutor 正在生成学习手册',
    HANDBOOK_READY: '提案与手册已生成，等待审阅',
    APPROVED: '已批准并创建 Learning Project',
  }[stage] || stage;
  const rounds = blueprint.rounds || [];
  return `
    <section class="card ld-proposal">
      <div class="ld-card-head">
        <div>
          <div class="lw-kicker">PROJECT BLUEPRINT · ${esc(proposal.id)}</div>
          <h3>${esc(blueprint.title || proposal.original_demand)}</h3>
          <div class="lw-muted">${esc(stageText)}</div>
        </div>
        <span class="pill ${esc(proposal.status)}">${esc(proposal.status)}</span>
      </div>
      <div class="ld-stagebar">
        ${['CONTEXT_READY', 'MAPPER_READY', 'RESOURCES_READY', 'HANDBOOK_READY', 'APPROVED']
          .map((item, index) => `<span class="${stage.includes(item) || (item === 'APPROVED' && proposal.status === 'APPROVED') ? 'done' : ''}">${index + 1}. ${esc(item.replaceAll('_', ' '))}</span>`).join('')}
      </div>
      ${proposal.error ? `<div class="fn-warn"><b>生成失败：</b>${esc(proposal.error)}</div>` : ''}
      ${blueprint.objective ? `
        <div class="ld-proposal-grid">
          <div><span>项目目标</span><b>${renderLearningInline(blueprint.objective)}</b></div>
          <div><span>为什么现在</span><b>${renderLearningInline(blueprint.why_now || 'UNKNOWN')}</b></div>
          <div><span>总工作量</span><b>${esc(blueprint.workload?.estimated_hours || 'UNKNOWN')} 小时</b></div>
        </div>
        <div class="ld-proposal-columns">
          <div><h4>过去连接</h4>${(blueprint.past_connections || []).map((x) => `<div>${esc(x)}</div>`).join('') || '<span class="lw-muted">UNKNOWN</span>'}</div>
          <div><h4>现在连接</h4>${(blueprint.present_connections || []).map((x) => `<div>${esc(x)}</div>`).join('') || '<span class="lw-muted">UNKNOWN</span>'}</div>
          <div><h4>未来连接</h4>${(blueprint.future_connections || []).map((x) => `<div>${esc(x)}</div>`).join('') || '<span class="lw-muted">UNKNOWN</span>'}</div>
        </div>
        <h4>可观察学习结果</h4>
        <ul>${(blueprint.observable_outcomes || []).map((x) => `<li>${esc(x)}</li>`).join('')}</ul>
        <details class="ld-handbook">
          <summary>基线诊断与完成标准</summary>
          <div class="ld-proposal-columns">
            <div><h4>已展示能力</h4>${(blueprint.baseline_diagnosis?.demonstrated || []).map((x) => `<div>${esc(x)}</div>`).join('') || '<span class="lw-muted">UNKNOWN</span>'}</div>
            <div><h4>已知 prerequisites</h4>${(blueprint.baseline_diagnosis?.known_prerequisites || []).map((x) => `<div>${esc(x)}</div>`).join('') || '<span class="lw-muted">UNKNOWN</span>'}</div>
            <div><h4>缺失 / 不确定</h4>${(blueprint.baseline_diagnosis?.missing_or_uncertain || []).map((x) => `<div>${esc(x)}</div>`).join('') || '<span class="lw-muted">UNKNOWN</span>'}</div>
          </div>
          <h4>项目完成标准</h4>
          <ul>${(blueprint.completion_criteria || []).map((x) => `<li>${esc(x)}</li>`).join('')}</ul>
        </details>
        <h4>学习轮次</h4>
        <div class="ld-rounds">${rounds.map((round, index) => `
          <article>
            <div class="ld-card-head"><b>${index + 1}. ${esc(round.title)}</b><span>${esc(round.estimated_hours)}h</span></div>
            <p>${renderLearningInline(round.objective)}</p>
            <div class="lw-muted">${esc((round.knowledge_topics || []).join(' · '))}</div>
            <div><b>实践：</b>${renderLearningInline(round.practice || 'UNKNOWN')}</div>
            <div><b>退出标准：</b>${renderLearningInline((round.exit_criteria || []).join('；'))}</div>
            ${(round.prerequisite_notes || []).length ? `<div class="fn-warn"><b>未映射为 round ID 的 prerequisite 说明：</b>${round.prerequisite_notes.map((x) => esc(x)).join('；')}</div>` : ''}
            ${(round.resources || []).length ? `<div class="ld-source-list">${round.resources.map((ref) => `<code>${esc(ref)}</code>`).join('')}</div>` : ''}
          </article>`).join('')}</div>
        <h4>资源研究</h4>
        <div class="ld-resources">${resources.length ? resources.map((item) => `
          <div>
            <div><b>${esc(item.title)}</b> <span class="pill">${esc(item.resource_type || 'source')}</span></div>
            <div class="lw-muted">${esc(item.author_or_institution || 'UNKNOWN')} · ${esc(item.location || 'UNKNOWN')} · retrieved=${esc(item.retrieved)}</div>
            <code>${esc(item.source_ref)}</code>
            <button class="btn small danger" data-ld-action="remove-resource" data-ref="${esc(item.source_ref)}">移除资源</button>
          </div>`).join('') : '<div class="lw-muted">没有检索到可验证材料；提案保留该限制。</div>'}</div>
        <div class="lw-muted">${esc(context.unknowns?.join('；') || '')}</div>
      ` : '<div class="empty">Mapper 尚未完成蓝图。</div>'}
      ${proposal.handbook_markdown ? `
        <details class="ld-handbook">
          <summary>学习手册 v${esc(proposal.handbook?.version || '?')} · ${esc(proposal.handbook?.title || blueprint.title || '')}</summary>
          <div class="lp-markdown lr-compact ld-handbook-rendered">${renderLearningMarkdown(proposal.handbook_markdown)}</div>
        </details>` : ''}
      <form class="ld-correction" data-ld-form="auto-edit">
        <div class="ld-form-row">
          <label>修订标题<input name="title" value="${esc(blueprint.title || '')}"></label>
          <label>每周节奏<input name="pace_note" value="${esc(blueprint.workload?.pace_note || '')}"></label>
          <label>修订分区<select name="section">
            <option value="whole blueprint">整个蓝图</option>
            <option value="objectives">学习目标</option>
            <option value="rounds">学习轮次</option>
            <option value="resources">资源</option>
            <option value="pace">节奏与工作量</option>
          </select></label>
          <label>具体修订意见<input name="instruction" placeholder="例如：加强数学推导和 mask 调试"></label>
        </div>
        <div class="ld-actions">
          <button class="btn small" type="button" data-ld-action="save-auto-edit">保存局部修改</button>
          <button class="btn small" type="submit">请求 Mapper 修订</button>
          ${['FAILED', 'GENERATING'].includes(proposal.status) || stage.endsWith('FAILED') || stage.endsWith('RUNNING') ? '<button class="btn small primary" type="button" data-ld-action="resume-auto">从当前阶段继续</button>' : ''}
          ${proposal.stage === 'HANDBOOK_READY' ? '<button class="btn primary" type="button" data-ld-action="approve-auto">批准并创建项目</button>' : ''}
        </div>
      </form>
    </section>`;
}

function renderShell() {
  return `
    <div class="lw-root ld-root">
      <section class="lw-head">
        <div>
          <div class="lw-kicker">NATURAL LANGUAGE → LEARNING TASK → AGENT</div>
          <h2>学习对话</h2>
          <p>直接问。系统在本地判断要教、要考还是画学习路径，自动检索相关项目与 Evidence，再把结构化任务交给现有 Agent。</p>
        </div>
        <span class="pill">One principal invocation</span>
      </section>
      <section class="card ld-compose">
        <form data-ld-form="compile">
          <label>你现在想问什么
            <textarea name="message" required placeholder="例如：为什么 Attention 要除以 sqrt(d_k)？"></textarea>
          </label>
          <div class="ld-form-row">
            <label>关联项目（可选）
              <select name="project_id"><option value="">自动匹配</option>${projectOptions(state.home, '')}</select>
            </label>
            <label>关联单元（可选）
              <select name="unit_id"><option value="">自动匹配</option></select>
            </label>
          </div>
          <p class="lw-status" data-ld-status></p>
          <div class="ld-actions">
            <button class="btn primary" type="submit">理解并生成学习任务</button>
            <span class="lw-muted">这一步不调用模型，也不花钱。</span>
          </div>
        </form>
      </section>
      ${interpretationCard(state.interaction)}
      ${renderProposal(state.proposal)}
      <section class="card">
        <div class="ld-card-head">
          <div><div class="lw-kicker">RECENT TRACES</div><h3>最近编译记录</h3></div>
          <span class="lw-muted">${state.history.length} 条</span>
        </div>
        <div class="ld-history">
          ${state.history.length ? state.history.map((row) => `
            <button class="ld-history-row" data-ld-action="open" data-id="${esc(row.id)}">
              <span>${renderLearningInline(row.original_user_message)}</span>
              <small>${esc(row.task_spec?.task_type || 'UNKNOWN')} · ${esc(roleLabel(row.task_spec?.selected_agent_role))} · ${esc(row.status)}</small>
            </button>`).join('') : '<div class="empty">还没有学习对话记录。</div>'}
        </div>
      </section>
      <section class="card">
        <div class="ld-card-head">
          <div><div class="lw-kicker">PROJECT GENERATION</div><h3>最近项目提案</h3></div>
          <span class="lw-muted">${state.proposals.length} 条</span>
        </div>
        <div class="ld-history">
          ${state.proposals.length ? state.proposals.map((row) => `
            <button class="ld-history-row" data-ld-action="open-proposal" data-id="${esc(row.id)}">
              <span>${esc(row.blueprint?.title || row.original_demand)}</span>
              <small>${esc(row.stage)} · ${esc(row.status)}</small>
            </button>`).join('') : '<div class="empty">还没有自动生成的 Learning Project 提案。</div>'}
        </div>
      </section>
    </div>`;
}

export async function mountLearningDialogue(host, ctx = {}) {
  host.dataset.ready = 'false';
  const api = ctx.api;
  const toast = ctx.toast || (() => {});
  const request = async (method, path, body) => {
    const response = await api(method, path, body);
    if (!response || response.ok === false) throw new Error(response?.error || '请求失败');
    return response.data;
  };
  const setStatus = (text, bad = false) => {
    const node = host.querySelector('[data-ld-status]');
    if (!node) return;
    node.textContent = text || '';
    node.classList.toggle('bad', bad);
  };
  const draw = () => {
    host.innerHTML = renderShell();
    bind();
  };
  const load = async () => {
    const [home, interactions, proposals] = await Promise.all([
      request('GET', '/api/learning/home'),
      request('GET', '/api/learning/compiler/interactions?limit=20'),
      request('GET', '/api/learning/auto-builder/proposals?limit=20'),
    ]);
    state.home = home;
    state.history = interactions.items || [];
    state.proposals = proposals.items || [];
    if (state.interaction) {
      state.interaction = state.history.find((row) => row.id === state.interaction.id)
        || state.interaction;
    }
    if (state.proposal) {
      state.proposal = state.proposals.find((row) => row.id === state.proposal.id)
        || state.proposal;
    }
    draw();
  };
  const run = async (button, task) => {
    if (state.busy) {
      toast('上一项学习任务仍在处理中', 'warn');
      return;
    }
    state.busy = true;
    host.dataset.busy = 'true';
    if (button) button.disabled = true;
    try { await task(); }
    catch (error) { toast(error.message || '操作失败', 'red'); }
    finally {
      state.busy = false;
      delete host.dataset.busy;
      if (button?.isConnected) button.disabled = false;
    }
  };

  function bind() {
    const projectSelect = host.querySelector('select[name="project_id"]');
    const unitSelect = host.querySelector('select[name="unit_id"]');
    if (projectSelect && unitSelect) {
      const fillUnits = () => {
        const projectId = projectSelect.value;
        const selected = state.interaction?.task_spec?.learning_unit_ref?.split(':').pop() || '';
        unitSelect.innerHTML = '<option value="">自动匹配</option>'
          + unitOptions(state.home?.projects || [], projectId, selected);
      };
      projectSelect.onchange = fillUnits;
      fillUnits();
    }

    const execute = host.querySelector('[data-ld-action="execute"]');
    if (execute) execute.onclick = () => run(execute, async () => {
      const updated = await request(
        'POST',
        `/api/learning/compiler/interactions/${encodeURIComponent(state.interaction.id)}/execute`,
        {},
      );
      state.interaction = updated;
      await load();
      toast(updated.status === 'COMPLETED' ? 'Agent 已返回' : 'Agent 未完成，已保留失败状态',
        updated.status === 'COMPLETED' ? 'green' : 'red');
    });
    const autoBuild = host.querySelector('[data-ld-action="auto-build"]');
    if (autoBuild) autoBuild.onclick = () => run(autoBuild, async () => {
      const proposal = await request('POST', '/api/learning/auto-builder/start', {
        demand: state.interaction.original_user_message,
        constraints: {},
      });
      state.proposal = proposal;
      await continueGeneration(proposal.id);
    });
    const resume = host.querySelector('[data-ld-action="resume-auto"]');
    if (resume) resume.onclick = () => run(resume, async () => {
      await continueGeneration(state.proposal.id);
    });
    const approve = host.querySelector('[data-ld-action="approve-auto"]');
    if (approve) approve.onclick = () => run(approve, async () => {
      const project = await request(
        'POST',
        `/api/learning/auto-builder/proposals/${encodeURIComponent(state.proposal.id)}/approve`,
        {},
      );
      toast('Learning Project 已创建', 'green');
      window.__cairnLearningOpenProject = project.id;
      ctx.nav('learning-hub');
      return project;
    });
    const saveEdit = host.querySelector('[data-ld-action="save-auto-edit"]');
    if (saveEdit) saveEdit.onclick = () => run(saveEdit, async () => {
      const form = host.querySelector('form[data-ld-form="auto-edit"]');
      const values = Object.fromEntries(new FormData(form).entries());
      state.proposal = await request(
        'POST',
        `/api/learning/auto-builder/proposals/${encodeURIComponent(state.proposal.id)}/edit`,
        { patch: { title: values.title || '', pace_note: values.pace_note || '' } },
      );
      draw();
      toast('项目提案已更新', 'green');
    });
    host.querySelectorAll('[data-ld-action="remove-resource"]').forEach((button) => {
      button.onclick = () => run(button, async () => {
        state.proposal = await request(
          'POST',
          `/api/learning/auto-builder/proposals/${encodeURIComponent(state.proposal.id)}/edit`,
          { patch: { remove_resource: button.dataset.ref } },
        );
        draw();
        toast('资源已从提案移除', 'green');
      });
    });
    host.querySelectorAll('[data-ld-action="open-proposal"]').forEach((button) => {
      button.onclick = () => run(button, async () => {
        state.proposal = await request(
          'GET',
          `/api/learning/auto-builder/proposals/${encodeURIComponent(button.dataset.id)}`,
        );
        draw();
      });
    });
    host.querySelectorAll('[data-ld-action="open"]').forEach((button) => {
      button.onclick = () => run(button, async () => {
        state.interaction = await request(
          'GET',
          `/api/learning/compiler/interactions/${encodeURIComponent(button.dataset.id)}`,
        );
        draw();
      });
    });
  }

  async function continueGeneration(proposalId) {
    let proposal = state.proposal;
    for (let step = 0; step < 5; step += 1) {
      if (['HANDBOOK_READY', 'APPROVED'].includes(proposal.stage)) break;
      try {
        proposal = await request(
          'POST',
          `/api/learning/auto-builder/proposals/${encodeURIComponent(proposalId)}/next`,
          {},
        );
        state.proposal = proposal;
        draw();
      } catch (error) {
        try {
          state.proposal = await request(
            'GET',
            `/api/learning/auto-builder/proposals/${encodeURIComponent(proposalId)}`,
          );
          draw();
        } catch { /* keep original failure */ }
        throw error;
      }
    }
    if (state.proposal?.stage === 'HANDBOOK_READY') {
      toast('项目提案与学习手册已生成，请审阅', 'green');
    }
  }

  host.onsubmit = async (event) => {
    const form = event.target.closest('[data-ld-form]');
    if (!form) return;
    event.preventDefault();
    const submitter = event.submitter || form.querySelector('button[type="submit"]');
    await run(submitter, async () => {
      const values = Object.fromEntries(new FormData(form).entries());
      try {
        if (form.dataset.ldForm === 'compile') {
          setStatus('正在本地解释意图、匹配上下文并编译任务…');
          const interaction = await request('POST', '/api/learning/compiler/compile', {
            message: values.message || '',
            project_id: values.project_id || '',
            unit_id: values.unit_id || '',
          });
          state.interaction = interaction;
          await load();
          setStatus('任务已编译；可在发送给 Agent 前修正。');
          toast('学习任务已理解', 'green');
          return;
        }
        if (form.dataset.ldForm === 'correct') {
          const taskType = values.task_type;
          const correction = {
            task_type: taskType,
            selected_agent_role: ROLE_BY_TASK[taskType],
            target_topic: values.target_topic || '',
            requested_depth: values.requested_depth || 'standard',
          };
          state.interaction = await request(
            'POST',
            `/api/learning/compiler/interactions/${encodeURIComponent(state.interaction.id)}/update`,
            { correction },
          );
          await load();
          toast('任务解释已按你的修正重新编译', 'green');
          return;
        }
        if (form.dataset.ldForm === 'auto-edit') {
          const instruction = String(values.instruction || '').trim();
          if (!instruction) {
            setStatus('请写一条希望 Mapper 修订的意见', true);
            return;
          }
          state.proposal = await request(
            'POST',
            `/api/learning/auto-builder/proposals/${encodeURIComponent(state.proposal.id)}/revise`,
            {
              instruction,
              section: values.section || 'whole blueprint',
            },
          );
          draw();
          toast('Mapper 已修订蓝图，继续资源检索与手册生成', 'green');
          await continueGeneration(state.proposal.id);
        }
      } catch (error) {
        setStatus(error.message || '编译失败', true);
        throw error;
      }
    });
  };

  draw();
  await run(null, load);
  host.dataset.ready = 'true';
}
