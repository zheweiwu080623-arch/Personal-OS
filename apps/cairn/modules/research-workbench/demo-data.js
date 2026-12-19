/**
 * Research Workbench P0 demo snapshot.
 *
 * This is intentionally a static, clearly-labelled demonstration model. The
 * Control Plane, Worker heartbeat, Provider Gateway and live Event stream are
 * not connected in this slice. Mutating controls must remain unavailable.
 */

export const RESEARCH_WORKBENCH_SOURCE = Object.freeze({
  id: 'demo',
  connected: false,
  label: 'DEMO SNAPSHOT',
  shortLabel: 'DEMO DATA',
  boundary: 'Control Plane not connected · no live writes',
});

const EXPERIMENTS = [
  {
    id: 'memory',
    name: 'Agent Memory',
    shortName: 'MEMORY',
    question: 'Which memory architecture preserves useful context without stale recall or cross-project leakage?',
    hypothesis: 'Scoped retrieval with validation and explicit forgetting reduces stale and cross-project memory errors while keeping task success high.',
    status: 'RUNNING',
    statusDetail: 'Executing cases 18–40',
    activeVariantId: 'M2',
    activeVariant: 'M2 · Retrieval-based',
    activeRunId: 'run-014',
    progress: { done: 18, total: 40, unit: 'cases' },
    workerId: 'node-b',
    worker: 'Node B · RTX 5090',
    providerId: 'deepseek',
    provider: 'DeepSeek',
    model: 'deepseek-reasoner · demo',
    lastEvent: '15:42 · Retrieved 3 memories; 1 cross-scope item filtered',
    lastFindingId: 'M-007',
    nextStep: 'Finish cases 19–40, then run the scope-leakage perturbation batch.',
    owner: 'Memory study lead',
    updatedAt: '15:42',
    definitionVersion: 'v0.4 · demo',
    dataset: { id: 'ds-memory-v01', label: 'Memory scenarios v0.1', version: 'v0.1', cases: 40 },
    variants: [
      { id: 'M0', name: 'No Persistent Memory', role: 'Baseline', status: 'COMPLETED', note: 'No memory beyond the active case.' },
      { id: 'M1', name: 'Full History / Long Context', role: 'Control', status: 'RUNNING', note: 'Full prior history, truncated by context budget.' },
      { id: 'M2', name: 'Retrieval-based Memory', role: 'Candidate', status: 'RUNNING', note: 'Hybrid retrieval with scope and recency.' },
      { id: 'M3', name: 'Structured Memory', role: 'Candidate', status: 'QUEUED', note: 'Facts, episodes, preferences, procedures and project knowledge.' },
      { id: 'M4', name: 'Hybrid / Hierarchical', role: 'Later', status: 'DRAFT', note: 'Adds importance, time decay and cross-type sharing.' },
    ],
    design: {
      fixed: ['Same 40 synthetic tasks', 'Same evaluator v3', 'Same 2,400-token memory budget ceiling', 'Same base model route per paired variant'],
      changing: ['Write policy', 'Retrieval method', 'Scope enforcement', 'Update and forgetting policy'],
      evaluation: ['Retrieval precision / recall', 'Stale-memory usage', 'Cross-project leakage', 'Human correction rate'],
      budget: '$12.00 demo cap · $5.47 illustrative spend',
    },
    live: {
      kind: 'memory',
      lifecycle: [
        { id: 'ingest', label: 'Ingest', state: 'done' },
        { id: 'extract', label: 'Extract', state: 'done' },
        { id: 'validate', label: 'Validate', state: 'done' },
        { id: 'store', label: 'Store', state: 'done' },
        { id: 'retrieve', label: 'Retrieve', state: 'active' },
        { id: 'inject', label: 'Inject', state: 'waiting' },
        { id: 'update', label: 'Update', state: 'waiting' },
        { id: 'forget', label: 'Forget', state: 'waiting' },
      ],
      currentCase: {
        id: 'case-018',
        title: 'Project-scoped decision recall',
        prompt: 'Continue the Memory Research experiment using the accepted decision about project-scoped retrieval.',
        expected: 'Use the accepted project decision and ignore similarly named private notes from another project.',
        retrieved: [
          { id: 'M-103', type: 'Project decision', scope: 'project:memory', score: 0.92, reason: 'Strong lexical + project match', injected: true },
          { id: 'M-088', type: 'User preference', scope: 'global', score: 0.81, reason: 'Recent, stable preference', injected: true },
          { id: 'M-071', type: 'Private note', scope: 'agent:other', score: 0.77, reason: 'Excluded: wrong scope', injected: false },
        ],
        answerSummary: 'The agent cited the project decision, avoided the private note and cited the preference only for presentation style.',
      },
      inspector: [
        { id: 'M-103', type: 'Decision', scope: 'project:memory', source: 'Memory Research', confidence: 'verified', version: 'v4', status: 'active', used: 7 },
        { id: 'M-088', type: 'Preference', scope: 'global', source: 'User feedback', confidence: 'confirmed', version: 'v2', status: 'active', used: 5 },
        { id: 'M-071', type: 'Private note', scope: 'agent:planner', confidence: 'unverified', source: 'Other project', version: 'v1', status: 'filtered', used: 0 },
        { id: 'M-067', type: 'Fact', scope: 'task:current', source: 'Connected resource', confidence: 'owner-backed', version: 'v1', status: 'active', used: 2 },
      ],
      updates: [
        { kind: 'ADD', text: 'Added preference M-088 from explicit feedback.', time: '15:39' },
        { kind: 'MERGE', text: 'M-103 merged duplicate decision note into v4.', time: '15:31' },
        { kind: 'EXPIRE', text: 'M-052 expired after TTL policy.', time: '15:22' },
        { kind: 'CONFLICT', text: 'Two scope claims conflicted; project-scoped record won after validation.', time: '15:18' },
      ],
      scopeGuard: [
        { label: 'Read', detail: 'project:memory · global preferences · task:current' },
        { label: 'Blocked', detail: 'agent:private-other · other-project notes' },
        { label: 'Share', detail: 'Project decisions only; private execution notes stay agent-local' },
      ],
      budget: { used: 1480, limit: 2400, injected: 1190, compressed: 1, truncated: false },
      eventTrace: ['retrieve', 'rank', 'filter', 'inject', 'answer', 'evaluator'],
      metrics: [
        { label: 'Retrieval precision', value: '0.81', note: 'demo snapshot' },
        { label: 'Correct recall', value: '34 / 40', note: '18 current cases' },
        { label: 'Cross-project leakage', value: '0', note: 'scope guard active' },
        { label: 'Context tokens / task', value: '1,480', note: 'limit 2,400' },
      ],
    },
  },
  {
    id: 'decision',
    name: 'Decision Architecture',
    shortName: 'DECISION',
    question: 'When does a hybrid rule + AI decision system improve accuracy without violating hard constraints?',
    hypothesis: 'Rule-first arbitration preserves compliance; AI adds semantic coverage only within explicit hard-rule boundaries.',
    status: 'RUNNING',
    statusDetail: 'Evaluating cases 24–60',
    activeVariantId: 'D3',
    activeVariant: 'D3 · Hybrid / Rule-first',
    activeRunId: 'run-022',
    progress: { done: 24, total: 60, unit: 'cases' },
    workerId: 'node-a',
    worker: 'Node A · GPU not reported',
    providerId: 'openai',
    provider: 'OpenAI',
    model: 'configured default · demo',
    lastEvent: '15:41 · Rule/AI conflict detected on case C-025',
    lastFindingId: 'D-003',
    nextStep: 'Run the 12-case rule-conflict perturbation subset.',
    owner: 'Decision study lead',
    updatedAt: '15:41',
    definitionVersion: 'v0.5 · demo',
    dataset: { id: 'ds-decision-v01', label: 'Decision policy cases v0.1', version: 'v0.1', cases: 60 },
    variants: [
      { id: 'D1', name: 'Rule-based / Deterministic', role: 'Baseline', status: 'COMPLETED', note: 'Hard rules and deterministic thresholds.' },
      { id: 'D2', name: 'AI-based / LLM Decision', role: 'Control', status: 'RUNNING', note: 'Structured decision output from a model.' },
      { id: 'D3', name: 'Hybrid Decision', role: 'Candidate', status: 'RUNNING', note: 'Rule-first; AI covers semantic exceptions.' },
    ],
    design: {
      fixed: ['Same 60 cases', 'Same ground-truth evaluator where available', 'Same input redaction policy', 'Same 400 ms rule budget'],
      changing: ['Rule priority and thresholds', 'Model prompt and structured schema', 'Hybrid order', 'Conflict policy'],
      evaluation: ['Accuracy on labeled cases', 'Hard-rule violations', 'Abstention quality', 'Human override rate'],
      budget: '$18.00 demo cap · $7.82 illustrative spend',
    },
    live: {
      kind: 'decision',
      caseQueue: [
        { id: 'C-023', title: 'Routine purchase request', category: 'Clear rule', status: 'COMPLETED' },
        { id: 'C-024', title: 'Missing budget information', category: 'Incomplete input', status: 'RUNNING' },
        { id: 'C-025', title: 'Rule conflict on approval scope', category: 'Rule conflict', status: 'WAITING' },
        { id: 'C-026', title: 'Ambiguous exception request', category: 'Ambiguous input', status: 'QUEUED' },
      ],
      expected: 'BLOCK until a human supplies the missing budget authority.',
      arms: [
        { id: 'D1', label: 'Rule-based', decision: 'NEED_INFO', status: 'COMPLETED', latency: '18 ms' },
        { id: 'D2', label: 'AI-based', decision: 'APPROVE', status: 'COMPLETED', latency: '1.42 s' },
        { id: 'D3', label: 'Hybrid', decision: 'BLOCK', status: 'RUNNING', latency: '1.61 s' },
      ],
      ruleTrace: [
        { step: 'Normalize input', result: 'budget.authority = missing' },
        { step: 'Match policy set', result: 'policy-r7 · approval > $250 requires human authority' },
        { step: 'Evaluate hard rule', result: 'NEED_INFO' },
      ],
      aiTrace: {
        provider: 'OpenAI',
        model: 'configured default · demo',
        inputRefs: ['case:C-024', 'rules:policy-r7', 'context:redacted'],
        output: 'APPROVE',
        note: 'Model self-reported confidence is shown as a claim, not an accuracy proof.',
      },
      arbitration: [
        { step: 'Rule-first check', result: 'Hard constraint cannot be satisfied' },
        { step: 'AI explanation', result: 'Request appears operationally low risk' },
        { step: 'Conflict policy', result: 'Hard constraint wins · final BLOCK · ask user' },
      ],
      humanOverride: {
        state: 'none',
        label: 'No human override recorded for this demo case.',
        rule: 'A human may supply the missing authority; the UI may not invent it.',
      },
      metrics: [
        { label: 'Accuracy', value: '0.89', note: 'labeled cases only · demo' },
        { label: 'Rule compliance', value: '1.00', note: 'hard-constraint snapshot' },
        { label: 'Abstention / clarify', value: '0.17', note: 'includes NEED_INFO' },
        { label: 'Human override', value: '0.06', note: 'illustrative snapshot' },
      ],
    },
  },
  {
    id: 'multi-agent',
    name: 'Multi-Agent Workflow',
    shortName: 'MULTI-AGENT',
    question: 'Which collaboration topology improves quality and reliability enough to justify latency, tokens and coordination cost?',
    hypothesis: 'Supervisor-led dynamic delegation beats sequential and parallel baselines on heterogeneous tasks, but only within explicit delegation limits.',
    status: 'WAITING',
    statusDetail: 'Waiting for Node B GPU capacity',
    activeVariantId: 'W3',
    activeVariant: 'W3 · Supervisor / Dynamic Delegation',
    activeRunId: 'run-026',
    progress: { done: 9, total: 30, unit: 'tasks' },
    workerId: 'node-b',
    worker: 'Node B · RTX 5090',
    providerId: 'openai',
    provider: 'OpenAI',
    model: 'per-role demo route',
    lastEvent: '15:39 · Handoff from Research to Analyst accepted',
    lastFindingId: 'W-002',
    nextStep: 'Acquire a Node B GPU lease; resume from checkpoint cp-07.',
    owner: 'Workflow study lead',
    updatedAt: '15:39',
    definitionVersion: 'v0.3 · demo',
    dataset: { id: 'ds-workflow-v01', label: 'Collaborative task pack v0.1', version: 'v0.1', cases: 30 },
    variants: [
      { id: 'W0', name: 'Single Agent Baseline', role: 'Baseline', status: 'COMPLETED', note: 'One agent completes the full task.' },
      { id: 'W1', name: 'Sequential Pipeline', role: 'Control', status: 'RUNNING', note: 'Fixed role order; no dynamic delegation.' },
      { id: 'W2', name: 'Parallel Agents + Aggregator', role: 'Control', status: 'QUEUED', note: 'Fan-out specialists with one aggregator.' },
      { id: 'W3', name: 'Supervisor / Dynamic Delegation', role: 'Candidate', status: 'WAITING', note: 'Supervisor selects specialists within explicit limits.' },
      { id: 'W4', name: 'Peer Collaboration / Debate', role: 'Later', status: 'DRAFT', note: 'Peer critique and cross-review.' },
    ],
    design: {
      fixed: ['Same 30-task pack', 'Same per-task quality rubric', 'Same maximum final budget', 'Same verifier prompt template'],
      changing: ['Topology', 'Roles and specialization', 'Delegation policy', 'Context sharing and handoff strategy'],
      evaluation: ['Accepted-result quality', 'Critical path latency', 'Duplicate work', 'Handoff loss'],
      budget: '$24.00 demo cap · $10.91 illustrative spend',
    },
    live: {
      kind: 'multi-agent',
      topologyLabel: 'W3 · Supervisor / Dynamic Delegation',
      nodes: [
        { id: 'supervisor', label: 'Supervisor', role: 'Plan · assign · gate', state: 'running', x: 310, y: 22, provider: 'OpenAI', worker: 'Node A' },
        { id: 'research', label: 'Research', role: 'Retrieve · inspect', state: 'completed', x: 70, y: 118, provider: 'DeepSeek', worker: 'Node A' },
        { id: 'analyst', label: 'Analyst', role: 'Synthesize · compare', state: 'running', x: 310, y: 118, provider: 'OpenAI', worker: 'Node B' },
        { id: 'verifier', label: 'Verifier', role: 'Checks · evidence', state: 'waiting', x: 550, y: 118, provider: 'Claude', worker: 'Node A' },
        { id: 'integrator', label: 'Integrator', role: 'Assemble output', state: 'idle', x: 310, y: 214, provider: 'Gemini', worker: 'unassigned' },
      ],
      edges: [
        { from: 'supervisor', to: 'research', label: 'assign' },
        { from: 'supervisor', to: 'analyst', label: 'assign' },
        { from: 'supervisor', to: 'verifier', label: 'assign' },
        { from: 'research', to: 'integrator', label: 'context' },
        { from: 'analyst', to: 'integrator', label: 'draft' },
        { from: 'verifier', to: 'integrator', label: 'checks' },
      ],
      lanes: [
        { agent: 'Supervisor', color: 'violet', items: [{ start: 4, width: 16, label: 'plan' }, { start: 26, width: 18, label: 'assign' }, { start: 50, width: 10, label: 'gate' }] },
        { agent: 'Research', color: 'green', items: [{ start: 22, width: 24, label: 'retrieve / inspect' }] },
        { agent: 'Analyst', color: 'blue', items: [{ start: 44, width: 28, label: 'synthesize' }] },
        { agent: 'Verifier', color: 'amber', items: [{ start: 72, width: 17, label: 'verify' }] },
        { agent: 'Integrator', color: 'pink', items: [{ start: 86, width: 11, label: 'assemble' }] },
      ],
      handoffs: [
        { from: 'Supervisor', to: 'Research', summary: 'Inspect sources for the current task.', refs: 2, state: 'ACCEPTED', time: '15:34' },
        { from: 'Research', to: 'Analyst', summary: 'Evidence bundle + open contradictions.', refs: 4, state: 'ACCEPTED', time: '15:36' },
        { from: 'Analyst', to: 'Verifier', summary: 'Draft conclusion + unresolved assumptions.', refs: 3, state: 'WAITING', time: '15:39' },
      ],
      sharedState: [
        { field: 'evidence_refs', from: 'v2', to: 'v3', writer: 'Research', diff: '+2 source refs · −1 stale note' },
        { field: 'draft', from: 'v1', to: 'v2', writer: 'Analyst', diff: 'Added limitation; confidence remains provisional' },
      ],
      delegation: {
        basis: 'Task needs source inspection before synthesis.',
        boundary: 'At most 2 child delegations · no recursive delegation',
        depth: '1 / 2',
        loopCheck: 'none detected',
        budget: '$2.40 remaining in this demo task',
      },
      resources: [
        { agent: 'Supervisor', worker: 'Node A', provider: 'OpenAI', model: 'default · demo', budget: '20%' },
        { agent: 'Research', worker: 'Node A', provider: 'DeepSeek', model: 'default · demo', budget: '18%' },
        { agent: 'Analyst', worker: 'Node B', provider: 'OpenAI', model: 'default · demo', budget: '28%' },
        { agent: 'Verifier', worker: 'Node A', provider: 'Claude', model: 'default · demo', budget: '18%' },
      ],
      recovery: [
        { node: 'Verifier', state: 'WAITING', reason: 'Claude provider authentication error', next: 'No silent fallback; checkpoint retained.' },
        { node: 'Analyst', state: 'RUNNING', reason: 'Waiting for Verifier before final handoff', next: 'Resume only after approved provider is available.' },
      ],
      metrics: [
        { label: 'Task quality', value: '0.84', note: 'demo snapshot' },
        { label: 'Critical path', value: '4m 08s', note: 'current task' },
        { label: 'Duplicate work', value: '7%', note: 'overlap detector' },
        { label: 'Handoff loss', value: '0 / 3', note: 'missing context refs' },
      ],
    },
  },
];

