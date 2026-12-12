# Personal OS Platform Contracts

> **Status**: `CONTRACT HARNESS ONLY — NO RUNTIME — NO INITIAL COMMIT`
>
> **Architecture baseline**: `POS-R2-FROZEN-20261108-R1`
>
> **F1 relationship**: implementation of the sealed F1 design is `NOT AUTHORIZED`.

This directory contains draft JSON Schema contracts, fixtures, and an offline acceptance suite for
the Personal OS platform layer. It is not a running Personal OS service and does not own Cairn,
University OS, Pigeon, or private personal data.

## Scope

The current harness covers eight schema families:

- module manifest and registry events;
- capability descriptors;
- module invocation and result;
- platform configuration;
- policy decisions;
- routing decisions.

It also verifies references to the separately sealed F1 contracts and their upstream manifest and
checksum ledger.

## Validate

Run from this directory:

```powershell
python -X utf8 tests/run_acceptance.py `
  --f1-package "<path-to-F1_FOUNDATION_CONTRACT_DESIGN_R1_20261108>" `
  --report-dir "<empty-report-directory>"
```

The suite must report `status: PASS`, 33 fixture cases, a passing four-entry exit-code matrix, and
zero denied network attempts.

## Non-claims

- No production service, executable module host, registry, policy engine, or model router exists.
- No schema is deployed.
- No personal data or credentials are part of this directory.
- The repository has no `HEAD`; all files are currently untracked.
- License and public distribution scope remain user decisions.
