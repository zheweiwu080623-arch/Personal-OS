# Assessment Contract

> **STATUS**: PROPOSED  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Authority

Cairn owns external Assessment. Deterministic rules are primary. A model may
assist classification or explanation but cannot become the authority.

## 2. Required provenance

Each Assessment records:

- source item and revision refs;
- deterministic method/version;
- rule inputs and outputs;
- optional model output reference;
- confidence/uncertainty;
- rationale;
- validity/staleness;
- human override/feedback refs;
- created timestamp.

## 3. Classification

```text
RULE_DECISION
MODEL_ASSISTANCE
USER_DECISION
SYSTEM_INFERENCE
```

The classification is explicit; model output cannot be relabelled as rule or
user decision.

## 4. Model output

If used, record:

```text
method/version
input_refs
output_ref/hash
confidence (if available)
timestamp
used_by_deterministic_decision
```

## 5. Staleness and human override

- New source revision marks older Assessment stale.
- Assessment revisions are immutable.
- UOS Opportunity decisions preserve prior user state when Assessment changes.
- Human override records user authority; it does not mutate historical
  Assessment.

## 6. Prohibitions

- no model output as Approval;
- no model-generated `verified=true`;
- no score without method/rationale;
- no silent overwrite of Assessment references.