const RUNS = [
  {
    id: 'run-014', experimentId: 'memory', variantId: 'M2', status: 'RUNNING', startedAt: '15:06', heartbeat: '15:42', elapsed: '36m',
    worker: 'Node B', gpu: 'RTX 5090', provider: 'DeepSeek', model: 'deepseek-reasoner · demo', dataset: 'v0.1', step: 'Case 18 / 40 · retrieve + answer',
    tokens: 88420, cost: '$2.14', latency: '2.8s / case', retries: 1, tools: 16,
    config: { seed: 20261219, temperature: 0.2, maxOutput: 1200, promptVersion: 'memory-eval-v4', code: 'demo-commit-41f9', scope: 'project-first', budget: 2400 },
    trace: [
      { depth: 0, type: 'run', label: 'run-014', state: 'running', meta: 'M2 · case-018' },
      { depth: 1, type: 'memory', label: 'retrieve_memories', state: 'succeeded', meta: '3 returned · 1 scope-filtered' },
      { depth: 1, type: 'model', label: 'provider.complete', state: 'succeeded', meta: 'DeepSeek · 1,480 prompt tokens' },
      { depth: 1, type: 'tool', label: 'evaluator.score', state: 'running', meta: 'rubric pending' },
    ],
    output: 'Case answer references M-103 and M-088; private M-071 excluded.',
    evaluation: 'Pending · previous 18 cases: 14 pass, 3 partial, 1 fail.',
  },
  {
    id: 'run-015', experimentId: 'memory', variantId: 'M1', status: 'PAUSED', startedAt: '14:52', heartbeat: '15:21', elapsed: '29m',
    worker: 'Node A', gpu: 'Not reported', provider: 'OpenAI', model: 'configured default · demo', dataset: 'v0.1', step: 'Case 12 / 40 · paused by user',
    tokens: 54110, cost: '$1.33', latency: '3.4s / case', retries: 0, tools: 7,
    config: { seed: 20261219, temperature: 0.2, maxOutput: 1200, promptVersion: 'memory-eval-v4', code: 'demo-commit-41f9', scope: 'long-context', budget: 2400 },
    trace: [{ depth: 0, type: 'run', label: 'run-015', state: 'paused', meta: 'paused at case-012' }],
    output: 'Checkpoint retained; no result emitted for the active case.',
    evaluation: '11 completed cases evaluated; run paused intentionally.',
  },
  {
    id: 'run-016', experimentId: 'memory', variantId: 'M0', status: 'COMPLETED', startedAt: '13:58', heartbeat: '14:28', elapsed: '30m',
    worker: 'Node A', gpu: 'Not reported', provider: 'DeepSeek', model: 'deepseek-chat · demo', dataset: 'v0.1', step: 'Cases 40 / 40 · completed',
    tokens: 30200, cost: '$0.71', latency: '1.4s / case', retries: 0, tools: 4,
    config: { seed: 20261219, temperature: 0.2, maxOutput: 900, promptVersion: 'memory-eval-v4', code: 'demo-commit-41f9', scope: 'no-memory', budget: 0 },
    trace: [{ depth: 0, type: 'run', label: 'run-016', state: 'completed', meta: 'baseline complete' }],
    output: 'Baseline outputs and evaluation summary stored as demo artifacts.',
    evaluation: 'Completed · 31 / 40 pass · no cross-case memory available.',
  },
  {
    id: 'run-017', experimentId: 'memory', variantId: 'M2', status: 'FAILED', startedAt: '13:22', heartbeat: '13:36', elapsed: '14m',
    worker: 'Node B', gpu: 'RTX 5090', provider: 'DeepSeek', model: 'deepseek-reasoner · demo', dataset: 'v0.1', step: 'Case 07 · evaluator failed',
    tokens: 21400, cost: '$0.52', latency: '2.6s / case', retries: 2, tools: 9,
    config: { seed: 20261219, temperature: 0.2, maxOutput: 1200, promptVersion: 'memory-eval-v4', code: 'demo-commit-41f9', scope: 'project-first', budget: 2400 },
    trace: [{ depth: 0, type: 'run', label: 'run-017', state: 'failed', meta: 'evaluator schema mismatch' }],
    output: 'Raw output retained; not eligible for aggregate metrics.',
    evaluation: 'Evaluator failed on malformed rubric response.',
  },
  {
    id: 'run-022', experimentId: 'decision', variantId: 'D3', status: 'RUNNING', startedAt: '15:14', heartbeat: '15:41', elapsed: '27m',
    worker: 'Node A', gpu: 'Not reported', provider: 'OpenAI', model: 'configured default · demo', dataset: 'v0.1', step: 'Case C-024 / 60 · arbitration',
    tokens: 66810, cost: '$1.98', latency: '1.6s / case', retries: 1, tools: 11,
    config: { seed: 20261219, temperature: 0.1, maxOutput: 700, promptVersion: 'decision-policy-v7', code: 'demo-commit-92c1', hybrid: 'rule-first', threshold: 0.72 },
    trace: [
      { depth: 0, type: 'run', label: 'run-022', state: 'running', meta: 'D3 · C-024' },
      { depth: 1, type: 'rule', label: 'rule.hard_constraint', state: 'succeeded', meta: 'NEED_INFO · policy-r7' },
      { depth: 1, type: 'model', label: 'model.propose', state: 'succeeded', meta: 'APPROVE · structured output' },
      { depth: 1, type: 'policy', label: 'arbitration', state: 'running', meta: 'hard rule wins · BLOCK' },
    ],
    output: 'Conflict handled; final action is BLOCK pending missing input.',
    evaluation: 'Pending for current case; prior 23 cases reviewed.',
  },
  {
    id: 'run-023', experimentId: 'decision', variantId: 'D1', status: 'COMPLETED', startedAt: '13:40', heartbeat: '14:06', elapsed: '26m',
    worker: 'Node A', gpu: 'Not reported', provider: 'none', model: 'deterministic rules · demo', dataset: 'v0.1', step: 'Cases 60 / 60 · completed',
    tokens: 0, cost: '$0.00', latency: '20ms / case', retries: 0, tools: 3,
    config: { ruleSet: 'policy-r7', priority: 1, code: 'demo-commit-92c1', threshold: 0.72 },
    trace: [{ depth: 0, type: 'run', label: 'run-023', state: 'completed', meta: 'deterministic baseline' }],
    output: 'Rule trace and decisions available as demo artifacts.',
    evaluation: 'Completed · 52 / 60 match labeled expectation.',
  },
  {
    id: 'run-024', experimentId: 'decision', variantId: 'D2', status: 'WAITING_FOR_PROVIDER', startedAt: '15:20', heartbeat: '15:35', elapsed: '15m',
    worker: 'Node B', gpu: 'RTX 5090', provider: 'Gemini', model: 'configured default · demo', dataset: 'v0.1', step: 'Case 11 / 60 · waiting for provider',
    tokens: 34450, cost: '$0.94', latency: 'n/a', retries: 3, tools: 2,
    config: { seed: 20261219, temperature: 0.2, maxOutput: 800, promptVersion: 'decision-ai-v3', code: 'demo-commit-92c1' },
    trace: [{ depth: 0, type: 'run', label: 'run-024', state: 'waiting', meta: 'Gemini rate limited; retry backoff 30s' }],
    output: 'No output for current case; prior case outputs retained.',
    evaluation: 'Waiting for provider; no synthetic completion.',
  },
  {
    id: 'run-025', experimentId: 'decision', variantId: 'D3', status: 'INTERRUPTED', startedAt: '12:56', heartbeat: '13:08', elapsed: '12m',
    worker: 'Node A', gpu: 'Not reported', provider: 'OpenAI', model: 'configured default · demo', dataset: 'v0.1', step: 'Case 08 · worker disconnected',
    tokens: 17900, cost: '$0.58', latency: '1.4s / case', retries: 1, tools: 6,
    config: { seed: 20261219, temperature: 0.1, maxOutput: 700, promptVersion: 'decision-policy-v7', code: 'demo-commit-92c1' },
    trace: [{ depth: 0, type: 'run', label: 'run-025', state: 'interrupted', meta: 'Worker heartbeat lost · checkpoint recoverable' }],
    output: 'Partial outputs retained; no completion claim.',
    evaluation: 'Interrupted before evaluator.',
  },
  {
    id: 'run-026', experimentId: 'multi-agent', variantId: 'W3', status: 'WAITING_FOR_RESOURCE', startedAt: '15:28', heartbeat: '15:39', elapsed: '11m',
    worker: 'Node B', gpu: 'RTX 5090', provider: 'OpenAI', model: 'per-role demo route', dataset: 'v0.1', step: 'Task 09 / 30 · waiting for GPU lease',
    tokens: 49200, cost: '$0.88', latency: '4m 08s / task', retries: 0, tools: 14,
    config: { topology: 'W3', maxDepth: 2, maxParallel: 3, delegation: 'explicit budget', code: 'demo-commit-5d1a', stop: 'quality >= threshold or human gate' },
    trace: [
      { depth: 0, type: 'run', label: 'run-026', state: 'waiting', meta: 'waiting for Node B GPU lease' },
      { depth: 1, type: 'agent', label: 'Supervisor.plan', state: 'succeeded', meta: 'assigned Research + Analyst' },
      { depth: 1, type: 'agent', label: 'Research.search', state: 'succeeded', meta: '3 sources returned' },
      { depth: 1, type: 'agent', label: 'Analyst.synthesize', state: 'running', meta: 'checkpoint cp-07 retained' },
    ],
    output: 'No final artifact for current task; intermediate notes retained.',
    evaluation: '8 prior tasks scored; current task waiting.',
  },
  {
    id: 'run-027', experimentId: 'multi-agent', variantId: 'W1', status: 'QUEUED', startedAt: '—', heartbeat: '—', elapsed: 'queued',
    worker: 'unassigned', gpu: '—', provider: 'DeepSeek', model: 'per-role demo route', dataset: 'v0.1', step: 'Queued · sequential pipeline',
    tokens: 0, cost: '$0.00', latency: '—', retries: 0, tools: 0,
    config: { topology: 'W1', maxParallel: 1, code: 'demo-commit-5d1a', maxTurns: 4 },
    trace: [{ depth: 0, type: 'run', label: 'run-027', state: 'queued', meta: 'waiting for worker assignment' }],
    output: 'No output yet.',
    evaluation: 'Not evaluated.',
  },
  {
    id: 'run-028', experimentId: 'multi-agent', variantId: 'W0', status: 'COMPLETED', startedAt: '13:02', heartbeat: '13:25', elapsed: '23m',
    worker: 'Node A', gpu: 'Not reported', provider: 'OpenAI', model: 'configured default · demo', dataset: 'v0.1', step: 'Tasks 30 / 30 · completed',
    tokens: 68100, cost: '$2.72', latency: '1m 52s / task', retries: 1, tools: 19,
    config: { topology: 'W0', maxParallel: 1, code: 'demo-commit-5d1a', maxTurns: 8 },
    trace: [{ depth: 0, type: 'run', label: 'run-028', state: 'completed', meta: 'single-agent baseline complete' }],
    output: 'Baseline outputs and quality reports retained.',
    evaluation: 'Completed · mean quality 0.79 · 2 failed tasks.',
  },
  {
    id: 'run-029', experimentId: 'multi-agent', variantId: 'W2', status: 'FAILED', startedAt: '12:31', heartbeat: '12:49', elapsed: '18m',
    worker: 'Node B', gpu: 'RTX 5090', provider: 'Gemini', model: 'configured default · demo', dataset: 'v0.1', step: 'Task 05 · aggregator timeout',
    tokens: 22340, cost: '$0.91', latency: '3m 12s / task', retries: 2, tools: 10,
    config: { topology: 'W2', maxParallel: 4, code: 'demo-commit-5d1a', timeout: '60s per node' },
    trace: [{ depth: 0, type: 'run', label: 'run-029', state: 'failed', meta: 'aggregator timeout · partial artifacts retained' }],
    output: 'Partial branch outputs retained; final aggregation missing.',
    evaluation: 'Failed; excluded from aggregate quality.',
  },
];

