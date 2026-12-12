# Changed Files

Baseline: `a83f57d74ee075a38fdd622f7e7fce408dc8d785`

## Runtime And Protocol

| File | Change |
| --- | --- |
| `university_os/store.py` | Added atomic batch collection replacement. |
| `university_os/evidence/store.py` | Added batched evidence upsert; idempotent token and tokenless replay. |
| `university_os/evidence/sync.py` | Disabled/offline non-attempts, batch writes, source-clock skew correction, reconciliation counters. |
| `university_os/evidence/registry.py` | Allowed result/status updates without advancing a poll attempt. |
| `university_os/evidence/adapters/device_inbox.py` | Evidence uses registered source ID; physical device remains provenance/event attribution. |
| `university_os/observations.py` | Batched normalization, agent-source exclusion, update-vs-duplicate classification, new fields, deadline/calendar expiry semantics, duplicate attribution. |
| `university_os/source_cadence.py` | New category defaults and due-source selection. |
| `university_os/observation_daemon.py` | Aligned slots, due-source observation, observation-before-briefing ordering, post-run next-slot persistence. |
| `university_os/briefings.py` | Day/previous-briefing windows, open backlog, clean titles, normalized task identity, deadline preservation. |
| `university_os/workflow_runner.py` | Due source IDs and `actions_proposed` transport context. |
| `university_os/protocol/freshness.py` | Transport/content/completeness split, last-new-content, source coverage. |
| `university_os/evidence/completion.py` | Read-only `uos.task_completion.v1`, freshness gaps, transition history. |
| `university_os/protocol/tools.py` | Registered `uos.task.completion` and `uos.sources.coverage`. |
| `university_os/adapters/agent/manifest.py` | Added both tools to audited read-only allowlist. |
| `university_os/cli.py` | Coverage command, source filter transport, isolated workflow actions/deadline fields. |

## Tests And Benchmarks

| File | Change |
| --- | --- |
| `tests/test_observation_quality_repair.py` | New 20-test audit regression suite covering the 14 required cases, real task-ref shape, tokenless replay, future calendar expiry, scheduler order, completion contract. |
| `tests/benchmark_observation_sync.py` | New reproducible 500-item duplicate-only benchmark. |
| `tests/test_evidence.py` | Updated disabled-source and idempotent replay expectations. |
| `tests/test_supervision.py` | Replaced an expired date fixture with a deterministic future date. |
| `tests/test_multi_device.py` | Pinned registered device-inbox evidence source and provenance-based evidence lookup. |

## Documentation

| File | Change |
| --- | --- |
| `WORLD_OBSERVATION.md` | Diagnostic/World separation, coverage, cadence, calendar/device semantics. |
| `BRIEFING_LOOP.md` | Briefing windows, backlog, clean titles, normalized task identity, observe-before-brief ordering. |
| `SYNC_ARCHITECTURE.md` | Batch/no-op storage, tokenless replay, disabled/offline, skew and attribution semantics. |
| `SOURCE_REGISTRY.md` | Source coverage command and bounded-completeness interpretation. |
| `COMPLETION_MODEL.md` | Read-only completion interface contract. |
| `../CURRENT_STATE.md` | Added the phase summary and runtime rollout status. |

## Deliverables

| File | Purpose |
| --- | --- |
| `OBSERVATION_RELIABILITY_REPORT.md` | Final implementation and acceptance report. |
| `SOURCE_COVERAGE_MATRIX.md` | Live registered-source coverage and timestamp semantics. |
| `STATE_TRANSITION_API_CONTRACT.md` | Read-only completion interface contract. |
| `STORAGE_PERFORMANCE_REPORT.md` | Batch-write and duplicate-only performance evidence. |
| `TEST_RESULTS.json` | Machine-readable tests, benchmark, DSH audit, and rollout verdict. |
| `CHANGED_FILES.md` | This change inventory. |

