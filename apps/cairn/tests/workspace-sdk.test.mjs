import assert from 'node:assert/strict';
import test from 'node:test';

import {
  WorkspaceSDK, buildBreadcrumb, boundaryBadgeHtml, decodeContext, encodeContext,
  mapStatus, normalizeContext, normalizeWorkflowRun, proposalFromChangeset,
  renderImpactProposal, renderProgressRail, renderRuntimeHealth, renderWorkflowInspector,
  statusBadgeHtml,
} from '../public/workspace-sdk.js';

test('workspace context roundtrips refs, view, filters and breadcrumb', () => {
  const ctx = normalizeContext({
    domain: 'research',
    project_ref: { kind: 'research_project', id: 'rproj_1', label: 'Agent Memory' },
    task_ref: { kind: 'task', id: 'task_1' },
    workflow_run_ref: { kind: 'workflow_run', id: 'run_1' },
    artifact_ref: { kind: 'artifact', id: 'draft_1' },
    view: 'experiments',
    filters: { status: 'failed' },
  });
  const restored = decodeContext(encodeContext(ctx));
  assert.equal(restored.domain, 'research');
  assert.equal(restored.project_ref.id, 'rproj_1');
  assert.equal(restored.project_ref.label, 'Agent Memory');
  assert.equal(restored.task_ref.id, 'task_1');
  assert.equal(restored.workflow_run_ref.id, 'run_1');
  assert.equal(restored.artifact_ref.id, 'draft_1');
  assert.equal(restored.view, 'experiments');
  assert.deepEqual(restored.filters, { status: 'failed' });
  const crumbs = buildBreadcrumb(restored).map((item) => item.kind);
  assert.deepEqual(crumbs, ['domain', 'project', 'task', 'run', 'artifact']);
});

test('status mapping and badges keep the nine canonical states distinct', () => {
  assert.equal(mapStatus('AwaitingApproval'), 'waiting');
  assert.equal(mapStatus('Applied'), 'succeeded');
  assert.equal(mapStatus('rejected'), 'blocked');
  assert.equal(mapStatus('rolled_back'), 'stale');
  assert.equal(mapStatus('Applied', { verificationStatus: 'Verified' }), 'verified');
  assert.equal(mapStatus('Applied', { verificationStatus: 'Verified', acceptedStatus: 'Accepted' }), 'accepted');
  assert.equal(mapStatus('Pending', { fromRevision: 2, currentRevision: 3 }), 'stale');
  const html = statusBadgeHtml('AwaitingApproval');
  assert.match(html, /data-ws-status="waiting"/);
  assert.match(html, /Waiting/);
  assert.match(boundaryBadgeHtml('read-only'), /Read-only/);
  assert.match(boundaryBadgeHtml('real-verified'), /Real &amp; Verified/);
});

test('legacy trace v2 nodes adapt to generic workflow steps and inspector', () => {
  const legacy = {
    run_id: 'it_legacy',
    task_type: 'research',
    status: 'Applied',
    total_ms: 123,
    nodes: [
      { id: 'intake', role: 'Intake/Trigger', status: 'done', duration_ms: 0, input_summary: { text: 'goal' } },
      { id: 'domain_solver', role: 'Domain Solver', agent: 'researcher-agent', status: 'done', duration_ms: 40, output: { draft_excerpt: 'x' } },
      { id: 'validator', role: 'Validator', status: 'done', duration_ms: 2, output: { ok: true, risk_level: 'LOW', errors: [], warnings: [] } },
      { id: 'hitl_gate', role: 'HITL Gate', status: 'done', duration_ms: 0, output: { decision: 'auto_applied', status: 'Applied' } },
    ],
  };
  const run = normalizeWorkflowRun(legacy);
  assert.equal(run.schema, 'personal-os.workflow-run.v1');
  assert.equal(run.domain, 'research');
  assert.equal(run.status, 'succeeded');
  assert.equal(run.steps.length, 4);
  assert.equal(run.steps[1].executor.kind, 'agent');
  assert.equal(run.steps[1].executor.label, 'researcher-agent');
  const html = renderWorkflowInspector(legacy, { noStyle: true });
  assert.match(html, /data-ws-workflow="it_legacy"/);
  assert.match(html, /Domain Solver/);
  assert.match(html, /data-ws-step="hitl_gate"/);
});