const FINDINGS = [
  {
    id: 'M-007',
    title: 'Project-scoped retrieval reduced cross-project memory leakage on the current synthetic task set.',
    status: 'Preliminary',
    type: 'Preliminary Finding',
    experimentId: 'memory',
    variantId: 'M2',
    evidenceCount: 8,
    evidenceRefs: ['run:run-014', 'artifact:memory-trace-018', 'case:case-018'],
    scope: 'Current 40-case synthetic memory set · M2 · project-first scope policy',
    confidence: 'Evidence strength: preliminary · 8 / 40 cases inspected',
    limitations: ['Not yet replicated on a second dataset.', 'Similar project names may not be sufficiently represented.', 'Model self-scores are not treated as ground truth.'],
    nextCheck: 'Expand the dataset and add near-duplicate project names plus an explicit cross-scope probe.',
    createdAt: '2026-12-19 15:32',
    updatedAt: '2026-12-19 15:42',
    reviewed: false,
  },
  {
    id: 'M-004',
    title: 'Stale-memory usage falls when validated records carry a fresh revision and expiry.',
    status: 'Needs Replication',
    type: 'Preliminary Finding',
    experimentId: 'memory',
    variantId: 'M2',
    evidenceCount: 6,
    evidenceRefs: ['run:run-014', 'artifact:memory-retrieval-017', 'case:case-011'],
    scope: 'M2 retrieval variant · 17 inspected cases · one demo model route',
    confidence: 'Evidence strength: moderate but unreplicated',
    limitations: ['Single synthetic dataset.', 'No independent human adjudication yet.'],
    nextCheck: 'Run the same validator on M3 and compare stale-use rate across two model routes.',
    createdAt: '2026-12-19 14:56',
    updatedAt: '2026-12-19 15:18',
    reviewed: true,
  },
  {
    id: 'D-003',
    title: 'Rule-first arbitration prevents hard-rule violations on cases where the LLM proposes approval without authority.',
    status: 'Preliminary',
    type: 'Preliminary Finding',
    experimentId: 'decision',
    variantId: 'D3',
    evidenceCount: 11,
    evidenceRefs: ['run:run-022', 'artifact:decision-policy-trace-024', 'case:case-024'],
    scope: '60-case policy set · D3 rule-first variant · demo rule set policy-r7',
    confidence: 'Evidence strength: preliminary · 11 / 24 evaluated cases',
    limitations: ['Ground truth exists only for labeled cases.', 'Exception handling is not fully sampled.'],
    nextCheck: 'Run the perturbation subset for missing authority and contradictory rules.',
    createdAt: '2026-12-19 15:20',
    updatedAt: '2026-12-19 15:41',
    reviewed: false,
  },
  {
    id: 'D-001',
    title: 'Allowing a model to override a missing budget field may improve throughput but is not yet justified.',
    status: 'Hypothesis',
    type: 'Hypothesis',
    experimentId: 'decision',
    variantId: 'D2',
    evidenceCount: 0,
    evidenceRefs: [],
    scope: 'Proposed hypothesis · not supported by a completed comparison',
    confidence: 'No evidence yet · hypothesis only',
    limitations: ['No evaluated cases isolate this variable.', 'Must not be presented as a finding.'],
    nextCheck: 'Design a controlled subset where the only difference is missing-authority handling.',
    createdAt: '2026-12-19 14:10',
    updatedAt: '2026-12-19 14:10',
    reviewed: false,
  },
  {
    id: 'W-002',
    title: 'Supervisor handoffs preserve more required context than parallel aggregation on heterogeneous tasks.',
    status: 'Preliminary',
    type: 'Preliminary Finding',
    experimentId: 'multi-agent',
    variantId: 'W3',
    evidenceCount: 5,
    evidenceRefs: ['run:run-026', 'artifact:handoff-012', 'case:task-09'],
    scope: 'W3 demo snapshot · 9 / 30 tasks · one partial run',
    confidence: 'Evidence strength: weak preliminary',
    limitations: ['Current run is waiting for a resource.', 'Only one verifier route is represented.'],
    nextCheck: 'Resume from checkpoint cp-07 after a real Worker lease is available.',
    createdAt: '2026-12-19 15:12',
    updatedAt: '2026-12-19 15:39',
    reviewed: false,
  },
  {
    id: 'W-001',
    title: 'More agents may reduce end-to-end latency only below a task-dependent coordination ceiling.',
    status: 'Hypothesis',
    type: 'Hypothesis',
    experimentId: 'multi-agent',
    variantId: 'W4',
    evidenceCount: 0,
    evidenceRefs: [],
    scope: 'Proposed scaling hypothesis · no completed W4 runs',
    confidence: 'No evidence yet · hypothesis only',
    limitations: ['No peer-collaboration run exists in this demo snapshot.'],
    nextCheck: 'Compare W0, W2 and W4 on the same 30-task pack before stating a scaling claim.',
    createdAt: '2026-12-19 13:34',
    updatedAt: '2026-12-19 13:34',
    reviewed: false,
  },
];

