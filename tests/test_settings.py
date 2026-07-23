from pathlib import Path

import pytest


def test_settings_load_required_secrets_and_derive_local_paths(monkeypatch) -> None:
    from nutrition_plan_bot.settings import AppSettings

    monkeypatch.setenv("NUTRITION_BOT_TELEGRAM_BOT_TOKEN", "telegram-secret")
    monkeypatch.setenv("NUTRITION_BOT_AUTHORIZED_USER_ID", "12345")
    monkeypatch.setenv("NUTRITION_BOT_DEEPSEEK_API_KEY", "deepseek-secret")
    monkeypatch.setenv("NUTRITION_BOT_DATA_DIR", "/srv/nutrition")
    configured_limits = {
        "DEEPSEEK_MAX_TOKENS": "1234",
        "DEEPSEEK_REQUEST_TIMEOUT_SECONDS": "111",
        "DEEPSEEK_CONNECT_TIMEOUT_SECONDS": "7",
        "SEARXNG_BASE_URL": "http://local-searxng:8080",
        "SEARXNG_SEARCH_MAX_RESULTS": "4",
        "SEARXNG_REQUEST_TIMEOUT_SECONDS": "25",
        "PDF_MAX_SIZE_MB": "3",
        "PDF_MAX_PAGES": "44",
        "PDF_MAX_OCR_PIXELS": "5000000",
        "PDF_MIN_TEXT_CHARACTERS": "8",
        "PDF_OCR_SCALE": "1.5",
        "PDF_OCR_LANGUAGES": "eng",
        "PDF_OCR_TIMEOUT_SECONDS": "45",
        "PDF_EXTRACTION_TIMEOUT_SECONDS": "240",
        "PLAN_PARSER_MAX_DOCUMENT_CHARACTERS": "300000",
        "PLAN_PARSER_MAX_ATTEMPTS": "4",
        "PLAN_IMPORT_TIMEOUT_SECONDS": "720",
        "SUBSTITUTION_HISTORY_LIMIT": "9",
        "TELEGRAM_CONCURRENCY_LIMIT": "2",
    }
    for name, value in configured_limits.items():
        monkeypatch.setenv(f"NUTRITION_BOT_{name}", value)

    settings = AppSettings(_env_file=None)

    assert settings.telegram_bot_token.get_secret_value() == "telegram-secret"
    assert settings.authorized_user_id == 12345
    assert settings.deepseek_api_key.get_secret_value() == "deepseek-secret"
    assert settings.database_path == Path("/srv/nutrition/nutrition.db")
    assert settings.pdf_directory == Path("/srv/nutrition/pdfs")
    assert settings.database_url == "sqlite+pysqlite:////srv/nutrition/nutrition.db"
    assert settings.deepseek_max_tokens == 1234
    assert settings.deepseek_request_timeout_seconds == 111
    assert settings.deepseek_connect_timeout_seconds == 7
    assert settings.searxng_base_url == "http://local-searxng:8080"
    assert settings.searxng_search_max_results == 4
    assert settings.searxng_request_timeout_seconds == 25
    assert settings.pdf_max_bytes == 3 * 1024 * 1024
    assert settings.pdf_max_pages == 44
    assert settings.pdf_max_ocr_pixels == 5_000_000
    assert settings.pdf_min_text_characters == 8
    assert settings.pdf_ocr_scale == 1.5
    assert settings.pdf_ocr_languages == "eng"
    assert settings.pdf_ocr_timeout_seconds == 45
    assert settings.pdf_extraction_timeout_seconds == 240
    assert settings.plan_parser_max_document_characters == 300_000
    assert settings.plan_parser_max_attempts == 4
    assert settings.plan_import_timeout_seconds == 720
    assert settings.substitution_history_limit == 9
    assert settings.telegram_concurrency_limit == 2


