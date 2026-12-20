import { PROJECT_KINDS, taskRef } from '../workspace/refs.mjs';
import {
  WorkspaceQueryError,
  actionInboxView,
  domainHierarchyView,
  getTask,
  inboxView,
  listProjectTasks,
  listProjects,
  listTasks,
  projectDetail,
  taskArtifacts,
  taskReceipts,
  taskRuns,
  taskWorkspace,
} from '../workspace/read-models.mjs';
import { loadWorkspaceSnapshot } from '../workspace/snapshot.mjs';
import {
  listTaskCommands,
  submitReceiptAcceptance,
  submitTaskCommand,
  submitTaskIntent,
} from '../workspace/command-service.mjs';

function decode(value) {
  try {
    return decodeURIComponent(value);
  } catch {
    return '';
  }
}

function sourceAvailable(snapshot, kind) {
  if (kind === 'research_project') return snapshot.sources.researchState.status !== 'unavailable';
  if (kind === 'learning_project') return snapshot.sources.learningState.status !== 'unavailable';
  return true;
}

export function createWorkspacePlatformRoutes({
  sendJson,
  sendError,
  readBody = async () => ({}),
  dataDir = '',
  env = process.env,
  now = () => Date.now(),
} = {}) {
  const snapshotNow = () => Number(now());
  const readSnapshot = () => loadWorkspaceSnapshot({
    dataDir,
    env,
    now: snapshotNow,
  });
  const delivered = (res, status, payload) => {
    sendJson(res, status, payload);
    return true;
  };
  const fail = (res, status, message, code) => delivered(
    res,
    status,
    { ok: false, error: message, ...(code ? { code } : {}) },
  );
  const ok = (res, status, data) => delivered(res, status, { ok: true, data });

  async function handle(req, res, url) {
    const rawPath = String(url.pathname || '');
    if (!rawPath.startsWith('/api/workspace/')) return false;
    if (rawPath === '/api/workspace/health' || rawPath === '/api/workspace/learning-loop'
      || rawPath.startsWith('/api/workspace/learning-loop/')
      || rawPath === '/api/workspace/research-context'
      || rawPath === '/api/workspace/research-decisions/propose'
      || /^\/api\/workspace\/proposals\/[^/]+\/decision$/.test(rawPath)) {
      return false;
    }
    const method = req.method;
    const taskIdMatch = rawPath.match(/^\/api\/workspace\/tasks\/([^/]+)(?:\/([^/]+))?(?:\/([^/]+))?$/);
    const commandReceipt = rawPath.match(/^\/api\/workspace\/tasks\/([^/]+)\/receipts\/([^/]+)\/accept$/);
    if (commandReceipt && method === 'POST') {
      const taskId = decode(commandReceipt[1]);
      const receiptId = decode(commandReceipt[2]);
      if (!taskRef(taskId) || !/^[A-Za-z0-9_.:-]{3,160}$/.test(receiptId)) {
        return fail(res, 400, 'invalid task or receipt id');
      }
      let body = {};
      try { body = await readBody(req); } catch { return fail(res, 400, 'invalid request body'); }
      void body;
      const result = submitReceiptAcceptance(taskId, receiptId, readSnapshot(), {
        dataDir, env, now: () => new Date(Number(now())),
      });
      return result.ok
        ? ok(res, result.status, result.data)
        : fail(res, result.status, result.error, result.code);
    }
    if (method === 'POST' && rawPath === '/api/workspace/task-intents') {
      let body;
      try { body = await readBody(req); } catch { return fail(res, 400, 'invalid request body'); }
      const result = submitTaskIntent(body, {
        dataDir, env, now: () => new Date(Number(now())),
      });
      return result.ok
        ? ok(res, result.status, result.data)
        : fail(res, result.status, result.error, result.code);
    }
    if (method === 'POST' && taskIdMatch?.[2] === 'commands' && !taskIdMatch?.[3]) {
      const taskId = decode(taskIdMatch[1]);
      let body;
      try { body = await readBody(req); } catch { return fail(res, 400, 'invalid request body'); }
      const result = submitTaskCommand(taskId, body, readSnapshot(), {
        dataDir, env, now: () => new Date(Number(now())),
      });
      return result.ok
        ? ok(res, result.status, result.data)
        : fail(res, result.status, result.error, result.code);
    }
    if (method !== 'GET') return false;
    try {
      if (rawPath === '/api/workspace/projects') {
        const snapshot = readSnapshot();
        if (snapshot.sources.researchState.status === 'unavailable'
          && snapshot.sources.learningState.status === 'unavailable') {
          return fail(res, 503, 'project sources are unavailable', 'project_sources_unavailable');
        }
        return ok(res, 200, listProjects(snapshot, url.searchParams));
      }
      if (rawPath === '/api/workspace/hierarchies') {
        return ok(res, 200, domainHierarchyView(
          readSnapshot(),
          url.searchParams.get('domain') || '',
        ));
      }
      if (rawPath === '/api/workspace/action-inbox') {
        return ok(res, 200, actionInboxView(readSnapshot()));
      }
      const projectTasks = rawPath.match(/^\/api\/workspace\/projects\/([^/]+)\/([^/]+)\/tasks$/);
      const projectOne = rawPath.match(/^\/api\/workspace\/projects\/([^/]+)\/([^/]+)$/);
      if (projectTasks || projectOne) {
        const match = projectTasks || projectOne;
        const kind = decode(match[1]);
        const id = decode(match[2]);
        if (!PROJECT_KINDS.includes(kind) || !/^[A-Za-z0-9_.:-]{1,160}$/.test(id)) {
          return fail(res, 400, 'invalid project kind or id');
        }
        const snapshot = readSnapshot();
        if (projectTasks && snapshot.sources.tasks.status === 'unavailable') {
          return fail(res, 503, 'task source is unavailable', 'task_source_unavailable');
        }
        const data = projectTasks
          ? listProjectTasks(snapshot, kind, id, url.searchParams)
          : projectDetail(snapshot, kind, id);
        if (!data) {
          return sourceAvailable(snapshot, kind)
            ? fail(res, 404, 'project not found', 'project_not_found')
            : fail(res, 503, 'project source is unavailable', 'project_source_unavailable');
        }
        return ok(res, 200, data);
      }
      if (rawPath === '/api/workspace/tasks') {
        const snapshot = readSnapshot();
        if (snapshot.sources.tasks.status === 'unavailable') {
          return fail(res, 503, 'task source is unavailable', 'task_source_unavailable');
        }
        return ok(res, 200, listTasks(snapshot, url.searchParams));
      }
      if (rawPath === '/api/workspace/inbox') {
        return ok(res, 200, inboxView(readSnapshot()));
      }
      if (['intents', 'proposals', 'decisions'].includes(rawPath.replace('/api/workspace/inbox/', ''))) {
        const key = rawPath.replace('/api/workspace/inbox/', '');
        const view = inboxView(readSnapshot());
        return ok(res, 200, {
          schema: `personal-os.workspace-inbox-${key}.v1`,
          generated_at: view.generated_at,
          status: view.status,
          items: view[key],
          warnings: view.warnings,
        });
      }
      const runOne = rawPath.match(/^\/api\/workspace\/runs\/([^/]+)$/);
      if (runOne) {
        const snapshot = readSnapshot();
        const run = snapshot.runs.find((item) => item.run_id === decode(runOne[1]));
        if (!run) {
          return snapshot.sources.runs.status === 'unavailable'
            ? fail(res, 503, 'workflow trace is unavailable', 'workflow_trace_unavailable')
            : fail(res, 404, 'run not found', 'run_not_found');
        }
        return ok(res, 200, run);
      }
      if (taskIdMatch) {
        const taskId = decode(taskIdMatch[1]);
        const child = taskIdMatch[2] || '';
        const third = taskIdMatch[3] || '';
        if (!taskRef(taskId) || third || !['', 'workspace', 'runs', 'artifacts', 'commands'].includes(child)) return false;
        const snapshot = readSnapshot();
        if (!getTask(snapshot, taskId)) {
          return snapshot.sources.tasks.status === 'unavailable'
            ? fail(res, 503, 'task source is unavailable', 'task_source_unavailable')
            : fail(res, 404, 'task not found', 'task_not_found');
        }
        if (!child) return ok(res, 200, getTask(snapshot, taskId));
        if (child === 'workspace') return ok(res, 200, taskWorkspace(snapshot, taskId));
        if (child === 'runs') {
          return ok(res, 200, {
            schema: 'personal-os.task-runs.v1',
            generated_at: snapshot.generated_at,
            status: snapshot.status,
            task_id: taskId,
            items: taskRuns(snapshot, taskId),
            warnings: snapshot.warnings,
          });
        }
        if (child === 'artifacts') {
          return ok(res, 200, {
            schema: 'personal-os.task-artifacts.v1',
            generated_at: snapshot.generated_at,
            status: snapshot.status,
            task_id: taskId,
            items: taskArtifacts(snapshot, taskId),
            receipts: taskReceipts(snapshot, taskId),
            warnings: snapshot.warnings,
          });
        }
        if (child === 'commands') {
          const commandView = listTaskCommands(taskId, { dataDir, env });
          return ok(res, 200, {
            schema: 'personal-os.task-command-inbox.v1',
            task_id: taskId,
            items: commandView.items || [],
            count: (commandView.items || []).length,
            boundary: 'queued_requests_are_not_applied_state',
          });
        }
      }
      return false;
    } catch (error) {
      if (error instanceof WorkspaceQueryError) return fail(res, error.status, error.message, 'invalid_query');
      return fail(res, 503, 'workspace read model unavailable', 'workspace_read_unavailable');
    }
  }
  return { handle };
}