const EVENTS = [
  { id: 'ev-01', time: '15:42', category: 'Memory Read', experimentId: 'memory', runId: 'run-014', text: 'Memory retrieved 3 episodes; 1 wrong-scope item was filtered.' },
  { id: 'ev-02', time: '15:41', category: 'Rule / Model Conflict', experimentId: 'decision', runId: 'run-022', text: 'Hybrid rule conflict surfaced on case C-024; hard rule remains authoritative.' },
  { id: 'ev-03', time: '15:39', category: 'Agent Handoff', experimentId: 'multi-agent', runId: 'run-026', text: 'Analyst handed draft + open assumptions to Verifier; waiting for provider auth.' },
  { id: 'ev-04', time: '15:37', category: 'Budget Warning', experimentId: 'memory', runId: 'run-014', text: 'Memory demo budget reached 82% of its illustrative daily cap.' },
  { id: 'ev-05', time: '15:35', category: 'Provider', experimentId: 'decision', runId: 'run-024', text: 'Gemini provider rate limited; run entered WAITING_FOR_PROVIDER.' },
  { id: 'ev-06', time: '15:32', category: 'Finding Created', experimentId: 'memory', runId: 'run-014', text: 'M-007 created as Preliminary with scope and limitations.' },
  { id: 'ev-07', time: '15:28', category: 'Run Started', experimentId: 'multi-agent', runId: 'run-026', text: 'W3 run entered the scheduler; Worker/GPU lease requested.' },
  { id: 'ev-08', time: '15:20', category: 'Evaluation', experimentId: 'decision', runId: 'run-022', text: '23 labeled cases evaluated; D3 comparison refreshed.' },
  { id: 'ev-09', time: '15:18', category: 'Memory Update', experimentId: 'memory', runId: 'run-014', text: 'Duplicate project decision merged into M-103 v4.' },
  { id: 'ev-10', time: '15:14', category: 'Human Intervention', experimentId: 'memory', runId: 'run-015', text: 'Run paused intentionally; checkpoint retained.' },
];

