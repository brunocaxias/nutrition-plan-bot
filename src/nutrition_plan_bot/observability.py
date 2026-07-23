import json
import logging
import re
import sys
from datetime import UTC, datetime

_SAFE_IDENTIFIER = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,127}$")
_SAFE_EXTRA_FIELDS = ("error_type", "operation")
_SAFE_REASON_CODES = frozenset(
    {
        "response_format",
        "schema_missing",
        "schema_extra",
        "schema_type",
        "schema_value",
        "source_page_out_of_range",
        "ungrounded_rule",
        "ungrounded_numeric",
        "missing_blocking_ambiguity",
    }
)


class RedactedJsonFormatter(logging.Formatter):
    """Emit useful event metadata without rendering arbitrary log messages."""

    def format(self, record: logging.LogRecord) -> str:
        event = self._event_name(record)
        payload: dict[str, str] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "event": event,
        }
        for field in _SAFE_EXTRA_FIELDS:
            value = getattr(record, field, None)
            if isinstance(value, str) and _SAFE_IDENTIFIER.fullmatch(value):
                payload[field] = value
        reason_code = getattr(record, "reason_code", None)
        if reason_code in _SAFE_REASON_CODES:
            payload["reason_code"] = reason_code
        return json.dumps(payload, separators=(",", ":"), sort_keys=True)

    @staticmethod
    def _event_name(record: logging.LogRecord) -> str:
        if not record.name.startswith("nutrition_plan_bot"):
            return "external_library_event"
        if isinstance(record.msg, str) and _SAFE_IDENTIFIER.fullmatch(record.msg):
            return record.msg
        return "redacted_application_event"


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(RedactedJsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)
