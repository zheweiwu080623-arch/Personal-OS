# 研究 · Research Workspace

Research is a separate product surface from Learning.

- **Research Overview** — actual project stage, current question, next action and pending decisions.
- **Literature Desk** — bounded discovery, paper identity, source state, structured reading notes and
  claim–evidence matrix.
- **Question Lab** — candidate questions, gaps, competing hypotheses and explicit user decisions.
- **Experiment Studio** — dataset provenance, protocol, immutable run records and reproduction status.
- **Results & Writing** — source-linked Research Memo generation and external PDF publication.

Ownership:

- Cairn discovers public academic sources and owns raw-source provenance.
- University OS is the only writer for research project state, notes, claims, questions, protocols,
  datasets, runs, memos and publication receipts.
- Agent output is always a proposal/derived analysis, never a fact or successful experiment.

The page never treats metadata retrieval as full-text inspection, a model-generated gap as novelty,
or a successful code run as experimental support.

## G2-R1 count and status semantics

- Imported literature, inspected literature, metadata-only literature and search candidates are
  distinct counters.
- Search candidates are persisted under `literature_candidates` and do not increase the imported
  paper count until identity-verified import.
- Preprint, under-review, accepted-conference and peer-reviewed-published states are displayed
  separately.
- Dataset records show benchmark role (`PRIMARY`, `DIAGNOSTIC_ORACLE`, `STRESS_TEST`,
  `FUTURE_EXTENSION`) and feasibility assessment.
- The current decision brief recommends a reader-free retrieval pilot but leaves the protocol
  `DRAFT` until the user approves the question, dataset download, metrics and resource budget.

## G2-R2 retrieval readiness

- The Experiment Studio shows the live protocol implementation state separately from the Run
  Registry state.
- `IMPLEMENTATION_READY`, `WAITING_FOR_DATASET_APPROVAL`, `DATASET_VERIFIED`, `READY_TO_RUN`,
  `COMPLETED`, `FAILED` and `INCONCLUSIVE` are displayed only when actually reached.
- The page lists the four deterministic retrieval methods without adding a capability marketplace or
  starting the experiment.
- LongMemEval-S remains metadata-only until the user supplies the exact download approval token.
  A completed run additionally needs the exact CPU-only run token and verified dataset hash.
- Run cards preserve dataset hash, git commit, artifact count and log reference; no real run is
  presented as completed in the current package.

## G2-R3 research operations

- **Research Portfolio** shows one formal Research Project, RQ1–RQ4, and the separate
  `Task-Adaptive Evaluation for Agent Analysis` candidate idea.
- **Research Guide** explains every object and why `Stage` and `Maturity` are different.
- **Start Research** renders a 14-step path from the persisted records. It reuses existing RQ,
  literature, hypothesis, Protocol, dataset and Run Plan; it does not ask for duplicate data.
- The historical v1 planned Run remains labelled historical. Protocol v3 has a separate
  `WAITING_FOR_APPROVAL` Run Plan with exact protocol hash and dataset hash.
- The Run Monitor shows persisted phases only. When exact query counts are unavailable it shows a
  stage, never an invented percentage.
- Results Viewer remains `NO RESULT` until a real Run completes; synthetic fixture results never
  enter this view.
- Literature Desk now renders Chinese reading cards from all 13 existing records with Tier A/B/C
  priority, exact stored page/section references, reading questions and RQ connections.

## Phase C2/C3 additions

- The left sidebar now lists **Research Topics** (all University OS projects) with a
  `+ 新建 Research Topic` form (title, research area, question, tags, seed literature). Topics are
  stored by University OS only; seed literature is metadata-only and never claims full-text inspection.
- The Experiment Studio adds **Parallel Experiment Runs** for `TEST_ONLY_SYNTHETIC_FIXTURE` only,
  with whitelisted `budget` / `fold_count` configs executed in isolated per-run directories by the
  Agent Relay worker. The comparison table shows deterministic fixture metrics only; real benchmark
  runs stay `WAITING_FOR_APPROVAL` and require the exact approval token. Conclusions always require
  explicit human confirmation.

## C4.3 Experience Shell

- The page uses the three-column task layout: Research Topics and task navigation on the left,
  the selected research task in the centre, and a progress/context drawer on the right.
- The drawer reads `/api/workspace/research-context?project_id=...`, which is built from
  loop/UOS-owned JSON files with an `mtime` cache and does not start Python.
- Parallel experiment rows can be filtered by status, retried only from `FAILED`, and fixed as a
  2–4 run comparison. Every comparison is explicitly labelled `TEST_ONLY_SYNTHETIC_FIXTURE` and is
  not evidence for a real benchmark claim.
- URL context records the active research project, view and experiment filter so a refresh restores
  the workspace. All writes still go through University OS APIs or the shared decision inbox.

## C4.4 evidence-backed decisions

- After fixing completed runs as a comparison, the user can generate a Research Decision or Memo
  proposal. Cairn re-reads the project from University OS, verifies every selected run belongs to
  it and is `COMPLETED`/`REPRODUCED`, and freezes the run ids and evidence scope in the TaskEnvelope.
- The proposal is held in the shared ledger at MEDIUM risk for explicit human approval. Only after
  approval does the Research effectuator call University OS and issue an `ExecutionReceipt`.
- `TEST_ONLY_SYNTHETIC_FIXTURE` inputs remain explicitly labelled as non-production evidence. Real
  benchmark execution still requires `WAITING_FOR_APPROVAL` and the exact approval token.
