"""Pluggable model providers for the Mini Collaboration Loop.

DeepSeek is wired through the existing University OS provider command
(UNIVERSITY_OS_LLM_CMD or SCHEDULE_LOOP_LLM_CMD: stdin JSON {prompt, context},
stdout text or JSON). OpenAI / Gemini / Claude entries are RESERVED in the
configuration and are NOT wired yet; asking them returns an explicit
"not wired" result instead of pretending to work.
"""

from __future__ import annotations

import json
import os
import subprocess
from typing import Protocol


class ModelProvider(Protocol):
    name: str

    def complete(
        self,
        prompt: str,
        context: list[str] | None = None,
        *,
        timeout: float = 60.0,
    ) -> dict:
        ...


class FakeProvider:
    """Deterministic provider for offline tests."""

    name = "fake"

    def __init__(self, script: dict[str, str] | None = None):
        self._script = script or {}

    def complete(self, prompt, context=None, *, timeout=60.0):
        for key, answer in self._script.items():
            if key in prompt:
                return {"ok": True, "text": answer}
        return {"ok": False, "error": "fake provider: no canned answer", "text": None}


class DeepSeekProvider:
    name = "deepseek"

    def __init__(self, cmd: str | None = None):
        self._cmd = (
            cmd
            or os.environ.get("SCHEDULE_LOOP_LLM_CMD")
            or os.environ.get("UNIVERSITY_OS_LLM_CMD")
        )

    def complete(self, prompt, context=None, *, timeout=60.0):
        if not self._cmd:
            return {
                "ok": False,
                "error": "DeepSeek provider command is not configured "
                "(SCHEDULE_LOOP_LLM_CMD or UNIVERSITY_OS_LLM_CMD)",
                "text": None,
            }
        payload = json.dumps(
            {"prompt": prompt, "context": context or []}, ensure_ascii=False
        )
        try:
            proc = subprocess.run(
                self._cmd,
                shell=True,
                input=payload,
                timeout=timeout,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            return {"ok": False, "error": f"provider call failed: {exc}", "text": None}
        text = (proc.stdout or "").strip()
        if not text:
            return {
                "ok": False,
                "error": (proc.stderr or "").strip()[:300] or "empty output",
                "text": None,
            }
        try:
            data = json.loads(text)
            return {
                "ok": True,
                "text": data.get("text") or data.get("answer") or text,
                "raw": data,
            }
        except json.JSONDecodeError:
            return {"ok": True, "text": text}


class ReservedProvider:
    """Explicit placeholder for providers that are configured but not wired."""

    def __init__(self, name: str):
        self.name = name

    def complete(self, prompt, context=None, *, timeout=60.0):
        return {
            "ok": False,
            "error": f"provider '{self.name}' is reserved in configuration but not wired yet",
            "text": None,
        }


class ProviderRouter:
    def __init__(self, providers: dict[str, ModelProvider], mapping: dict[str, str]):
        self._providers = providers
        self._mapping = mapping

    def for_role(self, role: str) -> ModelProvider:
        provider_name = self._mapping.get(role, "deepseek")
        provider = self._providers.get(provider_name)
        if provider is None:
            raise KeyError(f"unknown provider for role {role}: {provider_name}")
        return provider

    @classmethod
    def from_config(cls, config: dict) -> "ProviderRouter":
        providers: dict[str, ModelProvider] = {}
        for name, spec in (config.get("providers") or {}).items():
            kind = spec.get("type")
            if kind == "fake":
                providers[name] = FakeProvider(spec.get("script") or {})
            elif kind == "deepseek":
                providers[name] = DeepSeekProvider()
            elif spec.get("enabled") is False:
                providers[name] = ReservedProvider(name)
            else:
                providers[name] = ReservedProvider(name)
        providers.setdefault("deepseek", DeepSeekProvider())
        return cls(providers, config.get("roles") or {})
