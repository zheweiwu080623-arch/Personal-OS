"""Per-role connectivity/format probe for the collab config center."""

from __future__ import annotations

import json
import pathlib
import sys
import time

REPO = pathlib.Path(__file__).resolve().parents[1]
RELAY = REPO / "services" / "agent-relay"
if str(RELAY) not in sys.path:
    sys.path.insert(0, str(RELAY))

from schedule_agents.collab_config import load_config, build_router


def main() -> int:
    path = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else (
        REPO / "apps" / "cairn" / "data" / "collab-config.json"
    )
    config = load_config(path)
    router = build_router(config)
    prompt = (
        "Return a JSON object with exactly one key \"ok\" set to true. No prose."
    )
    results = []
    for role, provider_name in (config.get("roles") or {}).items():
        started = time.time()
        try:
            provider = router.for_role(role)
            response = provider.complete(prompt, timeout=60)
            text = str(response.get("text") or "")
            ok = bool(response.get("ok"))
            format_ok = '"ok"' in text and ('true' in text.lower() or 'false' in text.lower())
        except Exception as exc:  # noqa: BLE001
            ok, text, format_ok = False, "", False
        results.append(
            {
                "role": role,
                "provider": provider_name,
                "ok": ok,
                "format_ok": format_ok,
                "latency_ms": int((time.time() - started) * 1000),
            }
        )
    print(json.dumps({"ok": True, "roles": results}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