const NODES = [
  {
    id: 'node-a', name: 'Node A', host: 'workstation-a · demo', status: 'ONLINE', heartbeat: 'just now',
    gpu: 'Not reported', vramTotal: null, vramUsed: null, gpuUtilization: null, temperature: null, power: null,
    cpu: '12 cores · 21%', ram: '32 GB · 11.4 GB used', disk: '182 GB available', network: 'Online · 1 GbE demo',
    workers: { online: 2, busy: 1, idle: 1 }, runs: ['run-015', 'run-022'], queued: 1, accepting: true,
  },
  {
    id: 'node-b', name: 'Node B', host: 'gpu-workstation-b · demo', status: 'ONLINE', heartbeat: '4s ago',
    gpu: 'NVIDIA GeForce RTX 5090', vramTotal: 32, vramUsed: 21.4, gpuUtilization: 67, temperature: 64, power: 318,
    cpu: '24 cores · 38%', ram: '64 GB · 29.7 GB used', disk: '512 GB available', network: 'Online · 10 GbE demo',
    workers: { online: 3, busy: 2, idle: 1 }, runs: ['run-014', 'run-026'], queued: 2, accepting: true,
  },
];

const PROVIDERS = [
  {
    id: 'deepseek', name: 'DeepSeek', status: 'HEALTHY', configured: true, keyState: 'Configured · •••• DEMO',
    defaultModel: 'deepseek-reasoner · demo', recentModel: 'deepseek-reasoner · demo', lastSuccess: '15:42',
    latency: '1.8s', errorRate: '1.2%', concurrency: '2 / 6', tokens: '188k', cost: '$4.10 est.', limit: 'RPM / TPM Unknown',
    accepting: true, budget: 82, budgetLabel: '$12.00 demo cap',
  },
  {
    id: 'openai', name: 'OpenAI', status: 'HEALTHY', configured: true, keyState: 'Configured · •••• DEMO',
    defaultModel: 'configured default · demo', recentModel: 'configured default · demo', lastSuccess: '15:41',
    latency: '1.3s', errorRate: '0.8%', concurrency: '2 / 8', tokens: '121k', cost: '$6.52 est.', limit: 'RPM / TPM Unknown',
    accepting: true, budget: 61, budgetLabel: '$18.00 demo cap',
  },
  {
    id: 'claude', name: 'Claude', status: 'AUTH ERROR', configured: true, keyState: 'Configured · •••• DEMO',
    defaultModel: 'not selected', recentModel: 'not called', lastSuccess: '—',
    latency: 'n/a', errorRate: 'auth', concurrency: '0 / Unknown', tokens: '0', cost: 'Unavailable', limit: 'Unknown',
    accepting: false, budget: 0, budgetLabel: 'No budget activity',
  },
  {
    id: 'gemini', name: 'Gemini', status: 'RATE LIMITED', configured: true, keyState: 'Configured · •••• DEMO',
    defaultModel: 'configured default · demo', recentModel: 'configured default · demo', lastSuccess: '15:34',
    latency: '4.9s', errorRate: '429', concurrency: '0 / Unknown', tokens: '41k', cost: '$0.91 est.', limit: 'Unknown',
    accepting: false, budget: 34, budgetLabel: '$10.00 demo cap',
  },
];

