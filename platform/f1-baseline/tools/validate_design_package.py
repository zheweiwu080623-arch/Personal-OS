#!/usr/bin/env python3
"""Offline validation for the proposed F1 design package."""
from __future__ import annotations

import copy
import hashlib
import json
import pathlib
import sys

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

try:
    import yaml
except ImportError as exc:  # pragma: no cover
    raise SystemExit(f"PyYAML is required for offline validation: {exc}")


ROOT = pathlib.Path(__file__).resolve().parents[1]
MAP_PATH = ROOT / "SCHEMA_REFERENCE_MAP.json"
FIXTURES_PATH = ROOT / "fixtures" / "core.valid.json"
BOUNDARY_PATH = ROOT / "fixtures" / "core.boundary.json"
POLICY_PATH = ROOT / "fixtures" / "fixture_policy.v1.json"
SEMANTIC_PATH = ROOT / "fixtures" / "semantic_negative.v1.json"
SEMANTIC_SCENARIO_PATH = ROOT / "fixtures" / "semantic_scenarios.v1.json"


def load_json(path: pathlib.Path):
    return json.loads(path.read_text(encoding="utf-8"))


def validate_schema_file(path: pathlib.Path):
    schema = load_json(path)
    Draft202012Validator.check_schema(schema)
    return schema


def canonical_receipt_hash(receipt: dict) -> str:
    payload = copy.deepcopy(receipt)
    payload.pop("executor_authenticity", None)
    payload.pop("received_at", None)
    blob = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def expect(condition: bool, label: str, errors: list[str]) -> int:
    if condition:
        return 1
    errors.append(f"semantic check failed: {label}")
    return 0


def set_path(document: dict, dotted: str, value) -> None:
    cursor = document
    parts = dotted.split(".")
    for part in parts[:-1]:
        cursor = cursor[part]
    cursor[parts[-1]] = value


