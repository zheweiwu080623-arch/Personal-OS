import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from schedule_agents.collab_config import (
    ConfigWatcher,
    build_router,
    load_config,
    sanitize_config,
)


class CollabConfigTests(unittest.TestCase):
    def test_sanitize_drops_unknown_keys(self):
        cfg = sanitize_config(
            {"backend": "langgraph", "roles": {"ingest": "openai"}, "evil": "x"}
        )
        self.assertEqual(cfg["backend"], "langgraph")
        self.assertEqual(cfg["roles"]["ingest"], "openai")
        self.assertNotIn("evil", cfg)

    def test_load_missing_file_returns_defaults(self):
        cfg = load_config(Path(tempfile.gettempdir()) / "no-such-collab-config.json")
        self.assertEqual(cfg["backend"], "local")
        self.assertEqual(cfg["roles"]["critic"], "deepseek")

    def test_build_router_maps_roles(self):
        cfg = sanitize_config({"roles": {"ingest": "openai", "planner": "deepseek"}})
        router = build_router(cfg)
        self.assertEqual(router.for_role("ingest").name, "openai")
        self.assertEqual(router.for_role("planner").name, "deepseek")

    def test_watcher_reloads_on_mtime_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "collab-config.json"
            watcher = ConfigWatcher(path)
            self.assertEqual(watcher.get()["backend"], "local")
            path.write_text(
                json.dumps({"backend": "agno"}), encoding="utf-8"
            )
            self.assertEqual(watcher.get()["backend"], "agno")


if __name__ == "__main__":
    unittest.main()
