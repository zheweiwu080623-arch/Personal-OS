import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { reconcileCanvasSubmissionTasks } from '../lib/canvas-submission-sync.mjs';

const ROOT = dirname(dirname(fileURLToPath(import.meta.url)));

function fakeStore(tasks, links = {}) {
  const writes = [];
  const taskLinks = new Map(Object.entries(links));
  return {
    writes,
    taskLinks,
    listTasks: () => tasks,
    getTask: (id) => tasks.find((task) => task.id === id) || null,
    getConnectorTaskLink: (source, externalId) => taskLinks.get(`${source}:${externalId}`) || null,
    getTaskExternalLink: (taskId) => {
      for (const [key, link] of taskLinks) {
        if (link.task_id === taskId) {
          const [source, ...rest] = key.split(':');
          return { source, external_id: rest.join(':'), ...link };
        }
      }
      return null;
    },
    linkConnectorTask: (source, externalId, taskId) => {
      const row = { source, external_id: externalId, task_id: taskId };
      taskLinks.set(`${source}:${externalId}`, row);
      return row;
    },
    updateTask: (id, patch) => {
      const task = tasks.find((row) => row.id === id);
      if (!task) return null;
      Object.assign(task, patch);
      writes.push({ id, patch });
      return task;
    },
  };
}

const submitted = {
  kind: 'task',
  source: 'canvas',
  external_id: '97780-435364',
  title: 'Honors Mathematics II · Assignment 5',
  notes: '51 分 · 已提交',
  payload: { submit_state: 'submitted' },
};

{
  const task = {
    id: 'task-1',
    source: 'connector:canvas',
    title: submitted.title,
    status: 'todo',
    notes: '51 分',
  };
  const store = fakeStore([task], { 'canvas:97780-435364': { task_id: task.id } });
  const result = reconcileCanvasSubmissionTasks(store, [submitted], {
    now: new Date('2026-10-30T12:00:00.000Z'),
  });
  assert.equal(result.completed, 1);
  assert.equal(result.checked, 1);
  assert.equal(task.status, 'done');
  assert.match(task.notes, /Canvas 巡检确认已提交，自动标记完成/);
  assert.equal(store.writes.length, 1);
}

{
  const task = {
    id: 'task-2',
    source: 'connector:canvas',
    title: 'Data Science for Future Engineers · Homework 3',
    status: 'todo',
    notes: '20 分',
  };
  const store = fakeStore([task]);
  const item = {
    ...submitted,
    external_id: '97815-434823',
    title: task.title,
    payload: { submit_state: 'graded' },
  };
  const result = reconcileCanvasSubmissionTasks(store, [item]);
  assert.equal(result.completed, 1);
  assert.equal(store.taskLinks.get('canvas:97815-434823').task_id, task.id);
}

{
  const task = {
    id: 'task-3',
    source: 'connector:canvas',
    title: submitted.title,
    status: 'done',
    notes: '已完成',
  };
  const store = fakeStore([task], { 'canvas:97780-435364': { task_id: task.id } });
  const result = reconcileCanvasSubmissionTasks(store, [{
    ...submitted,
    payload: { submit_state: 'unsubmitted' },
  }]);
  assert.equal(result.completed, 0);
  assert.equal(result.skipped, 1);
  assert.equal(task.status, 'done');
  assert.equal(store.writes.length, 0);
}

{
  const task = {
    id: 'task-4',
    source: 'connector:canvas',
    title: submitted.title,
    status: 'todo',
    notes: '',
  };
  const store = fakeStore([task], {
    'canvas:97780-other': { task_id: task.id },
  });
  const result = reconcileCanvasSubmissionTasks(store, [submitted]);
  assert.equal(result.completed, 0);
  assert.equal(result.unlinked, 1);
  assert.equal(task.status, 'todo');
}

{
  const store = fakeStore([]);
  const result = reconcileCanvasSubmissionTasks(store, [
    submitted,
    { ...submitted, external_id: 'other', payload: { submit_state: 'unsubmitted' } },
    { ...submitted, source: 'email_sjtu', external_id: 'mail-1' },
  ]);
  assert.equal(result.unlinked, 1);
  assert.equal(result.skipped, 2);
  assert.equal(store.writes.length, 0);
}

{
  const server = readFileSync(join(ROOT, 'server.mjs'), 'utf8');
  assert.match(server, /reconcileCanvasSubmissionTasks\(store, \[r\]\)/);
  const index = readFileSync(join(ROOT, 'lib/connectors/index.mjs'), 'utf8');
  assert.match(index, /submit_state:\s*item\.submit_state,\s*submitted_at:/s);
}

console.log('canvas-submission-sync.test.mjs: PASS');
