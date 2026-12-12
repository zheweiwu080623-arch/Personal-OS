# Glossary

| Term | Meaning in Personal OS |
| --- | --- |
| Agent | Reasoning and orchestration role; it does not own canonical user data |
| Agent Profile | Durable configuration, role, model policy and permitted capability scope |
| Agent Instance | Active allocation or identity of an Agent profile |
| Agent Run | One execution with inputs, policy revision, budget, logs and terminal state |
| Session | Interaction or working-session context; not identical to an Agent Run or Task |
| Project | Durable grouping of intent, outcomes and related work |
| Workspace | Bounded context and application surfaces for a task or project |
| Task | Desired outcome plus acceptance conditions and accountability |
| Workflow Template | Reusable declared sequence of steps, policies and recovery behavior |
| Workflow Run | One immutable execution instance of a Workflow Template |
| Capability | Declared callable function with schemas, permissions and effects |
| Ability | Versioned package that may provide one or more capabilities |
| Adapter | Integration boundary for an external application or service |
| Connector | Source or transport integration that brings external data in or out |
| Skill | Reusable procedure exposed to a user or model; not itself an authority boundary |
| Artifact | Stable reference to content or software produced or governed by the platform |
| Revision | Immutable version or reference to an external version |
| Proposal | Suggested action or plan; not authorization |
| Approval | Exact user authority over a bounded action |
| Operation | Concrete execution attempt or command |
| Execution Receipt | Executor-reported result; not independent evidence |
| Evidence | Traceable observation or artifact that may support or contradict a claim |
| FACT | A governed, sufficiently supported conclusion; not synonymous with evidence |
| Event | Append-only record of a transition or occurrence |
| Memory | Typed retained context with provenance, scope and correction policy |
| Policy | Versioned rule governing permission, routing, retention or evaluation |
| State Projection | Rebuildable derived view of owner state |
| Kernel | Stable identity, ownership, contract, policy, transaction and audit foundation |
| Control Plane | Coordination of policy, approval, routing, workflow and recovery |
| Execution Plane | Bounded runtime that performs work and returns a receipt |
| Data Plane | Owner-specific storage and immutable references |
| As-Is Architecture | Current verified engineering structure |
| To-Be Architecture | Long-term target structure, not implementation status |

## Non-equivalences

- `Capability != Implementation`
- `Agent Instance != Agent Run`
- `Agent Run != Task`
- `Chat completed != Workflow completed`
- `ActionProposal != Approval`
- `Approval != Execution`
- `ExecutionReceipt != Evidence`
- `Evidence != FACT`
