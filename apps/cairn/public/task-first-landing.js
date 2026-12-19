const DAY_MS = 86400000;
let mountSerial = 0;

export const TASK_FIRST_DOMAINS = Object.freeze({
  'research-hub': 'research',
  'learning-hub': 'learning',
  'video-hub': 'video',
  'code-hub': 'code',
  'doc-hub': 'doc',
  'collab-hub': 'workflows',
});

const DOMAIN_COPY = Object.freeze({
  research: {
    title: 'Research',
    eyebrow: 'RESEARCH TASKS · 先任务后资料',
    subtitle: 'Research 是一类任务：读文献、定问题、审协议、做实验、写 Memo。',
    footer: 'Research Topics / Literature / Claims / Datasets / Memo 项目资源',
  },
  learning: {
    title: 'Learning',
    eyebrow: 'LEARNING TASKS · 先任务后课程',
    subtitle: 'Learning 是一类任务：复习、练习、写作与项目学习。',
    footer: 'Learning Projects / Units / Portfolio / 静态 Guide 只读参考',
  },
  video: {
    title: 'Video',
    eyebrow: 'VIDEO TASKS · 先任务后素材',
    subtitle: '视频任务从“这次要剪 / 拍 / 交付什么”开始。',
    footer: '媒体库 / 渲染历史 / 模板；均在工作任务之后',
  },
  code: {
    title: 'Code',
    eyebrow: 'CODE TASKS · 先任务后仓库',
    subtitle: '代码任务从要修、要加、要审的具体工作开始。',
    footer: '仓库、分支、测试环境、历史运行',
  },
  doc: {
    title: 'Doc',
    eyebrow: 'DOC TASKS · 先任务后文档库',
    subtitle: '文档任务从要写的具体段落和决策开始。',
    footer: '文档库 / 模板 / 发布记录',
  },
  workflows: {
    title: 'Workflows',
    eyebrow: 'ACTIVE WORKFLOW TASKS · 先任务后图',
    subtitle: '先看哪个任务需要 Agent 决策、执行或验证，再看流程本身。',
    footer: '所有运行 / 调度 / 触发器 / 运行历史',
  },
});

const STATUS_LABELS = Object.freeze({
  todo: ['待办', 'todo'],
  doing: ['进行中', 'doing'],
  done: ['已完成', 'done'],
  blocked: ['受阻', 'blocked'],
  planned: ['待办', 'planned'],
  ready: ['就绪', 'ready'],
  in_progress: ['进行中', 'in_progress'],
  waiting_review: ['待审核', 'waiting_review'],
  cancelled: ['已取消', 'cancelled'],
});

function strings(value) {
  if (Array.isArray(value)) return value.map(String);
  return String(value || '').split(/[,，;；|]+/).map((item) => item.trim()).filter(Boolean);
}

function lower(value) {
  return String(value || '').trim().toLowerCase();
}

function prefixDomain(title) {
  const match = String(title || '').match(/^\s*[\[【]([^\]】]+)[\]】]/);
  if (!match) return '';
  const prefix = lower(match[1]);
  if (/科研|研究|research|文献|论文/.test(prefix)) return 'research';
  if (/英语|学习|课程|考试|复习|learning/.test(prefix)) return 'learning';
  if (/视频|video|剪辑|影视/.test(prefix)) return 'video';
  if (/代码|编程|程序|code|开发/.test(prefix)) return 'code';
  if (/文档|写作|doc|报告|备忘/.test(prefix)) return 'doc';
  if (/系统|agent|workflow|工作流|自动化|连接器/.test(prefix)) return 'workflows';
  return '';
}

export function classifyOperationalTask(task) {
  const fromPrefix = prefixDomain(task?.title);
  if (fromPrefix) return fromPrefix;
  const haystack = lower([
    task?.title,
    strings(task?.tags).join(' '),
    task?.notes,
    task?.source,
  ].join(' '));
  if (/科研|research|\brq\b|论文|文献|实验|假设|dataset|literature/.test(haystack)) return 'research';
  if (/视频|video|剪辑|premiere|影视|\bpr\b/.test(haystack)) return 'video';
  if (/代码|编程|程序|code|vscode|github|仓库|脚本|\bbug\b|接口|测试补丁|软件/.test(haystack)) return 'code';
  if (/英语|toefl|雅思|课程|学习|复习|考试|作业|阅读|听力|数学|统计|learning/.test(haystack)) return 'learning';
  if (/文档|写作|写作|报告|简报|备忘录|memo|稿件|润色|\bdoc\b/.test(haystack)) return 'doc';
  if (/工作流|连接器|自动化|系统|健康|定时|流水线|agent|relay|workflow/.test(haystack)) return 'workflows';
  return '';
}

