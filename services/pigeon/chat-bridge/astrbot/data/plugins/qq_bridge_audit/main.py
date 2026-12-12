from __future__ import annotations

import hashlib
import json
import logging
import time
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from sys import maxsize

from astrbot.api import star
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import LLMResponse, ProviderRequest


_CORRELATION_KEY = "_qq_bridge_audit_correlation_id"
_REQUEST_STARTED_KEY = "_qq_bridge_audit_request_started"
_EVENT_STARTED_KEY = "_qq_bridge_audit_event_started"
_LOG_RELATIVE_PATH = Path("logs") / "qq-bridge-operational.jsonl"


class Main(star.Star):
    """Emit bounded, sanitized lifecycle telemetry without model content."""

    def __init__(self, context: star.Context) -> None:
        self.context = context
        self._logger = self._build_logger()

    def _build_logger(self) -> logging.Logger:
        logger = logging.getLogger("astrbot.qq_bridge_audit")
        if getattr(logger, "_qq_bridge_audit_configured", False):
            return logger

        # This plugin lives at data/plugins/qq_bridge_audit/main.py.
        data_dir = Path(__file__).resolve().parents[2]
        log_path = data_dir / _LOG_RELATIVE_PATH
        log_path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            log_path,
            maxBytes=2 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
        logger._qq_bridge_audit_configured = True
        return logger

    @staticmethod
    def _correlation_id(event: AstrMessageEvent) -> str:
        existing = event.get_extra(_CORRELATION_KEY)
        if existing:
            return str(existing)

        message_id = getattr(getattr(event, "message_obj", None), "message_id", "")
        seed = "|".join(
            (
                str(event.get_platform_name()),
                str(event.unified_msg_origin),
                str(message_id),
                str(time.time_ns()),
            )
        )
        correlation_id = "qbe_" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]
        event.set_extra(_CORRELATION_KEY, correlation_id)
        event.set_extra(_EVENT_STARTED_KEY, time.perf_counter())
        return correlation_id

    def _default_model(self, event: AstrMessageEvent) -> str | None:
        config = self.context.get_config(umo=event.unified_msg_origin)
        for provider in config.get("provider", []):
            if provider.get("enable") and provider.get("model"):
                return str(provider["model"])
        return None

    def _emit(
        self,
        event: AstrMessageEvent,
        stage: str,
        *,
        status: str = "ok",
        model: str | None = None,
        response_id: str | None = None,
        latency_ms: int | None = None,
        tool_call_count: int = 0,
    ) -> None:
        message_type = event.get_message_type()
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "correlation_id": self._correlation_id(event),
            "platform": str(event.get_platform_name()),
            "message_type": getattr(message_type, "value", str(message_type)),
            "stage": stage,
            "status": status,
            "model": model,
            "response_id": response_id,
            "latency_ms": latency_ms,
            "tool_call_count": tool_call_count,
        }
        self._logger.info(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))

    @filter.event_message_type(
        filter.EventMessageType.ALL,
        priority=maxsize - 2,
    )
    async def on_platform_event(self, event: AstrMessageEvent) -> None:
        self._emit(event, "platform_event_received")

    @filter.on_waiting_llm_request()
    async def on_waiting_llm_request(self, event: AstrMessageEvent) -> None:
        self._emit(event, "astrbot_message_accepted")

    @filter.on_llm_request()
    async def on_llm_request(
        self,
        event: AstrMessageEvent,
        request: ProviderRequest,
    ) -> None:
        event.set_extra(_REQUEST_STARTED_KEY, time.perf_counter())
        self._emit(
            event,
            "model_invocation_started",
            model=request.model or self._default_model(event),
        )

    @filter.on_llm_response()
    async def on_llm_response(
        self,
        event: AstrMessageEvent,
        response: LLMResponse,
    ) -> None:
        started = event.get_extra(_REQUEST_STARTED_KEY)
        latency_ms = (
            round((time.perf_counter() - started) * 1000) if started is not None else None
        )
        self._emit(
            event,
            "model_invocation_completed",
            response_id=response.id,
            latency_ms=latency_ms,
            tool_call_count=len(response.tools_call_name or []),
        )

    @filter.after_message_sent()
    async def after_message_sent(self, event: AstrMessageEvent) -> None:
        started = event.get_extra(_EVENT_STARTED_KEY)
        latency_ms = (
            round((time.perf_counter() - started) * 1000) if started is not None else None
        )
        self._emit(event, "response_sent", latency_ms=latency_ms)
