# Roadmap

> Roadmap means planned work. It is not implementation status. Current facts
> are in [Implementation Matrix](IMPLEMENTATION_MATRIX.md).

## Current stage

| Track | Current stage | Evidence / boundary |
| --- | --- | --- |
| Research framing | Candidate questions only | No accepted main RQ |
| Architecture | R2 frozen; F1 design accepted; newer PDF source unavailable | R2/F1 remain controlling; plan sync `Needs Review` |
| Learning slice | Local product slice | private University OS + Cairn UI |
| Engineering audit | E0 active | monorepo migration and source audit |
| Engineering infrastructure | isolated prototype | Agent Relay + DSH review pattern |
| Production kernel | not started | no unified runtime authorization |

## Product path E0-E6

| Stage | Deliverable | Exit criterion | Status |
| --- | --- | --- | --- |
| E0 Read-only Audit | repository, runtime, ownership and evidence facts | claims trace to code/tests/commits | Active |
| E1 Kernel Foundation | identity, ownership, contracts, registry, policy, transaction primitives | synthetic transaction can use stable kernel APIs | Not started |
| E2 Agent & Workflow | Agent run and workflow state | pause/resume/retry/idempotency verified | Not started |
| E3 Ability Runtime | manifest, lifecycle, isolation | install-enable-upgrade-revoke proof | Design only |
| E4 First Scenarios | real end-to-end slices | input → execution → receipt → evidence → verification | Partial product pieces only |
| E5 Multimodal Extensions | document/media/application Adapters | external revision and verification proof | Planned |
| E6 Personalization & Proactivity | adaptive long-term behavior | controlled personalization evaluation | Planned |

## Engineering Loop branch

This branch develops the tooling used to engineer Personal OS itself.

| Stage | Capability | Current state |
| --- | --- | --- |
| EL0 Repository Audit | inspect and record facts | Prototype / active |
| EL1 Task Planning and State | durable task state | Partial in Relay |
| EL2 Codex Execution | isolated implementation | Prototype |
| EL3 Automated Verification | tests and evidence capture | Prototype |
| EL4 DSH Independent Review | fixed review bundle | Prototype |
| EL5 Repair and Recovery | bounded repair loop | Prototype |
| EL6 Commit and Push | gated delivery | Not approved |
| EL7 Native Integration | Personal OS Ability/Workflow | Planned |

EL progress does not advance E1 automatically.

## Immediate sequence

1. Complete DSH review of the fixed migration plan.
2. Build the private staging clone from `aef5220` and import component histories.
3. Overlay the included dirty-worktree source, sanitize local/private strings and
   generate the derived F1 package.
4. Run component, root, history and documentation verification from the new
   paths.
5. Complete DSH independent source/evidence review and repair findings.
6. Ask the user to decide repository visibility and component publication scope.
7. Push only an approved feature branch after every gate passes.
8. Resolve the missing Master Architecture PDF in a separate evidence-backed
   planning task.
9. Keep dependency upgrades separate from repository consolidation.
10. Select one authorized implementation gate; do not infer authorization from
    the roadmap.
