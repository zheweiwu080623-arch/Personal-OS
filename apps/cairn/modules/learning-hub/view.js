import { mountLearningProjects } from './learning-projects.js?v=20261201a';
import { mountLearningDialogue } from './learning-dialogue.js';
import { mountLearningPortfolio } from './learning-portfolio.js';
import { mountLearningCapture } from './learning-capture.js';
import { mountLearningLoop } from './learning-loop.js';
import { mountLearningWinter } from './learning-winter.js?v=20261219c';

// 模块：统一学习区（learning-hub）—— **自己的一页**（kind: view）。
//
// 为什么有这一页：`养成`页管"每天做没做"，`课程辅助`页管"这学期的课件"，
// 谁都不管**跨年份的知识树与学习路线**。这一页专门放长期框架。
//
// 设计三条：
//   1) 只读：不写库、不碰文件、不联网、不发通知；
//   2) 内容 = 纯数据 + 纯函数 `renderPage()`（方便单独 import 做测试）；
//   3) mount() 只做一件事：把标签切换接上。

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (m) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[m]));

/** 「你现在在这儿」：会随学期推进而变，改这一处即可。 */
export const NOW = {
  date: 'Template',
  line: 'A neutral starting point for project-driven learning.',
  note: 'Replace this template in a private local customisation.',
};

/** 第 1 层：知识树（7 层 + 贯穿的 Research Method）。 */
export const LAYERS = [
  { n: 1, name: 'Foundations', why: 'Build durable programming and analysis skills.', is: 'Data structures · algorithms · complexity · testing · debugging', enough: 'Can choose and explain an approach, then verify it.' },
  { n: 2, name: 'Systems', why: 'Understand runtime, failure, and recovery.', is: 'Processes · threads · networking · concurrency · retries · idempotency', enough: 'Can trace a failure path and justify recovery behavior.' },
  { n: 3, name: 'Architecture', why: 'Keep boundaries explicit as systems grow.', is: 'Interfaces · modules · contracts · adapters · observability', enough: 'Can explain why a boundary exists and what it isolates.' },
  { n: 4, name: 'Machine Learning', why: 'Connect models to assumptions and evidence.', is: 'Mathematics · training · evaluation · uncertainty', enough: 'Can explain a metric, its assumptions, and its failure modes.' },
  { n: 5, name: 'Agents', why: 'Move from demos to testable behavior.', is: 'Planning · tools · memory · evaluation · reliability', enough: 'Can turn a problem into a reproducible hypothesis and experiment.' },
  { n: 6, name: 'Security', why: 'Treat every capability as a trust decision.', is: 'Least privilege · sandboxing · threat modeling · audit', enough: 'Can identify trust boundaries and the control at each boundary.' },
  { n: 7, name: 'Research Method', why: 'Make results understandable to other people.', is: 'Question · baseline · experiment · ablation · analysis · writing', enough: 'Can produce a repeatable experiment and honest report.' },
];

/** 第 2 层：能力诊断（14 个板块 + 暂时不需要）。 */
export const STATUS = {
  ok: { label: 'Ready', cls: 'lh-ok' },
  proj: { label: 'Used in projects', cls: 'lh-proj' },
  none: { label: 'Not started', cls: 'lh-none' },
  later: { label: 'Deferred', cls: 'lh-later' },
};

export const DIAGNOSIS = [
  { topic: 'Programming foundations', status: 'proj', note: 'Assess through explanation, tests, and debugging.' },
  { topic: 'Algorithms', status: 'none', note: 'Use problem solving, not a memorised list.' },
  { topic: 'Systems', status: 'proj', note: 'Trace real failure and recovery paths.' },
  { topic: 'Architecture', status: 'proj', note: 'Review interfaces, ownership, and change cost.' },
  { topic: 'Mathematics', status: 'none', note: 'Connect each topic to a concrete model or experiment.' },
  { topic: 'Machine learning', status: 'none', note: 'Prioritise evaluation and assumptions.' },
  { topic: 'Agents', status: 'proj', note: 'Measure behavior rather than feature count.' },
  { topic: 'Security', status: 'proj', note: 'Write down the threat model and trust boundary.' },
  { topic: 'Research method', status: 'none', note: 'Practise the full question-to-report loop.' },
];

export const NOT_NEEDED = [
  'Topics with no connection to the current project or research question',
  'Large reading lists without a prerequisite path',
  'Optimisation work before a measured bottleneck exists',
];