def test_settings_default_plan_import_timeout_is_ten_minutes() -> None:
    from nutrition_plan_bot.settings import AppSettings

    settings = AppSettings(
        _env_file=None,
        telegram_bot_token="telegram-secret",
        authorized_user_id=12345,
        deepseek_api_key="deepseek-secret",
    )

    assert settings.plan_import_timeout_seconds == 600


@pytest.mark.parametrize("timeout", [0, -1])
def test_settings_reject_non_positive_plan_import_timeout(timeout: float) -> None:
    from pydantic import ValidationError

    from nutrition_plan_bot.settings import AppSettings

    with pytest.raises(ValidationError):
        AppSettings(
            _env_file=None,
            telegram_bot_token="telegram-secret",
            authorized_user_id=12345,
            deepseek_api_key="deepseek-secret",
            plan_import_timeout_seconds=timeout,
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("deepseek_max_tokens", 0),
        ("deepseek_request_timeout_seconds", 0),
        ("deepseek_connect_timeout_seconds", 0),
        ("searxng_search_max_results", 0),
        ("searxng_search_max_results", 11),
        ("searxng_request_timeout_seconds", 0),
        ("pdf_max_size_mb", 0),
        ("pdf_max_size_mb", 21),
        ("pdf_max_pages", 0),
        ("pdf_max_ocr_pixels", 0),
        ("pdf_min_text_characters", 0),
        ("pdf_ocr_scale", 0),
        ("pdf_ocr_languages", " "),
        ("pdf_ocr_timeout_seconds", 0),
        ("pdf_extraction_timeout_seconds", 0),
        ("plan_parser_max_document_characters", 0),
        ("plan_parser_max_attempts", 0),
        ("substitution_history_limit", 0),
        ("telegram_concurrency_limit", 0),
    ],
)
def test_settings_reject_invalid_operator_limits(field: str, value: object) -> None:
    from pydantic import ValidationError

    from nutrition_plan_bot.settings import AppSettings

    with pytest.raises(ValidationError):
        AppSettings(
            _env_file=None,
            telegram_bot_token="telegram-secret",
            authorized_user_id=12345,
            deepseek_api_key="deepseek-secret",
            **{field: value},
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("telegram_bot_token", " "),
        ("authorized_user_id", 0),
        ("deepseek_api_key", " "),
    ],
)
def test_settings_reject_invalid_required_values(field: str, value: object) -> None:
    from pydantic import ValidationError

    from nutrition_plan_bot.settings import AppSettings

    values = {
        "telegram_bot_token": "telegram-secret",
        "authorized_user_id": 12345,
        "deepseek_api_key": "deepseek-secret",
        field: value,
    }

    with pytest.raises(ValidationError):
        AppSettings(_env_file=None, **values)


@pytest.mark.parametrize(
    "base_url",
    [
        "http://api.deepseek.com",
        "https://user:password@api.deepseek.com",
        "https://api.deepseek.com?token=secret",
    ],
)
def test_settings_reject_insecure_or_credential_bearing_ai_urls(base_url: str) -> None:
    from pydantic import ValidationError

    from nutrition_plan_bot.settings import AppSettings

    with pytest.raises(ValidationError, match="HTTPS URL"):
        AppSettings(
            _env_file=None,
            telegram_bot_token="telegram-secret",
            authorized_user_id=12345,
            deepseek_api_key="deepseek-secret",
            deepseek_base_url=base_url,
        )


@pytest.mark.parametrize(
    "base_url",
    [
        "ftp://searxng",
        "http://user:password@searxng:8080",
        "http://searxng:8080/search",
        "http://searxng:8080?token=secret",
    ],
)
def test_settings_reject_unsafe_searxng_urls(base_url: str) -> None:
    from pydantic import ValidationError

    from nutrition_plan_bot.settings import AppSettings

    with pytest.raises(ValidationError, match="HTTP or HTTPS URL"):
        AppSettings(
            _env_file=None,
            telegram_bot_token="telegram-secret",
            authorized_user_id=12345,
            deepseek_api_key="deepseek-secret",
            searxng_base_url=base_url,
        )
