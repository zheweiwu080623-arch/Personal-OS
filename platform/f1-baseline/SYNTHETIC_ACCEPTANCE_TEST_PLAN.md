# Synthetic Acceptance Test Plan

> **STATUS**: PROPOSED — NOT RUN  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Isolation

- temporary data roots;
- random ports;
- isolated synthetic provider;
- no real credentials/data;
- frozen version and dirty hashes recorded;
- sanitized logs;
- cleanup proof.

## 2. Core scenarios

| ID | Scenario | Expected |
|---|---|---|
| F1T-01 | synthetic SourceItem -> Assessment | immutable source/revision/Assessment refs |
| F1T-02 | Assessment revision supersedes old | Opportunity marked stale, no user-decision overwrite |
| F1T-03 | Proposal revision mismatch Approval | reject |
| F1T-04 | concurrent Approval consume | one success |
| F1T-05 | crash before dispatch commit | no burned Approval |
| F1T-06 | crash after dispatch commit | same command replay |
| F1T-07 | duplicate Executor command | one target mutation |
| F1T-08 | forged/unsigned Receipt | rejected |
| F1T-09 | target mismatch | NOT_DONE |
| F1T-10 | target read unavailable | UNKNOWN |
| F1T-11 | Receipt APPLIED but target unchanged | not DONE |
| F1T-12 | archive active surfaces | all required surfaces suppress |
| F1T-13 | explicit archived lookup/restore | authorized result |
| F1T-14 | restore without exact approval | rejected |
| F1T-15 | Pigeon delivery submitted | transaction not DONE |
| F1T-16 | invalid/unsupported schema version | quarantined |
| F1T-17 | duplicate outbox/inbox event | no duplicate effect |
| F1T-18 | cleanup after evidence sealing | verified no synthetic residue |

## 3. Contract fixture validation

Offline script:

```text
python tools/validate_design_package.py
```

Must validate:

- JSON Schemas;
- valid fixtures;
- expected invalid fixtures;
- boundary fixtures;
- version incompatibility fixtures;
- YAML parse.

## 4. Not allowed

- connecting to current Cairn port 3210;
- Pigeon live mailbox;
- real notification/task/calendar/email;
- new Executor implementation;
- model/network calls.