test('impact proposal renders cross-entity impacts and decision actions', () => {
  const cs = {
    changeset_id: 'cs_1',
    risk_level: 'MEDIUM',
    status: 'AwaitingApproval',
    base_revision: 5,
    proposed_by: 'learning-handler',
    reasons: [{ title: '关联课程作业，生成复习块' }],
    diff: {
      added: [{ block_id: 'blk_1', start_time: '2026-12-16T18:00:00+08:00', end_time: '2026-12-16T18:45:00+08:00', task_title: '复习' }],
      moved: [], removed: [],
      learning_tasks: {
        added: [{ task_id: 'task_l1', title: '完成作业', estimated_minutes: 90 }],
      },
    },
  };
  const proposal = proposalFromChangeset(cs, { domain: 'learning' });
  assert.equal(proposal.schema, 'personal-os.impact-proposal.v1');
  assert.equal(proposal.impacts.length, 2);
  assert.deepEqual(proposal.impacts.map((i) => i.entity_kind), ['schedule_block', 'learning_task']);
  assert.equal(proposal.risk_level, 'MEDIUM');
  const html = renderImpactProposal(proposal, { noStyle: true });
  assert.match(html, /data-ws-proposal="cs_1"/);
  assert.match(html, /data-impact-action="approve"/);
  assert.match(html, /data-impact-action="edit-approve"/);
  assert.match(html, /data-impact-action="reject"/);
  assert.match(html, /data-impact-diff/);
  const stale = renderImpactProposal({ ...proposal, status: 'Stale', actions_allowed: [] }, { noStyle: true });
  assert.match(stale, /Stale：/);
  assert.match(stale, /data-impact-action="approve"[^>]*disabled/);
});

test('progress rail shows step completion, checks, artifacts and receipt state', () => {
  const run = {
    run_id: 'run_p',
    domain: 'learning',
    task_type: 'learning',
    status: 'Applied',
    nodes: [
      { id: 'intake', role: 'Intake', status: 'done' },
      { id: 'planner', role: 'Planner', status: 'done' },
      { id: 'hitl', role: 'HITL', status: 'done' },
      { id: 'receipt', role: 'Receipt', status: 'skipped' },
    ],
  };
  const html = renderProgressRail(run, {
    noStyle: true,
    receipt: { receipt_id: 'rcpt_1', execution_status: 'Succeeded', verification_status: 'Verified', accepted_status: 'Pending', checks: [{ name: 'links', status: 'pass' }] },
    artifacts: [{ artifact_id: 'art_1', title: '学习准备单' }],
  });
  assert.match(html, /3\/4 steps/);
  assert.match(html, /75%/);
  assert.match(html, /Verified/);
  assert.match(html, /学习准备单/);
  assert.match(html, /rcpt_1/);
});

test('runtime health renders unavailable explicitly and dependency states', () => {
  assert.match(renderRuntimeHealth(null, { error: 'timeout' }), /Runtime Health unavailable/);
  const html = renderRuntimeHealth({
    schema: 'personal-os.runtime-health.v1',
    overall: 'degraded',
    generated_at: '2026-12-16T00:00:00+00:00',
    dependencies: [
      { id: 'cairn', label: 'Cairn', status: 'ok', detail: 'request ok' },
      { id: 'agent_relay', label: 'Agent Relay', status: 'stale', detail: 'heartbeat stale' },
    ],
  });
  assert.match(html, /data-health-overall="degraded"/);
  assert.match(html, /data-health-dep="agent_relay"/);
  assert.match(html, /stale/);
});

test('workspace context store updates and notifies subscribers', () => {
  const seen = [];
  const unsubscribe = WorkspaceSDK.subscribe((ctx) => seen.push(ctx.domain));
  WorkspaceSDK.setContext({ domain: 'learning', project_ref: { kind: 'learning_project', id: 'lp_1' } }, { syncHash: false });
  assert.equal(WorkspaceSDK.getContext().domain, 'learning');
  assert.equal(WorkspaceSDK.getContext().project_ref.id, 'lp_1');
  WorkspaceSDK.openEntity('task', 'task_1', '学习任务', { syncHash: false });
  assert.equal(WorkspaceSDK.getContext().task_ref.id, 'task_1');
  assert.deepEqual(seen.slice(-2), ['learning', 'learning']);
  unsubscribe();
});