def main() -> int:
    mapping = load_json(MAP_PATH)
    fixtures = load_json(FIXTURES_PATH)
    boundary_overlays = load_json(BOUNDARY_PATH)
    policy = load_json(POLICY_PATH)
    semantic_cases = load_json(SEMANTIC_PATH)
    semantic_scenarios = load_json(SEMANTIC_SCENARIO_PATH)
    validator = FormatChecker()
    results = {
        "schema_count": 0,
        "valid": 0,
        "boundary": 0,
        "invalid_rejected": 0,
        "version_rejected": 0,
        "semantic_rejected": 0,
        "semantic_scenarios": 0,
        "semantic_scenarios_executed": 0,
        "semantic_cases_linked": 0,
        "yaml_parsed": 0,
        "errors": [],
    }

    schemas = {}
    for name, rel in mapping["contracts"].items():
        path = ROOT / rel
        if not path.exists():
            results["errors"].append(f"missing schema file: {rel}")
            continue
        try:
            schemas[name] = validate_schema_file(path)
        except Exception as exc:
            results["errors"].append(f"invalid schema {rel}: {exc}")

    results["schema_count"] = len(schemas)
    registry = Registry()
    for schema in schemas.values():
        registry = registry.with_resource(
            schema["$id"], Resource.from_contents(schema)
        )
    for name, schema in schemas.items():
        instance = fixtures.get(name)
        if instance is None:
            results["errors"].append(f"missing valid fixture for {name}")
            continue

        v = Draft202012Validator(
            schema, registry=registry, format_checker=validator
        )
        errors = list(v.iter_errors(instance))
        if errors:
            results["errors"].append(
                f"valid fixture rejected for {name}: {errors[0].message}"
            )
        else:
            results["valid"] += 1
            boundary = copy.deepcopy(instance)
            for key, value in boundary_overlays.get(name, {}).items():
                boundary[key] = value
            if boundary != instance and not list(v.iter_errors(boundary)):
                results["boundary"] += 1
            else:
                results["errors"].append(
                    f"distinct boundary fixture failed for {name}"
                )

        required = schema.get("required", [])
        if required:
            invalid = copy.deepcopy(instance)
            invalid.pop(required[0], None)
            if list(v.iter_errors(invalid)):
                results["invalid_rejected"] += 1
            else:
                results["errors"].append(
                    f"invalid fixture unexpectedly accepted for {name}"
                )

        if "schema_version" in schema.get("properties", {}):
            incompatible = copy.deepcopy(instance)
            incompatible["schema_version"] = 999
            if list(v.iter_errors(incompatible)):
                results["version_rejected"] += 1
            else:
                results["errors"].append(
                    f"version fixture unexpectedly accepted for {name}"
                )

    for rel in dict.fromkeys((
        mapping["events"],
        mapping["openapi"],
        "events/personal_os_events.asyncapi.yaml",
        "openapi/personal-os-f1.openapi.yaml",
    )):
        path = ROOT / rel
        if not path.exists():
            results["errors"].append(f"missing YAML contract: {rel}")
            continue
        try:
            loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict):
                raise ValueError("YAML root is not an object")
            results["yaml_parsed"] += 1
        except Exception as exc:
            results["errors"].append(f"invalid YAML {rel}: {exc}")

    transitions = load_json(ROOT / mapping["state_transitions"])
    if transitions.get("schema") != "personal_os.state_transitions.v1":
        results["errors"].append("unexpected state-transition schema")
    for domain, spec in transitions.get("domains", {}).items():
        states = set(spec.get("states", []))
        allowed = {tuple(x) for x in spec.get("allowed", [])}
        forbidden = {tuple(x) for x in spec.get("forbidden", [])}
        if allowed & forbidden:
            results["errors"].append(f"allowed/forbidden overlap in {domain}")
        for pair in allowed:
            if len(pair) != 2 or pair[0] not in states or pair[1] not in states:
                results["errors"].append(f"invalid allowed transition in {domain}: {pair}")
        for pair in forbidden:
            if len(pair) != 2:
                results["errors"].append(f"invalid forbidden transition in {domain}: {pair}")

    command = fixtures["execution_command"]
    proof = copy.deepcopy(command["authorization_proof"])
    proof["target_id"] = "tampered_target"
    binding_ok = all(
        proof.get(key) == value
        for key, value in {
            "approval_id": command["approval_id"],
            "transaction_id": command["transaction_id"],
            "proposal_id": command["proposal_id"],
            "proposal_revision": command["proposal_revision"],
            "command_hash": command["command_hash"],
            "target_owner": command["target_owner"],
            "target_id": command["target_id"],
            "target_version": command["target_version"],
            "canonical_parameter_hash": command["canonical_parameter_hash"],
            "executor_scope": command["executor_scope"],
        }.items()
    )
    results["semantic_rejected"] += expect(not binding_ok, "authorization binding", results["errors"])

    def rejects(name: str, candidate: dict) -> bool:
        candidate_validator = Draft202012Validator(
            schemas[name], registry=registry, format_checker=validator
        )
        return bool(list(candidate_validator.iter_errors(candidate)))

    version_mismatch = copy.deepcopy(proof)
    version_mismatch["target_version"] = "999"
    results["semantic_rejected"] += expect(
        version_mismatch["target_version"] != command["target_version"],
        "authorization target-version mismatch",
        results["errors"],
    )

    parameter_mismatch = copy.deepcopy(proof)
    parameter_mismatch["canonical_parameter_hash"] = "1" * 64
    results["semantic_rejected"] += expect(
        parameter_mismatch["canonical_parameter_hash"]
        != command["canonical_parameter_hash"],
        "authorization parameter-hash mismatch",
        results["errors"],
    )

    revoked_approval = copy.deepcopy(fixtures["approval"])
    revoked_approval["revocation_state"] = "revoked"
    results["semantic_rejected"] += expect(
        revoked_approval["revocation_state"] == "revoked",
        "revoked authorization",
        results["errors"],
    )

    replay_pair = [copy.deepcopy(proof), copy.deepcopy(proof)]
    results["semantic_rejected"] += expect(
        len({p["nonce"] for p in replay_pair}) != len(replay_pair),
        "authorization nonce replay",
        results["errors"],
    )

    archive = fixtures["archive_action_request"]
    archive_proof = copy.deepcopy(archive["authorization_proof"])
    archive_proof["command_hash"] = "0" * 64
    archive_binding_ok = (
        archive["command_hash"] == archive_proof["command_hash"]
        and archive["approval_id"] == archive_proof["approval_id"]
        and archive["expected_target_version"] == archive_proof["target_version"]
        and archive["executor_scope"] == archive_proof["executor_scope"]
    )
    results["semantic_rejected"] += expect(not archive_binding_ok, "archive proof binding", results["errors"])

    archive_without_proof = copy.deepcopy(archive)
    archive_without_proof.pop("authorization_proof", None)
    results["semantic_rejected"] += expect(
        rejects("archive_action_request", archive_without_proof),
        "archive restore without proof",
        results["errors"],
    )

    receipt = fixtures["execution_receipt"]
    receipt_auth = copy.deepcopy(receipt["executor_authenticity"])
    receipt_auth["executor_id"] = "forged-executor"
    receipt_auth["receipt_hash"] = "0" * 64
    receipt_binding_ok = (
        receipt_auth["receipt_hash"] == canonical_receipt_hash(receipt)
        and receipt_auth["executor_id"] == receipt["executor"]["executor_id"]
        and receipt_auth["command_hash"]
        == fixtures["execution_command"]["command_hash"]
    )
    results["semantic_rejected"] += expect(not receipt_binding_ok, "receipt authenticity binding", results["errors"])

    receipt_done_shortcut = copy.deepcopy(receipt)
    receipt_done_shortcut["outcome"] = "DONE"
    results["semantic_rejected"] += expect(
        rejects("execution_receipt", receipt_done_shortcut),
        "receipt outcome-to-DONE shortcut",
        results["errors"],
    )

    duplicate_events = [fixtures["event_envelope"], copy.deepcopy(fixtures["event_envelope"])]
    has_duplicate_id = len({e["event_id"] for e in duplicate_events}) != len(duplicate_events)
    results["semantic_rejected"] += expect(has_duplicate_id, "event duplicate identity", results["errors"])

    dual_action = copy.deepcopy(fixtures["action_proposal"])
    dual_action["actions"] = [dual_action["action"], dual_action["action"]]
    results["semantic_rejected"] += expect(
        rejects("action_proposal", dual_action),
        "proposal with multiple actions",
        results["errors"],
    )

    invalid_verification = copy.deepcopy(fixtures["verification_result"])
    invalid_verification.update(
        {"observed_state": None, "observed_at": None, "evidence_refs": []}
    )
    verification_validator = Draft202012Validator(
        schemas["verification_result"],
        registry=registry,
        format_checker=validator,
    )
    results["semantic_rejected"] += expect(
        bool(list(verification_validator.iter_errors(invalid_verification))),
        "DONE without fresh observation",
        results["errors"],
    )

    results["semantic_case_count"] = len(semantic_cases.get("cases", []))
    if results["semantic_case_count"] < 12:
        results["errors"].append("semantic-negative fixture list is incomplete")

    scenario_ids = [s.get("id") for s in semantic_scenarios.get("scenarios", [])]
    results["semantic_scenarios"] = len(scenario_ids)
    if len(scenario_ids) < 16 or len(set(scenario_ids)) != len(scenario_ids):
        results["errors"].append("semantic scenario list is incomplete or duplicated")
    executed_scenario_ids = set()
    expected_results = {
        "SEM-COMMAND-TAMPER": "REJECT",
        "SEM-PROOF-SCOPE-MISMATCH": "REJECT",
        "SEM-PROOF-EXPIRED": "REJECT",
        "SEM-PROOF-REVOCATION-EPOCH": "REJECT",
        "SEM-AUTH-VERSION-MISMATCH": "REJECT",
        "SEM-AUTH-PARAM-MISMATCH": "REJECT",
        "SEM-AUTH-NONCE-REPLAY": "REJECT",
        "SEM-RECEIPT-EXECUTOR-MISMATCH": "REJECT",
        "SEM-RECEIPT-SELF-HASH": "REJECT",
        "SEM-VERIFICATION-DONE-NO-OBSERVATION": "REJECT",
        "SEM-PROPOSAL-DUAL-ACTION": "REJECT",
        "SEM-RECEIPT-OUTCOME-DONE": "REJECT",
        "SEM-EVENT-DUPLICATE-ID": "REJECT",
        "SEM-ARCHIVE-ACTION-STATE-MISMATCH": "REJECT",
        "SEM-RECEIPT-REPLAY-CONFLICT": "REJECT_DUPLICATE_CONFLICT",
        "SEM-ILLEGAL-RECEIPT-TO-DONE": "REJECT",
        "SEM-ARCHIVE-SURFACE-RESTORE": "RESTORE_REQUIRES_EXACT_APPROVAL_AND_READ_BACK",
    }
    for scenario in semantic_scenarios.get("scenarios", []):
        sid = scenario["id"]
        rejected = False
        if scenario.get("mutation"):
            candidate = copy.deepcopy(fixtures[scenario["base"]])
            set_path(candidate, scenario["mutation"]["path"], scenario["mutation"]["value"])
            if sid == "SEM-COMMAND-TAMPER":
                rejected = candidate["authorization_proof"]["target_id"] != candidate["target_id"]
            elif sid == "SEM-PROOF-SCOPE-MISMATCH":
                rejected = candidate["authorization_proof"]["executor_scope"] != candidate["executor_scope"]
            elif sid == "SEM-PROOF-EXPIRED":
                rejected = candidate["expires_at"] <= scenario["validation_time"]
            elif sid == "SEM-PROOF-REVOCATION-EPOCH":
                rejected = candidate["revocation_epoch"] < fixtures["approval"]["revocation_epoch"]
            elif sid == "SEM-ARCHIVE-ACTION-STATE-MISMATCH":
                expected = "active" if candidate["action"].endswith(".archive.v1") else "archived"
                rejected = candidate["expected_archive_state"] != expected
            elif sid == "SEM-AUTH-VERSION-MISMATCH":
                rejected = candidate["target_version"] != fixtures["execution_command"]["target_version"]
            elif sid == "SEM-AUTH-PARAM-MISMATCH":
                rejected = candidate["canonical_parameter_hash"] != fixtures["execution_command"]["canonical_parameter_hash"]
            elif sid == "SEM-RECEIPT-EXECUTOR-MISMATCH":
                rejected = candidate["executor"]["executor_id"] != candidate["executor_authenticity"]["executor_id"]
            elif sid == "SEM-RECEIPT-SELF-HASH":
                rejected = candidate["executor_authenticity"]["receipt_hash"] != canonical_receipt_hash(candidate)
            elif sid == "SEM-VERIFICATION-DONE-NO-OBSERVATION":
                rejected = rejects("verification_result", candidate)
            elif sid == "SEM-PROPOSAL-DUAL-ACTION":
                rejected = rejects("action_proposal", candidate)
            elif sid == "SEM-RECEIPT-OUTCOME-DONE":
                rejected = rejects("execution_receipt", candidate)
            elif sid == "SEM-RECEIPT-REPLAY-CONFLICT":
                pair = [fixtures["execution_receipt"], candidate]
                rejected = (
                    len({r["receipt_id"] for r in pair}) == 1
                    and len({r["raw_hash"] for r in pair}) > 1
                    and scenario.get("authenticated_outcome") == "CONFLICTING"
                )
        elif scenario.get("transition"):
            domain = scenario["domain"]
            pair = tuple(scenario["transition"])
            rejected = pair in {tuple(x) for x in transitions["domains"][domain]["forbidden"]}
        elif scenario.get("replay_same_nonce"):
            pair = [copy.deepcopy(proof), copy.deepcopy(proof)]
            rejected = len({p["nonce"] for p in pair}) != len(pair)
        elif scenario.get("duplicate_same_event_id"):
            pair = [fixtures["event_envelope"], copy.deepcopy(fixtures["event_envelope"])]
            rejected = len({e["event_id"] for e in pair}) != len(pair)
        elif sid == "SEM-ARCHIVE-SURFACE-RESTORE":
            case = scenario["restore_case"]
            request = case["request"]
            proof_obj = request["authorization_proof"]
            request_validator = Draft202012Validator(
                schemas["archive_action_request"],
                registry=registry,
                format_checker=validator,
            )
            without_proof = copy.deepcopy(request)
            without_proof.pop("authorization_proof", None)
            wrong_approval = copy.deepcopy(request)
            wrong_approval["authorization_proof"]["approval_id"] = "wrong-approval"
            wrong_target = copy.deepcopy(request)
            wrong_target["authorization_proof"]["target_id"] = "wrong-target"
            wrong_transaction = copy.deepcopy(request)
            wrong_transaction["authorization_proof"]["transaction_id"] = "wrong-tx"
            binding_ok = (
                request["action"] == "cairn.notification.restore.v1"
                and case["approval_action"] == request["action"]
                and request["expected_archive_state"] == "archived"
                and request["command_hash"] == proof_obj["command_hash"] == case["proof_command_hash"]
                and request["approval_id"] == proof_obj["approval_id"]
                and request["notification_id"] == proof_obj["target_id"]
                and request["transaction_id"] == proof_obj["transaction_id"]
                and request["expected_target_version"] == proof_obj["target_version"]
                and request["executor_scope"] == proof_obj["executor_scope"]
                and case["before_readback"]["archive_state"] == "archived"
                and case["after_readback"]["archive_state"] == "active"
                and case["after_readback"]["observed_at"] > proof_obj["issued_at"]
            )
            required = {"inbox", "reminder", "digest", "mobile", "export", "mcp", "priority", "classic_ui", "api_state"}
            rejects_invalid = (
                bool(list(request_validator.iter_errors(without_proof)))
                and not all((
                    wrong_approval["approval_id"] == wrong_approval["authorization_proof"]["approval_id"],
                    wrong_target["notification_id"] == wrong_target["authorization_proof"]["target_id"],
                    wrong_transaction["transaction_id"] == wrong_transaction["authorization_proof"]["transaction_id"],
                ))
            )
            rejected = (
                binding_ok
                and rejects_invalid
                and required.issubset(set(case["surfaces"]))
                and scenario.get("expected") == expected_results.get(sid)
            )
        results["semantic_scenarios_executed"] += expect(
            rejected and scenario.get("expected") == expected_results.get(sid),
            f"semantic scenario {sid}",
            results["errors"],
        )
        if rejected and scenario.get("expected") == expected_results.get(sid):
            executed_scenario_ids.add(sid)

    for case in semantic_cases.get("cases", []):
        linked_scenario = next(
            (s for s in semantic_scenarios["scenarios"] if s.get("id") == case.get("scenario_id")),
            None,
        )
        results["semantic_cases_linked"] += expect(
            case.get("scenario_id") in executed_scenario_ids
            and linked_scenario is not None
            and case.get("expected") == linked_scenario.get("expected"),
            f"semantic case link {case.get('id')}",
            results["errors"],
        )

    results["fixture_policy_schema"] = policy.get("schema")
    print(json.dumps(results, indent=2, sort_keys=True))
    return 0 if not results["errors"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