/** 第 3 层：学习路线（按依赖 + 项目 + 科研目标排序，不按大学课程顺序）。 */
export const PHASES = [
  {
    tag: 'Phase 0', when: 'Foundation', title: 'Build the prerequisites',
    learn: 'Programming · data structures · testing · debugging',
    why: 'Later work becomes guesswork without a reliable foundation.',
    enough: 'Can solve unfamiliar problems and explain the trade-offs.',
    map: 'Use one small project and one test suite.',
    impact: 'Makes independent engineering possible.',
    next: 'Move to systems once the basics are observable.',
  },
  {
    tag: 'Phase 1', when: 'Systems', title: 'Study reliability in context',
    learn: 'Networking · concurrency · failure · retries · idempotency',
    why: 'Reliability is learned by tracing real boundaries.',
    enough: 'Can draw success and failure paths and explain each state.',
    map: 'Instrument one existing workflow without changing its owner.',
    impact: 'Builds a concrete systems vocabulary.',
    next: 'Use the evidence to frame a measurable research question.',
  },
  {
    tag: 'Phase 2', when: 'Research', title: 'Run a small experiment',
    learn: 'Question · baseline · dataset · metric · ablation · analysis',
    why: 'A reproducible comparison is more useful than an opinion.',
    enough: 'Produces a report with a repeatable method and honest limits.',
    map: 'Keep raw data and code outside the public repository.',
    impact: 'Turns implementation experience into research evidence.',
    next: 'Iterate only after reviewing the result and threats to validity.',
  },
];

export const THREAD = {
  tag: 'Parallel', when: 'Ongoing', title: 'Sustainable practice',
  learn: 'Writing · communication · exercise · rest · deliberate review',
  why: 'A plan that cannot be sustained is not a successful plan.',
  enough: 'Maintain one small, repeatable check-in.',
  map: 'Use a habit tracker or calendar owned by the user.',
  impact: 'Protects attention and long-term consistency.',
  next: 'Adjust the cadence before adding new commitments.',
};

/** 第 4 层：资料地图（每主题最多 1 主教材 + 1 辅助 + 2~5 篇论文）。 */
export const RESOURCES = [
  { topic: 'Foundations', main: 'Official language and framework documentation', aux: 'One structured course', papers: ['Use primary sources and verify links before sharing'] },
  { topic: 'Systems', main: 'A current operating-systems or distributed-systems course', aux: 'System documentation', papers: ['Choose papers relevant to the active project'] },
  { topic: 'Research', main: 'A research-methods guide', aux: 'A recent related paper', papers: ['Read the method and evaluation sections first'] },
];

/** 第 5 层：项目驱动学习（知识 ↔ 你已有的系统）。 */
export const PROJECT_MAP = [
  { know: 'Process / Thread / 信号', proj: 'Pigeon execution model：pythonw 常驻、心跳超时重启、托盘、计划任务' },
  { know: 'Networking', proj: 'IMAP/SMTP 失败分析：连接超时、重试、TLS、发信受限' },
  { know: 'Distributed Systems', proj: 'retry / idempotency / outbox：重复请求与丢信的边界' },
  { know: 'Security', proj: 'allowlist + Agent execution boundary：邮箱被盗后还能不能执行' },
  { know: 'Agent', proj: 'Cairn capability selection：从一堆 capability 里选哪几个' },
  { know: 'Research Methodology', proj: '把 Cairn / Pigeon 的工程问题改写成 research question' },
  { know: 'Software Architecture', proj: '契约 source-item.v1 → signal.v1 → action.v1；新增能力不动核心' },
  { know: 'Mathematics / ML', proj: 'Planner 的语义兜底与优先级排序：规则 vs LLM vs 混合' },
];

/** 第 6 层：每周计划（必须 / 应该 / 以后）。 */
export const WEEKLY = {
  must: [
    '算法：每周 2 个专题 + 8~12 道题（对应 2027 春 ACM 选拔准备）',
    '课程当天清：ENGR1010J / MATH1860J / STAT1000J（数学当天清已是既有习惯）',
    '科研三块（Planner 已排）：周一 09:30–11:30 深度块 / 周六 09:00–11:30 收口块 / 周日 17:00–20:00 复盘块，共 7.5 h',
  ],
  should: [
    '文献精读 ≥1 篇/周（养成页已有习惯）',
    'research log ≥3 次/周（养成页已有习惯）',
    '英语 30 分钟/天（养成页已有习惯）',
    '把本周遇到的一个系统问题写成 10 行：现象 → 猜测 → 验证 → 结论',
  ],
  later: [
    '凸优化、强化学习理论、证明型数学分析 —— 等方向收敛再加，现在不用学',
    '编译原理 / 图形学 / 竞赛级高级算法 —— 除非 ACM 选拔明确要求',
    'AI Systems 的工程调优 —— 阶段 3 之前的"看"即可，不动手',
  ],
};

