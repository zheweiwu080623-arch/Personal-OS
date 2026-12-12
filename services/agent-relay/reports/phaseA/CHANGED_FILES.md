# Phase A Changed-File Inventory

Baseline commit: `f2e9646697c9b6fef2f79f6f62088016226b41c3`

No reset, clean, stash, commit, merge, push, release, or product-code change was
performed.

## Modified tracked files

| File | Purpose |
| --- | --- |
| `.gitignore` | Ignore pipeline runtime state, bundles, results, and local queues |
| `README.md` | Operator workflow, queue approval, security boundary |
| `ARCHITECTURE.md` | Phase A coordinator and fixed-bundle flow |
| `TASK_PROTOCOL.md` | Pipeline states, dependencies, freeze, review contract |
| `relay.py` | JSON argv provider override for hermetic structured-process tests |

The other tracked modifications already present at mission start are preserved
and not claimed as this task's changes.

## New source/test files

| File | Purpose |
| --- | --- |
| `pipeline.py` | Queue, revisions, dependency gates, fixed bundles, review loop |
| `contracts/phase_a_task_queue.v1.json` | Exact disabled P0-001 through P0-005 queue |
| `run_phase_a_pipeline_e2e.py` | Synthetic A-H acceptance scenario |
| `run_phase_a_real_supervised_example.py` | Foreground real Codex + real DSH example |
| `tests/test_pipeline.py` | Contract, baseline, dependency, security tests |
| `test_faults/fake_pipeline_codex.py` | Structured Codex protocol shim |
| `test_faults/fake_pipeline_codex.cmd` | Windows wrapper for provider version path |
| `test_faults/fake_pipeline_dsh.py` | Structured review protocol shim |

## Runtime/deliverable outputs

- `reports/phaseA/` six required design/security/E2E documents, result JSON,
  changed-file inventory, and complete walkthrough.
- `pipeline-state/baselines/` per-task dirty baseline manifests.
- `queues/phase-a-truth-safety-gate.json` disabled queue manifest.
- `evidence/phaseA-pipeline-20261104-011649/result.json`.
- `evidence/phaseA-real-supervised-20261104-011330/result.json`.
- `evidence/phase4-clean-tests-20261104-011917.json`.
- `evidence/phase4-dsh-path-probe-20261104-004818.json`.

Runtime directories are intentionally ignored by Git.

## Product repositories

Cairn, University OS, and Pigeon were read only:

- Cairn HEAD remains `92727a6063c320162b1db22a53bb857059fc584a`.
- University OS HEAD remains `a83f57d74ee075a38fdd622f7e7fce408dc8d785`.
- Pigeon HEAD remains `d372fb06bd9676edb6fb11cefadcb5fab569eed3`.

Their pre-existing dirty working trees were preserved.
