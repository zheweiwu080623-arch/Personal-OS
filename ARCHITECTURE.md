# Personal OS Architecture

## Implementation status view

The architecture keeps one writer per canonical object. The diagram separates
what exists today from what is partial or planned:

- **Implemented:** usable in the local working build and covered by the current
  test or browser evidence.
- **Partially Implemented:** a usable subset exists, but important source,
  compatibility, or completion paths remain open.
- **Prototype:** enough exists to test a contract or workflow, but it is not a
  general-purpose production component.
- **Planned:** design intent only; it must not be read as shipped behavior.

See [architecture/overview.md](architecture/overview.md) for the visual diagram
and [project-status.md](project-status.md) for per-feature status.

## Four planes

| Plane | Owner | Current implementation |
| --- | --- | --- |
| External information | Cairn | Local ingestion, normalization, task/calendar/notification presentation and capability exposure |
| Personal state and evidence | University OS | Private local source for goals, context, evidence, briefings, learning, research and bounded agent context |
| Agent reasoning | Agent | Reads bounded context; produces plans, explanations and action proposals |
| Authorized execution | Pigeon and environment adapters | Prototype transport/execution paths; receipts remain distinct from evidence |

The public repository contains documentation and screenshots only. The
University OS source is not redistributed here.

## Implemented data flow

```text
External source
  -> Cairn connector
  -> normalized local record
  -> Cairn UI / bounded capability
  -> University OS read-only context packet
  -> Agent proposal
  -> user decision when authority is required
```

The reverse direction is intentionally stricter:

```text
ActionProposal
  -> policy check
  -> user approval where required
  -> execution adapter
  -> ExecutionReceipt
  -> independently recorded Evidence
```

The public implementation does not claim that this final path is fully
autonomous or universally available.

## Ownership matrix

| Data | Canonical owner | Agent access |
| --- | --- | --- |
| External source content | Cairn | Read |
| External tasks and opportunities | Cairn | Read and propose |
| User goals and personal context | University OS / user-confirmed state | Read; propose changes |
| Local tasks | University OS | Read and propose |
| Learning and research objects | University OS | Bounded read; controlled writes through contracts |
| Evidence | University OS | Append through a controlled contract |
| Action proposal | Agent or workflow | Create and explain |
| Execution receipt | Execution adapter | Import as evidence input |
| Credentials | User-controlled secret store | Never read into prompts |

The same object must not have two independent writers. Cross-system reads must
preserve source, timestamp, freshness, and provenance.

## Failure semantics

- An unavailable source is `unavailable`, not empty.
- A partial synchronization remains partial and names the failed source.
- A proposal is not a commitment.
- A receipt is not evidence of the desired outcome.
- Evidence is not automatically a confirmed fact.
- Missing data remains explicit rather than inferred.
- A planned experiment is not a completed experiment.

## Compatibility

The current public engineering snapshot describes:

- Cairn `1.2.0` / `Vol.2.6`;
- Node.js 22 or newer for Cairn;
- Python 3.14.7 for the verified University OS test baseline;
- Windows as the primary local runtime, with cross-platform code paths tested;
- a documentation-only public repository and a private University OS source
  tree.

Historical release notes remain in [RELEASE_NOTES_v1.0.0.md](RELEASE_NOTES_v1.0.0.md).