/** 学习循环（不是清单，是环）。 */
export const LOOP = ['做项目', '遇到问题', '不懂为什么', '学基础', '回项目验证', '写下理解', '发现更深问题', '阅读论文', '找 research gap', '做实验', '得到新问题', '再学习'];

/** 非技术线：同样是"学习内容"，用同一套最小闭环要求。 */
export const NON_TECH = [
  { name: 'Writing', now: 'Template', goal: 'Explain one idea clearly', closed: 'Publish a short, reviewed note' },
  { name: 'Rest', now: 'Template', goal: 'Protect recovery time', closed: 'Keep one undisturbed recovery block' },
];

const TABS = [
  { id: 'tree', name: '知识树', ico: '🌳' },
  { id: 'diag', name: '能力诊断', ico: '🩺' },
  { id: 'route', name: '学习路线', ico: '🗺' },
  { id: 'res', name: '资料地图', ico: '📚' },
  { id: 'project', name: '项目驱动', ico: '🔗' },
  { id: 'weekly', name: '每周计划', ico: '📅' },
  { id: 'loop', name: '学习循环 · 检验', ico: '🔁' },
  { id: 'life', name: '非技术线', ico: '🏸' },
];

const chip = (s) => `<span class="lh-chip ${s.cls}">${esc(s.label)}</span>`;

function renderTree() {
  return `
    <div class="lh-note">${esc(NOW.note)}</div>
    <div class="lh-tree">
      ${LAYERS.map((l) => `
        <div class="lh-layer">
          <div class="lh-layer-n">L${l.n}</div>
          <div class="lh-layer-body">
            <div class="lh-layer-name">${esc(l.name)}</div>
            <div class="lh-dim"><b>为什么</b>：${esc(l.why)}</div>
            <div class="lh-dim"><b>学什么</b>：${esc(l.is)}</div>
            <div class="lh-dim"><b>够用的标准</b>：${esc(l.enough)}</div>
          </div>
        </div>`).join('')}
    </div>
    <div class="lh-note">${esc(NOW.date)} · ${esc(NOW.line)}</div>`;
}

function renderDiag() {
  return `
    <div class="lh-note">判定原则：<b>有项目经验 ≠ 理论掌握</b>。斜体说明只写事实，不替你下结论。</div>
    <div class="lh-rows">
      ${DIAGNOSIS.map((d) => `
        <div class="lh-row">
          <div class="lh-row-t">${esc(d.topic)}</div>
          <div class="lh-row-s">${chip(STATUS[d.status])}</div>
          <div class="lh-row-n">${esc(d.note)}</div>
        </div>`).join('')}
    </div>
    <div class="lh-sub">现在不用学（写了"暂时不需要"，是为了把有限时间留给上面的）</div>
    <ul class="lh-list">${NOT_NEEDED.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>`;
}

function renderRoute() {
  const card = (p) => `
    <div class="lh-phase">
      <div class="lh-phase-head"><span class="lh-tag">${esc(p.tag)}</span><b>${esc(p.title)}</b><span class="lh-dim">${esc(p.when)}</span></div>
      <div class="lh-dim"><b>学什么</b>：${esc(p.learn)}</div>
      <div class="lh-dim"><b>为什么现在学</b>：${esc(p.why)}</div>
      <div class="lh-dim"><b>学到什么程度就够</b>：${esc(p.enough)}</div>
      <div class="lh-dim"><b>对应 Cairn / Pigeon</b>：${esc(p.map)}</div>
      <div class="lh-dim"><b>对 ACM / 2+2 / 暑研 / Agent research</b>：${esc(p.impact)}</div>
      <div class="lh-dim"><b>下一阶段 prerequisite</b>：${esc(p.next)}</div>
    </div>`;
  return `<div class="lh-note">排序原则：按<b>依赖关系 + 你的实际项目 + 科研目标</b>，不按传统大学课程顺序。阶段可以并行，但不要同时推进过多主题。</div>
    ${PHASES.map(card).join('')}
    ${card(THREAD)}`;
}

function renderRes() {
  return `
    <div class="lh-note">每个主题最多 1 个主教材 + 1 个辅助 + 2~5 篇关键论文。优先大学课程 / 经典教材 / 官方文档 / lecture / 原始论文。</div>
    <div class="lh-note">凡我不能确认存在的东西，这里就不写——所以序号之间会有空缺，那是"先留着，别堆资源"。</div>
    ${RESOURCES.map((r) => `
      <div class="lh-res">
        <div class="lh-res-topic">${esc(r.topic)}</div>
        <div class="lh-dim"><b>主</b>：${esc(r.main)}</div>
        <div class="lh-dim"><b>辅</b>：${esc(r.aux)}</div>
        ${r.papers.map((p) => `<div class="lh-dim">📄 ${esc(p)}</div>`).join('')}
      </div>`).join('')}`;
}

