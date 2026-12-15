// Shared, DOM-free helpers for the collab workbench and the Today strip.
// Importable from Node tests as well as browser modules.

// The Experience Shell SDK is a browser ESM served at /workspace-sdk.js.
// Modules are also imported by Node tests, where a root-absolute import would
// fail, so resolve the browser singleton lazily instead of embedding a second
// copy or a broken relative URL.
export function getWorkspaceSdk() {
  return globalThis.WorkspaceSDK || null;
}

export const NODE_SPECS = Object.freeze([
  { id: 'intake', role: 'Intake/Trigger', label: 'Intake / Trigger' },
  { id: 'decomposer', role: 'Decomposer', label: 'Decomposer' },
  { id: 'domain_solver', role: 'Domain Solver', label: 'Domain Solver' },
  { id: 'critic', role: 'Critic', label: 'Critic' },
  { id: 'validator', role: 'Validator', label: 'Validator' },
  { id: 'hitl_gate', role: 'HITL Gate', label: 'HITL Gate' },
]);

export const STAGE_LABEL = Object.freeze({
  intake_received: 'Intake 已入队',
  decomposed: 'Decomposer 拆解',
  handler_proposal: 'Domain Solver 提案',
  validator: 'Validator 校验',
  applied: 'Applied / AwaitingApproval',
});

export function esc(value) {
  return String(value === null || value === undefined ? '' : value).replace(/[&<>"']/g, (m) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[m]));
}

export function excerpt(value, limit = 160) {
  return String(value === null || value === undefined ? '' : value).replace(/\s+/g, ' ').trim().slice(0, limit);
}

export function shortId(value = '') {
  const text = String(value || '');
  return text.length > 18 ? `${text.slice(0, 10)}…${text.slice(-5)}` : text;
}

export function safeJson(value) {
  try { return JSON.stringify(value, null, 2); } catch { return '{}'; }
}

export function statusLabel(status) {
  const map = {
    applied: '已应用', awaiting_approval: '待审批', rejected: '已驳回',
    rolled_back: '已回滚', noop: '无需动作', duplicate: '重复（幂等跳过）',
    skipped: '已跳过', failed: '失败', unknown: '未知',
    done: '完成', waiting: '等待中',
  };
  return map[String(status || '').toLowerCase()] || String(status || '—');
}

function legacyNode(stage) {
  if (!stage) return null;
  return {
    id: stage.stage,
    status: stage.status === 'waiting' ? 'waiting' : 'done',
    at: stage.at || null,
    duration_ms: Number(stage.duration_ms) || 0,
    output: {
      changeset_id: stage.changeset_id || null,
      risk_level: stage.risk_level || null,
    },
  };
}

/** Return the six canonical nodes for a run (supports v2 nodes + v1 stages). */
export function buildStageModel(run) {
  const safeRun = run && typeof run === 'object' ? run : {};
  const nodes = Array.isArray(safeRun.nodes) ? safeRun.nodes : [];
  const byId = new Map(nodes.filter((node) => node && node.id).map((node) => [node.id, node]));
  const stages = Array.isArray(safeRun.stages) ? safeRun.stages : [];
  const stageMap = new Map(stages.filter((stage) => stage && stage.stage).map((stage) => [stage.stage, stage]));
  const legacy = {
    intake: stageMap.get('intake_received'),
    decomposer: stageMap.get('decomposed'),
    domain_solver: stageMap.get('handler_proposal'),
    validator: stageMap.get('validator'),
    hitl_gate: stageMap.get('awaiting_approval') || stageMap.get('applied'),
  };
  return NODE_SPECS.map((spec) => {
    let node = byId.get(spec.id);
    if (!node) {
      const fromStage = legacyNode(legacy[spec.id]);
      node = fromStage
        ? { ...spec, ...fromStage, id: spec.id }
        : { id: spec.id, role: spec.role, status: 'skipped', at: null, duration_ms: 0, output: {} };
    }
    return { ...spec, node };
  });
}

export function runStatus(run) {
  const raw = String((run && run.status) || '').toLowerCase();
  if (raw) return raw;
  const gate = buildStageModel(run).find((entry) => entry.id === 'hitl_gate')?.node || {};
  if (gate.status === 'waiting') return 'awaiting_approval';
  const out = gate.output || {};
  if (out.decision === 'rejected') return 'rejected';
  if (out.status === 'AwaitingApproval') return 'awaiting_approval';
  if (out.status === 'Applied' || out.decision === 'auto_applied') return 'applied';
  return 'unknown';
}

export function triggerLabel(run) {
  const trigger = run && run.trigger;
  if (!trigger || typeof trigger !== 'object') return '手动 / 直投';
  const kind = trigger.kind === 'event' ? '事件' : trigger.kind === 'schedule' ? '定时' : '触发器';
  return `${kind} · ${trigger.name || 'unknown'}`;
}

export function sortedRuns(trace, limit = 10) {
  const runs = trace && Array.isArray(trace.runs) ? trace.runs.slice() : [];
  runs.sort((a, b) => String((b && (b.finished_at || b.started_at)) || '').localeCompare(String((a && (a.finished_at || a.started_at)) || '')));
  return Number(limit) > 0 ? runs.slice(0, Number(limit)) : runs;
}

export function diffSummary(diff) {
  const d = diff && typeof diff === 'object' ? diff : {};
  return {
    added: Array.isArray(d.added) ? d.added.length : 0,
    moved: Array.isArray(d.moved) ? d.moved.length : 0,
    removed: Array.isArray(d.removed) ? d.removed.length : 0,
  };
}

export function diffRows(diff) {
  const d = diff && typeof diff === 'object' ? diff : {};
  const rows = [];
  for (const block of d.added || []) {
    if (!block || typeof block !== 'object') continue;
    const title = excerpt(block.task_title || block.title || block.task_id || block.block_id || '', 48);
    rows.push(`<li class="diff-add">＋ ${esc(block.start_time || '?')} → ${esc(block.end_time || '?')} · ${esc(title)}</li>`);
  }
  for (const move of d.moved || []) {
    if (!move || typeof move !== 'object') continue;
    const to = move.to || {};
    rows.push(`<li class="diff-move">↕ ${esc(shortId(move.block_id || ''))} → ${esc(to.start_time || '?')} → ${esc(to.end_time || '?')}</li>`);
  }
  for (const id of d.removed || []) {
    rows.push(`<li class="diff-del">－ ${esc(shortId(String(id)))}</li>`);
  }
  return rows.join('');
}

export function deriveInputSummary(run) {
  const model = buildStageModel(run);
  const intake = model.find((entry) => entry.id === 'intake')?.node || {};
  return intake.input_summary || {};
}

export async function postDecision(payload) {
  const res = await fetch('/api/schedule-loop/decision', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const data = await res.json().catch(() => ({}));
  if (!data.ok) throw new Error(data.error || `决策提交失败（${res.status}）`);
  return data;
}

export async function postEnvelope(payload) {
  const res = await fetch('/api/schedule-loop/envelope', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const data = await res.json().catch(() => ({}));
  if (!data.ok) throw new Error(data.error || `投递失败（${res.status}）`);
  return data;
}
