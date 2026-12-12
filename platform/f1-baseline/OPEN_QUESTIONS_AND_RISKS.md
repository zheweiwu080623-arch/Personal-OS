# Open Questions and Risks

> **STATUS**: PROPOSED — RISKS RETAINED  
> **ARCHITECTURE_BASELINE**: `POS-R2-FROZEN-20261108-R1`  
> **IMPLEMENTATION_STATUS**: NOT IMPLEMENTED  
> **USER_ACCEPTANCE**: PENDING

## 1. Open questions

| ID | Question | Owner stage | Blocks design completion? |
|---|---|---|---|
| OQ-01 | Exact JSON Schema field set acceptance | user/F1 review | no; this is proposed |
| OQ-02 | Signature vs online validation proof | G0 | no |
| OQ-03 | Same-user ACL/AppContainer mechanism | G0 | no |
| OQ-04 | Evidence journal storage engine | implementation | no |
| OQ-05 | Production retention durations | F7/privacy | no |
| OQ-06 | Dashboard active deployment relationship | F4/F6 | no |
| OQ-07 | Pigeon outbox physical transport | F2/F6 | no |
| OQ-08 | Cairn Assessment model providers | F2 | no; method contract fixed |

## 2. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Schema designed around stale code | mismatch | implementation gap register; read-only source checks |
| Approval proof too abstract | implementation ambiguity | G0 explicit proof interface |
| Same-user Agent can read secrets | authorization weakness | ACL/AppContainer and online validation in G0 |
| Evidence view still mutable | false completion | journal/view separation and tests |
| Existing code auto-writes task status | ownership violation | required approval command path |
| Pigeon sends real data by accident | privacy leakage | synthetic-only guard |
| Dashboard code gets merged wholesale | regression | selective extraction only |
| Contract package treated as implementation authorization | scope breach | explicit gate statements |

## 3. Dependency conflict record

`DEP-01`: older Master Plan P1 design sequencing versus explicit current F1
Contract Design authorization.

Resolution:

- current task authorizes design only;
- no G0/T01/gate is marked PASS;
- implementation remains blocked.

## 4. Unknowns

- C0b runtime behavior;
- live Pigeon configuration;
- exact same-user isolation;
- future production retention;
- real target read adapter availability.
