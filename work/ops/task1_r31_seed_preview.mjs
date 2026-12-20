import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const worktree = resolve(here, '..', '..');
const previewRoot = join(worktree, 'work', 'tmp', 'task1-r31-preview');
const api = 'http://127.0.0.1:38971';
const requiredMarker = 'personal-os.task1.r31-preview-runtime.v1';
const runtime = JSON.parse(await (await import('node:fs/promises')).readFile(join(previewRoot, 'preview-runtime.json'), 'utf8'));
if (runtime.schema !== requiredMarker || runtime.port !== 38971 || !resolve(runtime.data_root).startsWith(resolve(worktree))) {
  throw new Error('Refusing to seed anything except the isolated R3.1 preview');
}

async function post(path, body) {
  const response = await fetch(`${api}${path}`, {
    method: 'POST',
    headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok || payload?.ok === false) throw new Error(payload?.error || `HTTP ${response.status}`);
  return payload;
}

const fixtureTitle = 'R3.1 Cross-Application Companion Fixture';
const existingHome = await (await fetch(`${api}/api/research/home`)).json();
let projectId = (existingHome.data?.projects || []).find((project) => project.title === fixtureTitle)?.id || null;
if (!projectId) {
  const created = await post('/api/research/projects', {
    title: fixtureTitle,
    research_area: 'Human-AI collaboration',
    motivation: 'Verify that one typed ProjectRef and TaskRef survive VS Code, Word and Premiere context switching.',
    stage: 'PILOT',
    maturity: 'IDEA_ONLY',
    next_action: 'Verify the shared native Companion overlay',
  });
  projectId = created.data?.id;
}
if (!/^rproj_[A-Za-z0-9]+$/.test(String(projectId || ''))) throw new Error('Research Owner did not return a real project id');

const taskId = 'task_r31_companion_fixture';
const proposalFile = join(previewRoot, 'uos-data', 'schedule_loop', 'proposal_view.json');
mkdirSync(dirname(proposalFile), { recursive: true });
writeFileSync(proposalFile, `${JSON.stringify({
  tasks: [{
    schema: 'personal-os.task.v1',
    task_id: taskId,
    project_ref: { kind: 'research_project', id: projectId },
    title: 'Verify cross-application Companion context',
    objective: 'Confirm one ProjectRef/TaskRef pin is retained while application-specific context switches without leaking between profiles.',
    priority: 'HIGH',
    task_status: 'ready',
    execution_status: 'Pending',
    verification_status: 'unverified',
    acceptance_status: 'pending',
    source: 'r31-isolated-explicit-fixture',
    updated_at: new Date().toISOString(),
  }],
  updated_at: new Date().toISOString(),
}, null, 2)}\n`, 'utf8');

let projects = 0;
let tasks = 0;
for (let attempt = 0; attempt < 160; attempt += 1) {
  const hierarchy = await (await fetch(`${api}/api/workspace/hierarchies`)).json();
  const research = hierarchy.data?.domains?.research;
  projects = research?.roots?.length || 0;
  tasks = (research?.roots || []).reduce((count, root) => count + (root.children || []).filter((child) => child.node_kind === 'task').length, 0)
    + (research?.unassigned || []).filter((node) => node.node_kind === 'task').length;
  if (projects > 0 && tasks > 0) break;
  await new Promise((resolveWait) => setTimeout(resolveWait, 250));
}
if (!projects || !tasks) throw new Error('Seeded Owner data did not materialize in the R3.1 workspace hierarchy');
console.log(JSON.stringify({ schema: 'personal-os.task1.r31-preview-fixture.v1', project_ref: { kind: 'research_project', id: projectId }, task_ref: { kind: 'task', id: taskId }, projects, tasks, isolated: true }));
