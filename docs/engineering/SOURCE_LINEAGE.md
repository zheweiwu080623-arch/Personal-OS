# Source Lineage

> Status: planned migration lineage; final commit IDs are populated after the
> overlay and verification commits exist.

| Target | Original source | Original commit | Dirty overlay |
| --- | --- | --- | --- |
| `apps/cairn` | Cairn public Git history | `7a8c82dfc3749b6fd4061091fdfff3290e256782` (contains local `92727a6` plus public sanitization `8804fdc`) | Current dirty worktree reconciled with the six public-sanitization paths |
| `systems/university-os` | University OS Git repository | `a83f57d74ee075a38fdd622f7e7fce408dc8d785` | University OS current worktree |
| `services/pigeon` | Pigeon Git repository | `d372fb06bd9676edb6fb11cefadcb5fab569eed3` | Pigeon current worktree |
| `services/agent-relay` | Agent Relay Git repository | `f2e9646697c9b6fef2f79f6f62088016226b41c3` | Agent Relay current worktree |
| `platform/*` | Personal OS Platform directory | no commit | current snapshot |
| `platform/f1-baseline` | accepted F1 sealed package; original `MANIFEST.json` and `SHA256SUMS.txt` retained under `docs/engineering/F1_ORIGINAL_PROVENANCE/` | no component Git commit | derived sanitized package with a newly generated manifest and checksum ledger |
| `tools/dataset-recorder` | local prototype | no Git | current snapshot |
| `tools/uos-metadata-projection` | local prototype | no Git | current snapshot |

The migration commit chain will record:

1. subtree history import;
2. current dirty-worktree overlay;
3. root tooling and documentation;
4. verification/security repair commits.

No old commit timestamp or authorship is rewritten.

Platform, F1, Recorder and Projection are snapshot imports. They do not claim a
fabricated component commit history.

## Canonical normalization

- Commit with `core.autocrlf=false`.
- Use root `.gitattributes` with `* text=auto eol=lf`.
- Compare text through a canonical UTF-8/LF SHA-256 while retaining the raw
  source SHA-256 and Git blob/integrity data in `SOURCE_DISPOSITION.json`.
- Compare binaries byte-for-byte.
- The source-to-target manifest records include/exclude reason, target path,
  source commit, raw SHA-256, canonical SHA-256, sanitization actions and
  post-migration target hash.

Current categories:

- **168** source files with documented sanitization changes;
- final origin: **168** sanitized targets, **43** overlaid/generated targets and
  **1,090** unchanged targets on the public snapshot branch (the full
  1,304-file private candidate lists 43 overlaid/generated and 1,093
  unchanged);

The expected final source-target aggregate is stored separately from the
pre-overlay sanitized aggregate through `sanitized_expected_sha256` and
`final_expected_sha256`. The committed-blob verifier checks every target after
Git line-ending normalization.

The two F1 source-provenance files are marked `-text` in `.gitattributes` so
their original sealed byte hashes remain reproducible after checkout.

- source aggregate: `CC13708FA18D0C42C5F0ABB2AF7BBA29776E4C77A5A64E04227334440A8066AD`;
- sanitized pre-overlay aggregate:
  `07D18AB3DEDEC4E343D85EED8FECBD8414523BD3BED91E4C3AB211FFA60E81E7`;
- expected final source-target aggregate:
  `8CED7E007801ACB87101C0E5DDD3AE7D64B1F98B3C990B071E1262249701D484`.
