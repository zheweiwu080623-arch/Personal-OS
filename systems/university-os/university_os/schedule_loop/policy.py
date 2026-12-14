"""Risk-based HITL policy for the Mini Collaboration Loop.

LOW risk (valid, additive-only) is applied automatically and recorded in the
event ledger. MEDIUM / HIGH risk is held and turned into a structured approval
request; the human decides through the console (M3) or the CLI.
"""

from __future__ import annotations

from . import validator as validator_mod


def classify(validation: dict) -> str:
    return validation.get("risk_level", "HIGH")


def apply_or_hold(
    store,
    changeset: dict,
    validation: dict,
    *,
    actor: str = "system",
) -> dict:
    changeset_id = changeset["changeset_id"]
    if validation.get("ok") and validation.get("risk_level") == "LOW":
        # Re-validate against the CURRENT ledger before auto-applying.  A LOW
        # verdict computed at propose time is not proof the proposal is still
        # safe after other changes were applied.
        fresh = validator_mod.validate_changeset(
            changeset, store.list_tasks(), store.list_blocks()
        )
        if fresh.get("ok") and fresh.get("risk_level") == "LOW":
            store.apply_changeset(
                changeset_id,
                decided_by=actor,
                decision_note="auto-applied by risk-based policy (LOW)",
            )
            store.append_event(
                "applied",
                actor,
                refs={"changeset_id": changeset_id},
                payload={"policy": "auto_low"},
            )
            return {"held": False, "state": "APPLIED", "changeset_id": changeset_id}
        validation = fresh
    store.update_changeset(changeset_id, {"status": "AwaitingApproval"})
    store.append_event(
        "approval_requested",
        actor,
        refs={"changeset_id": changeset_id},
        payload={
            "risk_level": validation.get("risk_level"),
            "errors": validation.get("errors", []),
            "warnings": validation.get("warnings", []),
        },
    )
    return {"held": True, "state": "AWAITING_APPROVAL", "changeset_id": changeset_id}
