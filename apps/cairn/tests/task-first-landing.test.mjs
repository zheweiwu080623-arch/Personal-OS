import assert from 'node:assert/strict';
import test from 'node:test';

import {
  TASK_FIRST_DOMAINS,
  classifyOperationalTask,
  normalizeOperationalTask,
  normalizeWorkspaceTask,
  tasksForDomain,
} from '../public/task-first-landing.js';

const NOW = Date.parse('2026-12-16T12:00:00+08:00');

test('the six task-first entries map back to their existing module tabs', () => {
  assert.deepEqual(TASK_FIRST_DOMAINS, {
    'research-hub': 'research',
    'learning-hub': 'learning',
    'video-hub': 'video',
    'code-hub': 'code',
    'doc-hub': 'doc',
    'collab-hub': 'workflows',
  });
  assert.equal(Object.hasOwn(TASK_FIRST_DOMAINS, 'today'), false);
  assert.equal(Object.hasOwn(TASK_FIRST_DOMAINS, 'calendar'), false);
  assert.equal(Object.hasOwn(TASK_FIRST_DOMAINS, 'notifications'), false);
});

test('operational tasks are routed by explicit prefix or truthful domain keywords', () => {
  assert.equal(classifyOperationalTask({ title: '[英语] 完成 TOEFL 模考' }), 'learning');
  assert.equal(classifyOperationalTask({ title: '[科研] 定 RQ 一页纸' }), 'research');
  assert.equal(classifyOperationalTask({ title: '[系统] 修复 email 连接器超时' }), 'workflows');
  assert.equal(classifyOperationalTask({ title: '[视频] 剪 90 秒粗剪' }), 'video');
  assert.equal(classifyOperationalTask({ title: '[代码] 修复登录接口失败测试' }), 'code');
  assert.equal(classifyOperationalTask({ title: '[文档] 完成研究备忘录证据段' }), 'doc');
  assert.equal(classifyOperationalTask({
    title: '修复 PR 时间线', tags: '视频,剪辑', notes: 'Premiere Pro',
  }), 'video');
});

test('task rows preserve the fields used by the task-first table', () => {
  const overdue = normalizeOperationalTask({
    id: '7', title: '[科研] 核实反例', status: 'doing', priority: 1,
    due_at: '2026-12-15T09:00:00+08:00', tags: '记忆研究,证据', source: 'app',
  }, { now: NOW });
  assert.equal(overdue.domain, 'research');
  assert.equal(overdue.status_label, '进行中');
  assert.match(overdue.due_label, /^已逾期/);
  assert.equal(overdue.priority_label, '高');
  assert.equal(overdue.context, '记忆研究 · 证据');
  assert.equal(overdue.overdue, true);

  const formal = normalizeWorkspaceTask({
    task_id: 'task_literature01', title: '精读论文', domain: 'research', task_kind: 'literature',
    project_ref: { kind: 'research_project', id: 'rproj_1', label: 'Memory' },
    task_status: 'waiting_review', priority: 'MEDIUM', due_at: '2026-12-17',
    source: 'owner task projection',
  }, { now: NOW });
  assert.equal(formal.kind, 'workspace');
  assert.equal(formal.context, 'Research · literature · Memory');
  assert.equal(formal.status_label, '待审核');
  assert.equal(formal.due_label, '明天');
  assert.match(formal.source, /^Workflow Task/);
});

test('each domain gets its own tasks while Workflows can carry all formal workflow candidates', () => {
  const tasks = [
    { id: 'a', title: '[科研] RQ', status: 'todo', priority: 1 },
    { id: 'b', title: '[英语] TOEFL', status: 'todo', priority: 1 },
    { id: 'c', title: '[系统] connector', status: 'doing', priority: 0 },
    { id: 'd', title: '没有领域标签', status: 'todo', priority: 3 },
  ];
  const workspace = [
    { task_id: 'w1', title: 'Read paper', domain: 'research', task_kind: 'literature', task_status: 'ready', priority: 'HIGH' },
    { task_id: 'w2', title: 'Review test', domain: 'learning', task_kind: 'learning', task_status: 'in_progress', priority: 'MEDIUM' },
    { task_id: 'w3', title: 'Fix test', domain: 'engineering', task_kind: 'code', task_status: 'planned', priority: 'LOW' },
  ];
  const research = tasksForDomain('research', { operational: tasks, workspace, now: NOW });
  assert.deepEqual(research.map((task) => task.id), ['a', 'w1']);
  const learning = tasksForDomain('learning', { operational: tasks, workspace, now: NOW });
  assert.deepEqual(learning.map((task) => task.id), ['b', 'w2']);
  const code = tasksForDomain('code', { operational: tasks, workspace, now: NOW });
  assert.deepEqual(code.map((task) => task.id), ['w3']);
  const workflows = tasksForDomain('workflows', { operational: tasks, workspace, now: NOW });
  assert.deepEqual(workflows.map((task) => task.id).sort(), ['c', 'w1', 'w2', 'w3']);
});

test('completed tasks remain present for the explicit completed toggle', () => {
  const tasks = tasksForDomain('learning', {
    operational: [
      { id: 'done', title: '[学习] 已完成', status: 'done', priority: 2 },
      { id: 'open', title: '[学习] 还没完成', status: 'todo', priority: 2 },
    ],
    now: NOW,
  });
  assert.equal(tasks.find((task) => task.id === 'done').done, true);
  assert.equal(tasks.find((task) => task.id === 'open').done, false);
});