function renderProject() {
  return `
    <div class="lh-note">让项目暴露问题 → 学知识 → 回项目验证 → 抽象成研究问题。下面每一条都是你已经在做的。</div>
    <table class="lh-table">
      <thead><tr><th>知识</th><th>落到哪个真实问题</th></tr></thead>
      <tbody>${PROJECT_MAP.map((p) => `<tr><td>${esc(p.know)}</td><td>${esc(p.proj)}</td></tr>`).join('')}</tbody>
    </table>`;
}

function renderWeekly() {
  const block = (title, cls, items) => `
    <div class="lh-week">
      <div class="lh-week-t ${cls}">${esc(title)}</div>
      <ul class="lh-list">${items.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>
    </div>`;
  return `<div class="lh-note">每周只安排有限内容。不要让我同时推进过多主题——所以每周计划分三档。</div>
    ${block('必须掌握', 'must', WEEKLY.must)}
    ${block('应该理解', 'should', WEEKLY.should)}
    ${block('可以以后学', 'later', WEEKLY.later)}`;
}

function renderLoop() {
  return `
    <div class="lh-note">最终要形成的不是一张清单，而是一个环：</div>
    <div class="lh-loop">${LOOP.map((x, i) => `${i ? '<span class="lh-arrow">→</span>' : ''}<span class="lh-step">${esc(x)}</span>`).join('')}</div>
    <div class="lh-note" style="margin-top:10px">你已经不是"做 100 道 LeetCode 才知道 CS 是什么"的学生了——你有真实系统当实验场。</div>
    <div class="lh-sub">主动学习（每学完一个主题）</div>
    <ol class="lh-list">
      <li>先让我用自己的话解释概念</li>
      <li>再给我一个小问题</li>
      <li>再让我分析真实代码 / 系统</li>
      <li>最后给一个新的、没见过的问题</li>
    </ol>
    <div class="lh-note">如果我只会背定义而不会应用，直接指出来。</div>
    <div class="lh-sub">知识检验（四类，不只选择题）</div>
    <div class="lh-know">A 概念理解 · B 推理题 · C 代码/系统分析 · D 新问题迁移</div>
    <div class="lh-note">答错时：判断是概念错误 / 推理错误 / 数学基础错误 / 工程经验不足 → 指出 prerequisite → 给最小补课 → 再重测。</div>
    <div class="lh-sub">科研训练（掌握一定基础后）</div>
    <div class="lh-dim">读论文 · 找 research gap · 提 hypothesis · 设计 baseline · 设计 ablation · 选 evaluation metric · 解释 negative result · 写 research proposal。最终目标是完成：读懂论文 → 复现核心实验 → 找到局限 → 提一个可验证小问题 → 设计实验 → 实现 prototype → 分析结果 → 写成 research report。</div>`;
}

function renderLife() {
  return `
    <div class="lh-note">这一线和阶段 0～4 并行。每项只要求一个最小闭环，不求同时推进——这也是"不想把大学过成另一个高三"的落地方式。</div>
    ${NON_TECH.map((x) => `
      <div class="lh-life">
        <div class="lh-life-t">${esc(x.name)}</div>
        <div class="lh-dim"><b>现状</b>：${esc(x.now)}</div>
        <div class="lh-dim"><b>目标</b>：${esc(x.goal)}</div>
        <div class="lh-dim"><b>最小闭环</b>：${esc(x.closed)}</div>
      </div>`).join('')}`;
}

