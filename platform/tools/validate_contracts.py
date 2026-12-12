#!/usr/bin/env python3
"""Offline validator for the Personal OS VS-01A module-contract package."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import socket
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import ValidationError
from referencing import Registry, Resource


DRAFT_2020_12 = "https://json-schema.org/draft/2020-12/schema"
EXPECTED_F1_MANIFEST_SHA256 = (
    "C99C671D67B90393468882789BD1C83DC0B33B3A808F1994A869D22430A0585F"
)
EXPECTED_F1_SUMS_SHA256 = (
    "718CFC3C41285B61A0CA24402731EBA03E9C648CBF185F3292BA440B5B1D2A9C"
)
EXPECTED_SCHEMAS = (
    "module-manifest.v1.schema.json",
    "capability-descriptor.v1.schema.json",
    "module-invocation.v1.schema.json",
    "module-result.v1.schema.json",
    "module-registry-event.v1.schema.json",
    "platform-config.v1.schema.json",
    "policy-decision.v1.schema.json",
    "routing-decision.v1.schema.json",
)
EXPECTED_IDS = {
    name: f"https://personal-os.local/platform/contracts/v1/{name}"
    for name in EXPECTED_SCHEMAS
}
F1_REQUIRED_CONTRACTS = (
    "typed_ref",
    "error",
    "approval",
    "execution_receipt",
    "evidence",
    "verification_result",
)

_NETWORK_ATTEMPTS = 0


def _deny_network(*_args: Any, **_kwargs: Any) -> None:
    global _NETWORK_ATTEMPTS
    _NETWORK_ATTEMPTS += 1
    raise RuntimeError("NETWORK_DENIED: VS-01A validation is offline-only")


# The validator is an offline component. Refuse socket and DNS use before any
# schema validation can accidentally attempt remote reference resolution.
socket.socket.connect = _deny_network  # type: ignore[method-assign]
socket.socket.connect_ex = _deny_network  # type: ignore[method-assign]
socket.create_connection = _deny_network  # type: ignore[assignment]
socket.getaddrinfo = _deny_network  # type: ignore[assignment]


class UnsupportedContract(RuntimeError):
    """Raised for an unsupported schema generation or F1 binding."""


def _load_json_file(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _walk_refs(value: Any) -> Iterable[str]:
    if isinstance(value, dict):
        for key, child in value.items():
            if key == "$ref" and isinstance(child, str):
                yield child
            else:
                yield from _walk_refs(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_refs(child)


def _walk_objects(value: Any) -> Iterable[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_objects(child)


def _leaf_errors(error: ValidationError) -> Iterable[ValidationError]:
    if error.context:
        for child in error.context:
            yield from _leaf_errors(child)
    else:
        yield error


def _classify_leaf(error: ValidationError) -> str:
    if error.validator == "required":
        return "MISSING_REQUIRED"
    if error.validator == "type":
        return "WRONG_TYPE"
    if error.validator == "additionalProperties":
        return "UNEXPECTED_PROPERTY"
    if error.validator in {
        "const",
        "enum",
        "pattern",
        "format",
        "minimum",
        "maximum",
        "minItems",
        "maxItems",
        "minLength",
        "maxLength",
        "uniqueItems",
        "not",
        "anyOf",
        "oneOf",
        "allOf",
    }:
        return "UNEXPECTED_VALUE"
    return "OTHER_VALIDATION_ERROR"


def _normalize_errors(errors: list[ValidationError]) -> list[dict[str, Any]]:
    rows: dict[tuple[str, str, str], dict[str, Any]] = {}
    for error in errors:
        for leaf in _leaf_errors(error):
            row = {
                "code": _classify_leaf(leaf),
                "path": "/".join(str(part) for part in leaf.absolute_path) or "$",
                "validator": str(leaf.validator),
                "schema_path": "/".join(
                    str(part) for part in leaf.absolute_schema_path
                ),
            }
            rows[(row["code"], row["path"], row["schema_path"])] = row
    return [rows[key] for key in sorted(rows)]


def _read_ledger(path: Path) -> dict[str, str]:
    ledger: dict[str, str] = {}
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line:
            continue
        match = re.fullmatch(r"([A-Fa-f0-9]{64})  (.+)", line)
        if match is None:
            raise RuntimeError(f"SHA256SUMS malformed at line {line_number}")
        digest, relative = match.groups()
        if relative in ledger:
            raise RuntimeError(f"SHA256SUMS duplicate entry: {relative}")
        ledger[relative] = digest.upper()
    return ledger


def _resolve_local_path(root: Path, relative: str) -> Path:
    root = root.resolve()
    candidate = (root / relative).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise RuntimeError(f"path escapes root: {relative}") from exc
    return candidate


def _verify_f1_package(
    f1_package: Path,
    fixture_index_dir: Path,
    expected_manifest_sha256: str,
    expected_sums_sha256: str,
) -> tuple[dict[str, Any], Registry]:
    if not f1_package.is_dir():
        raise UnsupportedContract(f"F1 package not found: {f1_package}")

    manifest_path = f1_package / "MANIFEST.json"
    sums_path = f1_package / "SHA256SUMS.txt"
    if not manifest_path.is_file() or not sums_path.is_file():
        raise UnsupportedContract("F1 manifest or checksum ledger is missing")

    manifest_sha256 = _sha256_file(manifest_path)
    sums_sha256 = _sha256_file(sums_path)
    if manifest_sha256 != expected_manifest_sha256.upper():
        raise UnsupportedContract("F1 source manifest hash is not the accepted baseline")
    if sums_sha256 != expected_sums_sha256.upper():
        raise UnsupportedContract("F1 checksum ledger hash is not the accepted baseline")

    manifest = _load_json_file(manifest_path)
    manifest_files = manifest.get("files")
    if not isinstance(manifest_files, list) or len(manifest_files) != 85:
        raise UnsupportedContract("F1 manifest file inventory is not the accepted 85")

    hash_failures: list[str] = []
    for row in manifest_files:
        relative = row.get("path")
        expected_hash = row.get("sha256")
        if not isinstance(relative, str) or not isinstance(expected_hash, str):
            hash_failures.append("MALFORMED_MANIFEST_ROW")
            continue
        path = _resolve_local_path(f1_package, relative)
        if not path.is_file():
            hash_failures.append(f"missing:{relative}")
            continue
        if _sha256_file(path) != expected_hash.upper():
            hash_failures.append(f"hash:{relative}")
        if path.stat().st_size != row.get("bytes"):
            hash_failures.append(f"bytes:{relative}")

    ledger = _read_ledger(sums_path)
    manifest_paths = {row["path"] for row in manifest_files}
    if set(ledger) != manifest_paths | {"MANIFEST.json"}:
        hash_failures.append("ledger_inventory_mismatch")
    for row in manifest_files:
        if ledger.get(row["path"]) != row["sha256"].upper():
            hash_failures.append(f"ledger:{row['path']}")
    if ledger.get("MANIFEST.json") != manifest_sha256:
        hash_failures.append("ledger:MANIFEST.json")
    if hash_failures:
        raise UnsupportedContract(
            "F1 package integrity failure: " + ", ".join(sorted(hash_failures))
        )

    reference_map_path = fixture_index_dir / "f1-reference-map.v1.json"
    reference_map = _load_json_file(reference_map_path)
    contract_rows = {
        row.get("name"): row for row in reference_map.get("contracts", [])
    }
    if set(contract_rows) != set(F1_REQUIRED_CONTRACTS):
        raise UnsupportedContract("F1 reference map does not contain the required six contracts")

    registry = Registry()
    contract_results: list[dict[str, Any]] = []
    for name in F1_REQUIRED_CONTRACTS:
        row = contract_rows[name]
        relative = row.get("file")
        expected_id = row.get("schema_id")
        if not isinstance(relative, str) or not isinstance(expected_id, str):
            raise UnsupportedContract(f"Malformed F1 reference row: {name}")
        schema_path = _resolve_local_path(f1_package, relative)
        schema = _load_json_file(schema_path)
        if schema.get("$schema") != DRAFT_2020_12:
            raise UnsupportedContract(f"Unsupported F1 schema draft: {name}")
        if schema.get("$id") != expected_id:
            raise UnsupportedContract(f"F1 schema ID mismatch: {name}")
        Draft202012Validator.check_schema(schema)
        required = set(schema.get("required", []))
        expected_fields = set(row.get("required_semantics", []))
        if not expected_fields.issubset(required):
            raise UnsupportedContract(f"F1 required semantics drift: {name}")
        registry = registry.with_resource(
            expected_id, Resource.from_contents(schema)
        )
        contract_results.append(
            {
                "name": name,
                "schema_id": expected_id,
                "required_semantics_checked": len(expected_fields),
                "status": "PASS",
            }
        )

    yaml_available = importlib.util.find_spec("yaml") is not None
    report = {
        "manifest_sha256": manifest_sha256,
        "checksum_ledger_sha256": sums_sha256,
        "manifest_files_checked": len(manifest_files),
        "ledger_entries": len(ledger),
        "required_schemas_checked": len(contract_results),
        "contracts": contract_results,
        "full_f1_package_validator": {
            "status": "NOT_RUN",
            "reason": "PY_YAML_AVAILABILITY_NOT_ASSUMED",
            "pyyaml_available": yaml_available,
            "claim": "F1_FULL_SEMANTIC_VALIDATION_NOT_CLAIMED",
        },
    }
    return report, registry


def _load_platform_schemas(
    contracts_root: Path,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    errors: list[str] = []
    actual = {
        path.name for path in contracts_root.glob("*.schema.json") if path.is_file()
    }
    expected = set(EXPECTED_SCHEMAS)
    if actual != expected:
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        errors.append(f"SCHEMA_INVENTORY_MISSING:{','.join(missing)}")
        errors.append(f"SCHEMA_INVENTORY_EXTRA:{','.join(extra)}")

    schemas: dict[str, dict[str, Any]] = {}
    for name in EXPECTED_SCHEMAS:
        path = contracts_root / name
        if not path.is_file():
            continue
        try:
            schema = _load_json_file(path)
        except Exception as exc:
            errors.append(f"INVALID_JSON:{name}:{type(exc).__name__}")
            continue
        if schema.get("$schema") != DRAFT_2020_12:
            raise UnsupportedContract(f"Unsupported schema draft: {name}")
        if schema.get("$id") != EXPECTED_IDS[name]:
            errors.append(f"SCHEMA_ID_MISMATCH:{name}")
        try:
            Draft202012Validator.check_schema(schema)
        except Exception as exc:
            errors.append(f"INVALID_SCHEMA:{name}:{type(exc).__name__}")
        schemas[name] = schema
    return schemas, errors


def _secret_scan(root: Path) -> dict[str, Any]:
    patterns = {
        "PRIVATE_KEY_BLOCK": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
        "AWS_ACCESS_KEY": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        "BEARER_TOKEN": re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{24,}\b"),
        "LONG_HEX_SECRET_VALUE": re.compile(
            r"""["'](?:api[_-]?key|token|password|secret)["']\s*:\s*["'][A-Fa-f0-9]{40,}["']""",
            re.IGNORECASE,
        ),
    }
    findings: list[dict[str, str]] = []
    files = 0
    for path in sorted(root.rglob("*.json")):
        if not path.is_file():
            continue
        files += 1
        text = path.read_text(encoding="utf-8")
        for name, pattern in patterns.items():
            if pattern.search(text):
                findings.append(
                    {
                        "code": name,
                        "path": path.relative_to(root).as_posix(),
                    }
                )
    return {
        "files_scanned": files,
        "patterns_checked": len(patterns),
        "findings": findings,
        "status": "PASS" if not findings else "FAIL",
    }


