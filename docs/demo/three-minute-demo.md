# Three-Minute Demonstration Script

## 0:00-0:30 — What Personal OS is

Explain that Personal OS separates:

- external information;
- personal state and evidence;
- Agent reasoning;
- authorized execution.

Point readers to the As-Is architecture and repository map.

## 0:30-1:00 — Show the publication boundary

Show that Personal-OS is the candidate canonical entry and that Cairn has a
public, MIT-licensed lineage. State clearly that the full branch is not approved
for public Push because University OS, Pigeon, Relay and the local prototypes
lack confirmed redistribution licenses.

Do not imply that a blocked public distribution means the local source does not
exist.

## 1:00-1:50 — Run component verification

Run:

```bash
node tests/run-portable.mjs
```

Show the migrated Cairn suite and `149/149` result. Explain that public
`7a8c82d` remains `126/126`, while the internal dirty overlay adds 23 test-file
entries and is still local evidence.

## 1:50-2:30 — Explain the engineering loop

Use the repository/module map to explain:

```text
isolated checkout -> implementation -> tests -> DSH review -> receipt -> human delivery decision
```

Label Agent Relay as a prototype, not a production runtime.

## 2:30-3:00 — State the next real milestone

The next milestone is an authorized end-to-end slice with:

- explicit task and acceptance criteria;
- exact approval where required;
- execution receipt;
- independent target verification;
- public-safe evidence.

Until that exists, the complete product workflow remains a planned target.