/** 纯函数：给状态，返回整页 HTML（方便测试与单独渲染）。 */
export function renderPage(state = {}) {
  const tab = TABS.some((t) => t.id === state.tab) ? state.tab : 'tree';
  const body = {
    tree: renderTree, diag: renderDiag, route: renderRoute, res: renderRes,
    project: renderProject, weekly: renderWeekly, loop: renderLoop,
    life: renderLife,
  }[tab]();
  return `
  <style>
    .lh-tabs{display:flex;flex-wrap:wrap;gap:6px;margin:2px 0 12px}
    .lh-tab{border:1px solid var(--line,#2a2a2a);background:transparent;color:inherit;border-radius:999px;padding:5px 12px;cursor:pointer;font-size:13px}
    .lh-tab.active{background:#e60012;border-color:#e60012;color:#fff}
    .lh-note{font-size:13px;opacity:.82;margin:6px 0}
    .lh-sub{font-weight:700;margin:14px 0 6px}
    .lh-dim{font-size:13px;opacity:.86;margin:3px 0;line-height:1.65}
    .lh-chip{display:inline-block;font-size:12px;padding:2px 8px;border-radius:999px;white-space:nowrap}
    .lh-ok{background:#123d24;color:#7ee2a8}.lh-proj{background:#3d3410;color:#ffd166}
    .lh-none{background:#3d1414;color:#ff9b9b}.lh-later{background:#22262c;color:#aab}
    .lh-layer{display:flex;gap:10px;padding:10px 0;border-bottom:1px dashed var(--line,#2a2a2a)}
    .lh-layer-n{font-weight:800;color:#e60012;min-width:34px}
    .lh-layer-name{font-weight:700;margin-bottom:4px}
    .lh-row{display:grid;grid-template-columns:1.3fr 150px 2fr;gap:8px;align-items:start;padding:8px 0;border-bottom:1px dashed var(--line,#2a2a2a)}
    .lh-row-t{font-weight:600}.lh-row-n{font-size:13px;opacity:.84;line-height:1.6}
    .lh-phase{border:1px solid var(--line,#2a2a2a);border-radius:10px;padding:10px 12px;margin:10px 0}
    .lh-phase-head{display:flex;gap:8px;align-items:baseline;flex-wrap:wrap;margin-bottom:6px}
    .lh-tag{background:#e60012;color:#fff;border-radius:6px;padding:1px 8px;font-size:12px}
    .lh-res{border:1px solid var(--line,#2a2a2a);border-radius:10px;padding:9px 12px;margin:8px 0}
    .lh-res-topic{font-weight:700;margin-bottom:4px}
    .lh-table{width:100%;border-collapse:collapse;font-size:13px}
    .lh-table th,.lh-table td{border:1px solid var(--line,#2a2a2a);padding:7px 9px;text-align:left;vertical-align:top}
    .lh-week{border-left:3px solid var(--line,#2a2a2a);padding-left:10px;margin:10px 0}
    .lh-week-t{font-weight:700}.lh-week-t.must{color:#ff6b6b}.lh-week-t.should{color:#ffd166}.lh-week-t.later{color:#8ab4f8}
    .lh-list{margin:4px 0 4px 18px;font-size:13px;line-height:1.75}
    .lh-loop{display:flex;flex-wrap:wrap;gap:6px;align-items:center;font-size:13px}
    .lh-step{background:var(--line,#2a2a2a);border-radius:6px;padding:3px 8px}
    .lh-arrow{opacity:.5}
    .lh-know{font-size:13px;opacity:.9}
    .lh-life{border:1px solid var(--line,#2a2a2a);border-radius:10px;padding:9px 12px;margin:8px 0}
    .lh-life-t{font-weight:700;margin-bottom:4px}
  </style>
  <div class="card">
    <div class="flex" style="justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:8px">
      <h3 style="margin:0">🧭 学习区 · 以 Agent research 为中心</h3>
      <a class="btn small" href="/docs/LEARNING_FRAMEWORK.md" target="_blank" rel="noopener">📄 打开长文版</a>
    </div>
    <div class="lh-dim" style="margin-top:6px">${esc(NOW.date)} · ${esc(NOW.line)}</div>
    <div class="lh-tabs" style="margin-top:10px">
      ${TABS.map((t) => `<button class="lh-tab ${t.id === tab ? 'active' : ''}" data-lh-tab="${esc(t.id)}">${esc(t.ico)} ${esc(t.name)}</button>`).join('')}
    </div>
    <div id="lh-body">${body}</div>
  </div>`;
}

function ensureProjectStyles() {
  const id = 'learning-projects-styles';
  if (!document.getElementById(id)) {
    const link = document.createElement('link');
    link.id = id;
    link.rel = 'stylesheet';
    link.href = new URL('./learning-projects.css?v=20261201a', import.meta.url).href;
    document.head.appendChild(link);
  }
  if (!document.getElementById('learning-capture-styles')) {
    const capture = document.createElement('link');
    capture.id = 'learning-capture-styles';
    capture.rel = 'stylesheet';
    capture.href = new URL('./learning-capture.css?v=20261120a', import.meta.url).href;
    document.head.appendChild(capture);
  }
  if (!document.getElementById('learning-loop-styles')) {
    const loop = document.createElement('link');
    loop.id = 'learning-loop-styles';
    loop.rel = 'stylesheet';
    loop.href = new URL('./learning-loop.css?v=20261216a', import.meta.url).href;
    document.head.appendChild(loop);
  }
  if (!document.getElementById('learning-winter-styles')) {
    const winter = document.createElement('link');
    winter.id = 'learning-winter-styles';
    winter.rel = 'stylesheet';
    winter.href = new URL('./learning-winter.css?v=20261219b', import.meta.url).href;
    document.head.appendChild(winter);
  }
}

