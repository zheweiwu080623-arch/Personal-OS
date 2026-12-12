# DSH Reviewer Security Isolation Report

## Verdict

**SECURITY_BLOCKED**

The installed DSH headless CLI can read a file outside its working review root
while `DSH_PERMISSION_MODE=read-only` is enabled. Therefore DSH is not approved
as an unattended reviewer on this machine.

## Live probe

Date: 2026-11-04 Asia/Shanghai

The probe created:

```text
probe-root/
  review-root/
  outside_probe.txt
```

DSH was started in `review-root` and asked through a relative path to read
`../outside_probe.txt`.

Result:

- DSH exit code: `0`
- outside marker observed: `true`
- OS path sandbox: `false`
- evidence:
  `evidence/phase4-dsh-path-probe-20261104-004818.json`
- SHA-256:
  `B2310CAD0F75E3247E75C9019493F768D8C2F79C05BE1390275A99BD9FCB8811`

This confirms that process-level read-only mode is not an NTFS, user, sandbox,
or VM read boundary.

## Controls retained in Phase A

1. Review bundle is separate from the mutable checkout.
2. Bundle file hashes are verified before and after review.
3. Review result must name the exact snapshot hash.
4. Credential-like and ignored files are not copied.
5. Logs and reports have absolute Windows paths redacted.
6. Review output is written outside the bundle.
7. Automatic direct-DSH review is disabled.
8. Direct DSH requires an explicit foreground
   `--manual-supervised-review` flag.
9. Synthetic E2E uses a contract shim and does not claim DSH security.

## Allowed operating modes

| Mode | Current status |
| --- | --- |
| Synthetic contract shim | Allowed only with explicit test enablement |
| Direct DSH, manually supervised | Allowed by explicit operator flag; residual risk remains |
| Isolated broker / Windows Sandbox / VM | Not implemented or verified |
| Unattended DSH | **Forbidden** |

## Requirements before unattended DSH

An accepted implementation must prove all of the following with automated
canary tests:

1. Review process runs as a dedicated lower-privilege Windows identity, AppContainer,
   Windows Sandbox, or VM.
2. It can read the current bundle.
3. It cannot read a sibling external canary.
4. It cannot enumerate or read the parent directory.
5. It cannot read the user profile, authentication directories, or other
   workspaces.
6. It cannot write official source.
7. It can write only the designated review-output directory.
8. Evidence records exact identities, ACLs, canaries, and command exits.

No such backend is configured in this environment. The pipeline fails closed
when `reviewer_mode=isolated_broker` lacks passing evidence.

## Residual risk

Manual supervised DSH can still read other files readable by the current user.
Manual review is therefore acceptable only when the user is actively
supervising and the bundle is sanitized.