function canonicalFormalDomain(task) {
  const domain = lower(task?.domain);
  const kind = lower(task?.task_kind);
  if (domain === 'research') return 'research';
  if (domain === 'learning') return 'learning';
  if (kind === 'video' || /视频|剪辑/.test(kind)) return 'video';
  if (domain === 'engineering' || ['code', 'coding', 'software', 'programming', 'engineering'].includes(kind)) return 'code';
  if (['doc', 'document', 'documentation', 'writing'].includes(kind)) return 'doc';
  return domain || 'workflows';
}

function priorityInfo(value) {
  if (typeof value === 'number' || /^[0-3]$/.test(String(value))) {
    return ({
      0: ['紧急', 0],
      1: ['高', 1],
      2: ['中', 2],
      3: ['低', 3],
    })[Number(value)] || ['中', 2];
  }
  const raw = lower(value);
  if (['high', '高', 'urgent', '紧急'].includes(raw)) return ['高', 1];
  if (['low', '低'].includes(raw)) return ['低', 3];
  return ['中', 2];
}

function dueInfo(value, now) {
  if (!value) return { label: '无日期', note: '未设置截止时间', band: 4, ms: Number.POSITIVE_INFINITY };
  const ms = Date.parse(value);
  if (!Number.isFinite(ms)) return { label: String(value), note: '截止时间待确认', band: 4, ms: Number.POSITIVE_INFINITY };
  const date = new Date(ms);
  const today = new Date(now);
  today.setHours(0, 0, 0, 0);
  const day = new Date(ms);
  day.setHours(0, 0, 0, 0);
  const deltaDays = Math.round((day.getTime() - today.getTime()) / DAY_MS);
  const hhmm = `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`;
  const mmdd = `${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
  const isTimed = /T[0-9]{2}:[0-9]{2}/.test(String(value));
  if (ms < now) {
    return { label: `已逾期 · ${mmdd}${isTimed ? ` ${hhmm}` : ''}`, note: '需要重新安排', band: 0, ms, overdue: true };
  }
  if (deltaDays === 0) return { label: `今天${isTimed ? ` ${hhmm}` : ''}`, note: isTimed ? '今天截止' : '今天', band: 1, ms, soon: true };
  if (deltaDays === 1) return { label: `明天${isTimed ? ` ${hhmm}` : ''}`, note: '明天截止', band: 2, ms };
  return { label: `${mmdd}${isTimed ? ` ${hhmm}` : ''}`, note: '截止时间', band: 3, ms };
}

function domainLabel(domain) {
  return DOMAIN_COPY[domain]?.title || domain;
}

export function normalizeOperationalTask(task, { now = Date.now() } = {}) {
  const domain = classifyOperationalTask(task) || 'other';
  const priority = priorityInfo(task.priority);
  const due = dueInfo(task.due_at, now);
  const status = normalizedStatus(task.status);
  const tags = strings(task.tags);
  return {
    kind: 'operational',
    id: String(task.id ?? ''),
    raw: task,
    domain,
    title: String(task.title || '未命名任务'),
    context: tags.length ? tags.join(' · ') : `${domainLabel(domain)} · Cairn 本地任务`,
    source: 'Cairn operational task',
    due_label: due.label,
    due_note: due.note,
    due_ms: due.ms,
    due_band: due.band,
    overdue: Boolean(due.overdue),
    soon: Boolean(due.soon),
    priority_label: priority[0],
    priority_rank: priority[1],
    status_label: status[0],
    status_code: status[1],
    done: status[1] === 'done',
  };
}

export function normalizeWorkspaceTask(task, { now = Date.now() } = {}) {
  const domain = canonicalFormalDomain(task);
  const priority = priorityInfo(task.priority);
  const due = dueInfo(task.due_at || task.dueDate, now);
  const status = normalizedStatus(task.task_status || task.status || 'planned');
  const project = task.project_ref;
  const projectText = project?.label || (project?.kind && project?.id ? `${project.kind}: ${project.id}` : '');
  return {
    kind: 'workspace',
    id: String(task.task_id || task.id || ''),
    raw: task,
    domain,
    title: String(task.title || '未命名任务'),
    context: [domainLabel(domain), task.task_kind, projectText].filter(Boolean).join(' · '),
    source: `Workflow Task · ${task.source || 'owner ledger'}`,
    due_label: due.label,
    due_note: due.note,
    due_ms: due.ms,
    due_band: due.band,
    overdue: Boolean(due.overdue),
    soon: Boolean(due.soon),
    priority_label: priority[0],
    priority_rank: priority[1],
    status_label: status[0],
    status_code: status[1],
    done: status[1] === 'done' || status[1] === 'cancelled',
  };
}

function normalizedStatus(value) {
  const raw = lower(value);
  const key = Object.prototype.hasOwnProperty.call(STATUS_LABELS, raw) ? raw : (
    raw === 'inprogress' ? 'in_progress' : raw === 'waiting' ? 'waiting_review' : 'todo'
  );
  return STATUS_LABELS[key] || ['待办', 'todo'];
}

export function tasksForDomain(domain, {
  operational = [],
  workspace = [],
  now = Date.now(),
} = {}) {
  const legacy = operational
    .map((task) => normalizeOperationalTask(task, { now }))
    .filter((task) => task.id && task.domain === domain);
  const formal = workspace
    .map((task) => normalizeWorkspaceTask(task, { now }))
    .filter((task) => task.id && (task.domain === domain || domain === 'workflows'));
  const unique = [];
  const seen = new Set();
  for (const task of [...legacy, ...formal]) {
    const key = `${task.kind}:${task.id}`;
    if (seen.has(key)) continue;
    seen.add(key);
    unique.push(task);
  }
  return unique;
}

function sortTasks(tasks) {
  return [...tasks].sort((left, right) => {
    if (left.done !== right.done) return left.done ? 1 : -1;
    if (left.due_band !== right.due_band) return left.due_band - right.due_band;
    if (left.due_ms !== right.due_ms) return left.due_ms - right.due_ms;
    if (left.priority_rank !== right.priority_rank) return left.priority_rank - right.priority_rank;
    return String(left.title).localeCompare(String(right.title), 'zh-CN');
  });
}

function node(doc, tag, className = '', text = '') {
  const element = doc.createElement(tag);
  if (className) element.className = className;
  if (text !== '') element.textContent = text;
  return element;
}

function iconCircle(doc, label, tone = '') {
  const circle = node(doc, 'span', `tfl-status-ring ${tone}`.trim());
  circle.setAttribute('aria-hidden', 'true');
  if (label) circle.textContent = label;
  return circle;
}

function renderRow(doc, task, index) {
  const row = node(doc, 'button', `tfl-task-row${index === 0 ? ' is-primary' : ''}${task.done ? ' is-done' : ''}`);
  row.type = 'button';
  row.dataset.taskId = task.id;
  row.dataset.taskKind = task.kind;
  row.dataset.domain = task.domain;
  row.setAttribute('aria-label', `打开任务：${task.title}`);

  const status = node(doc, 'span', 'tfl-status');
  status.append(iconCircle(doc, task.done ? '✓' : '', task.status_code));
  row.append(status);

  const main = node(doc, 'span', 'tfl-row-main');
  main.append(
    node(doc, 'strong', 'tfl-row-title', task.title),
    node(doc, 'span', 'tfl-row-context', task.context),
    node(doc, 'span', 'tfl-row-source', task.source),
  );
  row.append(main);

  const due = node(doc, 'span', `tfl-cell tfl-due${task.overdue ? ' is-overdue' : task.soon ? ' is-soon' : ''}`);
  due.append(
    node(doc, 'strong', '', task.due_label),
    node(doc, 'small', '', task.due_note),
  );
  row.append(due);

  const priority = node(doc, 'span', `tfl-pill tfl-priority p${task.priority_rank}`);
  priority.textContent = task.priority_label;
  row.append(priority);

  const state = node(doc, 'span', `tfl-pill tfl-state s-${task.status_code}`);
  state.textContent = task.status_label;
  row.append(state);

  const chevron = node(doc, 'span', 'tfl-chevron', '›');
  chevron.setAttribute('aria-hidden', 'true');
  row.append(chevron);
  return row;
}

function renderBoard(ctx, state, version) {
  const {
    host, doc = host.ownerDocument, domain, serial, openFullWorkspace,
  } = ctx;
  if (serial !== version || !host.isConnected) return;
  const copy = DOMAIN_COPY[domain];
  const open = state.tasks.filter((task) => !task.done);
  const completed = state.tasks.filter((task) => task.done);
  const shell = node(doc, 'section', 'tfl-shell');
  shell.dataset.domain = domain;

  const head = node(doc, 'header', 'tfl-heading');
  const titleWrap = node(doc, 'div');
  titleWrap.append(
    node(doc, 'span', 'tfl-eyebrow', copy.eyebrow),
    node(doc, 'h2', '', `${copy.title} · 现在需要完成的任务`),
    node(doc, 'p', 'tfl-subtitle', copy.subtitle),
  );
  head.append(titleWrap);
  const tools = node(doc, 'div', 'tfl-tools');
  const search = node(doc, 'label', 'tfl-search');
  search.append(node(doc, 'span', '', '⌕'));
  const input = node(doc, 'input');
  input.type = 'search';
  input.placeholder = '搜索任务';
  input.setAttribute('aria-label', `搜索 ${copy.title} 任务`);
  search.append(input);
  const create = node(doc, 'button', 'tfl-new-task', '+ 新建任务');
  create.type = 'button';
  tools.append(search, create);
  if (domain === 'research' && typeof openFullWorkspace === 'function') {
    const full = node(doc, 'button', 'tfl-full-workspace', '打开完整 Research 工作区');
    full.type = 'button';
    full.dataset.openFullWorkspace = domain;
    full.addEventListener('click', () => openFullWorkspace());
    tools.append(full);
  }
  head.append(tools);
  shell.append(head);

  const summary = node(doc, 'div', 'tfl-summary');
  summary.append(node(doc, 'span', 'tfl-count'));
  if (state.notice) summary.append(node(doc, 'span', 'tfl-source-note', state.notice));
  shell.append(summary);

  const columns = node(doc, 'div', 'tfl-table-head');
  for (const [className, label] of [
    ['tfl-col-status', ''],
    ['tfl-col-main', '任务'],
    ['tfl-col-due', '截止时间'],
    ['tfl-col-priority', '优先级'],
    ['tfl-col-state', '状态'],
    ['tfl-col-chevron', ''],
  ]) {
    const cell = node(doc, 'span', className, label);
    columns.append(cell);
  }
  shell.append(columns);

  const list = node(doc, 'div', 'tfl-task-list');
  list.setAttribute('role', 'list');
  const empty = node(doc, 'div', 'tfl-empty');
  empty.append(
    node(doc, 'strong', '', '这个领域暂时没有需要完成的任务'),
    node(doc, 'p', '', '任务会在这里最先出现。点击右上角新建，或切换到其他领域。'),
  );
  shell.append(list, empty);
  const footer = node(doc, 'div', 'tfl-after-tasks');
  footer.append(
    node(doc, 'span', '', `▸  ${copy.footer}`),
    node(doc, 'small', '', '任务之后，不抢占首屏'),
  );
  shell.append(footer);
  host.replaceChildren(shell);

  let showCompleted = false;
  let query = '';
  const sync = () => {
    const normalized = lower(query);
    let visible = sortTasks(state.tasks.filter((task) => {
      if (!showCompleted && task.done) return false;
      if (!normalized) return true;
      return lower(`${task.title} ${task.context} ${task.source} ${task.status_label}`).includes(normalized);
    }));
    if (!showCompleted) visible = visible.filter((task) => !task.done);
    summary.querySelector('.tfl-count').textContent = state.loading
      ? '正在读取任务…'
      : `${open.length} 个未完成任务 · 按“现在最需要推进”排序`;
    list.replaceChildren(...visible.map((task, index) => renderRow(doc, task, index)));
    empty.hidden = visible.length > 0;
    completedToggle.hidden = completed.length === 0;
    completedToggle.textContent = showCompleted ? `隐藏已完成 (${completed.length})` : `显示已完成 (${completed.length})`;
  };

  const completedToggle = node(doc, 'button', 'tfl-completed-toggle');
  completedToggle.type = 'button';
  completedToggle.addEventListener('click', () => {
    showCompleted = !showCompleted;
    sync();
  });
  footer.prepend(completedToggle);
  input.addEventListener('input', () => {
    query = input.value;
    sync();
  });
  create.addEventListener('click', () => ctx.openNewTask?.(domain));
  const openTask = (task) => {
    if (state.opening === true) return;
    state.opening = true;
    try {
      if (typeof ctx.openTask === 'function') ctx.openTask(task);
      else if (task.kind === 'operational') ctx.openOperationalTask?.(task.raw);
      else ctx.openWorkspaceTask?.(task.raw);
    } finally {
      setTimeout(() => { state.opening = false; }, 150);
    }
  };
  list.addEventListener('click', (event) => {
    const row = event.target.closest('.tfl-task-row');
    if (!row) return;
    const item = state.tasks.find((task) => task.kind === row.dataset.taskKind && task.id === row.dataset.taskId);
    if (item) openTask(item);
  });
  sync();
}

export async function mount(host, {
  domain,
  tab,
  operationalTasks = [],
  api,
  openOperationalTask,
  openWorkspaceTask,
  openNewTask,
  openTask,
  openFullWorkspace,
} = {}) {
  if (!host || !DOMAIN_COPY[domain]) return null;
  const doc = host.ownerDocument;
  if (domain === 'learning') {
    const serial = ++mountSerial;
    host.dataset.taskFirst = '1';
    host.dataset.domain = domain;
    host.dataset.learningMode = 'winter-preparation';
    host.setAttribute('aria-label', 'Winter Preparation learning tasks');
    if (!doc.getElementById('learning-winter-styles')) {
      const link = doc.createElement('link');
      link.id = 'learning-winter-styles';
      link.rel = 'stylesheet';
      link.href = '/modules/learning-hub/learning-winter.css?v=20261219b';
      doc.head.appendChild(link);
    }
    try {
      const winter = await import('/modules/learning-hub/learning-winter.js?v=20261219c');
      if (serial !== mountSerial || !host.isConnected) return null;
      await winter.mountLearningWinter(host, { api, openFullWorkspace });
      if (serial !== mountSerial || !host.isConnected) return null;
      return { tab, domain, mode: 'winter-preparation' };
    } catch (error) {
      if (typeof console !== 'undefined') console.error('[winter-preparation] mount failed', error);
      const message = doc.createElement('div');
      message.className = 'empty';
      message.textContent = 'Winter Preparation 暂时无法加载：' + String((error && error.message) || error);
      host.replaceChildren(message);
      return null;
    }
  }
  const serial = ++mountSerial;
  const version = serial;
  host.dataset.taskFirst = '1';
  host.dataset.domain = domain;
  host.setAttribute('aria-label', `${DOMAIN_COPY[domain].title} tasks`);

  const state = {
    loading: true,
    notice: '',
    tasks: tasksForDomain(domain, { operational: operationalTasks }),
  };
  renderBoard({
    host, doc, domain, serial, openOperationalTask, openWorkspaceTask, openNewTask, openTask,
    openFullWorkspace,
  }, state, version);

  let workspace = [];
  if (typeof api === 'function') {
    try {
      const response = await api('GET', '/api/workspace/tasks?limit=200&sort=updated_desc');
      workspace = response?.ok && Array.isArray(response.data?.items) ? response.data.items : [];
      if (response?.ok && response.data?.status && response.data.status !== 'ok') {
        state.notice = `Project Task source is ${response.data.status}; showing available owner tasks.`;
      }
    } catch {
      state.notice = 'Project Task source is unavailable; showing Cairn operational tasks only.';
    }
  }
  if (serial !== mountSerial || !host.isConnected) return null;
  state.loading = false;
  state.tasks = tasksForDomain(domain, { operational: operationalTasks, workspace });
  renderBoard({
    host, doc, domain, serial, openOperationalTask, openWorkspaceTask, openNewTask, openTask,
    openFullWorkspace,
  }, state, version);
  return {
    tab,
    domain,
    operationalCount: state.tasks.filter((task) => task.kind === 'operational').length,
    workspaceCount: state.tasks.filter((task) => task.kind === 'workspace').length,
  };
}

globalThis.CairnTaskFirstLanding = Object.freeze({
  TASK_FIRST_DOMAINS,
  mount,
});