function renderLearningGuide() {
  return `
    <section class="lp-hero">
      <div><span class="lp-eyebrow">LEARNING OPERATING GUIDE</span><h1>学习如何被记录</h1><p>系统把“发生了什么”“有什么证据”“是否掌握”和“下一步做什么”分开显示。</p></div>
    </section>
    <div class="lp-state-guide">
      <article><span>01</span><h3>系统自动记录</h3><p>点击“开始学习”会创建真实 Session 和计时；结束会话会记录实际时长。Tutor/Examiner 的显式提交会保存为 Activity/Evidence。</p><small>活动 ≠ 掌握</small></article>
      <article><span>02</span><h3>快速记录应用外学习</h3><p>只写一句话并保存。系统会尽量识别课程、Unit、时长和结果；无法判断时先进入“待归类学习记录”，原文不被改写。</p><small>USER_REPORTED</small></article>
      <article><span>03</span><h3>独立评估</h3><p>原始回答由 Examiner 按 rubric 反馈时标为 ASSESSMENT_DERIVED。自评最高只到 UNDERSTOOD，不能自动声称 VERIFIED 或 RETAINED。</p><small>回答 ≠ 独立验证</small></article>
      <article><span>04</span><h3>下一步建议</h3><p>每个 Unit 只给一个主建议，并显示触发证据。建议不会自动修改日历；接受后才成为你的计划。</p><small>AGENT_PROPOSED ≠ 已执行</small></article>
    </div>
    <div class="lp-two-col">
      <section class="lp-panel"><h2>三种进度不要混在一起</h2>
        <div class="lp-state-layers">
          <div><span>Activity state</span><b>NOT_STARTED / IN_PROGRESS / NEEDS_REVIEW</b><small>你做了什么</small></div>
          <div><span>Learning evidence</span><b>Session / answer / note / assessment</b><small>留下了什么可检查输出</small></div>
          <div><span>Knowledge mastery</span><b>READ / FAMILIAR / UNDERSTOOD / VERIFIED / RETAINED</b><small>掌握是否被支持</small></div>
        </div>
      </section>
      <section class="lp-panel"><h2>Evidence 覆盖率是什么意思</h2><p>项目页只显示“有多少 Unit 保存过真实输出 / 有多少 Unit 有明确完成标准”。它不按学习时间加权，也不是掌握度百分比。</p><p>学习 60 分钟只能证明活动；打开 PDF 不等于读完；自评“懂了”仍需要练习或独立评估。</p></section>
    </div>
    <section class="lp-panel"><h2>如何修正错误状态</h2>
      <ol class="lp-guide-list">
        <li>打开项目 → 学习历史。</li>
        <li>在最近学习记录中点击“查看 / 修正”。</li>
        <li>修正 Unit、活动类型、流程状态、时长与待复习主题。</li>
        <li>保存会追加新版本；旧记录和 Evidence 不会被删除。</li>
      </ol>
      <div class="lp-warning">外部 PDF、实体教材、纸质练习和其他 App 的学习无法被 Personal OS 自动观察；只能通过一句话快速记录或后续上传证据。应用内 Reader 目前没有逐页阅读 telemetry，因此不会把“打开文件”写成“已读完成”。</div>
    </section>`;
}