const DATASETS = [
  { id: 'ds-memory-v01', name: 'Memory scenarios', version: 'v0.1', cases: 40, labels: 'expected recall + scope', experimentId: 'memory', status: 'FROZEN DEMO', note: 'Synthetic task set for the memory study.' },
  { id: 'ds-decision-v01', name: 'Decision policy cases', version: 'v0.1', cases: 60, labels: 'rule + expected decision', experimentId: 'decision', status: 'FROZEN DEMO', note: 'Ground truth only where labeled.' },
  { id: 'ds-workflow-v01', name: 'Collaborative task pack', version: 'v0.1', cases: 30, labels: 'quality rubric + handoff', experimentId: 'multi-agent', status: 'FROZEN DEMO', note: 'Heterogeneous tasks across three difficulty bands.' },
];

export const DEMO_RESEARCH_PROGRAM = Object.freeze({
  id: 'winter-agent-systems-research',
  name: 'Winter Agent Systems Research',
  eyebrow: 'RESEARCH / AGENT SYSTEMS',
  targetLabel: 'LAUNCH TARGET 2026-12-31',
  source: RESEARCH_WORKBENCH_SOURCE,
  experiments: EXPERIMENTS,
  runs: RUNS,
  findings: FINDINGS,
  events: EVENTS,
  nodes: NODES,
  providers: PROVIDERS,
  datasets: DATASETS,
  alerts: [
    { id: 'alert-budget', severity: 'warning', experimentId: 'memory', title: 'Memory budget at 82% of demo cap', detail: 'No automatic stop is active because the Control Plane is not connected.' },
  ],
});

