"""Validate one JSON instance passed on stdin against a repository schema."""

from __future__ import annotations

import argparse
import json
import pathlib
import sys

import jsonschema


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--schema", required=True)
    args = parser.parse_args()
    schema = json.loads(pathlib.Path(args.schema).read_text(encoding="utf-8"))
    instance = json.loads(sys.stdin.read())
    jsonschema.validate(instance=instance, schema=schema)
    print(json.dumps({"ok": True, "schema": schema.get("$id")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
