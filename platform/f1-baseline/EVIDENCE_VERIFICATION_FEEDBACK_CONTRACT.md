# Evidence, Verification and Feedback Contract

> **STATUS**: PROPOSED  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Separation

```text
ExecutionReceipt
  -> EventLog append
  -> Evidence observation
  -> independent VerificationResult
  -> explicit Feedback
```

A Receipt is not Evidence; Evidence is not verified FACT; Verification is not
Feedback.

## 2. EventLog

Event envelopes are append-only. Corrections append a new event and change a
projection only; historical events remain.

## 3. Evidence

Raw producer evidence remains immutable in an append-only journal. UOS may keep
a derived mutable view for status/indexes, but it must reference the immutable
journal record and version.

Evidence fields:

- source;
- subject/target;
- transaction/command/receipt refs;
- provenance;
- confidence;
- observed timestamp;
- content/raw hash;
- status/version.

## 4. Verification

The verifier:

- independently reads target owner state;
- compares expected and observed version/state;
- records query/read method;
- emits `DONE | NOT_DONE | PARTIAL | UNKNOWN`;
- stores freshness and evidence refs;
- never borrows Executor success.

Operational `BLOCKED` is not a verification verdict.

## 5. Feedback

Feedback:

- is explicitly user-attributed;
- links transaction/verification;
- states whether it affects one transaction or future behavior;
- preserves preference scope/decay;
- never rewrites historical Evidence.

Model-inferred preference remains system inference and requires a separate
memory/proposal path.
