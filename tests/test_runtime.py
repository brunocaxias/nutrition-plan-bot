import asyncio
import sqlite3
import stat
from pathlib import Path

import httpx


def test_runtime_builds_local_application_from_validated_settings(tmp_path: Path) -> None:
    from nutrition_plan_bot.runtime import build_controller
    from nutrition_plan_bot.settings import AppSettings

    settings = AppSettings(
        _env_file=None,
        telegram_bot_token="123456:abcdefghijklmnopqrstuvwxyzABCDEFG",
        authorized_user_id=123,
        deepseek_api_key="deepseek-secret",
        data_dir=tmp_path / "data",
        deepseek_max_tokens=4321,
        pdf_max_size_mb=2,
        pdf_max_pages=55,
        pdf_max_ocr_pixels=6_000_000,
        pdf_min_text_characters=12,
        pdf_ocr_scale=1.25,
        pdf_ocr_languages="eng",
        pdf_ocr_timeout_seconds=46,
        pdf_extraction_timeout_seconds=241,
        plan_parser_max_document_characters=310_000,
        plan_parser_max_attempts=5,
        plan_import_timeout_seconds=321,
        substitution_history_limit=7,
    )

    async def execute() -> str:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _request: httpx.Response(500))
        ) as client:
            controller = build_controller(settings, client)
            services = controller._services
            plan_import = services.plan_import
            options = plan_import._text_extractor._options
            assert plan_import._import_timeout_seconds == 321
            assert plan_import._document_store._store._max_pdf_bytes == 2 * 1024 * 1024
            assert plan_import._document_store._store._max_pages == 55
            assert options.max_pdf_bytes == 2 * 1024 * 1024
            assert options.max_pages == 55
            assert options.max_ocr_pixels == 6_000_000
            assert options.min_text_characters == 12
            assert options.ocr_scale == 1.25
            assert options.ocr_languages == "eng"
            assert options.ocr_timeout_seconds == 46
            assert options.max_extraction_seconds == 241
            assert plan_import._parser._max_document_characters == 310_000
            assert plan_import._parser._max_attempts == 5
            assert plan_import._parser._client._max_tokens == 4321
            assert services.substitutions._recent_limit == 7
            return controller.list_plans()

    result = asyncio.run(execute())

    assert result == "No plan versions have been imported."
    assert settings.database_path.is_file()
    assert stat.S_IMODE(settings.data_dir.stat().st_mode) == 0o700
    with sqlite3.connect(settings.database_path) as connection:
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "0002_add_chat_context",
        )


def test_migrated_runtime_restart_preserves_active_and_superseded_versions(
    tmp_path: Path,
) -> None:
    from nutrition_plan_bot.adapters.sqlite import (
        SqlAlchemyPlanRepository,
        create_sqlite_engine,
    )
    from nutrition_plan_bot.domain.plans import PlanSource, PlanStatus
    from nutrition_plan_bot.runtime import build_controller
    from nutrition_plan_bot.settings import AppSettings

    settings = AppSettings(
        _env_file=None,
        telegram_bot_token="123456:abcdefghijklmnopqrstuvwxyzABCDEFG",
        authorized_user_id=123,
        deepseek_api_key="deepseek-secret",
        data_dir=tmp_path / "data",
    )

    async def build_twice() -> None:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _request: httpx.Response(500))
        ) as client:
            build_controller(settings, client)
            engine = create_sqlite_engine(settings.database_url)
            repository = SqlAlchemyPlanRepository(engine)
            first = repository.create_draft(
                PlanSource("one.pdf", "a" * 64, "pdfs/one.pdf", 100),
                {"title": "one"},
            )
            second = repository.create_draft(
                PlanSource("two.pdf", "b" * 64, "pdfs/two.pdf", 100),
                {"title": "two"},
            )
            repository.activate(first.id)
            repository.activate(second.id)
            engine.dispose()
            build_controller(settings, client)

    asyncio.run(build_twice())

    restarted_engine = create_sqlite_engine(settings.database_url)
    restarted = SqlAlchemyPlanRepository(restarted_engine)
    versions = restarted.list_versions()

    assert [version.status for version in versions] == [
        PlanStatus.SUPERSEDED,
        PlanStatus.ACTIVE,
    ]
    assert restarted.get_active().payload == {"title": "two"}
    restarted_engine.dispose()


def test_polling_limits_update_concurrency_for_single_user(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from aiogram import Dispatcher

    import nutrition_plan_bot.runtime as runtime_module
    from nutrition_plan_bot.runtime import run
    from nutrition_plan_bot.settings import AppSettings

    captured: dict[str, object] = {}

    async def fake_start_polling(self, bot, **kwargs) -> None:
        captured.update(kwargs)

    monkeypatch.setattr(Dispatcher, "start_polling", fake_start_polling)
    real_build_controller = runtime_module.build_controller

    def capture_http_timeout(settings, http_client):
        captured["http_timeout"] = http_client.timeout
        return real_build_controller(settings, http_client)

    monkeypatch.setattr(runtime_module, "build_controller", capture_http_timeout)
    settings = AppSettings(
        _env_file=None,
        telegram_bot_token="123456:abcdefghijklmnopqrstuvwxyzABCDEFG",
        authorized_user_id=123,
        deepseek_api_key="deepseek-secret",
        data_dir=tmp_path / "data",
        deepseek_request_timeout_seconds=77,
        deepseek_connect_timeout_seconds=11,
        telegram_concurrency_limit=3,
    )

    asyncio.run(run(settings))

    assert captured["tasks_concurrency_limit"] == 3
    assert captured["http_timeout"].connect == 11
    assert captured["http_timeout"].read == 77