def _custom_check(name: str, instance: dict[str, Any]) -> list[dict[str, str]]:
    if name == "REJECT_SELF_DEPENDENCY":
        module_id = instance.get("module_id")
        dependencies = instance.get("dependencies", [])
        if any(
            row.get("module_id") == module_id
            for row in dependencies
            if isinstance(row, dict)
        ):
            return [
                {
                    "code": "SELF_DEPENDENCY",
                    "path": "dependencies",
                    "validator": "custom",
                    "schema_path": "custom/self_dependency",
                }
            ]
        return []

    if name == "ROUTING_SELECTION_MUST_BE_ELIGIBLE_AND_COMPATIBLE":
        if instance.get("decision") != "SELECTED":
            return []
        selected = instance.get("selected", {})
        candidates = instance.get("candidate_capabilities", [])
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            if all(
                candidate.get(field) == selected.get(field)
                for field in (
                    "module_id",
                    "module_version",
                    "capability_id",
                    "capability_version",
                )
            ):
                valid = (
                    candidate.get("eligible") is True
                    and candidate.get("compatibility")
                    in {"COMPATIBLE", "COMPATIBLE_WITH_ADAPTER"}
                )
                if valid:
                    return []
        return [
            {
                "code": "SELECTED_NOT_ELIGIBLE",
                "path": "selected",
                "validator": "custom",
                "schema_path": "custom/routing_selection",
            }
        ]

    return [
        {
            "code": "UNKNOWN_CUSTOM_CHECK",
            "path": "$",
            "validator": "custom",
            "schema_path": "custom",
        }
    ]


