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

    def test_triggers_defaults_and_deep_sanitize(self):
        default = sanitize_config({})
        self.assertIsNone(default["triggers"]["event"]["canvas_ddl"])
        self.assertFalse(default["triggers"]["event"]["research_topic_created"])
        self.assertFalse(default["triggers"]["event"]["literature_imported"])
        self.assertFalse(default["triggers"]["event"]["learning_canvas_change"])
        self.assertFalse(default["triggers"]["event"]["learning_material_changed"])
        self.assertFalse(default["triggers"]["schedule"]["schedule_patrol"]["enabled"])
        self.assertFalse(default["triggers"]["schedule"]["literature_triage"]["enabled"])
        self.assertEqual(default["triggers"]["limits"]["max_runs_per_tick"], 5)
        cfg = sanitize_config(
            {
                "triggers": {
                    "enabled": True,
                    "event": {
                        "canvas_ddl": False,
                        "research_topic_created": True,
                        "learning_canvas_change": True,
                        "learning_material_changed": True,
                        "evil": True,
                    },
                    "schedule": {
                        "schedule_patrol": {
                            "enabled": True,
                            "times": ["08:00", "bad", "25:00", "20:00", "08:00", "22:00"],
                            "horizon_hours": 9999,
                        },
                        "literature_triage": {"enabled": True, "interval_hours": 0, "batch_limit": 999},
                    },
                    "limits": {"max_proposals_per_day": -5, "max_runs_per_tick": 99},
                    "timezone": "UTC",
                    "hack": {"exec": "rm"},
                }
            }
        )
        triggers = cfg["triggers"]
        self.assertIs(triggers["event"]["canvas_ddl"], False)
        self.assertTrue(triggers["event"]["research_topic_created"])
        self.assertTrue(triggers["event"]["learning_canvas_change"])
        self.assertTrue(triggers["event"]["learning_material_changed"])
        self.assertNotIn("evil", triggers["event"])
        self.assertEqual(triggers["schedule"]["schedule_patrol"]["times"], ["08:00", "20:00", "22:00"])
        self.assertEqual(triggers["schedule"]["schedule_patrol"]["horizon_hours"], 168)
        self.assertEqual(triggers["schedule"]["literature_triage"]["interval_hours"], 1)
        self.assertEqual(triggers["schedule"]["literature_triage"]["batch_limit"], 20)
        self.assertEqual(triggers["limits"]["max_proposals_per_day"], 0)
        self.assertEqual(triggers["limits"]["max_runs_per_tick"], 5)
        self.assertEqual(triggers["timezone"], "+08:00")
        self.assertNotIn("hack", triggers)


if __name__ == "__main__":
    unittest.main()
