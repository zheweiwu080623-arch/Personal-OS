"""Public University OS ScheduleLoop owner facade used by Agent Relay.

Relay submits operations to this facade instead of implementing UOS projection
writes itself.
"""

from __future__ import annotations

from . import projection as projection_mod
from . import writeback as writeback_mod


class ScheduleLoopOwnerAPI:
    def __init__(self, store):
        self.store = store

    @staticmethod
    def resolve_target_dir(target_dir=None):
        return writeback_mod.resolve_target_dir(target_dir)

    def write_projection(self, projection_path):
        projection_mod.write_view(self.store, projection_path)
        return {"ok": True, "projection_path": str(projection_path)}

    def sync_projection(self, target_dir):
        return writeback_mod.sync(self.store, target_dir)
