# University OS State Transition API Contract

Version: `uos.task_completion.v1`  
Status: implemented, read-only  
Tool: `uos.task.completion`

## Request

```json
{
  "task_id": "uos-local-task-id"
}
```

The task identifier must resolve to a local University OS task. External Cairn
tasks remain read-only external snapshots and are not copied by this interface.

## Response

```json
{
  "schema": "uos.task_completion.v1",
  "task_id": "uos-local-task-id",
  "task_title": "Task title",
  "status": "DONE | PARTIAL | BLOCKED | UNKNOWN",
  "evidence_refs": ["ev_..."],
  "evidence": [
    {
      "id": "ev_...",
      "timestamp": "ISO-8601",
      "source": "registered-source-id",
      "source_type": "USER | GIT | FILESYSTEM | ...",
      "event": "event-type",
      "confidence": "CONFIRMED | HIGH | MEDIUM | LOW | CONFLICTED",
      "status": "ACTIVE | SUPERSEDED | STALE | REJECTED",
      "subject": "subject"
    }
  ],
  "observation_time": "ISO-8601",
  "status_change_reason": "human-readable evidence-based reason",
  "confidence": "CONFIRMED | HIGH | MEDIUM | LOW | null",
  "uncertainty": {
    "missing_evidence": [],
    "freshness_gaps": [],
    "conflicts": []
  },
  "source_freshness": [],
  "transition_history": [],
  "transition_history_status": "RECORDED | NO_TRANSITION_RECORDED",
  "completion_authority": "evidence+criteria",
  "proposed_transition": {
    "from": "current-local-task-status",
    "to": "DONE | PARTIAL | BLOCKED | UNKNOWN",
    "reason": "evidence-based reason",
    "applied": false
  }
}
```

## Status Semantics

| Status | Meaning |
| --- | --- |
| `DONE` | Every required completion criterion has qualifying evidence above its minimum confidence. |
| `PARTIAL` | At least one required criterion is satisfied, but others remain unknown. |
| `BLOCKED` | At least one required criterion has explicit negative evidence. |
| `UNKNOWN` | No criteria, no qualifying evidence, or unresolved conflicts. Missing evidence never becomes “zero remaining work.” |

## Read-Only Invariants

1. The call must not modify task status, task fields, observations, evidence, or
   criteria.
2. `proposed_transition.applied` is always `false`.
3. `DONE` requires direct evidence and declared criteria.
4. Agent self-report, notification state, “candidate task,” or a task field
   claiming done cannot satisfy completion alone.
5. Conflicted evidence keeps the result uncertain.
6. Unregistered evidence sources produce an `UNREGISTERED` freshness gap.
7. The generic protocol audit log records the invocation, as it does for every
   tool call; that audit does not change domain authority.

## Permissions

* Permission: `green`
* `writes: false`
* Present in the audited MCP read-only allowlist
* No approval identifier is required

## Transition History

The response includes recorded task status history and status changes on
observations explicitly linked to the task. If no history is stored, the
interface returns an empty list and
`transition_history_status=NO_TRANSITION_RECORDED`; it does not invent history.

## Source Freshness

`source_freshness` carries the registered source’s:

* transport status;
* content freshness;
* completeness boundary;
* last successful pull;
* last new-content time;
* last attempted poll;
* device offline state when applicable.

The response never treats an unavailable, disabled, offline, or unregistered
source as complete.

## Cairn Integration Boundary

This task delivers the University OS interface contract only. A later Cairn
integration task may consume the result, but no Cairn code is changed here and
no external task completion is written back.

