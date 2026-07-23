from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _read(name: str) -> str:
    return (PROJECT_ROOT / name).read_text(encoding="utf-8")


def test_dockerfile_uses_python_313_non_root_and_ocr_languages() -> None:
    dockerfile = _read("Dockerfile")

    assert "FROM python:3.13-slim" in dockerfile
    assert "tesseract-ocr-eng" in dockerfile
    assert "tesseract-ocr-por" in dockerfile
    assert "USER 10001:10001" in dockerfile
    assert "HEALTHCHECK" in dockerfile
    assert "EXPOSE" not in dockerfile
    assert dockerfile.index("COPY alembic.ini ./") < dockerfile.index("RUN uv sync")
    assert dockerfile.index("COPY migrations/ migrations/") < dockerfile.index("RUN uv sync")


def test_compose_has_persistent_data_and_internal_searxng_without_inbound_ports() -> None:
    compose = _read("compose.yaml")

    assert "nutrition-data:/data" in compose
    assert "name: nutrition-plan-bot-data" in compose
    assert "searxng:" in compose
    assert "docker.io/searxng/searxng:latest" in compose
    assert "http://searxng:8080" in compose
    assert "searxng-cache:/var/cache/searxng" in compose
    assert "name: nutrition-plan-bot-searxng-cache" in compose
    assert "NUTRITION_BOT_SEARXNG_SECRET" in compose
    assert "env_file:" in compose
    assert "ports:" not in compose
    assert "init: true" in compose
    assert "read_only: true" in compose
    assert "cap_drop:" in compose
    assert "NUTRITION_BOT_CONTAINER_MEMORY_LIMIT" in compose
    assert "NUTRITION_BOT_CONTAINER_CPU_LIMIT" in compose
    assert "NUTRITION_BOT_CONTAINER_TMP_SIZE" in compose
    assert "NUTRITION_BOT_HEALTHCHECK_TIMEOUT" in compose


def test_environment_template_lists_every_operator_limit() -> None:
    env_template = _read(".env.example")
    expected = {
        "NUTRITION_BOT_DEEPSEEK_MAX_TOKENS",
        "NUTRITION_BOT_DEEPSEEK_REQUEST_TIMEOUT_SECONDS",
        "NUTRITION_BOT_DEEPSEEK_CONNECT_TIMEOUT_SECONDS",
        "NUTRITION_BOT_SEARXNG_SECRET",
        "NUTRITION_BOT_SEARXNG_BASE_URL",
        "NUTRITION_BOT_SEARXNG_SEARCH_MAX_RESULTS",
        "NUTRITION_BOT_SEARXNG_REQUEST_TIMEOUT_SECONDS",
        "NUTRITION_BOT_PDF_MAX_SIZE_MB",
        "NUTRITION_BOT_PDF_MAX_PAGES",
        "NUTRITION_BOT_PDF_MAX_OCR_PIXELS",
        "NUTRITION_BOT_PDF_MIN_TEXT_CHARACTERS",
        "NUTRITION_BOT_PDF_OCR_SCALE",
        "NUTRITION_BOT_PDF_OCR_LANGUAGES",
        "NUTRITION_BOT_PDF_OCR_TIMEOUT_SECONDS",
        "NUTRITION_BOT_PDF_EXTRACTION_TIMEOUT_SECONDS",
        "NUTRITION_BOT_PLAN_PARSER_MAX_DOCUMENT_CHARACTERS",
        "NUTRITION_BOT_PLAN_PARSER_MAX_ATTEMPTS",
        "NUTRITION_BOT_PLAN_IMPORT_TIMEOUT_SECONDS",
        "NUTRITION_BOT_SUBSTITUTION_HISTORY_LIMIT",
        "NUTRITION_BOT_TELEGRAM_CONCURRENCY_LIMIT",
        "NUTRITION_BOT_CONTAINER_MEMORY_LIMIT",
        "NUTRITION_BOT_CONTAINER_CPU_LIMIT",
        "NUTRITION_BOT_SEARXNG_CONTAINER_MEMORY_LIMIT",
        "NUTRITION_BOT_SEARXNG_CONTAINER_CPU_LIMIT",
        "NUTRITION_BOT_CONTAINER_TMP_SIZE",
        "NUTRITION_BOT_CONTAINER_STOP_GRACE_PERIOD",
        "NUTRITION_BOT_HEALTHCHECK_INTERVAL",
        "NUTRITION_BOT_HEALTHCHECK_TIMEOUT",
        "NUTRITION_BOT_HEALTHCHECK_START_PERIOD",
        "NUTRITION_BOT_HEALTHCHECK_RETRIES",
        "NUTRITION_BOT_HEALTHCHECK_DATABASE_TIMEOUT_SECONDS",
    }

    assert all(f"{name}=" in env_template for name in expected)


def test_entrypoint_runs_migration_before_execing_bot() -> None:
    entrypoint = _read("docker/entrypoint.sh")

    assert entrypoint.index("alembic upgrade head") < entrypoint.index('exec "$@"')


def test_build_context_excludes_local_secrets_and_state() -> None:
    ignored = set(_read(".dockerignore").splitlines())

    assert {".env", "data", "backups", ".git"} <= ignored