export function renderUnifiedShell(active) {
  const surfaces = [
    { id: 'winter', icon: '❄', name: '冬备任务' },
    { id: 'overview', icon: '⌂', name: '学习总览' },
    { id: 'courses', icon: '▦', name: '我的课程' },
    { id: 'domains', icon: '◎', name: '长期学习' },
    { id: 'materials', icon: '▤', name: '学习资料' },
    { id: 'handbooks', icon: '▭', name: '讲义库' },
    { id: 'assessment', icon: '✓', name: '学习评估' },
    { id: 'guide', icon: '?', name: '使用说明' },
  ];
  return `
    <div class="lw-learning-shell ${active === 'winter' ? 'lw-winter-mode' : ''}">
      <header class="lw-learning-top">
        <div>
          <span class="lp-eyebrow">CAIRN × UNIVERSITY OS</span>
          <h1>学习 · Learning</h1>
          <p>连接过去、规划现在、沉淀未来。</p>
        </div>
        <div class="lw-top-actions">
          <button class="lp-btn primary" data-lh-quick-capture>＋ 快速记录</button>
          <button class="lp-btn quiet" data-lh-open-dialogue>智能学习助手</button>
          <button class="lp-btn quiet" id="lh-course-settings" type="button">设置</button>
        </div>
      </header>
      <div class="lw-learning-body">
        <nav class="lw-learning-nav" aria-label="Learning navigation">
          ${surfaces.map((s) => `<button class="${s.id === active ? 'active' : ''}" data-lh-surface="${s.id}">
            <span>${esc(s.icon)}</span><b>${esc(s.name)}</b>
          </button>`).join('')}
          <div class="ll-task-list-wrap">
            <b>当前学习任务</b>
            <div id="lh-learning-task-list" class="ll-task-list"><div class="ll-empty">读取学习任务…</div></div>
          </div>
          <div class="lw-nav-note"><b>Real &amp; Verified</b><span>变更经审批后写回 University OS</span></div>
        </nav>
        <main class="lw-learning-stage">
          <section id="lh-learning-loop-panel" aria-label="Learning multi-agent loop"></section>
          <section class="lh-surface" id="lh-surface-winter"></section>
          <section class="lh-surface" id="lh-surface-overview"></section>
          <section class="lh-surface" id="lh-surface-courses"></section>
          <section class="lh-surface" id="lh-surface-domains"></section>
          <section class="lh-surface" id="lh-surface-materials"></section>
          <section class="lh-surface" id="lh-surface-handbooks"></section>
          <section class="lh-surface" id="lh-surface-assessment"></section>
          <section class="lh-surface" id="lh-surface-guide"></section>
          <section class="lh-surface" id="lh-surface-projects"></section>
          <section class="lh-surface" id="lh-surface-dialogue"></section>
          <section class="lh-surface" id="lh-surface-map"></section>
          <section class="lh-surface" id="lh-surface-course"></section>
        </main>
        <aside id="lh-learning-progress" class="lw-learning-progress" aria-label="Learning Task 进度">
          <b>当前 Task 进度</b><p class="ll-dim">读取任务检查项…</p>
        </aside>
      </div>
      <div id="lh-learning-capture"></div>
    </div>`;
}

