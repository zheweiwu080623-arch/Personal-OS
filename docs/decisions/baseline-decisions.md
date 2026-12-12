# Accepted Baseline Decisions

> **Status**: Public decision index
> **Authority sources**: R2 freeze and F1 design-acceptance material in the
> private engineering workspace
> **Boundary**: The source bundles are not redistributed in this repository.

These entries record decisions relied on by the public architecture. They do not
authorize implementation beyond the accepted design boundary.

| ID | Status | Decision | Consequence |
| --- | --- | --- | --- |
| `DEC-ARCH-001` | Accepted | R2 is frozen as `POS-R2-FROZEN-20261108-R1`. | Current component responsibilities cannot be silently redesigned. |
| `DEC-ARCH-002` | Accepted | F1 contract design is accepted with non-blocking findings. | The contract design is a usable baseline, but findings remain implementation conditions. |
| `DEC-IMPL-001` | Accepted | F1 implementation, G0, C0b Phase B, C0c and T01/T01a are not authorized; C0b Phase A remains `BLOCKED AT R1.3.3`. | A document or schema pass is not implementation approval. |
| `DEC-DATA-001` | Accepted | Tasks use a layered model: Cairn operational/reminder tasks and University OS planning/evaluation tasks, without a dual-write shortcut. | A deployed synchronization contract is still required. |
| `DEC-DATA-002` | Accepted | Opportunity uses the R2 `B` model: Cairn raw external assessment; University OS curated opportunity/action proposal. | Neither side may silently become a second owner. |
| `DEC-DATA-003` | Accepted | Agent Session uses the R2 `A` model: University OS auditable summary; runtime keeps execution process and tool logs. | Runtime logs remain execution-local references. |
| `DEC-SEC-001` | Accepted | High-impact actions require exact-action approval; approval is not transferable or reusable. | Proposal is not approval, and approval is not execution. |
| `DEC-SEC-002` | Accepted | Execution receipts require independent executor authenticity proof. | Receipt is not evidence until verification requirements are met. |
| `DEC-GOV-001` | Accepted | `ActionProposal != ExecutionReceipt != Evidence != FACT`. | Completion claims require the appropriate evidence chain. |

## Not decided here

- The missing 2026-11-18 Master Architecture Plan `D-01` through `D-18`.
- Any new repository merge or public-source boundary.
- A production secret-store or approval mechanism.
- Research novelty or empirical success.

See the [Roadmap](../ROADMAP.md) and
[Implementation Matrix](../IMPLEMENTATION_MATRIX.md) for current consequences.
