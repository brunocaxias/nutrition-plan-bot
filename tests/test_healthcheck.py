import sqlite3
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

from nutrition_plan_bot.healthcheck import HealthCheckError, check_health


def test_healthcheck_rejects_non_positive_database_timeout(tmp_path: Path) -> None:
    with pytest.raises(HealthCheckError, match="timeout must be positive"):
        check_health(tmp_path, database_timeout_seconds=0)


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _upgrade_database(monkeypatch: pytest.MonkeyPatch, data_dir: Path) -> None:
    monkeypatch.setenv("NUTRITION_BOT_DATA_DIR", str(data_dir))
    command.upgrade(Config(str(PROJECT_ROOT / "alembic.ini")), "head")


def test_healthcheck_accepts_writable_current_sqlite_database(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir = tmp_path / "data"
    _upgrade_database(monkeypatch, data_dir)

    check_health(data_dir, alembic_config_path=PROJECT_ROOT / "alembic.ini")


def test_healthcheck_rejects_database_without_alembic_revision(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    sqlite3.connect(data_dir / "nutrition.db").close()

    with pytest.raises(HealthCheckError, match="health query failed"):
        check_health(data_dir, alembic_config_path=PROJECT_ROOT / "alembic.ini")


def test_healthcheck_rejects_stale_migration_revision(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir = tmp_path / "data"
    _upgrade_database(monkeypatch, data_dir)
    with sqlite3.connect(data_dir / "nutrition.db") as connection:
        connection.execute("UPDATE alembic_version SET version_num = 'stale_revision'")

    with pytest.raises(HealthCheckError, match="does not match"):
        check_health(data_dir, alembic_config_path=PROJECT_ROOT / "alembic.ini")