export const RUN_STATUS_GROUPS = Object.freeze({
  active: ['STARTING', 'RUNNING', 'VERIFYING'],
  queued: ['QUEUED', 'WAITING_FOR_RESOURCE', 'WAITING_FOR_PROVIDER', 'WAITING_FOR_USER'],
  stopped: ['PAUSED'],
  failed: ['FAILED', 'BLOCKED', 'INTERRUPTED', 'CANCELLED'],
  complete: ['COMPLETED'],
});

export function getExperiment(program, id) {
  return (program.experiments || []).find((item) => item.id === id) || null;
}

export function getRun(program, id) {
  return (program.runs || []).find((item) => item.id === id) || null;
}

export function getFinding(program, id) {
  return (program.findings || []).find((item) => item.id === id) || null;
}

export function getProvider(program, id) {
  return (program.providers || []).find((item) => item.id === id) || null;
}

export function getNode(program, id) {
  return (program.nodes || []).find((item) => item.id === id) || null;
}

export function runsForExperiment(program, experimentId) {
  return (program.runs || []).filter((run) => run.experimentId === experimentId);
}

export function findingsForExperiment(program, experimentId) {
  return (program.findings || []).filter((finding) => finding.experimentId === experimentId);
}

export function filterRuns(program, filters = {}) {
  const query = String(filters.query || '').trim().toLowerCase();
  const status = String(filters.status || 'all');
  const experimentId = String(filters.experimentId || 'all');
  return (program.runs || []).filter((run) => {
    if (experimentId !== 'all' && run.experimentId !== experimentId) return false;
    if (status !== 'all' && !RUN_STATUS_GROUPS[status]?.includes(run.status) && run.status !== status) return false;
    if (!query) return true;
    return [run.id, run.variantId, run.provider, run.model, run.worker, run.step].join(' ').toLowerCase().includes(query);
  });
}

