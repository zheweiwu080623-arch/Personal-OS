# Ownership and Writer Matrix

> **STATUS**: PROPOSED  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Matrix

| Object | Authority owner | Canonical writer | Primary store owner | Stable ID | Main readers |
|---|---|---|---|---|---|
| SourceItem | Cairn | Cairn acquisition | Cairn | `source_item_id` + source external ID | Cairn, UOS |
| SourceRevision | Cairn | Cairn acquisition | Cairn | `source_item_id` + `revision` | Assessment, UOS |
| SourceReference | Cairn | Cairn | Cairn | ref ID plus item/revision | UOS, Agent |
| Assessment | Cairn | Cairn Assessment service | Cairn | `assessment_id` | UOS, Cairn projections |
| Goal | UOS | UOS planning | UOS | `goal_id` | Context, Agent |
| PlanningTask | UOS | UOS planning | UOS | `uos:task:<id>` | Context, evaluator |
| Cairn operational Task | Cairn | Cairn task service | Cairn | `ext:cairn:task:<uuid>` | UOS read-only, projections |
| CuratedOpportunity | UOS | UOS opportunity/decision service | UOS | `opportunity_id` | Proposal, briefing |
| ContextSnapshot | UOS | UOS Proposal engine | UOS | `context_snapshot_id` | Proposal, audit |
| ActionProposal | UOS | UOS Proposal engine | UOS | `proposal_id` + revision | Approval UI, Agent |
| SessionSummary | UOS | UOS session/audit service | UOS | `session_summary_id` | audit, transaction |
| Approval | UOS trusted channel | UOS authority service | UOS | `approval_id` | Executor via proof |
| ExecutionCommand | UOS | UOS transaction coordinator | UOS outbox | `command_id` | Agent, Executor |
| ExecutionReceipt | Executor | Executor | Executor + UOS inbox | `receipt_id` | UOS Event/Evidence |
| TransactionEvent | UOS transaction domain | UOS EventLog | UOS | `event_id` | audit, projections |
| Evidence | UOS | UOS evidence service | UOS | `evidence_id` | verifier, UI |
| VerificationResult | UOS | UOS verifier | UOS | `verification_id` | transaction, UI |
| Feedback | UOS | UOS feedback service | UOS | `feedback_id` | planning, scoped projection |
| Pigeon Source Envelope | Pigeon for transport facts | Pigeon outbox adapter | Pigeon | `outbox_event_id` | Cairn |
| Message delivery state | Pigeon | Pigeon | Pigeon | provider/route ID | UOS projection |
| ArchiveState | Cairn | Cairn archive Executor only | Cairn | `notification_id` + state version | all archive surfaces |
| ArchiveEvent | Cairn | Cairn archive Executor | Cairn local audit log | `archive_event_id` | UOS EventLog by ref |
| Relay Receipt | Relay | Relay development runtime | Relay | `relay_receipt_id` | reference only |

## 2. Forbidden writers

- Agent may not write Approval, verification outcome or personal facts.
- Cairn source sync may not write `ArchiveState`.
- Generic PATCH, DELETE, UI and scheduler may not write archive state.
- Pigeon may not write UOS Approval or Cairn archive state.
- Relay may not write UOS user transaction state.
- Projections may not be promoted to authority by in-place mutation.

## 3. Task rule

D11/D12 layered ownership is frozen. `TaskRef` is a typed reference, not a
shared mutable row. No title merge or dual-write.
