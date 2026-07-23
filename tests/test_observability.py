import json
import logging
from pathlib import Path


def _record(logger_name: str, message: object, **extra: object) -> logging.LogRecord:
    record = logging.LogRecord(
        logger_name,
        logging.ERROR,
        __file__,
        1,
        message,
        (),
        None,
    )
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_structured_formatter_keeps_safe_application_metadata() -> None:
    from nutrition_plan_bot.observability import RedactedJsonFormatter

    output = RedactedJsonFormatter().format(
        _record(
            "nutrition_plan_bot.adapters.telegram",
            "request_failed",
            error_type="RuntimeError",
            operation="telegram_update",
            reason_code="schema_value",
        )
    )
    payload = json.loads(output)

    assert payload["event"] == "request_failed"
    assert payload["error_type"] == "RuntimeError"
    assert payload["operation"] == "telegram_update"
    assert payload["reason_code"] == "schema_value"
    assert payload["level"] == "ERROR"


def test_structured_formatter_never_renders_untrusted_messages_or_exceptions() -> None:
    from nutrition_plan_bot.observability import RedactedJsonFormatter

    secret = "PRIVATE PDF: exact meal plan and macros"
    application_output = RedactedJsonFormatter().format(
        _record("nutrition_plan_bot.application", secret, error_type=secret)
    )
    external_output = RedactedJsonFormatter().format(_record("aiogram.event", secret))

    assert secret not in application_output
    assert secret not in external_output
    assert json.loads(application_output)["event"] == "redacted_application_event"
    assert json.loads(external_output)["event"] == "external_library_event"


def test_structured_formatter_drops_identifier_shaped_unknown_reason_code() -> None:
    from nutrition_plan_bot.observability import RedactedJsonFormatter

    output = RedactedJsonFormatter().format(
        _record(
            "nutrition_plan_bot.application.plan_parser",
            "plan_parser_attempt_failed",
            reason_code="patient_private_filename",
        )
    )

    assert "reason_code" not in json.loads(output)


def test_structured_formatter_keeps_missing_blocking_ambiguity_reason_code() -> None:
    from nutrition_plan_bot.observability import RedactedJsonFormatter

    output = RedactedJsonFormatter().format(
        _record(
            "nutrition_plan_bot.application.plan_parser",
            "plan_parser_attempt_failed",
            reason_code="missing_blocking_ambiguity",
        )
    )

    assert json.loads(output)["reason_code"] == "missing_blocking_ambiguity"


def test_runtime_migration_preserves_redacted_logging(tmp_path: Path) -> None:
    from nutrition_plan_bot.adapters.migrations import upgrade_database
    from nutrition_plan_bot.observability import (
        RedactedJsonFormatter,
        configure_logging,
    )

    root = logging.getLogger()
    original_handlers = list(root.handlers)
    original_level = root.level
    try:
        configure_logging("INFO")
        upgrade_database(tmp_path / "data")

        assert root.level == logging.INFO
        assert len(root.handlers) == 1
        assert isinstance(root.handlers[0].formatter, RedactedJsonFormatter)
    finally:
        root.handlers = original_handlers
        root.setLevel(original_level)