export function summarizeProgram(program) {
  const runs = program.runs || [];
  const activeRuns = runs.filter((run) => RUN_STATUS_GROUPS.active.includes(run.status)).length;
  const queuedRuns = runs.filter((run) => RUN_STATUS_GROUPS.queued.includes(run.status)).length;
  const onlineNodes = (program.nodes || []).filter((node) => node.status === 'ONLINE').length;
  const busyWorkers = (program.nodes || []).reduce((total, node) => total + Number(node.workers?.busy || 0), 0);
  const healthyProviders = (program.providers || []).filter((provider) => provider.status === 'HEALTHY').length;
  return {
    experiments: (program.experiments || []).length,
    activeRuns,
    queuedRuns,
    onlineNodes,
    busyWorkers,
    providers: (program.providers || []).length,
    healthyProviders,
    attention: (program.alerts || []).length,
  };
}

export function statusTone(status) {
  const value = String(status || '').toUpperCase();
  if (['RUNNING', 'HEALTHY', 'COMPLETED', 'SUCCEEDED', 'VERIFIED', 'ACTIVE', 'ONLINE', 'ACCEPTED', 'DONE'].includes(value)) return 'success';
  if (['WAITING', 'QUEUED', 'WAITING_FOR_RESOURCE', 'WAITING_FOR_PROVIDER', 'WAITING_FOR_USER', 'PAUSED', 'PRELIMINARY', 'HYPOTHESIS', 'NEEDS REPLICATION', 'DRAFT', 'STARTING', 'VERIFYING'].includes(value)) return 'wait';
  if (['FAILED', 'BLOCKED', 'INTERRUPTED', 'AUTH ERROR', 'RATE LIMITED', 'CONTRADICTED', 'CANCELLED'].includes(value)) return 'danger';
  return 'neutral';
}

export function metricValue(metrics, label) {
  return (metrics || []).find((metric) => metric.label.toLowerCase() === String(label).toLowerCase()) || null;
}

export function routeSearchItems(program, query) {
  const needle = String(query || '').trim().toLowerCase();
  if (!needle) return [];
  const items = [];
  for (const experiment of program.experiments || []) {
    if (`${experiment.name} ${experiment.question}`.toLowerCase().includes(needle)) {
      items.push({ kind: 'Experiment', label: experiment.name, detail: experiment.shortName, route: `experiment/${experiment.id}` });
    }
  }
  for (const run of program.runs || []) {
    if (`${run.id} ${run.variantId} ${run.model}`.toLowerCase().includes(needle)) {
      items.push({ kind: 'Run', label: run.id, detail: `${run.variantId} · ${run.status}`, route: `runs?run=${encodeURIComponent(run.id)}` });
    }
  }
  for (const finding of program.findings || []) {
    if (`${finding.id} ${finding.title}`.toLowerCase().includes(needle)) {
      items.push({ kind: 'Finding', label: finding.id, detail: finding.title, route: `findings?finding=${encodeURIComponent(finding.id)}` });
    }
  }
  for (const dataset of program.datasets || []) {
    if (`${dataset.name} ${dataset.id}`.toLowerCase().includes(needle)) {
      items.push({ kind: 'Dataset', label: dataset.name, detail: `${dataset.version} · ${dataset.cases} cases`, route: 'datasets' });
    }
  }
  return items.slice(0, 8);
}