def _validate_fixtures(
    fixtures_root: Path,
    schemas: dict[str, dict[str, Any]],
    base_registry: Registry,
) -> tuple[dict[str, Any], list[str]]:
    index_path = fixtures_root.parent / "fixture-index.v1.json"
    index = _load_json_file(index_path)
    cases = index.get("cases")
    if not isinstance(cases, list) or not cases:
        raise RuntimeError("Fixture index is empty or malformed")

    registry = base_registry
    for name, schema in schemas.items():
        registry = registry.with_resource(
            schema["$id"], Resource.from_contents(schema)
        )

    registry_errors: list[str] = []
    for name, schema in schemas.items():
        try:
            resolver = registry.resolver(schema["$id"])
            for reference in _walk_refs(schema):
                resolver.lookup(reference)
        except Exception as exc:
            registry_errors.append(
                f"UNRESOLVED_REF:{name}:{type(exc).__name__}"
            )

    case_rows: list[dict[str, Any]] = []
    active_errors: list[str] = list(registry_errors)
    seen_ids: set[str] = set()
    passing_instances: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for case in cases:
        case_id = case.get("id")
        schema_name = case.get("schema")
        relative = case.get("path")
        expected = case.get("expected")
        if (
            not isinstance(case_id, str)
            or not isinstance(schema_name, str)
            or not isinstance(relative, str)
            or expected not in {"PASS", "FAIL"}
        ):
            active_errors.append("MALFORMED_FIXTURE_CASE")
            continue
        if case_id in seen_ids:
            active_errors.append(f"DUPLICATE_CASE_ID:{case_id}")
            continue
        seen_ids.add(case_id)
        if schema_name not in schemas:
            active_errors.append(f"UNKNOWN_SCHEMA_CASE:{case_id}")
            continue
        fixture_path = _resolve_local_path(fixtures_root, relative)
        if not fixture_path.is_file():
            active_errors.append(f"MISSING_FIXTURE:{case_id}")
            continue
        instance = _load_json_file(fixture_path)
        validator = Draft202012Validator(
            schemas[schema_name],
            registry=registry,
            format_checker=FormatChecker(),
        )
        validation_errors = list(validator.iter_errors(instance))
        normalized = _normalize_errors(validation_errors)
        custom_name = case.get("custom_check")
        if isinstance(custom_name, str) and isinstance(instance, dict):
            normalized.extend(_custom_check(custom_name, instance))
        normalized.sort(key=lambda row: (row["code"], row["path"], row["schema_path"]))
        observed = "FAIL" if normalized else "PASS"
        codes = sorted({row["code"] for row in normalized})
        required_codes = set(case.get("required_error_codes", []))
        if observed != expected:
            active_errors.append(f"FIXTURE_EXPECTATION:{case_id}")
        if not required_codes.issubset(codes):
            active_errors.append(f"ERROR_CLASS_MISSING:{case_id}")
        if observed == "PASS":
            passing_instances.append((case, instance))
        case_rows.append(
            {
                "id": case_id,
                "schema": schema_name,
                "path": relative,
                "expected": expected,
                "observed": observed,
                "error_codes": codes,
                "status": "PASS" if observed == expected else "FAIL",
            }
        )

    policy_decisions = {
        instance.get("decision")
        for case, instance in passing_instances
        if case["schema"] == "policy-decision.v1.schema.json"
    }
    routing_decisions = {
        instance.get("decision")
        for case, instance in passing_instances
        if case["schema"] == "routing-decision.v1.schema.json"
    }
    result_outcomes = {
        instance.get("outcome")
        for case, instance in passing_instances
        if case["schema"] == "module-result.v1.schema.json"
    }

    expected_policy = {"ALLOW", "DENY", "REQUIRE_APPROVAL", "UNKNOWN"}
    expected_routing = {"SELECTED", "NO_ROUTE", "DENIED", "UNKNOWN"}
    expected_results = {"SUCCESS", "FAILED", "REFUSED", "UNKNOWN"}
    if policy_decisions != expected_policy:
        active_errors.append("POLICY_STATE_MATRIX_INCOMPLETE")
    if routing_decisions != expected_routing:
        active_errors.append("ROUTING_STATE_MATRIX_INCOMPLETE")
    if result_outcomes != expected_results:
        active_errors.append("RESULT_STATE_MATRIX_INCOMPLETE")

    capability_schema = schemas.get("capability-descriptor.v1.schema.json", {})
    capability_required = set(capability_schema.get("required", []))
    state_fields = {
        "declaration_state",
        "availability_state",
        "permission_state",
        "execution_state",
    }
    if not state_fields.issubset(capability_required):
        active_errors.append("CAPABILITY_STATE_FIELDS_COLLAPSED")

    invocation_schema = schemas.get("module-invocation.v1.schema.json", {})
    invocation_required = set(invocation_schema.get("required", []))
    if not {"transaction_id", "correlation_id"}.issubset(invocation_required):
        active_errors.append("INVOCATION_IDENTITY_MISSING")
    result_schema = schemas.get("module-result.v1.schema.json", {})
    result_required = set(result_schema.get("required", []))
    if not {"transaction_id", "correlation_id"}.issubset(result_required):
        active_errors.append("RESULT_IDENTITY_MISSING")

    module_versions = {
        instance.get("module_version")
        for case, instance in passing_instances
        if case["schema"] == "module-invocation.v1.schema.json"
    }
    f1_versions = {1}
    version_independent = bool(module_versions) and not (
        module_versions & {str(value) for value in f1_versions}
    )
    if not version_independent:
        active_errors.append("MODULE_VERSION_NOT_INDEPENDENT")

    report = {
        "total": len(case_rows),
        "pass_expected": sum(row["expected"] == "PASS" for row in case_rows),
        "fail_expected": sum(row["expected"] == "FAIL" for row in case_rows),
        "cases": case_rows,
        "policy_states": sorted(value for value in policy_decisions if value),
        "routing_states": sorted(value for value in routing_decisions if value),
        "result_states": sorted(value for value in result_outcomes if value),
        "capability_states_separated": state_fields.issubset(capability_required),
        "module_version_independent_from_f1": version_independent,
    }
    return report, active_errors


