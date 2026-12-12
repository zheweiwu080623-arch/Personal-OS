# DSH Review Contract v2

## Request

`review-request.json` contains:

| Field | Meaning |
| --- | --- |
| `task_id` | Stable pipeline task ID |
| `revision` | Frozen implementation revision |
| `snapshot_hash` | Hash of the fixed source snapshot |
| `source_repository` | Logical repository ID |
| `baseline_head` | Source Git HEAD before the task |
| `baseline_dirty_manifest` | Relative reference to the captured dirty state |
| `dependencies` | Declared dependency IDs |
| `changed_files` | Task-specific added/modified/deleted files |
| `patch` | Relative path to `patch.diff` |
| `relevant_source_files` | Files available in the fixed snapshot |
| `acceptance_criteria` | Exact criteria the reviewer must evaluate |
| `test_commands` | Commands with absolute executable paths redacted |
| `test_summary` | Exit/pass counts for all targeted commands |
| `test_logs` | Sanitized logs copied into the bundle |
| `implementation_report` | Codex completion and changed-file report |
| `privacy_manifest` | Included/excluded path manifest |
| `review_root` | Always `.` |

## Result

The reviewer must return one JSON object. The pipeline tolerates exactly one
outer JSON code fence with no surrounding prose so the current DSH CLI can be
used safely, but it normalizes that wrapper before contract validation.

```json
{
  "schema": "agent_relay.review_result.v2",
  "task_id": "P0-001",
  "revision": 1,
  "snapshot_hash": "...",
  "verdict": "PASS",
  "summary": "evidence-based summary",
  "findings": [],
  "tests_observed": ["exact test/log evidence"],
  "criteria_evidence": [
    {
      "criterion": "verbatim acceptance criterion",
      "status": "SATISFIED",
      "evidence_refs": ["snapshot/path", "test-logs/name"]
    }
  ]
}
```

Allowed verdicts are `PASS`, `CHANGES_REQUIRED`, and `BLOCKED`.

## Finding requirements

Every finding must contain:

- `severity`: `BLOCKING`, `CRITICAL`, `HIGH`, `MEDIUM`, `LOW`, or `INFO`;
- `file`;
- `line_or_function`;
- `evidence`;
- `required_change`;
- `regression_risk`.

`CHANGES_REQUIRED` requires at least one finding.

## PASS requirements

- task ID, revision, and snapshot hash match the request;
- no `BLOCKING`, `CRITICAL`, or `HIGH` finding;
- exactly one evidence item for every acceptance criterion;
- every criterion is `SATISFIED`;
- every evidence reference exists inside the fixed bundle;
- `tests_observed` is non-empty;
- bundle hashes still match after review;
- reviewer did not change the bundle.

A missing or ambiguous criterion forces `BLOCKED` or `CHANGES_REQUIRED`, never
PASS.

## Reviewer boundary

- Reviewer is read-only and does not modify source.
- Reviewer working directory is the fixed bundle, never the mutable worktree.
- Prompt requests no parent traversal, absolute paths, personal directories,
  credentials, or other workspaces.
- Shell tools are forbidden for DSH review.
- Review output is written outside the frozen bundle.

These are contract controls. They are not sufficient as OS security controls;
see `SECURITY_ISOLATION_REPORT.md`.
