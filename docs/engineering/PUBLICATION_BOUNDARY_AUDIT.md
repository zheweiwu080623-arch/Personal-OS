# Publication Boundary Audit

> Date: 2026-12-10  
> Target: `https://github.com/zheweiwu080623-arch/Personal-OS`  
> Result: **PUBLIC PUSH BLOCKED**

## Target repository

【实测】

```text
visibility=public
private=false
default_branch=main
remote_main=b81c87071f45d73958403b327b09b3ef13920946
local_remediation_branch=docs/personal-os-portfolio-remediation
local_remediation_head=aef5220163fccca570f3a125e1c22eaf46b7e14d
cairn_origin_main=7a8c82dfc3749b6fd4061091fdfff3290e256782
cairn_local_head_is_ancestor_of_public=true
```

The target snapshot is captured machine-readably in the private audit evidence
`MIGRATION_EVIDENCE/TARGET_REPOSITORY_EVIDENCE.txt`
(SHA-256 `2A3D70B25A18103256E38953A644B0D74314B00136640D017DB61BE73A632136`)
with the recorded commands, remote output, `origin/main`, default branch and
capture time. The publication gate can be reviewed from that file without
relying on this prose section.

The target repository has its own MIT license. The root license does not
automatically establish redistribution rights for separately developed
subcomponents.

## Component publication inventory

| Component | Source location | Own license | Visibility evidence | Public migration |
| --- | --- | --- | --- | --- |
| Cairn | `cairn` | MIT `LICENSE`; package declares MIT; vendored DOMPurify/KaTeX/marked notices present | public GitHub origin; local head is an ancestor of public `origin/main` | public source itself is compatible, but the combined monorepo Push remains blocked |
| University OS | `university-os` | no root LICENSE found | no remote; previously private/local | **blocked** |
| Pigeon | `pigeon` | MIT `LICENSE` | no remote; previously private/local | blocked until explicit publication decision |
| Agent Relay | `RELAY_MVP` | no own root LICENSE; MIT files only inside imported review snapshots | no remote; private/local | **blocked** |
| Personal OS Platform | `personal-os-platform` | no LICENSE; README says license/public scope are user decisions | unborn private repo | **blocked** |
| F1 Contract Baseline | accepted F1 design package | no separate LICENSE | derived sanitized package; raw DSH traces excluded | **blocked** |
| Dataset Recorder | `dataset-recorder-mvp` | no LICENSE | local prototype | **blocked** |
| UOS Metadata Projection | `uos-metadata-projection-prototype` | no LICENSE | local prototype | **blocked** |
| CWP / Collaboration Kernel | not located | none | no source/repository found | `Not Located / Not Implemented` |

## Why public Push is blocked

The V3.0 task requires all valid sources to become part of Personal-OS. A
complete monorepo would therefore contain source whose publication and license
scope has not been explicitly approved by the user.

The task explicitly prohibits treating the destination directory or root MIT
license as approval to publish private component source. Even though Cairn is
already public, the V3 branch as a whole cannot be pushed while it contains
unapproved components.

## Required user decision

Choose one:

1. **Private canonical monorepo** — migrate all currently valid component source
   into a repository that is private or has no public remote.
2. **Public subset monorepo** — generate a separate reduced branch/profile with a
   subset registry and subset-aware CI. The full-source candidate in this branch
   cannot be approved as a public subset.
3. **Explicit public-source approval and licensing** — user confirms each
   component can be redistributed under chosen terms; missing LICENSE files are
   resolved before public Push.
4. **Defer migration** — retain the current multi-repository topology.

## Hard rules

- Do not change GitHub visibility automatically.
- Do not Push private component source to the current public repository.
- Do not copy private source into a public repository and rely on a directory
  name or `.gitignore`.
- Do not delete original component repositories.
- Reviewed portable Windows launchers are allowed in the candidate tree only
  after path sanitization, license review and parser checks; unredacted
  machine-specific adapters remain excluded.
- Do not merge or force-push `main`.
- Always exclude credentials, personal state, mail, runtime stores, logs,
  worktrees and local absolute paths regardless of repository visibility.

## Current gate value

All pushable component gates are **BLOCKED** until a user decision is recorded.
CWP is `Not Located` and has no pushable gate. Source visibility metadata does
not itself authorize the combined Push.
