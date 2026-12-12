# Expected Demo Results

## Cairn in the monorepo

| Check | Expected |
| --- | --- |
| Test command exit | `0` |
| Internal test-file invocations | `149` |
| Passing invocations | `149` |
| Failing invocations | `0` |
| Health endpoint | `ok: true` |

The count is test-file invocations, not assertion count.

## Personal-OS repository validation

The documentation validator should pass:

- all required monorepo docs exist;
- internal Markdown links resolve;
- `components.json` matches the v3 schema and repository invariants;
- `VERSION` matches the component registry release;
- no local absolute user path or credential-shaped value is present;
- the missing Master Plan source remains explicitly `Needs Review`.

## Not expected

- a public distribution approval for every private component;
- a live Pigeon execution environment or credentials;
- a production approval/execution chain;
- a completed research benchmark;
- a claim that Cairn and University OS form one deployed runtime.