def run_validation(args: argparse.Namespace) -> dict[str, Any]:
    contracts_root = Path(args.contracts).resolve()
    fixtures_root = Path(args.fixtures).resolve()
    f1_package = Path(args.f1_package).resolve()

    schemas, schema_errors = _load_platform_schemas(contracts_root)
    f1_report, base_registry = _verify_f1_package(
        f1_package,
        fixtures_root.parent,
        args.f1_manifest_sha256,
        args.f1_sums_sha256,
    )
    fixture_report, fixture_errors = _validate_fixtures(
        fixtures_root, schemas, base_registry
    )
    secret_report = _secret_scan(fixtures_root)
    if secret_report["status"] != "PASS":
        fixture_errors.append("SENSITIVE_DATA_FOUND")

    errors = schema_errors + fixture_errors
    if _NETWORK_ATTEMPTS:
        errors.append(f"NETWORK_ATTEMPTS_DENIED:{_NETWORK_ATTEMPTS}")

    checks = {
        "AC-01_SCHEMAS_DRAFT_2020_12": "PASS" if not schema_errors else "FAIL",
        "AC-03_TO_AC_05_TYPED_REJECTIONS": (
            "PASS"
            if not any(item.startswith("FIXTURE_EXPECTATION") for item in errors)
            else "FAIL"
        ),
        "AC-06_TO_AC_08_ELIGIBILITY_AND_PERMISSION": (
            "PASS"
            if "CAPABILITY_STATE_FIELDS_COLLAPSED" not in errors
            else "FAIL"
        ),
        "AC-09_CONFIG_HARD_SECURITY": (
            "PASS" if "SENSITIVE_DATA_FOUND" not in errors else "FAIL"
        ),
        "AC-10_RESULT_SAFETY": (
            "PASS" if "RESULT_STATE_MATRIX_INCOMPLETE" not in errors else "FAIL"
        ),
        "AC-11_POLICY_MATRIX": (
            "PASS" if "POLICY_STATE_MATRIX_INCOMPLETE" not in errors else "FAIL"
        ),
        "AC-12_ROUTING_MATRIX": (
            "PASS" if "ROUTING_STATE_MATRIX_INCOMPLETE" not in errors else "FAIL"
        ),
        "AC-13_F1_REFERENCE_BINDING": "PASS",
        "AC-14_INDEPENDENT_MODULE_VERSION": (
            "PASS"
            if "MODULE_VERSION_NOT_INDEPENDENT" not in errors
            else "FAIL"
        ),
        "AC-15_NETWORK_GUARD": (
            "PASS" if _NETWORK_ATTEMPTS == 0 else "FAIL"
        ),
        "AC-20_FIXTURE_SENSITIVE_SCAN": secret_report["status"],
    }

    report = {
        "suite": "personal-os.vs01a.contract-validation",
        "schema_version": 1,
        "status": "PASS" if not errors else "FAIL",
        "contracts": {
            "expected": list(EXPECTED_SCHEMAS),
            "found": len(schemas),
            "draft": DRAFT_2020_12,
            "status": "PASS" if not schema_errors else "FAIL",
        },
        "f1_binding": f1_report,
        "fixtures": fixture_report,
        "secret_scan": secret_report,
        "network": {
            "policy": "DENY_ALL",
            "denied_attempts": _NETWORK_ATTEMPTS,
        },
        "checks": checks,
        "external_checks_required": {
            "AC-02_VALID_MANIFEST": "fixture case VALID_MODULE_MANIFEST",
            "AC-16_DUAL_RUN_NORMALIZATION": "tests/run_acceptance.py",
            "AC-17_EXIT_CODE_MATRIX": "tests/run_acceptance.py",
            "AC-18_BUSINESS_REPOSITORY_STABILITY": "external evidence",
            "AC-19_APPROVED_FILE_SCOPE": "external evidence",
        },
        "errors": sorted(errors),
    }
    return report


