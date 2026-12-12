# Immutable Review Bundle Specification

## Location

```text
RELAY_MVP/
  review-bundles/<task_id>/<bundle_id>/
    snapshot/
    patch.diff
    FILE_MANIFEST.json
    baseline-dirty-manifest.json
    IMPLEMENTATION_REPORT.md
    privacy-manifest.json
    review-request.json
    test-logs/
    BUNDLE_MANIFEST.json
```

Review output is deliberately outside the immutable bundle:

```text
review-results/<bundle_id>/
  review-prompt.md
  review.stdout.log
  review.stderr.log
  review-result.json
```

## Freeze procedure

1. Capture the source's HEAD and dirty-state manifest at task creation.
2. Clone the Git HEAD into a no-remote disposable checkout.
3. Overlay the current unignored working-tree files without copying ignored or
   credential-like paths.
4. Snapshot the complete overlay as the task baseline.
5. Run Codex only in the mutable disposable checkout.
6. Run all targeted test commands and retain raw outputs.
7. Snapshot all final tracked and unignored files into `snapshot/`.
8. Compare final files against the captured baseline, not against HEAD alone.
9. Generate a task-specific `patch.diff` with repository-relative paths.
10. Create manifest, implementation report, privacy manifest, test-log copies,
    and review request.
11. Compute `snapshot_hash` and `bundle_hash`.
12. Mark bundle files read-only and insert its identity into
    `pipeline_bundles`.
13. Emit `TASK_REVIEW_REQUESTED`.

No later Codex revision may overwrite a previous bundle.

## Hash definitions

`snapshot_hash` is SHA-256 over sorted repository-relative path, file kind, byte
size, and file-content hash for every file in `snapshot/`.

`bundle_hash` applies the same process to every bundle file except
`BUNDLE_MANIFEST.json`, avoiding a self-referential hash.

`BUNDLE_MANIFEST.json` records both hashes and the bundle ID. The reviewer must
return the exact `snapshot_hash`. Verification runs before and after review.
Any mismatch, added file, deleted file, or content change returns
`REVIEW_BUNDLE_TAMPERED` and prevents PASS.

## Content rules

- Credential-like names and extensions are excluded.
- Ignored files are not copied.
- Panic and build outputs are excluded.
- Logs and implementation summaries have Windows absolute paths replaced with
  `<path>`.
- Text source files are preserved because the reviewer needs context.
- The patch contains only changes relative to the captured dirty baseline.
- Large files and bundle size are bounded; breach blocks review rather than
  deleting evidence.

## Dirty-baseline rule

The dirty baseline is not treated as task output. It is captured in a separate
manifest and copied into the initial disposable checkout. This lets tasks run
against current user work without modifying the source repository and without
misattributing pre-existing local changes to Codex.

## Immutability boundary

File read-only flags plus pre/post hash verification detect accidental or
cooperative changes. They are not an OS read sandbox. Until an external
OS-enforced broker is verified, review remains `SECURITY_BLOCKED` for unattended
use.
