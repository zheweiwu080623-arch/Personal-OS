import { renderLearningMarkdown } from '../learning-hub/learning-render.js';

const S = {
  home: null,
  detail: null,
  projectId: '',
  active: 'overview',
  literatureId: '',
  discovery: [],
  discoveryTrace: null,
  memo: null,
  busy: '',
  error: '',
  notice: '',
  topicFormOpen: false,
  experiments: [],
  context: null,
  contextError: '',
  expFilter: 'all',
  compareJobs: [],
  expConfigs: [
    { label: 'Config A', budget: 4096, fold_count: 5 },
    { label: 'Config B', budget: 8192, fold_count: 5 },
  ],
};

let mountedRoot = null;
let expPollTimer = null;
let ctxRef = null;

function getWorkspaceSdk() {
  return globalThis.WorkspaceSDK || null;
}

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (char) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[char]));
}

function safeError(error) {
  return String(error?.message || error || '未知错误')
    .replace(/[A-Za-z]:\\[^\s"'<>]+/g, '<本机路径>')
    .replace(/(api[_ -]?key|token|password|secret)\s*[:=]\s*\S+/gi, '$1=<已隐藏>');
}

function dateText(value) {
  if (!value) return '未记录';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(date);
}

function lines(value) {
  return String(value || '').split(/\r?\n/).map((item) => item.trim()).filter(Boolean);
}

function csv(value) {
  return String(value || '').split(/[,，;\n]+/).map((item) => item.trim()).filter(Boolean);
}

async function api(method, path, body) {
  const response = await fetch(path, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok || payload.ok === false) {
    throw new Error(payload.error || `请求失败（${response.status}）`);
  }
  return payload.data;
}

function ensureStyles() {
  if (document.getElementById('research-hub-styles')) return;
  const link = document.createElement('link');
  link.id = 'research-hub-styles';
  link.rel = 'stylesheet';
  link.href = new URL('./research.css?v=20261216a', import.meta.url).href;
  document.head.appendChild(link);
}

function label(value) {
  return {
    EXPLORATION: '探索',
    LITERATURE_REVIEW: '文献综述',
    QUESTION_FORMULATION: '问题形成',
    METHOD_DESIGN: '方法设计',
    PILOT: '小规模试点',
    EXPERIMENT: '实验',
    ANALYSIS: '分析',
    WRITING: '写作',
    PAUSED: '暂停',
    COMPLETED: '完成',
    IDEA_ONLY: '仅想法',
    LITERATURE_SUPPORTED: '有文献线索',
    PROTOCOL_REVIEWED: '协议已审阅',
    PILOT_RESULT: '试点结果',
    REPRODUCED: '已复现',
    EXPERIMENTALLY_SUPPORTED: '实验支持',
    INCONCLUSIVE: '不确定',
    CONTRADICTED: '被反驳',
    DISCOVERED: '已发现',
    METADATA_RETRIEVED: '元数据已取',
    FULL_TEXT_RETRIEVED: '全文已取',
    PARSED: '已解析',
    INSPECTED: '已检查',
    NOTES_CREATED: '笔记已建',
    CANDIDATE: '候选问题',
    USER_APPROVED: '用户已批准',
    USER_REJECTED: '用户已拒绝',
    SUPERSEDED: '已取代',
    CANDIDATE_GAP: '候选缺口',
    LITERATURE_SUPPORTED_GAP: '文献支持缺口',
    INSUFFICIENT_EVIDENCE: '证据不足',
    DRAFT: '草案',
    WAITING_FOR_REVIEW: '等待审阅',
    WAITING_FOR_APPROVAL: '等待批准',
    QUEUED: '已排队',
    RUNNING: '运行中',
    CANCELLED: '已取消',
    REPRODUCED: '已复现',
    BLOCKED: '阻塞',
    READY: '可执行',
    COMPLETED: '完成',
    FAILED: '失败',
    PUBLISHED: '已发布',
    IDEA: '研究想法',
    LITERATURE_EXPLORATION: '文献探索',
    QUESTION_CANDIDATE: '问题候选',
    READY_FOR_USER_DECISION: '等待用户决定',
    PROMOTED: '已立项',
    REJECTED: '已拒绝',
    TO_READ: '待读',
    READING: '阅读中',
    READ: '已读',
    NOTES_COMPLETED: '笔记完成',
    CLOSE_READ_COMPLETED: '精读完成',
    TIER_A: '优先级 A',
    TIER_B: '优先级 B',
    TIER_C: '优先级 C',
    UNRANKED: '未排序',
    DOWNLOAD_APPROVED: '下载已批准',
    WAITING_FOR_DATASET_APPROVAL: '等待数据授权',
  }[value] || value || '未知';
}

function badge(value) {
  const state = String(value || 'UNKNOWN').toLowerCase().replaceAll('_', '-');
  return `<span class="rs-badge" data-state="${esc(state)}">${esc(label(value))}</span>`;
}

function stageFlow(stage) {
  const stages = [
    'EXPLORATION', 'LITERATURE_REVIEW', 'QUESTION_FORMULATION',
    'METHOD_DESIGN', 'PILOT', 'EXPERIMENT', 'ANALYSIS', 'WRITING',
  ];
  return `<div class="rs-stageflow">${stages.map((row) => `
    <span class="${row === stage ? 'active' : ''}">${esc(label(row))}</span>
  `).join('')}</div>`;
}

function errorBox() {
  return S.error ? `<div class="rs-message error"><b>操作失败</b><span>${esc(S.error)}</span></div>` : '';
}

function noticeBox() {
  return S.notice ? `<div class="rs-message ok"><b>已更新</b><span>${esc(S.notice)}</span></div>` : '';
}

function researchChecks() {
  const detail = S.detail || {};
  const context = S.context || {};
  const questions = (detail.questions || []).length;
  const literature = (detail.literature || []).length;
  const experimentsDone = (S.experiments || []).filter((job) => ['COMPLETED', 'FAILED'].includes(job.status));
  const drafts = (context.drafts || []).length;
  return [
    { name: '研究问题', status: questions ? 'pass' : 'pending', detail: `${questions} 个` },
    { name: '文献证据', status: literature ? 'pass' : 'pending', detail: `${literature} 篇` },
    { name: '实验运行', status: experimentsDone.length ? 'pass' : 'pending', detail: `${experimentsDone.length} 个已结束（TEST_ONLY 夹具）` },
    { name: '结构化草稿', status: drafts ? 'pass' : 'pending', detail: `${drafts} 份` },
  ];
}

function contextDrawer() {
  if (!S.projectId) return '<aside class="rs-context"><b>当前任务进度</b><p class="rs-dim-note">选择或创建一个 Research Topic 后显示。</p></aside>';
  const context = S.context || {};
  const checks = researchChecks();
  const passed = checks.filter((item) => item.status === 'pass').length;
  const pct = Math.round((passed / checks.length) * 100);
  const runs = Array.isArray(context.workflow_runs) ? context.workflow_runs.slice(0, 5) : [];
  const drafts = Array.isArray(context.drafts) ? context.drafts.slice(0, 5) : [];
  const decisions = (S.detail?.decisions || []).filter((row) => row.target_type === 'RESEARCH_DECISION');
  const memos = Array.isArray(S.detail?.memos) ? S.detail.memos : [];
  const proposals = Array.isArray(context.pending_proposals) ? context.pending_proposals : [];
  const receipts = Array.isArray(context.receipts) ? context.receipts.slice(0, 5) : [];
  const sdk = getWorkspaceSdk();
  return `<aside class="rs-context" aria-label="Research Task 进度与上下文">
    <div class="rs-context-head"><b>当前 Task 进度</b><span>${passed}/${checks.length} · ${pct}%</span></div>
    <div class="rs-context-progress"><i style="width:${pct}%"></i></div>
    <ul class="rs-context-checks">${checks.map((item) => `<li data-state="${item.status}"><b>${item.status === 'pass' ? '✔' : '○'} ${esc(item.name)}</b><small>${esc(item.detail)}</small></li>`).join('')}</ul>
    <section class="rs-context-block">
      <h4>Workflow Runs</h4>
      ${runs.length ? runs.map((run) => `<button class="rs-context-row" data-rs-open-run="${esc(run.run_id)}"><b>${esc(run.task_type || 'research')} · ${esc(run.status || '—')}</b><small>${esc(shortIdSafe(run.run_id))} · ${esc(run.total_ms || 0)}ms</small></button>`).join('') : '<p class="rs-dim-note">当前课题尚无关联运行。</p>'}
    </section>
    <section class="rs-context-block">
      <h4>Research Drafts & Critic</h4>
      ${drafts.length ? drafts.map((draft) => `<div class="rs-context-item"><b>${esc(draft.title || draft.draft_id)}</b><small>${esc(draft.critic_review?.verdict || '未审查')} · ${esc(draft.changeset_status || '无提案')}</small></div>`).join('') : '<p class="rs-dim-note">暂无草稿。</p>'}
    </section>
    <section class="rs-context-block">
      <h4>Decisions & Memos</h4>
      ${[...decisions, ...memos].length ? [...decisions.map((row) => ({ title: row.reason || row.target_id, meta: `${row.decision || 'ACCEPTED'} · ${row.evidence_scope || 'reviewed'}`, refs: row.evidence_run_ids || [] })), ...memos.map((row) => ({ title: row.title || row.memo_id, meta: `${row.memo_type || 'MEMO'} · ${row.evidence_scope || 'reviewed'}`, refs: row.evidence_run_ids || [] }))].slice(0, 6).map((row) => `<div class="rs-context-item"><b>${esc(row.title)}</b><small>${esc(row.meta)}${(row.refs || []).length ? ` · runs ${esc(row.refs.join(', '))}` : ''}</small></div>`).join('') : '<p class="rs-dim-note">尚无已批准的决定或 Memo。</p>'}
    </section>
    <section class="rs-context-block">
      <h4>待审批变更单</h4>
      ${proposals.length ? proposals.map((item) => sdk
        ? sdk.renderImpactProposal(item, { noStyle: true, domain: 'research', title: `Research 提案 · ${shortIdSafe(item.changeset_id)}` })
        : `<div class="rs-context-item"><b>${esc(shortIdSafe(item.changeset_id))}</b><small>SDK 不可用</small></div>`).join('') : '<p class="rs-dim-note">没有待审批提案。</p>'}
    </section>
    <section class="rs-context-block">
      <h4>Receipts</h4>
      ${receipts.length ? receipts.map((receipt) => `<div class="rs-context-item"><b>${esc(receipt.action || receipt.receipt_id)}</b><small>${esc(receipt.verification_status || 'Unverified')} · ${esc(receipt.accepted_status || 'Pending')}</small></div>`).join('') : '<p class="rs-dim-note">尚无研究回执。</p>'}
    </section>
    ${S.contextError ? `<div class="rs-message error"><b>上下文不可用</b><span>${esc(S.contextError)}</span></div>` : ''}
  </aside>`;
}

function shortIdSafe(value) {
  const text = String(value || '');
  return text.length > 18 ? `${text.slice(0, 10)}…${text.slice(-5)}` : text;
}

function topicSidebar() {
  const projects = Array.isArray(S.home?.projects) ? S.home.projects : [];
  const list = projects.map((project) => `
    <button class="rs-topic ${project.id === S.projectId ? 'active' : ''}" data-rs-topic="${esc(project.id)}">
      <span class="rs-topic-title">${esc(project.title)}</span>
      <small>${esc(project.stage || '')}${project.research_area ? ` · ${esc(project.research_area)}` : ''}</small>
      ${(project.tags || []).length ? `<span class="rs-topic-tags">${project.tags.map((tag) => `<i>${esc(tag)}</i>`).join('')}</span>` : ''}
    </button>`).join('');
  const form = S.topicFormOpen ? `
    <form class="rs-topic-form" data-rs-form="topic">
      <input name="title" placeholder="课题标题" required>
      <input name="research_area" placeholder="研究领域（如 Agent Memory）" required>
      <textarea name="research_question" placeholder="核心研究问题（可选）"></textarea>
      <input name="tags" placeholder="标签（逗号分隔，最多 8 个）">
      <textarea name="seed_literature" placeholder="种子文献（每行：标题 | URL 或 arXiv/DOI，可选）"></textarea>
      <div class="rs-topic-form-actions">
        <button class="btn primary small">创建课题</button>
        <button class="btn small" type="button" data-rs-topic-cancel>取消</button>
      </div>
    </form>` : '';
  return `<section class="rs-topics">
    <div class="rs-topics-head"><b>Research Topics</b><button class="btn small" data-rs-topic-new>+ 新建 Research Topic</button></div>
    ${list || '<div class="rs-dim-note">还没有课题。</div>'}
    ${form}
  </section>`;
}

function nav() {
  const items = [
    ['overview', '⌂', '研究组合'],
    ['start', '▶', '开始研究'],
    ['guide', '?', '研究指南'],
    ['literature', '▤', '文献桌'],
    ['questions', '◇', '问题实验室'],
    ['experiments', '⌁', '实验工作室'],
    ['writing', '▭', '结果与写作'],
  ];
  return `<nav class="rs-nav">${topicSidebar()}${items.map(([id, icon, text]) => `
    <button class="${S.active === id ? 'active' : ''}" data-rs-nav="${id}">
      <span>${icon}</span><b>${text}</b>
    </button>
  `).join('')}</nav>`;
}

function empty(title, body, action = '') {
  return `<div class="rs-empty"><b>${esc(title)}</b><p>${esc(body)}</p>${action}</div>`;
}

function contextLabel(ref) {
  if (ref === 'uos:learning-domain:ai_agent') return 'Learning · AI 与 Agent';
  if (String(ref).startsWith('uos:learning-project:')) return 'Learning · 已关联项目';
  if (ref === 'repo:cairn') return 'Engineering · Cairn';
  if (ref === 'repo:university-os') return 'Engineering · University OS';
  if (String(ref).startsWith('goal:')) return '长期目标 · 已关联';
  if (String(ref).startsWith('long-term:')) return '长期方向 · 已关联';
  return '关联上下文';
}

function detailQuestionShort(id) {
  const row = (S.detail?.portfolio || []).find((item) => item.id === id);
  return row?.short_title || id;
}

function projectHeader() {
  const project = S.detail?.project;
  if (!project) return '';
  return `
    <section class="rs-project-head">
      <div>
        <div class="rs-eyebrow">RESEARCH PROJECT · ${esc(project.research_area)}</div>
        <h2>${esc(project.title)}</h2>
        <p>${esc(project.motivation || '动机尚未填写。')}</p>
        ${(project.tags || []).length ? `<div class="rs-topic-tags">${project.tags.map((tag) => `<i>${esc(tag)}</i>`).join('')}</div>` : ''}
        <div class="rs-context-links">
          ${(project.learning_refs || []).map((ref) => `<span>${esc(contextLabel(ref))}</span>`).join('')}
          ${(project.engineering_refs || []).map((ref) => `<span>${esc(contextLabel(ref))}</span>`).join('')}
        </div>
      </div>
      <div class="rs-project-state">
        ${badge(project.stage)}
        ${badge(project.maturity)}
      </div>
    </section>
    ${stageFlow(project.stage)}
  `;
}

function overview() {
  const detail = S.detail;
  if (!detail) {
    return empty(
      '还没有 Research Project',
      '研究项目代表一条真实探索线，不是课程或学习域。',
      `<form class="rs-inline-form" data-rs-form="project">
        <input name="title" placeholder="项目标题" required>
        <input name="research_area" placeholder="研究领域" required>
        <button class="btn primary">创建探索项目</button>
      </form>`,
    );
  }
  const project = detail.project;
  const portfolio = detail.portfolio || [];
  const ideas = (detail.research_ideas || []).filter((row) => row.status !== 'REJECTED');
  const directions = [
    {
      title: project.title,
      status: project.stage,
      maturity: project.maturity,
      next: portfolio.find((row) => row.recommended)?.next_required_decision || project.next_action,
      kind: '正式研究项目',
    },
    ...ideas.map((row) => ({
      title: row.title,
      status: row.status,
      maturity: 'IDEA_ONLY',
      next: row.next_action || '审阅方向简报',
      kind: '候选研究方向',
    })),
  ];
  return `
    ${projectHeader()}
    <section class="rs-section rs-next-focus">
      <div class="rs-section-head"><h3>唯一下一步</h3><span>用户是研究决策者</span></div>
      <p>${esc(portfolio.find((row) => row.recommended)?.next_required_decision || project.next_action || '先定义一次有边界的文献检索')}</p>
    </section>
    <section class="rs-section">
      <div class="rs-section-head"><h3>研究方向与研究组合</h3><span>研究问题是项目内部方向，不是四个独立项目</span></div>
      <div class="rs-direction-table">
        ${directions.map((row) => `
          <article class="rs-direction">
            <div><small>${esc(row.kind)}</small><h4>${esc(row.title)}</h4></div>
            <div>${badge(row.status)} ${badge(row.maturity)}</div>
            <p>${esc(row.next)}</p>
            <button class="rs-link" data-rs-nav="${row.kind === '正式研究项目' ? 'start' : 'guide'}">${row.kind === '正式研究项目' ? '打开启动路径 →' : '查看研究指南 →'}</button>
          </article>
        `).join('')}
      </div>
    </section>
    <section class="rs-section">
      <div class="rs-section-head"><h3>${esc(project.title)} · RQ1–RQ4</h3><span>每张卡都显示真实状态、证据数量和下一次决定</span></div>
      <div class="rs-question-grid">
        ${portfolio.map((row, index) => `
          <article class="rs-question-card ${row.recommended ? 'recommended' : ''}">
            <div class="rs-question-card-head">
              <span>RQ${index + 1}</span>
              ${row.recommended ? '<b>推荐首个 pilot</b>' : ''}
              ${badge(row.status)}
            </div>
            <h4>${esc(row.short_title)}</h4>
            <p>${esc(row.chinese_explanation)}</p>
            <div class="rs-question-facts">
              <span>支持文献 <b>${esc(row.supporting_literature_count)}</b></span>
              <span>反证/限制 <b>${esc(row.contradictory_evidence_count)}</b></span>
              <span>假设 <b>${row.hypothesis ? esc(label(row.hypothesis.status)) : '无'}</b></span>
              <span>协议 <b>${row.protocol ? `v${esc(row.protocol.version)} ${esc(label(row.protocol.status))}` : '无'}</b></span>
            </div>
            <div class="rs-question-next"><small>下一次决定</small><b>${esc(row.next_required_decision)}</b></div>
            <div class="rs-actions">
              <button class="btn small" data-rs-nav="questions">查看证据与假设</button>
              ${row.recommended ? '<button class="btn small primary" data-rs-nav="start">进入启动路径</button>' : ''}
            </div>
          </article>
        `).join('') || empty('还没有候选问题', '先完成至少三篇论文的结构化阅读，再形成问题。')}
      </div>
    </section>
    <section class="rs-section">
      <div class="rs-section-head"><h3>独立候选方向</h3><span>只有用户决定后才能变成第二个正式 Research Project</span></div>
      <div class="rs-list">${ideas.map((row) => `
        <article class="rs-question-card idea">
          <div class="rs-question-card-head"><span>研究想法</span>${badge(row.status)}</div>
          <h4>${esc(row.title)}</h4>
          <p>${esc(row.summary || '候选方向说明尚未生成')}</p>
          <div class="rs-question-next"><small>候选问题</small><b>${esc(row.candidate_question || row.next_action || '等待方向简报')}</b></div>
        </article>
      `).join('') || '<div class="rs-empty compact">尚无独立候选方向。</div>'}</div>
    </section>
    <section class="rs-section">
      <div class="rs-section-head"><h3>最近文献</h3><button class="rs-link" data-rs-nav="literature">打开文献桌 →</button></div>
      <div class="rs-paper-grid">${(detail.literature || []).slice(0, 6).map((paper) => `
        <article class="rs-paper">
          <div>${badge(paper.source_state)}</div>
          <h4>${esc(paper.title)}</h4>
          <p>${esc((paper.authors || []).slice(0, 3).join(', '))}</p>
          <small>${esc(paper.publication_status || 'STATUS UNKNOWN')} · ${esc(paper.arxiv_id ? `arXiv:${paper.arxiv_id} ${paper.arxiv_version}` : paper.doi || '身份待补充')}</small>
        </article>
      `).join('') || empty('没有文献记录', '文献桌只展示 Cairn 来源引用和 University OS 检查状态。')}</div>
    </section>
    <section class="rs-section">
      <div class="rs-section-head"><h3>待决定</h3><span>用户是研究决策者</span></div>
      <div class="rs-list">${[
        ...(detail.questions || []).filter((row) => ['CANDIDATE', 'LITERATURE_SUPPORTED'].includes(row.status)),
        ...(detail.hypotheses || []).filter((row) => ['DRAFT', 'LITERATURE_SUPPORTED'].includes(row.status)),
      ].map((row) => `
        <article class="rs-row">
          <div><h4>${esc(row.text || row.statement)}</h4><p>${esc(row.candidate_gap || row.falsification_condition || '')}</p></div>
          <button class="rs-link" data-rs-nav="questions">去审阅</button>
        </article>
      `).join('') || '<div class="rs-empty compact">当前没有待决定条目。</div>'}</div>
    </section>
  `;
}

function guide() {
  const objects = [
    ['Research Project', '一条会持续数周或数月的研究线。一个问题可以失败或被取代，但项目仍可继续。'],
    ['Research Question', '项目内具体的未知问题。候选、文献支持、用户批准是三个不同状态。'],
    ['Literature', '已经导入并核实来源的论文。搜索候选不等于导入论文，摘要也不等于全文已检查。'],
    ['Claim–Evidence', '某个判断由哪些论文页段支持或反驳；模型综合本身不是 primary evidence。'],
    ['Research Gap', '现有工作尚未充分解决的问题。候选 gap 不自动等于 novelty。'],
    ['Hypothesis', '可以被实验证伪的预测，必须写明预期结果和失败条件。'],
    ['Experiment Protocol', '测试假设的冻结方法、baseline、指标、随机种子和停止条件。'],
    ['Dataset', '公开或授权的数据来源，必须记录 license、版本、大小、hash 和 schema。'],
    ['Run', '一次真实执行。实现通过测试、协议 READY 都不等于已经运行。'],
    ['Result', '真实 Run 的原始输出、统计解释和失败样本；没有 Run 就没有结果。'],
    ['Research Memo', '把文献、假设、方法、结果和限制连接起来的可读版本。'],
  ];
  return `
    ${projectHeader()}
    <section class="rs-section">
      <div class="rs-section-head"><h3>研究流程</h3><span>无需理解数据库结构</span></div>
      <div class="rs-guide-flow">
        ${['Research Project', 'Question', 'Literature', 'Claim-Evidence', 'Gap', 'Hypothesis', 'Protocol', 'Dataset', 'Approval', 'Run', 'Results', 'Memo'].map((row, index, all) => `
          <span><b>${index + 1}</b>${esc(row)}</span>${index < all.length - 1 ? '<i>→</i>' : ''}
        `).join('')}
      </div>
    </section>
    <div class="rs-guide-grid">
      ${objects.map(([name, body]) => `<article><h4>${esc(name)}</h4><p>${esc(body)}</p></article>`).join('')}
    </div>
    <section class="rs-section">
      <div class="rs-section-head"><h3>候选方向比较</h3><span>候选方向不会自动成为第二个 Research Project</span></div>
      <div class="rs-compare-table">
        <div><b>方向</b><b>当前状态</b><b>下一次行动</b></div>
        <div><span>Agent Memory & Context Continuity</span><span>${esc(S.detail?.project?.stage || 'METHOD_DESIGN')}</span><span>决定是否批准推荐 RQ</span></div>
        ${(S.detail?.research_ideas || []).map((row) => `<div><span>${esc(row.title)}</span><span>${esc(label(row.status))}</span><span>${esc(row.next_action || '审阅候选方向')}</span></div>`).join('')}
      </div>
      ${(S.detail?.research_ideas || []).map((row) => `
        <article class="rs-direction idea-detail">
          <div><small>候选研究想法</small><h4>${esc(row.title)}</h4></div>
          <p>${esc(row.summary || '')}</p>
          <div class="rs-question-next"><small>候选问题</small><b>${esc(row.candidate_question || '')}</b></div>
          <div class="rs-question-evidence">
            <div><b>候选假设</b>${esc((row.candidate_hypotheses || []).join('；') || '尚未形成')}</div>
            <div><b>主要风险</b>${esc((row.risks || []).join('；') || '尚未评估')}</div>
          </div>
        </article>
      `).join('')}
    </section>
    <section class="rs-section">
      <div class="rs-section-head"><h3>Stage 与 Maturity 不是同一件事</h3></div>
      <div class="rs-question-evidence">
        <div><b>Research Stage</b>项目在流程中的位置，例如 METHOD_DESIGN。</div>
        <div><b>Research Maturity</b>证据支持强度，例如 LITERATURE_SUPPORTED。</div>
      </div>
      <div class="rs-message pending"><b>当前解释</b><span>METHOD_DESIGN + LITERATURE_SUPPORTED 表示方法正在设计、文献给出线索，但实验尚未提供科学证据。代码测试通过不会自动升级 Stage 或 Maturity。</span></div>
    </section>
    <section class="rs-section">
      <div class="rs-section-head"><h3>实际操作顺序</h3><span>按钮对应真实界面</span></div>
      <ol class="rs-start-list compact">
        <li><b>研究组合</b><span>先看正式项目、四个 RQ 与独立候选方向。</span></li>
        <li><b>问题实验室</b><span>审阅支持/反证文献并批准或拒绝研究问题。</span></li>
        <li><b>实验工作室</b><span>审批 Protocol、数据集获取和执行 token。</span></li>
        <li><b>开始研究</b><span>沿 14 步启动清单操作；系统复取现有记录。</span></li>
        <li><b>结果与写作</b><span>真实 Run 完成后查看指标、原始工件并生成 Memo/PDF。</span></li>
      </ol>
    </section>
  `;
}

function approvalTokenForm({ targetType, targetId, token, label, hint }) {
  return `
    <form class="rs-form inset" data-rs-form="approval-token" data-target-type="${esc(targetType)}" data-target="${esc(targetId)}">
      <h3>${esc(label)}</h3>
      <p>${esc(hint)}</p>
      <label>决定理由<input name="reason" required placeholder="说明为什么批准"></label>
      <label>精确 token<textarea name="approval_token" required placeholder="${esc(token)}"></textarea></label>
      <button class="btn primary">记录用户批准</button>
    </form>`;
}

function startResearch() {
  const detail = S.detail;
  if (!detail) return empty('先创建研究项目', '启动路径需要真实的 Research Project。');
  const startup = detail.startup || {};
  const selected = startup.selected_question || {};
  const dataset = startup.dataset || {};
  const protocol = (detail.protocols || []).find((row) => String(row.id) === String(startup.steps?.[0]?.protocol_ref)) || (detail.protocols || [])[0] || {};
  const currentMonitor = detail.run_monitor || {};
  const datasetToken = 'APPROVE_G2R2_LONGMEMEVAL_S_D6F21EA9D60A0D56F34A05B609C79C88A451D2AE03597821EA3D5A9678C3A442';
  const runToken = 'APPROVE_G2R2_RQ3_D6F21EA9D60A0D56F34A05B609C79C88A451D2AE03597821EA3D5A9678C3A442_CPU_ONLY';
  const currentRun = currentMonitor.run || null;
  return `
    ${projectHeader()}
    <section class="rs-start-hero">
      <div>
        <div class="rs-eyebrow">START RESEARCH · 复用现有记录</div>
        <h2>${esc(selected.short_title || '尚未选择研究问题')}</h2>
        <p>${esc(selected.chinese_explanation || '从问题实验室选择一个候选问题。')}</p>
      </div>
      <div>${badge(startup.status || 'WAITING_FOR_APPROVAL')}<small>自动下载：否 · 自动运行：否</small></div>
    </section>
    <section class="rs-section">
      <div class="rs-section-head"><h3>启动清单</h3><span>当前步骤 ${esc(startup.current_step || '—')} / ${esc(startup.steps?.length || 0)}</span></div>
      <ol class="rs-start-list">
        ${(startup.steps || []).map((row) => `
          <li data-state="${esc(row.state)}">
            <span>${esc(row.number)}</span>
            <div><b>${esc(row.title)}</b><small>${esc(row.detail)}</small></div>
            ${badge(row.state)}
          </li>
        `).join('')}
      </ol>
    </section>
    <div class="rs-grid two">
      <section class="rs-card">
        <span>Protocol v${esc(protocol.version || 3)}</span>
        <h3>${esc(protocol.status || 'DRAFT')} · ${esc(protocol.implementation_status || 'IMPLEMENTATION_READY')}</h3>
        <p>${esc(protocol.objective || '协议尚未读取')}</p>
        <small>主指标：${esc(protocol.implementation_metadata?.primary_metric || 'evidence_session_ndcg@10')}<br>方法：${esc((protocol.retrieval_methods || []).join(' · ') || 'UNKNOWN')}</small>
        <button class="btn small" data-rs-nav="experiments">审阅完整协议</button>
      </section>
      <section class="rs-card">
        <span>LongMemEval-S</span>
        <h3>${esc(dataset.title || '尚未绑定')}</h3>
        <p>${esc(dataset.license || 'LICENSE UNKNOWN')} · ${esc(dataset.size_bytes || 0)} bytes · ${esc(dataset.record_count || 'UNKNOWN')} records</p>
        <small>${esc(dataset.sha256 || 'SHA-256 UNKNOWN')}<br>${esc(dataset.download_gate || 'WAITING_FOR_DATASET_APPROVAL')}</small>
        <details class="rs-token-details"><summary>查看精确授权 token</summary><code>${esc(datasetToken)}</code><p>批准只更新 gate；不会立即联网，也不会自动下载。</p></details>
      </section>
    </div>
    ${startup.current_step === 8 ? `
      <section class="rs-section"><div class="rs-message pending"><b>下一步需要你决定</b><span>在“问题实验室”批准或拒绝推荐问题。批准理由会写入 append-only decision。</span></div><button class="btn primary" data-rs-nav="questions">去审阅研究问题</button></section>
    ` : ''}
    ${startup.current_step === 9 ? `
      <section class="rs-section"><div class="rs-message pending"><b>下一步需要你决定</b><span>协议参数已冻结，仍需用户审阅。批准不会自动启动实验。</span></div><button class="btn primary" data-rs-nav="experiments">去审阅 Protocol</button></section>
    ` : ''}
    ${startup.current_step === 10 && dataset.id ? approvalTokenForm({
      targetType: 'DATASET',
      targetId: dataset.id,
      token: datasetToken,
      label: '批准 LongMemEval-S 下载',
      hint: `只会记录批准并更新下载门；不会立即联网。必须匹配 ${dataset.sha256 || '冻结 SHA-256'}。`,
    }) : ''}
    ${startup.current_step === 11 ? `<section class="rs-section"><div class="rs-message pending"><b>数据尚未验证</b><span>下载后必须检查文件大小、SHA-256 和 schema。当前界面不会伪造“已验证”。</span></div></section>` : ''}
    ${startup.current_step === 12 && currentRun ? approvalTokenForm({
      targetType: 'RUN',
      targetId: currentRun.id,
      token: runToken,
      label: '批准 CPU-only 实验执行',
      hint: '只有数据集 hash/schema 已验证且协议已批准时才会接受该 token；批准后仍需显式启动命令。',
    }) : ''}
    <section class="rs-section">
      <div class="rs-section-head"><h3>Run Monitor</h3><span>${esc(currentMonitor.status || 'NOT_CREATED')}</span></div>
      ${currentRun ? `
        <div class="rs-monitor">
          <div class="rs-monitor-facts">
            <span>当前阶段<b>${esc(currentMonitor.current_phase || 'WAITING_FOR_APPROVAL')}</b></span>
            <span>Current Fold<b>${esc(currentMonitor.current_fold ?? '—')}</b></span>
            <span>Completed queries<b>${esc(currentMonitor.completed_queries ?? 'UNKNOWN')}</b></span>
            <span>Started<b>${esc(currentMonitor.started_at || '尚未开始')}</b></span>
            <span>Latest log<b>${esc(currentMonitor.log_ref || '无')}</b></span>
          </div>
          <div class="rs-phase-list">${(currentMonitor.phases || []).map((row) => `<span data-state="${esc(row.state)}"><b>${esc(row.number)}</b>${esc(row.title)}</span>`).join('')}</div>
        </div>
      ` : '<div class="rs-empty compact">尚未创建 Protocol v3 Run Plan。</div>'}
    </section>
  `;
}

function literatureDetail(paper) {
  if (!paper) return '';
  const notes = paper.notes || {};
  const reading = paper.reading || {};
  return `
    <article class="rs-reader">
      <div class="rs-reader-head">
        <div>
          <div class="rs-eyebrow">PAPER · ${esc(paper.source_state)}</div>
          <h2>${esc(paper.title)}</h2>
          <p>${esc((paper.authors || []).join(', '))}</p>
          <p>${esc([
            paper.publication_status || 'REVIEW STATUS UNKNOWN',
            paper.venue || '',
          ].filter(Boolean).join(' · '))}</p>
        </div>
        <a class="btn small" href="${esc(paper.url)}" target="_blank" rel="noopener">打开来源</a>
      </div>
      <div class="rs-identity">
        <span>${esc(paper.arxiv_id ? `arXiv:${paper.arxiv_id} ${paper.arxiv_version}` : paper.doi || '无稳定标识')}</span>
        <span>${esc(paper.license_or_access || '许可/访问状态 UNKNOWN')}</span>
        <span>${paper.date_inspected ? `检查于 ${esc(dateText(paper.date_inspected))}` : '尚未记录全文检查时间'}</span>
      </div>
      ${(paper.extraction_limitations || []).length ? `<div class="rs-message pending"><b>提取限制</b><span>${esc(paper.extraction_limitations.join('；'))}</span></div>` : ''}
      <p class="rs-abstract">${esc(paper.abstract || '摘要尚未导入。')}</p>
      ${Object.keys(notes).length ? `
        <div class="rs-notes">
          <h3>结构化阅读笔记</h3>
          ${['problem', 'main_contribution', 'method', 'main_findings'].map((key) => `
            <div><b>${{ problem: '问题', main_contribution: '主要贡献', method: '方法', main_findings: '主要发现' }[key]}</b><p>${esc(notes[key] || '未填写')}</p></div>
          `).join('')}
          <div><b>局限</b><p>${esc((notes.limitations || []).join('；') || '未填写')}</p></div>
          <div><b>页码 / 章节证据</b><ul>${(notes.page_section_refs || []).map((ref) => `
            <li><code>${esc(ref.location)}</code> ${esc(ref.note)}</li>
          `).join('') || '<li>尚无精确定位</li>'}</ul></div>
        </div>
      ` : ''}
      <div class="rs-reading-card">
        <div class="rs-reading-head">
          <div><small>中文阅读卡</small><h3>${esc(paper.title)}</h3></div>
          <div>${badge(reading.status || 'TO_READ')} ${badge(reading.priority || 'UNRANKED')}</div>
        </div>
        <p>${esc(reading.chinese_summary || '中文总结尚未生成；不要把英文摘要当成独立复核。')}</p>
        <div class="rs-protocol-grid">
          <div><span>为什么相关</span><b>${esc(reading.relevance_summary || 'UNKNOWN')}</b></div>
          <div><span>Motivation</span><b>${esc(reading.motivation || notes.motivation || 'UNKNOWN')}</b></div>
          <div><span>Baselines</span><b>${esc((reading.baselines || notes.baselines || []).join(' · ') || 'UNKNOWN')}</b></div>
          <div><span>Metrics</span><b>${esc((reading.metrics || notes.evaluation_metrics || []).join(' · ') || 'UNKNOWN')}</b></div>
        </div>
        ${(reading.reading_sections || []).length ? `
          <div class="rs-reading-sections">
            ${reading.reading_sections.map((section) => `
              <article>
                <code>${esc(section.location)}</code>
                <h4>${esc(section.why_it_matters || '为什么读这一节')}</h4>
                <p>${esc(section.main_claim || '')}</p>
                ${section.figure_or_table ? `<small>图表：${esc(section.figure_or_table)}</small>` : ''}
                <div><b>读完要能回答</b><ul>${(section.questions || []).map((item) => `<li>${esc(item)}</li>`).join('') || '<li>尚未生成问题</li>'}</ul></div>
                <div><b>影响的 RQ</b><span>${esc((section.affects_question_refs || []).map((id) => detailQuestionShort(id)).join(' · ') || '未指定')}</span></div>
                ${section.required_output ? `<div><b>完成后输出</b><span>${esc(section.required_output)}</span></div>` : ''}
              </article>
            `).join('')}
          </div>
        ` : ''}
        <form class="rs-form inset" data-rs-form="reading" data-literature="${esc(paper.id)}">
          <h3>记录阅读进度与自己的理解</h3>
          <div class="rs-form-grid">
            <label>阅读状态<select name="status">${['TO_READ','READING','READ','NOTES_COMPLETED','CLOSE_READ_COMPLETED'].map((value) => `<option value="${value}" ${value === (reading.status || 'TO_READ') ? 'selected' : ''}>${esc(label(value))}</option>`).join('')}</select></label>
            <label>优先级<select name="priority">${['TIER_A','TIER_B','TIER_C','UNRANKED'].map((value) => `<option value="${value}" ${value === (reading.priority || 'UNRANKED') ? 'selected' : ''}>${esc(label(value))}</option>`).join('')}</select></label>
          </div>
          <label>自己的笔记 / 解释<textarea name="user_notes">${esc(reading.user_notes || '')}</textarea></label>
          <label>仍不理解的问题（每行一条）<textarea name="user_questions">${esc((reading.user_questions || []).join('\n'))}</textarea></label>
          <button class="btn primary">保存阅读状态</button>
        </form>
      </div>
      <form class="rs-form inset" data-rs-form="notes" data-literature="${esc(paper.id)}">
        <h3>记录为已检查</h3>
        <label>问题<input name="problem" value="${esc(notes.problem || '')}" required></label>
        <label>主要贡献<textarea name="main_contribution" required>${esc(notes.main_contribution || '')}</textarea></label>
        <label>方法<textarea name="method" required>${esc(notes.method || '')}</textarea></label>
        <label>主要发现<textarea name="main_findings" required>${esc(notes.main_findings || '')}</textarea></label>
        <label>局限（每行一条）<textarea name="limitations">${esc((notes.limitations || []).join('\n'))}</textarea></label>
        <label>页码 / 章节证据（每行：位置 | 说明）
          <textarea name="page_refs" required placeholder="pp. 1-2, Abstract | Five abilities and benchmark contribution">${esc((notes.page_section_refs || []).map((ref) => `${ref.location} | ${ref.note}`).join('\n'))}</textarea>
        </label>
        <button class="btn primary">保存阅读笔记</button>
      </form>
    </article>
  `;
}

function literature() {
  const detail = S.detail;
  if (!detail) return empty('先创建研究项目', '文献必须归属于真实 Research Project。');
  const selected = detail.literature?.find((row) => row.id === S.literatureId);
  return `
    ${projectHeader()}
    <section class="rs-toolbar">
      <form class="rs-search" data-rs-form="discover">
        <input name="query" value="agent memory" aria-label="文献检索词">
        <input name="categories" value="cs.CL cs.AI" aria-label="arXiv 分类">
        <button class="btn primary">搜索现有 arXiv 来源</button>
      </form>
      <small>检索只调用 Cairn 已安装的 arXiv 连接器；搜索命中不等于论文已读。</small>
    </section>
    ${S.discovery.length ? `
      <section class="rs-section">
        <div class="rs-section-head"><h3>检索候选</h3><span>${esc(S.discoveryTrace?.path || '')}</span></div>
        <div class="rs-list">${S.discovery.map((row, index) => `
          <article class="rs-row candidate">
            <div><h4>${esc(row.title)}</h4><p>${esc(row.arxiv_id || row.url)}</p></div>
            <button class="btn small" data-rs-import-candidate="${index}">加入文献桌</button>
          </article>
        `).join('')}</div>
      </section>
    ` : ''}
    <div class="rs-split">
      <section class="rs-paper-list">
        <div class="rs-section-head"><h3>文献记录</h3><span>${detail.literature?.length || 0} 条</span></div>
        ${(detail.literature || []).map((paper) => `
          <button class="rs-paper-row ${paper.id === S.literatureId ? 'active' : ''}" data-rs-literature="${esc(paper.id)}">
            <span>${badge(paper.source_state)}</span>
            <b>${esc(paper.title)}</b>
            <small>${esc(paper.publication_status || 'STATUS UNKNOWN')} · ${esc(paper.arxiv_id ? `arXiv:${paper.arxiv_id} ${paper.arxiv_version}` : paper.doi || '身份 UNKNOWN')}</small>
          </button>
        `).join('') || empty('暂无文献', '从上方搜索并导入候选，或通过审计导入真实全文。')}
      </section>
      <section class="rs-reader-column">${literatureDetail(selected) || empty('选择一篇论文', '查看来源身份、结构化笔记和 Claim–Evidence Matrix。')}</section>
    </div>
    <section class="rs-section">
      <div class="rs-section-head"><h3>Claim–Evidence Matrix</h3><span>模型综合不是 primary evidence</span></div>
      <div class="rs-list">${(detail.claims || []).map((claim) => `
        <article class="rs-claim">
          <h4>${esc(claim.text)}</h4>
          <div>${badge(claim.evidence_quality)} ${badge(claim.confidence)}</div>
          <p>支持：${esc((claim.supporting_literature_refs || []).join(', ') || 'NONE')}</p>
          <p>反证：${esc((claim.contradicting_literature_refs || []).join(', ') || 'NONE')}</p>
          ${((claim.supporting_page_refs || []).length + (claim.contradicting_page_refs || []).length) ? `
            <small>页/节：${esc([
              ...(claim.supporting_page_refs || []),
              ...(claim.contradicting_page_refs || []),
            ].join(' · '))}</small>
          ` : ''}
          <small>${esc(claim.uncertainty || '不确定项未填写')}</small>
        </article>
      `).join('') || '<div class="rs-empty compact">没有 claim 记录。</div>'}</div>
      <form class="rs-form" data-rs-form="claim">
        <h3>新增证据主张</h3>
        <label>Claim<textarea name="text" required></textarea></label>
        <label>支持文献<select name="supporting">${(detail.literature || []).map((row) => `<option value="${esc(row.id)}">${esc(row.title)}</option>`).join('')}</select></label>
        <label>反证 / 限制文献<select name="contradicting"><option value="">NONE</option>${(detail.literature || []).map((row) => `<option value="${esc(row.id)}">${esc(row.title)}</option>`).join('')}</select></label>
        <div class="rs-form-grid">
          <label>证据质量<select name="evidence_quality"><option>UNKNOWN</option><option>LOW</option><option>MEDIUM</option><option>HIGH</option></select></label>
          <label>置信度<select name="confidence"><option>UNKNOWN</option><option>LOW</option><option>MEDIUM</option><option>HIGH</option></select></label>
        </div>
        <label>不确定性<textarea name="uncertainty"></textarea></label>
        <button class="btn primary">保存 Claim</button>
      </form>
    </section>
  `;
}

function questions() {
  const detail = S.detail;
  if (!detail) return empty('先创建研究项目', '问题与假设必须归属于一条真实研究线。');
  const paperName = (id) => detail.literature?.find((row) => row.id === id)?.title || id;
  return `
    ${projectHeader()}
    <section class="rs-section">
      <div class="rs-section-head"><h3>Research Gap Registry</h3><span>缺口只是候选，不是自动 novelty</span></div>
      <div class="rs-list">${(detail.gaps || []).map((row) => `
        <article class="rs-question rs-gap">
          <div class="rs-question-head"><div>${badge(row.status)}<h4>${esc(row.statement)}</h4></div></div>
          <p>已做到：${esc(row.what_papers_accomplished || 'UNKNOWN')}</p>
          <p>观察到的限制：${esc(row.observed_limitation || 'UNKNOWN')}</p>
          <div class="rs-question-evidence">
            <div><b>支持证据</b>${esc((row.supporting_evidence || []).join('；') || 'UNKNOWN')}</div>
            <div><b>反证 / 待补</b>${esc((row.contradicting_evidence || []).join('；') || 'UNKNOWN')}</div>
          </div>
          ${!['LITERATURE_SUPPORTED_GAP', 'USER_REJECTED'].includes(row.status) ? `<div class="rs-actions rs-decision-actions">
            <input class="rs-decision-reason" data-rs-reason="${esc(row.id)}" placeholder="记录确认或拒绝理由">
            <button class="btn small primary" data-rs-decision="GAP" data-target="${esc(row.id)}" data-decision="ACCEPTED">确认有文献支持</button>
            <button class="btn small" data-rs-decision="GAP" data-target="${esc(row.id)}" data-decision="REJECTED">拒绝候选</button>
          </div>` : ''}
        </article>
      `).join('') || empty('还没有 gap 记录', '一个 gap 必须写清已检查论文、已有贡献、实际限制和反证。')}</div>
      <form class="rs-form" data-rs-form="gap">
        <h3>新增候选 gap</h3>
        <label>所属问题<select name="question_id">${(detail.questions || []).map((row) => `<option value="${esc(row.id)}">${esc(row.text)}</option>`).join('')}</select></label>
        <label>候选缺口<textarea name="statement" required></textarea></label>
        <label>相关论文已完成什么<textarea name="what_papers_accomplished" required></textarea></label>
        <label>实际观察到的限制<textarea name="observed_limitation" required></textarea></label>
        <label>支持证据（每行一条）<textarea name="supporting_evidence"></textarea></label>
        <label>反证或待补证据（每行一条）<textarea name="contradicting_evidence"></textarea></label>
        <button class="btn primary">保存候选 gap</button>
      </form>
    </section>
    <section class="rs-section">
      <div class="rs-section-head"><h3>候选研究问题</h3><span>Agent 只能提议，不能批准</span></div>
      <div class="rs-list">${(detail.questions || []).map((row) => `
        <article class="rs-question">
          <div class="rs-question-head"><div>${badge(row.status)}<h4>${esc(row.text)}</h4></div><small>v${esc(row.version || 1)}</small></div>
          <p>${esc(row.background || row.motivation || '背景待补充')}</p>
          <div class="rs-claims-mini"><span>候选 gap</span>${esc(row.candidate_gap || 'UNKNOWN')}</div>
          <div class="rs-question-evidence">
            <div><b>支持文献</b>${esc((row.supporting_literature_refs || []).map(paperName).join('；') || 'UNKNOWN')}</div>
            <div><b>反证 / 限制</b>${esc((row.contradicting_literature_refs || []).map(paperName).join('；') || 'UNKNOWN')}</div>
          </div>
          <div class="rs-form-grid">
            <span>重要性 ${badge(row.importance)}</span>
            <span>可行性 ${badge(row.feasibility)}</span>
          </div>
          ${row.status !== 'USER_APPROVED' ? `<div class="rs-actions rs-decision-actions">
            <input class="rs-decision-reason" data-rs-reason="${esc(row.id)}" placeholder="写下批准或拒绝理由">
            <button class="btn small primary" data-rs-decision="QUESTION" data-target="${esc(row.id)}" data-decision="ACCEPTED">批准研究方向</button>
            <button class="btn small" data-rs-decision="QUESTION" data-target="${esc(row.id)}" data-decision="REJECTED">拒绝</button>
          </div>` : ''}
          <details class="rs-edit">
            <summary>修订问题并保留版本</summary>
            <form class="rs-form inset" data-rs-form="question-edit" data-question="${esc(row.id)}">
              <label>研究问题<textarea name="text" required>${esc(row.text)}</textarea></label>
              <label>背景<textarea name="background">${esc(row.background || '')}</textarea></label>
              <label>候选 gap<textarea name="candidate_gap">${esc(row.candidate_gap || '')}</textarea></label>
              <button class="btn primary">保存新版本</button>
            </form>
          </details>
        </article>
      `).join('') || empty('还没有研究问题', '问题必须建立在已检查文献而不是空泛的热点词上。')}</div>
      <form class="rs-form" data-rs-form="question">
        <h3>新增候选问题</h3>
        <label>研究问题<textarea name="text" required></textarea></label>
        <label>背景 / 动机<textarea name="background"></textarea></label>
        <label>候选 gap<textarea name="candidate_gap"></textarea></label>
        <label>相关文献 ID（逗号分隔）<input name="related_literature_refs"></label>
        <label>支持文献 ID（逗号分隔）<input name="supporting_literature_refs"></label>
        <label>反证 / 限制文献 ID（逗号分隔）<input name="contradicting_literature_refs"></label>
        <div class="rs-form-grid">
          <label>重要性<select name="importance"><option>UNKNOWN</option><option>LOW</option><option>MEDIUM</option><option>HIGH</option></select></label>
          <label>可行性<select name="feasibility"><option>UNKNOWN</option><option>LOW</option><option>MEDIUM</option><option>HIGH</option></select></label>
        </div>
        <label>替代解释（每行一条）<textarea name="alternative_explanations"></textarea></label>
        <button class="btn primary">保存候选问题</button>
      </form>
    </section>
    <section class="rs-section">
      <div class="rs-section-head"><h3>竞争假设</h3><span>允许保留多个，不自动选“最好看”</span></div>
      <div class="rs-list">${(detail.hypotheses || []).map((row) => `
        <article class="rs-question">
          <div class="rs-question-head"><div>${badge(row.status)}<h4>${esc(row.statement)}</h4></div></div>
          <p>预期：${esc(row.expected_outcome)}</p>
          <p>可证伪条件：${esc(row.falsification_condition)}</p>
          ${row.status !== 'USER_APPROVED' ? `<div class="rs-actions rs-decision-actions">
            <input class="rs-decision-reason" data-rs-reason="${esc(row.id)}" placeholder="写下批准或拒绝理由">
            <button class="btn small primary" data-rs-decision="HYPOTHESIS" data-target="${esc(row.id)}" data-decision="ACCEPTED">批准假设</button>
            <button class="btn small" data-rs-decision="HYPOTHESIS" data-target="${esc(row.id)}" data-decision="REJECTED">拒绝</button>
          </div>` : ''}
        </article>
      `).join('') || '<div class="rs-empty compact">还没有可检验假设。</div>'}</div>
      <form class="rs-form" data-rs-form="hypothesis">
        <h3>新增可证伪假设</h3>
        <label>所属问题<select name="question_id">${(detail.questions || []).map((row) => `<option value="${esc(row.id)}">${esc(row.text)}</option>`).join('')}</select></label>
        <label>假设<textarea name="statement" required></textarea></label>
        <label>预期结果<textarea name="expected_outcome" required></textarea></label>
        <label>可证伪条件<textarea name="falsification_condition" required></textarea></label>
        <label>替代解释（每行一条）<textarea name="alternative_explanations"></textarea></label>
        <button class="btn primary">保存假设</button>
      </form>
    </section>
  `;
}

function formatExperimentMetric(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number.toFixed(3) : '—';
}

function parallelExperiments(detail) {
  const allJobs = Array.isArray(S.experiments) ? S.experiments : [];
  const filter = ['all', 'running', 'completed', 'failed'].includes(S.expFilter) ? S.expFilter : 'all';
  const jobs = allJobs.filter((job) => {
    const status = String(job.status || '').toUpperCase();
    if (filter === 'running') return ['QUEUED', 'RUNNING'].includes(status);
    if (filter === 'completed') return status === 'COMPLETED';
    if (filter === 'failed') return status === 'FAILED';
    return true;
  });
  const selected = allJobs
    .filter((job) => (S.compareJobs || []).includes(job.job_id))
    .slice(0, 4);
  const configs = Array.isArray(S.expConfigs) && S.expConfigs.length
    ? S.expConfigs
    : [{ label: 'Config A', budget: 4096, fold_count: 5 }];
  const sdk = getWorkspaceSdk();
  const statusView = (status) => sdk ? sdk.statusBadgeHtml(status) : badge(status);
  const rows = jobs.map((job) => {
    const config = job.config || {};
    const metrics = job.metrics || {};
    const router = metrics.deterministic_query_feature_router || {};
    const hybrid = metrics.fixed_hybrid_rrf || {};
    const running = job.status === 'RUNNING' || job.status === 'QUEUED';
    const checked = selected.some((item) => item.job_id === job.job_id);
    return `
      <tr>
        <td><input type="checkbox" data-rs-exp-compare="${esc(job.job_id)}" aria-label="固定为对照" ${checked ? 'checked' : ''} ${!checked && selected.length >= 4 ? 'disabled' : ''}></td>
        <td><b>${esc(job.label || config.label || job.job_id)}</b><br><small>${esc(job.job_id || '')}${job.retry_of ? `<br>retry of ${esc(job.retry_of)}` : ''}</small></td>
        <td>${statusView(job.status || 'QUEUED')}${job.error ? `<br><small>${esc(job.error)}</small>` : ''}</td>
        <td>${esc(config.budget ?? '—')}</td>
        <td>${esc(config.fold_count ?? '—')}</td>
        <td>${formatExperimentMetric(router['evidence_session_ndcg@10'])}</td>
        <td>${formatExperimentMetric(router['evidence_session_recall@5'])}</td>
        <td>${formatExperimentMetric(hybrid['evidence_session_ndcg@10'])}</td>
        <td>${esc(job.result_status || '—')}</td>
        <td>${running ? `<button class="btn small" data-rs-exp-cancel="${esc(job.job_id)}">取消</button>` : ''}${String(job.status || '').toUpperCase() === 'FAILED' ? `<button class="btn small" data-rs-exp-retry="${esc(job.job_id)}">重跑</button>` : ''}</td>
      </tr>`;
  }).join('');
  const compareRows = selected.length >= 2 ? `
    <div class="rs-table-wrap rs-compare-wrap">
      <div class="rs-compare-caption">固定对照 · 2–4 个运行 · <b>TEST_ONLY_SYNTHETIC_FIXTURE（不构成真实实验证据）</b></div>
      <table class="rs-exp-table rs-compare-table">
        <thead><tr><th>指标</th>${selected.map((job) => `<th>${esc(job.label || job.config?.label || shortIdSafe(job.job_id))}</th>`).join('')}</tr></thead>
        <tbody>
          <tr><td>状态</td>${selected.map((job) => `<td>${statusView(job.status || 'QUEUED')}</td>`).join('')}</tr>
          <tr><td>Budget</td>${selected.map((job) => `<td>${esc(job.config?.budget ?? '—')}</td>`).join('')}</tr>
          <tr><td>Folds</td>${selected.map((job) => `<td>${esc(job.config?.fold_count ?? '—')}</td>`).join('')}</tr>
          <tr><td>Router nDCG@10</td>${selected.map((job) => `<td>${formatExperimentMetric(job.metrics?.deterministic_query_feature_router?.['evidence_session_ndcg@10'])}</td>`).join('')}</tr>
          <tr><td>Router Recall@5</td>${selected.map((job) => `<td>${formatExperimentMetric(job.metrics?.deterministic_query_feature_router?.['evidence_session_recall@5'])}</td>`).join('')}</tr>
          <tr><td>Hybrid nDCG@10</td>${selected.map((job) => `<td>${formatExperimentMetric(job.metrics?.fixed_hybrid_rrf?.['evidence_session_ndcg@10'])}</td>`).join('')}</tr>
          <tr><td>result_status</td>${selected.map((job) => `<td>${esc(job.result_status || '—')}</td>`).join('')}</tr>
        </tbody>
      </table>
    </div>` : '<p class="rs-dim-note">勾选至少 2 个运行固定为对照列；最多同时对照 4 个。</p>';
  const eligibleRuns = selected.filter((job) => (
    String(job.status || '').toUpperCase() === 'COMPLETED'
    && /^rrun_[A-Za-z0-9_]+$/.test(String(job.uos_run_id || ''))
  ));
  const proposalForm = eligibleRuns.length ? `
    <form class="rs-form rs-evidence-proposal" data-rs-form="research-evidence-proposal" data-rs-runs="${esc(eligibleRuns.map((job) => job.uos_run_id).join(','))}">
      <h4>从已选实验形成 Research Decision / Memo 草案</h4>
      <p class="rs-dim-note">只生成审批提案，不直接写入 University OS。证据范围由 University OS 的 run 记录重新判定；TEST_ONLY 合成夹具会被强制标注为非真实实验证据，且仍须人工批准。</p>
      <div class="rs-form-grid">
        <label>产物类型<select name="mode"><option value="decision">Research Decision</option><option value="memo">Research Memo</option></select></label>
        <label>标题<input name="title" placeholder="例如：检索路由对照结论（需人工确认）" required></label>
      </div>
      <label>人工理由 / 限制<textarea name="reason" required placeholder="说明这份证据支持什么、不能支持什么。"></textarea></label>
      <button class="btn primary">生成审批提案</button>
    </form>` : '';
  const configRows = configs.map((config, index) => `
    <div class="rs-exp-config-row">
      <input name="exp_label_${index}" value="${esc(config.label || `Config ${index + 1}`)}" aria-label="配置名称" />
      <select name="exp_budget_${index}" aria-label="Token budget">
        ${[2048, 4096, 8192, 16384].map((value) => `<option value="${value}" ${Number(config.budget) === value ? 'selected' : ''}>${value}</option>`).join('')}
      </select>
      <select name="exp_folds_${index}" aria-label="Fold count">
        ${[3, 5, 10].map((value) => `<option value="${value}" ${Number(config.fold_count) === value ? 'selected' : ''}>${value} folds</option>`).join('')}
      </select>
      <button type="button" class="btn small" data-rs-exp-remove="${index}">移除</button>
    </div>`).join('');
  return `
    <section class="rs-section">
      <div class="rs-section-head"><h3>Parallel Experiment Runs</h3><span>仅 TEST_ONLY 合成夹具 · 并发上限 2（可配置到 4）· 不构成实验证据</span></div>
      <div class="rs-message pending"><b>边界</b><span>这里只运行 TEST_ONLY_SYNTHETIC_FIXTURE 的确定性检索夹具并横向比较指标；真实 benchmark 仍停在 WAITING_FOR_APPROVAL，必须人工填写精确审批 token。任何结论或协议改动都需人工确认。</span></div>
      <form class="rs-experiment-form" data-rs-form="parallel-experiment">
        <div class="rs-exp-configs">${configRows}</div>
        <div class="rs-topic-form-actions">
          <button type="button" class="btn small" data-rs-exp-add ${configs.length >= 4 ? 'disabled' : ''}>+ 添加配置</button>
          <button class="btn primary">并发运行（TEST_ONLY）</button>
        </div>
      </form>
      <div class="rs-filter-row" role="group" aria-label="实验状态筛选">
        ${['all', 'running', 'completed', 'failed'].map((value) => `<button class="btn small ${filter === value ? 'primary' : ''}" data-rs-exp-filter="${value}">${({ all: '全部', running: '运行中', completed: '已完成', failed: '失败' })[value]}</button>`).join('')}
      </div>
      ${jobs.length ? `
        <div class="rs-table-wrap">
          <table class="rs-exp-table">
            <thead><tr><th>对照</th><th>配置</th><th>状态</th><th>Budget</th><th>Folds</th><th>Router nDCG@10</th><th>Router Recall@5</th><th>Hybrid nDCG@10</th><th>result_status</th><th></th></tr></thead>
            <tbody>${rows}</tbody>
          </table>
        </div>
        ${compareRows}
        ${proposalForm}
        <p class="rs-dim-note">对比表仅展示确定性夹具指标；需要形成结论时请由你人工确认并记录研究决定。</p>` : '<div class="rs-empty compact">当前筛选下没有实验运行。</div>'}
    </section>`;
}

function experiments() {
  const detail = S.detail;
  if (!detail) return empty('先创建研究项目', '实验必须绑定问题、协议、数据集和不可变 run。');
  const protocols = detail.protocols || [];
  const currentRuns = (detail.runs || []).filter((row) => row.protocol_version === 3 && row.configuration?.plan_class === 'CURRENT_V3');
  const currentPlan = currentRuns[currentRuns.length - 1] || null;
  const monitor = detail.run_monitor || {};
  const results = detail.results_viewer || {};
  const datasetLabel = (id) => detail.datasets?.find((row) => row.id === id)?.title || 'BLOCKED — none confirmed';
  return `
    ${projectHeader()}
    ${parallelExperiments(detail)}
    <section class="rs-section">
      <div class="rs-section-head"><h3>数据集与许可</h3><span>UNKNOWN 不会自动变成可用</span></div>
      <div class="rs-list">${(detail.datasets || []).map((row) => `
        <article class="rs-row">
          <div><h4>${esc(row.title)}</h4><p>${esc(row.source_url || '来源未填写')}</p><small>ROLE · ${esc(row.benchmark_role || 'UNKNOWN')} · ASSESSMENT · ${esc(row.assessment_status || 'UNKNOWN')}</small></div>
          <div>${badge(row.source_state)}<small>DOWNLOAD GATE · ${esc(row.download_gate || 'N/A')}<br>LICENSE · ${esc(row.license || 'UNKNOWN')}<br>SIZE · ${esc(row.size_bytes || 0)} bytes · RECORDS · ${esc(row.record_count || 'UNKNOWN')}<br>SHA-256 · ${esc(row.sha256 || 'UNKNOWN')}<br>SNAPSHOT · ${esc(row.snapshot_date || 'UNKNOWN')}</small></div>
        </article>
      `).join('') || '<div class="rs-empty compact">还没有数据集记录。</div>'}</div>
      <form class="rs-form" data-rs-form="dataset">
        <h3>登记候选数据集</h3>
        <label>名称<input name="title" required></label>
        <label>官方来源 URL<input name="source_url" required></label>
        <div class="rs-form-grid">
          <label>许可证<input name="license" placeholder="UNKNOWN"></label>
          <label>版本<input name="version" placeholder="UNKNOWN"></label>
        </div>
        <label>隐私分类<select name="privacy_classification"><option>UNKNOWN</option><option>PUBLIC</option><option>PERSONAL</option><option>SENSITIVE</option></select></label>
        <button class="btn primary">登记数据集</button>
      </form>
    </section>
    <section class="rs-section">
      <div class="rs-section-head"><h3>Experiment Protocols</h3><span>用户审阅前不执行</span></div>
      <div class="rs-list">${protocols.map((row) => `
        <article class="rs-protocol">
          <div class="rs-question-head"><div>${badge(row.status)} ${row.implementation_status ? badge(row.implementation_status) : ''} ${row.preflight_status ? badge(row.preflight_status) : ''}<h4>${esc(row.objective)}</h4></div><small>v${esc(row.version || 1)}</small></div>
          <div class="rs-protocol-grid">
            <div><span>Dataset</span><b>${esc(datasetLabel(row.dataset_ref))}</b></div>
            <div><span>Dataset gate</span><b>${esc(row.dataset_gate || 'UNKNOWN')}</b></div>
            <div><span>Baselines</span><b>${esc((row.baselines || []).join(', ') || 'UNKNOWN')}</b></div>
            <div><span>Metrics</span><b>${esc((row.metrics || []).join(', ') || 'UNKNOWN')}</b></div>
            <div><span>Seeds</span><b>${esc((row.random_seeds || []).join(', ') || 'UNKNOWN')}</b></div>
            <div><span>Reader</span><b>${esc(row.reader_requirement || 'UNKNOWN')}</b></div>
            <div><span>Estimated cost</span><b>${esc(row.estimated_cost || 'UNKNOWN')}</b></div>
            <div><span>Sample plan</span><b>${esc(row.sample_plan || 'UNKNOWN')}</b></div>
          </div>
          <div class="rs-claims-mini"><span>Retrieval methods</span>${esc((row.retrieval_methods || []).join(' · ') || 'UNKNOWN')}</div>
          <div class="rs-claims-mini"><span>Primary outcome</span>${esc(row.implementation_metadata?.primary_metric || 'UNKNOWN')}</div>
          <div class="rs-claims-mini"><span>Approval gate</span>${esc(row.approval_gate || 'UNKNOWN')}</div>
          <div class="rs-claims-mini"><span>Mandatory validity checks</span>${esc((row.mandatory_validity_checks || []).join(' · ') || 'UNKNOWN')}</div>
          <p>${esc((row.limitations || []).join('；') || '局限尚未填写。')}</p>
          ${row.status === 'DRAFT' ? `<div class="rs-actions rs-decision-actions">
            <input class="rs-decision-reason" data-rs-reason="${esc(row.id)}" placeholder="审阅协议后的批准或拒绝理由">
            <button class="btn small primary" data-rs-decision="PROTOCOL" data-target="${esc(row.id)}" data-decision="ACCEPTED">批准协议</button>
            <button class="btn small" data-rs-decision="PROTOCOL" data-target="${esc(row.id)}" data-decision="REJECTED">拒绝协议</button>
          </div>` : ''}
          ${row.status === 'USER_APPROVED' ? `<div class="rs-actions">
            <button class="btn small primary" data-rs-protocol-ready="${esc(row.id)}">标记可执行</button>
          </div>` : ''}
        </article>
      `).join('') || empty('没有实验协议', '初始探索可以停在 METHOD_DESIGN；不要伪造数据集来制造“可运行”。')}</div>
      <form class="rs-form" data-rs-form="protocol">
        <h3>新增协议草案</h3>
        <label>Objective<textarea name="objective" required></textarea></label>
        <label>Dataset<select name="dataset_ref"><option value="">BLOCKED — no confirmed dataset</option>${(detail.datasets || []).map((row) => `<option value="${esc(row.id)}">${esc(row.title)}</option>`).join('')}</select></label>
        <label>Baselines（逗号分隔）<input name="baselines"></label>
        <label>Methods（逗号分隔）<input name="proposed_methods"></label>
        <label>Metrics（逗号分隔）<input name="metrics"></label>
        <label>Validity risks（每行一条）<textarea name="validity_risks"></textarea></label>
        <label>状态<select name="status"><option>BLOCKED</option><option>DRAFT</option></select></label>
        <button class="btn primary">保存协议</button>
      </form>
    </section>
    <section class="rs-section">
      <div class="rs-section-head"><h3>当前 Protocol v3 Run Plan</h3><span>与历史 v1 计划分开</span></div>
      ${currentPlan ? `
        <article class="rs-run current-plan">
          <div>${badge(currentPlan.status)}<h4>${esc(currentPlan.execution_approval || 'NOT_APPROVED')}</h4><p>Protocol v${esc(currentPlan.protocol_version)} · ${esc(currentPlan.protocol_hash || 'HASH MISSING')}</p></div>
          <div><small>DATASET · ${esc(currentPlan.dataset_snapshot_sha256 || 'UNKNOWN')}<br>ENVIRONMENT · ${esc(currentPlan.environment || 'UNKNOWN')}<br>PHASE · ${esc(monitor.current_phase || 'WAITING_FOR_APPROVAL')}<br>COMMAND · ${esc(currentPlan.command || 'UNKNOWN')}</small></div>
        </article>
      ` : `<div class="rs-empty compact"><b>尚未创建当前 Run Plan</b><p>协议 v3 已存在，但尚未建立与 exact protocol hash 关联的计划。</p><button class="btn small primary" data-rs-prepare-run data-protocol="${esc(protocols[0]?.id || '')}">创建 Protocol v3 Run Plan</button></div>`}
      ${currentPlan ? `
        <div class="rs-monitor">
          <div class="rs-monitor-facts">
            <span>Run status<b>${esc(monitor.status)}</b></span>
            <span>Current phase<b>${esc(monitor.current_phase)}</b></span>
            <span>Current fold<b>${esc(monitor.current_fold ?? '—')}</b></span>
            <span>Queries<b>${esc(monitor.completed_queries ?? 'UNKNOWN')}</b></span>
            <span>Latest log<b>${esc(monitor.log_ref || '无')}</b></span>
          </div>
          <div class="rs-phase-list">${(monitor.phases || []).map((row) => `<span data-state="${esc(row.state)}"><b>${esc(row.number)}</b>${esc(row.title)}</span>`).join('')}</div>
          ${monitor.exact_query_progress_available ? '' : '<p class="rs-dim-note">系统只显示真实阶段；没有精确 query 进度时不生成百分比。</p>'}
        </div>
      ` : ''}
    </section>
    <section class="rs-section">
      <div class="rs-section-head"><h3>结果查看器</h3><span>${results.has_results ? '真实结果' : '尚未执行'}</span></div>
      ${results.has_results ? `
        <div class="rs-list">${(results.runs || []).map((row) => `<article class="rs-run"><div><h4>${esc(row.id)}</h4><p>${esc(row.status)}</p></div><pre>${esc(JSON.stringify(row.metrics || {}, null, 2))}</pre></article>`).join('')}</div>
      ` : `<div class="rs-empty"><b>NO RESULT</b><p>${esc(results.message || '尚无真实结果。')}</p><small>Reader-free retrieval 指标不能被解释为回答准确率或 novelty。</small></div>`}
      <div class="rs-guide-grid compact-grid">
        ${Object.entries(results.metric_explanations_zh || {}).map(([key, value]) => `<article><h4>${esc(key)}</h4><p>${esc(value)}</p></article>`).join('')}
      </div>
      <div class="rs-message pending"><b>结果不能证明什么</b><span>${esc((results.does_not_establish || []).join(' · '))}</span></div>
    </section>
    <section class="rs-section">
      <div class="rs-section-head"><h3>历史 / 当前 Run Registry</h3><span>成功执行 ≠ 科研支持</span></div>
      <div class="rs-list">${(detail.runs || []).map((row) => {
        const isCurrent = currentRuns.includes(row);
        return `
        <article class="rs-run">
          <div>${badge(row.status)}<h4>${isCurrent ? '当前 v3 Run Plan' : '历史 Planned Run'} · ${esc(dateText(row.created_at))}</h4><p>协议版本 v${esc(row.protocol_version || 1)} · 创建于 ${esc(dateText(row.created_at))}</p>${isCurrent ? '' : '<small>历史 G2-R0 配置，未使用当前 dataset hash / command，不计为 v3 Run。</small>'}</div>
          <div><small>REPRODUCTION · ${esc(row.reproduction_status)}<br>DATASET · ${esc(row.dataset_snapshot_sha256 || 'UNKNOWN')}<br>CODE · ${esc(row.git_commit || 'UNKNOWN')}<br>ARTIFACTS · ${esc(Object.keys(row.artifact_hashes || {}).length)} · LOG · ${esc(row.log_ref || 'UNKNOWN')}</small><pre>${esc(JSON.stringify(row.metrics || {}, null, 2))}</pre></div>
        </article>
      `; }).join('') || '<div class="rs-empty compact">没有 Run。单个 run 也不能证明泛化。</div>'}</div>
    </section>
  `;
}

function writing() {
  const detail = S.detail;
  if (!detail) return empty('先创建研究项目', 'Memo 只能从真实研究记录生成。');
  return `
    ${projectHeader()}
    <section class="rs-toolbar">
      <form class="rs-inline-form" data-rs-form="memo">
        <select name="memo_type">
          <option value="RESEARCH_EXPLORATION">Research Exploration Memo</option>
          <option value="LITERATURE_REVIEW">Literature Review</option>
          <option value="EXPERIMENT_PROTOCOL">Experiment Protocol</option>
          <option value="EXPERIMENT_REPORT">Experiment Report</option>
          <option value="RESEARCH_PROGRESS">Research Progress</option>
          <option value="RESEARCH_DECISION_BRIEF">Research Decision Brief</option>
        </select>
        <button class="btn primary">从真实记录生成新版本</button>
      </form>
      <small>Memo 不声明 publication readiness。</small>
    </section>
    <div class="rs-split">
      <section class="rs-paper-list">
        <div class="rs-section-head"><h3>Memo versions</h3><span>${detail.memos?.length || 0}</span></div>
        ${(detail.memos || []).slice().reverse().map((memo) => `
          <button class="rs-paper-row ${S.memo?.id === memo.id ? 'active' : ''}" data-rs-memo="${esc(memo.id)}">
            ${badge(memo.status)}
            <b>${esc(memo.title)}</b>
            <small>${esc(memo.memo_type)} · v${esc(memo.version)}</small>
          </button>
        `).join('') || empty('还没有 Memo', '先保存至少一篇真实论文笔记和候选问题。')}
      </section>
      <section class="rs-reader-column">${S.memo ? `
        <article class="rs-reader">
          <div class="rs-reader-head"><div><div class="rs-eyebrow">RESEARCH MEMO · v${esc(S.memo.version)}</div><h2>${esc(S.memo.title)}</h2></div>
          <button class="btn small primary" data-rs-publish="${esc(S.memo.id)}">发布外部 PDF</button></div>
          <div class="rs-markdown">${renderLearningMarkdown(S.memo.markdown || '')}</div>
        </article>
      ` : empty('选择 Memo', '预览由真实文献、问题、协议、run 和 limitations 生成的 Markdown。')}</section>
    </div>
    <section class="rs-section">
      <div class="rs-section-head"><h3>Publication receipts</h3><span>文件名 + hash；正常视图不展示本机路径</span></div>
      <div class="rs-list">${(detail.publications || []).map((row) => `
        <article class="rs-row"><div><h4>${esc(row.file_name)}</h4><p>${esc(row.file_sha256)}</p></div><small>${esc(row.size_bytes)} bytes · ${esc(dateText(row.published_at))}</small></article>
      `).join('') || '<div class="rs-empty compact">尚未发布 Research PDF。</div>'}</div>
    </section>
  `;
}

function body() {
  if (S.busy && !S.detail) return `<div class="rs-loading">正在读取 Research Workspace…</div>`;
  if (S.active === 'guide') return guide();
  if (S.active === 'start') return startResearch();
  if (S.active === 'literature') return literature();
  if (S.active === 'questions') return questions();
  if (S.active === 'experiments') return experiments();
  if (S.active === 'writing') return writing();
  return overview();
}

function syncWorkspaceContext() {
  const sdk = ctxRef?.workspace || getWorkspaceSdk();
  if (!sdk || typeof sdk.setContext !== 'function') return;
  const project = S.detail?.project;
  sdk.setContext({
    domain: 'research',
    project_ref: S.projectId ? {
      kind: 'research_project',
      id: S.projectId,
      ...(project?.title ? { label: project.title } : {}),
    } : null,
    task_ref: null,
    workflow_run_ref: null,
    artifact_ref: null,
    view: S.active,
    filters: { experiment_status: S.expFilter },
  }, { replace: true, syncHash: true });
}

function render() {
  if (!mountedRoot) return;
  mountedRoot.removeAttribute('aria-busy');
  mountedRoot.querySelector('.rs-shell')?.removeAttribute('aria-busy');
  const sdk = getWorkspaceSdk();
  mountedRoot.innerHTML = `${sdk?.SDK_STYLE || ''}
    <div class="rs-shell">
      <header class="rs-top rs-top-compact">
        <div>
          <div class="rs-eyebrow">RESEARCH WORKSPACE</div>
          <h1>研究任务</h1>
        </div>
        <div class="rs-top-meta">
          <span>${esc(S.home?.counts?.literature || 0)} imported papers</span>
          <span>${esc(S.home?.counts?.inspected_literature || 0)} inspected</span>
          <span>${esc(S.home?.counts?.literature_candidates || 0)} search candidates</span>
          <span>${esc(S.home?.counts?.questions || 0)} questions</span>
          <span>${esc(S.home?.counts?.runs || 0)} runs</span>
          <span>Real &amp; Verified · UOS 只读投影</span>
        </div>
      </header>
      <div class="rs-layout">
        ${nav()}
        <main class="rs-stage">
          ${errorBox()}
          ${noticeBox()}
          ${body()}
        </main>
        ${contextDrawer()}
      </div>
    </div>
  `;
  bind();
  syncWorkspaceContext();
}

function markBusy(label) {
  if (!mountedRoot) return;
  mountedRoot.setAttribute('aria-busy', 'true');
  mountedRoot.querySelector('.rs-shell')?.setAttribute('aria-busy', 'true');
  mountedRoot.querySelectorAll('button, input, textarea, select').forEach((node) => {
    node.disabled = true;
  });
  const stage = mountedRoot.querySelector('.rs-stage');
  if (stage && !stage.querySelector('.rs-busy-note')) {
    const note = document.createElement('div');
    note.className = 'rs-message pending rs-busy-note';
    note.innerHTML = `<b>正在执行</b><span>${esc(label)}</span>`;
    stage.prepend(note);
  }
}

async function loadAll(projectId = '') {
  S.busy = 'load';
  S.error = '';
  S.contextError = '';
  try {
    S.home = await api('GET', '/api/research/home');
    if (!Array.isArray(S.home.projects)) S.home.projects = [];
    const current = S.home.projects.some((project) => project.id === S.projectId) ? S.projectId : '';
    const id = projectId || current || S.home.active_project_id || S.home.active_project?.id || S.home.projects[0]?.id || '';
    S.projectId = id;
    if (id) S.detail = await api('GET', `/api/research/projects/${encodeURIComponent(id)}`);
    else S.detail = null;
    if (id) {
      const [contextResult, experimentResult] = await Promise.all([
        api('GET', `/api/workspace/research-context?project_id=${encodeURIComponent(id)}`)
          .catch((error) => {
            S.contextError = safeError(error);
            return null;
          }),
        api('GET', `/api/research/experiments?project_id=${encodeURIComponent(id)}`)
          .catch(() => ({ jobs: [] })),
      ]);
      S.context = contextResult || null;
      S.experiments = Array.isArray(experimentResult.jobs) ? experimentResult.jobs : [];
    } else {
      S.context = null;
      S.experiments = [];
    }
  } catch (error) {
    S.error = safeError(error);
  } finally {
    S.busy = '';
    render();
    if (S.active === 'experiments' && (S.experiments || []).some((job) => ['QUEUED', 'RUNNING'].includes(job.status))) {
      scheduleExperimentPoll();
    }
  }
}

function scheduleExperimentPoll() {
  if (expPollTimer) clearTimeout(expPollTimer);
  expPollTimer = setTimeout(async () => {
    if (!mountedRoot || S.active !== 'experiments') return;
    try {
      const [data, context] = await Promise.all([
        api('GET', `/api/research/experiments?project_id=${encodeURIComponent(S.projectId)}`),
        api('GET', `/api/workspace/research-context?project_id=${encodeURIComponent(S.projectId)}`).catch(() => S.context),
      ]);
      S.experiments = Array.isArray(data.jobs) ? data.jobs : [];
      S.context = context || S.context;
    } catch { /* keep previous snapshot */ }
    render();
    if ((S.experiments || []).some((job) => ['QUEUED', 'RUNNING'].includes(job.status))) scheduleExperimentPoll();
  }, 1500);
}

async function mutate(task, success) {
  S.busy = task;
  S.error = '';
  S.notice = '';
  markBusy('请求已提交，正在等待 University OS 或本地发布器返回结果。');
  try {
    await task();
    S.busy = '';
    S.notice = success;
    await loadAll(S.projectId);
  } catch (error) {
    S.busy = '';
    S.error = safeError(error);
    render();
  }
}

function formValues(form) {
  return Object.fromEntries(new FormData(form).entries());
}

function bind() {
  if (!mountedRoot) return;
  mountedRoot.querySelectorAll('[data-rs-topic]').forEach((button) => {
    button.onclick = () => {
      const id = button.dataset.rsTopic;
      if (!id || id === S.projectId) return;
      S.projectId = id;
      S.literatureId = '';
      S.memo = null;
      S.discovery = [];
      S.active = 'overview';
      S.expFilter = 'all';
      S.compareJobs = [];
      S.notice = '';
      S.error = '';
      loadAll(id);
    };
  });
  const topicNew = mountedRoot.querySelector('[data-rs-topic-new]');
  if (topicNew) topicNew.onclick = () => { S.topicFormOpen = !S.topicFormOpen; render(); };
  const topicCancel = mountedRoot.querySelector('[data-rs-topic-cancel]');
  if (topicCancel) topicCancel.onclick = () => { S.topicFormOpen = false; render(); };
  mountedRoot.querySelectorAll('[data-rs-exp-add]').forEach((button) => {
    button.onclick = () => {
      if (S.expConfigs.length >= 4) return;
      const next = String.fromCharCode(65 + S.expConfigs.length);
      S.expConfigs = [...S.expConfigs, { label: `Config ${next}`, budget: 4096, fold_count: 5 }];
      render();
    };
  });
  mountedRoot.querySelectorAll('[data-rs-exp-remove]').forEach((button) => {
    button.onclick = () => {
      const index = Number(button.dataset.rsExpRemove);
      if (!Number.isInteger(index) || S.expConfigs.length <= 1) return;
      S.expConfigs = S.expConfigs.filter((_, position) => position !== index);
      render();
    };
  });
  mountedRoot.querySelectorAll('[data-rs-exp-cancel]').forEach((button) => {
    button.onclick = () => mutate(
      () => api('POST', `/api/research/experiments/${encodeURIComponent(button.dataset.rsExpCancel)}/cancel`, {}),
      '已请求取消该实验运行。',
    );
  });
  mountedRoot.querySelectorAll('[data-rs-exp-filter]').forEach((button) => {
    button.onclick = () => {
      S.expFilter = button.dataset.rsExpFilter || 'all';
      render();
    };
  });
  mountedRoot.querySelectorAll('[data-rs-exp-compare]').forEach((input) => {
    input.onchange = () => {
      const id = input.dataset.rsExpCompare || '';
      if (!id) return;
      const current = Array.isArray(S.compareJobs) ? S.compareJobs.filter((item) => item !== id) : [];
      S.compareJobs = input.checked ? [...current, id].slice(-4) : current;
      render();
    };
  });
  mountedRoot.querySelectorAll('[data-rs-exp-retry]').forEach((button) => {
    button.onclick = () => mutate(
      () => api('POST', `/api/research/experiments/${encodeURIComponent(button.dataset.rsExpRetry)}/retry`, {}),
      '已创建隔离重跑任务；沿用原参数并继续标记为 TEST_ONLY 合成夹具。',
    );
  });
  mountedRoot.querySelectorAll('[data-rs-open-run]').forEach((button) => {
    button.onclick = () => {
      const sdk = ctxRef?.workspace || getWorkspaceSdk();
      if (sdk?.openEntity) sdk.openEntity('workflow_run', button.dataset.rsOpenRun || '', '', { replace: true });
      if (ctxRef && typeof ctxRef.nav === 'function') ctxRef.nav('collab-hub');
    };
  });
  mountedRoot.querySelectorAll('[data-impact-action]').forEach((button) => {
    button.onclick = () => {
      const action = button.dataset.impactAction || '';
      const cs = button.dataset.changeset || '';
      let editedDiff = null;
      if (action === 'edit-approve') {
        const area = button.closest('[data-ws-proposal]')?.querySelector('[data-impact-diff]');
        try {
          editedDiff = JSON.parse(area?.value || '');
        } catch {
          S.error = 'Diff JSON 解析失败，请修正后再审批。';
          render();
          return;
        }
      }
      mutate(async () => {
        const sdk = ctxRef?.workspace || getWorkspaceSdk();
        const decision = action === 'edit-approve' ? 'approve' : action;
        if (sdk?.submitProposalDecision) {
          await sdk.submitProposalDecision(cs, decision, { editedDiff });
          return;
        }
        await api('POST', `/api/workspace/proposals/${encodeURIComponent(cs)}/decision`, {
          decision, changeset_id: cs, ...(editedDiff ? { edited_diff: editedDiff } : {}),
        });
      }, '人工决策已写入同一审批收件箱，等待 run_loop 重新校验与入账。');
    };
  });
  mountedRoot.querySelectorAll('[data-rs-nav]').forEach((button) => {
    button.onclick = () => {
      S.active = button.dataset.rsNav;
      S.notice = '';
      S.error = '';
      render();
    };
  });
  mountedRoot.querySelectorAll('[data-rs-literature]').forEach((button) => {
    button.onclick = () => {
      S.literatureId = button.dataset.rsLiterature;
      render();
    };
  });
  mountedRoot.querySelectorAll('[data-rs-memo]').forEach((button) => {
    button.onclick = () => {
      S.memo = S.detail?.memos?.find((row) => row.id === button.dataset.rsMemo) || null;
      render();
    };
  });
  mountedRoot.querySelectorAll('[data-rs-import-candidate]').forEach((button) => {
    button.onclick = () => {
      const candidate = S.discovery[Number(button.dataset.rsImportCandidate)];
      mutate(() => api('POST', '/api/research/literature', {
        ...candidate,
        project_id: S.projectId,
        source_state: 'METADATA_RETRIEVED',
        authors: [],
      }), '论文元数据已加入文献桌；全文仍未标记为已检查。');
    };
  });
  mountedRoot.querySelectorAll('[data-rs-decision]').forEach((button) => {
    button.onclick = () => {
      const reason = button.closest('.rs-decision-actions')
        ?.querySelector('.rs-decision-reason')?.value.trim();
      if (!reason) {
        S.error = '请先填写研究决定理由。';
        render();
        return;
      }
      mutate(() => api('POST', '/api/research/decisions', {
        target_type: button.dataset.rsDecision,
        target_id: button.dataset.target,
        decision: button.dataset.decision,
        reason,
        decision_maker: 'USER',
      }), '研究决定已记录；其他候选仍保留。');
    };
  });
  mountedRoot.querySelectorAll('[data-rs-publish]').forEach((button) => {
    button.onclick = () => mutate(
      () => api('POST', `/api/research/memos/${encodeURIComponent(button.dataset.rsPublish)}/publish`, {}),
      'Research Memo 已发布为版本化外部 PDF。',
    );
  });
  mountedRoot.querySelectorAll('[data-rs-protocol-ready]').forEach((button) => {
    button.onclick = () => mutate(
      () => api('PATCH', `/api/research/protocols/${encodeURIComponent(button.dataset.rsProtocolReady)}`, {
        status: 'READY',
      }),
      '实验协议已标记 READY；仍需另一次显式执行命令，当前不会启动 run。',
    );
  });
  mountedRoot.querySelectorAll('[data-rs-prepare-run]').forEach((button) => {
    button.onclick = () => mutate(
      () => api('POST', '/api/research/runs/prepare', {
        protocol_id: button.dataset.protocol,
      }),
      'Protocol v3 Run Plan 已创建；状态为等待用户批准，不会自动执行。',
    );
  });
  mountedRoot.querySelectorAll('form[data-rs-form]').forEach((form) => {
    form.onsubmit = (event) => {
      event.preventDefault();
      const values = formValues(form);
      const kind = form.dataset.rsForm;
      if (kind === 'project') {
        mutate(() => api('POST', '/api/research/projects', {
          title: values.title,
          research_area: values.research_area,
          stage: 'EXPLORATION',
          maturity: 'IDEA_ONLY',
          next_action: '完成有界文献检索',
        }).then((project) => { S.projectId = project.id; }), '探索项目已创建。');
      } else if (kind === 'topic') {
        const seeds = lines(values.seed_literature).map((line) => {
          const parts = line.split('|').map((part) => part.trim());
          const seed = { title: parts[0] || '' };
          const ref = parts[1] || '';
          if (/^10\./.test(ref)) seed.doi = ref;
          else if (/^arxiv:/i.test(ref) || /^\d{4}\.\d{4,5}/.test(ref)) seed.arxiv_id = ref.replace(/^arxiv:/i, '');
          else if (ref) seed.url = ref;
          return seed;
        }).filter((seed) => seed.title);
        mutate(() => api('POST', '/api/research/topics', {
          title: values.title,
          research_area: values.research_area || '未分类',
          research_question: (values.research_question || '').trim(),
          tags: csv(values.tags),
          seed_literature: seeds,
        }).then((data) => {
          S.projectId = data.project.id;
          S.topicFormOpen = false;
        }), 'Research Topic 已创建；研究问题与种子文献已写入 University OS。');
      } else if (kind === 'parallel-experiment') {
        const configs = S.expConfigs.map((_, index) => ({
          label: values[`exp_label_${index}`],
          budget: Number(values[`exp_budget_${index}`]),
          fold_count: Number(values[`exp_folds_${index}`]),
        }));
        mutate(() => api('POST', '/api/research/experiments/parallel', {
          project_id: S.projectId,
          configs,
        }).then((data) => {
          S.experiments = [...(data.jobs || []), ...(S.experiments || [])];
        }), '实验配置已入队；Agent Relay 将并发运行 TEST_ONLY 夹具并回写 University OS。');
      } else if (kind === 'research-evidence-proposal') {
        const evidenceRunIds = String(form.dataset.rsRuns || '').split(',').map((item) => item.trim()).filter(Boolean);
        mutate(() => api('POST', '/api/workspace/research-decisions/propose', {
          project_id: S.projectId,
          kind: values.mode,
          evidence_run_ids: evidenceRunIds,
          title: values.title,
          reason: values.reason,
          memo_type: 'RESEARCH_DECISION_BRIEF',
        }), 'Research Decision / Memo 提案已提交；它将进入统一审批收件箱，批准前不会写入 University OS。');
      } else if (kind === 'discover') {
        mutate(async () => {
          const data = await api('POST', '/api/research/literature/discover', {
            ...values,
            project_id: S.projectId,
          });
          S.discovery = data.candidates || [];
          S.discoveryTrace = data.source_trace || {};
        }, '候选论文已返回；尚未视为已读。');
      } else if (kind === 'notes') {
        const refs = lines(values.page_refs).map((line) => {
          const [location, ...rest] = line.split('|');
          return { location: location.trim(), note: rest.join('|').trim() };
        });
        mutate(() => api('POST', `/api/research/literature/${encodeURIComponent(form.dataset.literature)}/notes`, {
          notes: {
            problem: values.problem,
            main_contribution: values.main_contribution,
            method: values.method,
            main_findings: values.main_findings,
            limitations: lines(values.limitations),
            page_section_refs: refs,
          },
        }), '结构化阅读笔记已保存，并记录为全文已检查。');
      } else if (kind === 'reading') {
        mutate(() => api('PATCH', `/api/research/literature/${encodeURIComponent(form.dataset.literature)}/reading`, {
          status: values.status,
          priority: values.priority,
          user_notes: values.user_notes,
          user_questions: lines(values.user_questions),
        }), '阅读进度与个人理解已保存；不会自动把论文标为“完全理解”。');
      } else if (kind === 'approval-token') {
        mutate(() => api('POST', '/api/research/decisions', {
          target_type: form.dataset.targetType,
          target_id: form.dataset.target,
          decision: 'ACCEPTED',
          reason: values.reason,
          approval_token: values.approval_token.trim(),
          decision_maker: 'USER',
        }), form.dataset.targetType === 'DATASET'
          ? '数据集下载批准已记录；不会自动下载。'
          : '实验执行批准已记录；仍需明确启动命令。');
      } else if (kind === 'claim') {
        mutate(() => api('POST', '/api/research/claims', {
          project_id: S.projectId,
          text: values.text,
          supporting_literature_refs: values.supporting ? [values.supporting] : [],
          contradicting_literature_refs: values.contradicting ? [values.contradicting] : [],
          evidence_quality: values.evidence_quality,
          confidence: values.confidence,
          uncertainty: values.uncertainty,
          synthesis_origin: 'USER',
        }), 'Claim 已加入证据矩阵。');
      } else if (kind === 'question') {
        mutate(() => api('POST', '/api/research/questions', {
          project_id: S.projectId,
          text: values.text,
          background: values.background,
          candidate_gap: values.candidate_gap,
          related_literature_refs: csv(values.related_literature_refs),
          supporting_literature_refs: csv(values.supporting_literature_refs),
          contradicting_literature_refs: csv(values.contradicting_literature_refs),
          importance: values.importance,
          feasibility: values.feasibility,
          alternative_explanations: lines(values.alternative_explanations),
          status: 'CANDIDATE',
        }), '候选问题已保存；尚不代表 novelty 或用户批准。');
      } else if (kind === 'gap') {
        mutate(() => api('POST', '/api/research/gaps', {
          project_id: S.projectId,
          question_id: values.question_id,
          statement: values.statement,
          what_papers_accomplished: values.what_papers_accomplished,
          observed_limitation: values.observed_limitation,
          supporting_evidence: lines(values.supporting_evidence),
          contradicting_evidence: lines(values.contradicting_evidence),
          status: 'CANDIDATE_GAP',
        }), '候选 gap 已保存；仍需更多搜索和反证检查。');
      } else if (kind === 'question-edit') {
        mutate(() => api('PATCH', `/api/research/questions/${encodeURIComponent(form.dataset.question)}`, {
          text: values.text,
          background: values.background,
          candidate_gap: values.candidate_gap,
        }), '研究问题已修订为新版本，旧版本保留在历史中。');
      } else if (kind === 'hypothesis') {
        mutate(() => api('POST', '/api/research/hypotheses', {
          project_id: S.projectId,
          question_id: values.question_id,
          statement: values.statement,
          expected_outcome: values.expected_outcome,
          falsification_condition: values.falsification_condition,
          alternative_explanations: lines(values.alternative_explanations),
          status: 'DRAFT',
        }), '可证伪假设已保存为草案。');
      } else if (kind === 'dataset') {
        mutate(() => api('POST', '/api/research/datasets', {
          project_id: S.projectId,
          title: values.title,
          source_url: values.source_url,
          license: values.license || 'UNKNOWN',
          version: values.version || 'UNKNOWN',
          privacy_classification: values.privacy_classification,
          source_state: 'DISCOVERED',
        }), '候选数据集已登记；许可与快照仍需核实。');
      } else if (kind === 'protocol') {
        mutate(() => api('POST', '/api/research/protocols', {
          project_id: S.projectId,
          objective: values.objective,
          dataset_ref: values.dataset_ref,
          baselines: csv(values.baselines),
          proposed_methods: csv(values.proposed_methods),
          metrics: csv(values.metrics),
          validity_risks: lines(values.validity_risks),
          limitations: lines(values.validity_risks),
          status: values.status || 'BLOCKED',
        }), '实验协议草案已保存；不会自动执行。');
      } else if (kind === 'memo') {
        mutate(async () => {
          S.memo = await api('POST', '/api/research/memos', {
            project_id: S.projectId,
            memo_type: values.memo_type,
          });
        }, 'Research Memo 新版本已生成。');
      }
    };
  });
}

export async function mount(el, ctx = null) {
  ensureStyles();
  mountedRoot = el;
  ctxRef = ctx || null;
  const sdk = ctxRef?.workspace || getWorkspaceSdk();
  const restored = sdk?.getContext?.();
  if (restored?.domain === 'research') {
    if (restored.project_ref?.id) S.projectId = restored.project_ref.id;
    if (restored.view) S.active = restored.view;
    if (restored.filters?.experiment_status) S.expFilter = restored.filters.experiment_status;
  }
  await loadAll(S.projectId);
}