def _base_failure_report(status: str, code: str, message: str) -> dict[str, Any]:
    return {
        "suite": "personal-os.vs01a.contract-validation",
        "schema_version": 1,
        "status": status,
        "errors": [{"code": code, "message": message}],
        "network": {
            "policy": "DENY_ALL",
            "denied_attempts": _NETWORK_ATTEMPTS,
        },
    }


def _write_report(output: str | None, report: dict[str, Any]) -> None:
    if output is None:
        return
    destination = Path(output)
    if destination.exists() and destination.is_dir():
        destination = destination / "validator-result.json"
    elif output.endswith(("\\", "/")):
        destination.mkdir(parents=True, exist_ok=True)
        destination = destination / "validator-result.json"
    destination.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contracts", required=True)
    parser.add_argument("--fixtures", required=True)
    parser.add_argument("--f1-package", required=True)
    parser.add_argument("--output")
    parser.add_argument(
        "--f1-manifest-sha256",
        default=EXPECTED_F1_MANIFEST_SHA256,
    )
    parser.add_argument(
        "--f1-sums-sha256",
        default=EXPECTED_F1_SUMS_SHA256,
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
        report = run_validation(args)
        exit_code = 0 if report["status"] == "PASS" else 1
    except UnsupportedContract as exc:
        report = _base_failure_report("UNSUPPORTED", "UNSUPPORTED_BINDING", str(exc))
        exit_code = 3
    except Exception as exc:
        report = _base_failure_report(
            "INTERNAL_FAILURE",
            "INTERNAL_VALIDATOR_FAILURE",
            f"{type(exc).__name__}: {exc}",
        )
        exit_code = 2

    try:
        _write_report(locals().get("args").output if "args" in locals() else None, report)
    except Exception as exc:
        report = _base_failure_report(
            "INTERNAL_FAILURE",
            "OUTPUT_WRITE_FAILURE",
            f"{type(exc).__name__}: {exc}",
        )
        exit_code = 2

    print(json.dumps(report, indent=2, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
