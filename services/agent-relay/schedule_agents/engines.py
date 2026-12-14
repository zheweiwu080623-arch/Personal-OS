"""External engine adapters for Phase C2.

Engines only produce *draft proposals*; they never write the ledger.  The
dispatcher/handler layer owns the deterministic validator + HITL inbox, so a
draft is committed through ``handlers.commit_draft``.

``local`` is the built-in execution path (ScheduleTaskHandler already performs
ingest -> plan -> validate -> apply-or-hold), so its adapter returns an empty
draft.  ``agno`` and ``langgraph`` are declared as reserved adapters and are not
wired yet — calling them returns an empty draft with ``not_wired``.
"""

from __future__ import annotations

import dataclasses
from typing import Protocol

from .envelope import TaskEnvelope


@dataclasses.dataclass
class EngineDraft:
    engine: str
    diff: dict
    reasons: list[dict] = dataclasses.field(default_factory=list)
    fallback_used: bool = False
    not_wired: bool = False

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


class ExternalEngineAdapter(Protocol):
    name: str

    def propose(self, envelope: TaskEnvelope, ctx: dict | None = None) -> EngineDraft: ...


class LocalEngineAdapter:
    """Default local engine: built-in workflow path (no external process)."""

    name = "local"

    def propose(self, envelope: TaskEnvelope, ctx: dict | None = None) -> EngineDraft:
        del envelope, ctx
        return EngineDraft(engine=self.name, diff={"added": [], "moved": [], "removed": []})


class _ReservedEngineAdapter:
    def __init__(self, name: str) -> None:
        self.name = name

    def propose(self, envelope: TaskEnvelope, ctx: dict | None = None) -> EngineDraft:
        del envelope, ctx
        return EngineDraft(
            engine=self.name,
            diff={"added": [], "moved": [], "removed": []},
            not_wired=True,
        )


class AgnoAdapter(_ReservedEngineAdapter):
    def __init__(self) -> None:
        super().__init__("agno")


class LangGraphAdapter(_ReservedEngineAdapter):
    def __init__(self) -> None:
        super().__init__("langgraph")
