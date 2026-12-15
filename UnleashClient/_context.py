"""Evaluation context enrichment, shared by the sync and async Unleash clients."""

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from UnleashClient.config import UnleashConfig

BASE_CONTEXT_FIELDS = [
    "userId",
    "sessionId",
    "environment",
    "appName",
    "currentTime",
    "remoteAddress",
    "properties",
]


def _safe_value(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


class _ContextEnricher:
    """
    Turns a caller-supplied context into the shape the engine expects.

    Example::

        enricher = _ContextEnricher(config)
        context = enricher.build({"userId": "123"})
    """

    def __init__(self, config: UnleashConfig) -> None:
        self._config: UnleashConfig = config

    def build(self, context: Optional[dict] = None) -> dict:
        new_context: Dict[str, Any] = {
            "appName": self._config.app_name,
            "environment": self._config.environment,
        }
        # A None value means "not set": leave it out so the engine sees the field
        # as absent instead of the string "None".
        new_context.update({k: v for k, v in (context or {}).items() if v is not None})

        if "currentTime" not in new_context:
            new_context["currentTime"] = datetime.now(timezone.utc).isoformat()

        safe_properties = self._extract_properties(new_context)
        safe_properties = {k: _safe_value(v) for k, v in safe_properties.items()}
        safe_context: Dict[str, Any] = {
            k: _safe_value(v) for k, v in new_context.items() if k != "properties"
        }

        safe_context["properties"] = safe_properties

        return safe_context

    def _extract_properties(self, context: dict) -> dict:
        properties = context.get("properties") or {}
        extracted_fields = {
            k: v for k, v in context.items() if k not in BASE_CONTEXT_FIELDS
        }
        extracted_fields.update({k: v for k, v in properties.items() if v is not None})
        return extracted_fields