/** Mount the simplified Learning portfolio and preserve legacy learning tools. */
export async function mount(el, ctx = {}) {
  const { toast = () => {} } = ctx;
  const workspace = ctx.workspace || globalThis.WorkspaceSDK || null;
  ensureProjectStyles();
  const wanted = window.__cairnLearningWanted;
  delete window.__cairnLearningWanted;
  const openProjectId = window.__cairnLearningOpenProject || '';
  delete window.__cairnLearningOpenProject;
  const aliases = {
    projects: 'courses',
    course: 'materials',
    dialogue: 'overview',
    map: 'domains',
  };
  const saved = workspace?.getContext?.();
  const savedSurface = saved?.domain === 'learning' ? surfacesId(saved.view) : '';
  let surface = surfacesId(wanted in aliases ? aliases[wanted] : wanted) || savedSurface || 'winter';
  let tab = 'tree';
  const mounted = {
    winter: false, overview: false, courses: false, domains: false, materials: false,
    handbooks: false, assessment: false, guide: false, dialogue: false, projects: false,
    map: false, course: false,
  };
  el.innerHTML = renderUnifiedShell(surface);
  mountLearningLoop({
    panel: el.querySelector('#lh-learning-loop-panel'),
    progress: el.querySelector('#lh-learning-progress'),
    taskList: el.querySelector('#lh-learning-task-list'),
  }, { ...ctx, workspace });
  mounted.winter = true;
  const winter = await mountLearningWinter(el.querySelector('#lh-surface-winter'), { ...ctx, workspace });
  const capture = mountLearningCapture(el.querySelector('#lh-learning-capture'), ctx);
  const stageHosts = () => el.querySelectorAll('.lh-surface');

  function surfacesId(value) {
    return ['winter', 'overview', 'courses', 'domains', 'materials', 'handbooks', 'assessment', 'guide'].includes(value)
      ? value
      : '';
  }

  const show = async (next) => {
    surface = next;
    if (!['projects'].includes(next)) {
      window.__cairnLearningCurrentContext = { projectId: '', unitId: '' };
    }
    el.querySelectorAll('[data-lh-surface]').forEach((button) => {
      button.classList.toggle('active', button.dataset.lhSurface === next);
    });
    stageHosts().forEach((node) => node.classList.remove('active'));
    el.querySelector(`#lh-surface-${next}`)?.classList.add('active');
    el.querySelector('.lw-learning-shell')?.classList.toggle('lw-winter-mode', next === 'winter');
    if (workspace?.setContext) {
      const current = workspace.getContext?.() || {};
      workspace.setContext({
        domain: 'learning', view: next,
        ...(next === 'overview'
          ? { task_ref: current.task_ref || null }
          : { task_ref: null, workflow_run_ref: null, artifact_ref: null }),
      }, { replace: true, syncHash: true });
    }
  };

  const portfolioOptions = {
    onOpenProject: openProject,
    onOpenDialogue: () => openDialogue(),
    onNavigate: (next) => showSurface(next),
    onOpenCourseTools: async () => {
      await show('course');
      if (!mounted.course) await drawCourse();
    },
    onQuickCapture: (context = {}) => capture.open(context),
    onOpenMap: async () => {
      await show('map');
      if (!mounted.map) {
        mounted.map = true;
        drawMap();
      }
    },
  };

  const drawPortfolio = async (next) => {
    const host = el.querySelector(`#lh-surface-${next}`);
    if (!host) return;
    await mountLearningPortfolio(host, ctx, { ...portfolioOptions, view: next });
  };

  async function showSurface(next) {
    await show(next);
    if (['overview', 'courses', 'domains', 'materials', 'handbooks', 'assessment'].includes(next)) {
      mounted[next] = true;
      await drawPortfolio(next);
    } else if (next === 'guide') {
      mounted.guide = true;
      drawGuide();
    }
  }

  const drawMap = () => {
    const host = el.querySelector('#lh-surface-map');
    host.innerHTML = renderPage({ tab });
    el.querySelectorAll('[data-lh-tab]').forEach((b) => {
      b.onclick = () => { tab = b.dataset.lhTab; drawMap(); };
    });
  };

  const drawGuide = () => {
    const host = el.querySelector('#lh-surface-guide');
    if (host) {
      host.innerHTML = `${renderLearningGuide()}
        <section class="lh-readonly-template" aria-label="Read-only static methodology templates">
          <div class="lh-readonly-banner">Read-only 模板 · 不代表当前学习状态 · 无写操作</div>
          ${renderPage({ tab: 'tree' })}
        </section>`;
    }
  };

  const drawCourse = async () => {
    const host = el.querySelector('#lh-surface-course');
    host.innerHTML = '<div class="card"><div class="dim">正在载入课程与巩固…</div></div>';
    try {
      const registry = await ctx.api('GET', '/api/modules');
      const mod = (registry.modules || []).find((item) => item.id === 'course-assist-view');
      if (!mod?.entry?.view) throw new Error('课程与巩固模块没有注册');
      const version = encodeURIComponent(`${mod.version || '0'}-${mod.mtime || 0}`);
      const imported = await import(`/modules/course-assist-view/${mod.entry.view}?v=${version}`);
      await imported.mount(host, ctx);
      mounted.course = true;
    } catch (error) {
      host.innerHTML = `<div class="card"><h3>课程与巩固暂时无法载入</h3>
        <div class="dim">${esc(error.message || '模块载入失败')}</div>
        <button class="btn small" data-lh-course-retry>重试</button></div>`;
      host.querySelector('[data-lh-course-retry]')?.addEventListener('click', drawCourse);
    }
  };

  async function openProject(projectId) {
    if (!projectId) return;
    await show('projects');
    mounted.projects = true;
    const host = el.querySelector('#lh-surface-projects');
    await mountLearningProjects(host, {
      ...ctx,
      initialProjectId: projectId,
      onBack: () => showSurface('courses'),
      openQuickCapture: (context = {}) => capture.open({ surface: 'course', projectId, ...context }),
    });
  }

  async function openDialogue() {
    await show('dialogue');
    mounted.dialogue = true;
    await mountLearningDialogue(el.querySelector('#lh-surface-dialogue'), ctx);
  };

  el.querySelectorAll('[data-lh-surface]').forEach((button) => {
    button.onclick = () => showSurface(button.dataset.lhSurface);
  });
  el.querySelector('[data-lh-open-dialogue]')?.addEventListener('click', openDialogue);
  el.querySelector('[data-lh-quick-capture]')?.addEventListener('click', () => capture.open({
    surface,
    ...(window.__cairnLearningCurrentContext || {}),
  }));
  const courseSettings = el.querySelector('#lh-course-settings');
  if (courseSettings && typeof ctx.openFunctionSettings === 'function') {
    courseSettings.onclick = () => ctx.openFunctionSettings(['course-assist-view']);
  }
  if (openProjectId) {
    await openProject(openProjectId);
  } else {
    await showSurface(surface);
  }
}
