from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


class HealthCheckError(RuntimeError):
    """Raised when local persistent state is not safe to use."""


def _migration_heads(config_path: Path) -> set[str]:
    if not config_path.is_file():
        raise HealthCheckError(f"Alembic config does not exist: {config_path}")
    config = Config(str(config_path))
    script_location = Path(config.get_main_option("script_location"))
    if not script_location.is_absolute():
        config.set_main_option(
            "script_location",
            str((config_path.parent / script_location).resolve()),
        )
    heads = set(ScriptDirectory.from_config(config).get_heads())
    if not heads:
        raise HealthCheckError("no Alembic migration head is defined")
    return heads


def _assert_data_dir_writable(data_dir: Path) -> None:
    if not data_dir.is_dir():
        raise HealthCheckError(f"data directory does not exist: {data_dir}")
    probe_path: Path | None = None
    try:
        descriptor, probe_name = tempfile.mkstemp(prefix=".health-", dir=data_dir)
        os.close(descriptor)
        probe_path = Path(probe_name)
    except OSError as exc:
        raise HealthCheckError(f"data directory is not writable: {data_dir}") from exc
    finally:
        if probe_path is not None:
            try:
                probe_path.unlink(missing_ok=True)
            except OSError as exc:
                raise HealthCheckError("data directory write probe could not be removed") from exc


def check_health(
    data_dir: Path,
    *,
    alembic_config_path: Path = Path("alembic.ini"),
    database_timeout_seconds: float = 2.0,
) -> None:
    if database_timeout_seconds <= 0:
        raise HealthCheckError("database health timeout must be positive")
    _assert_data_dir_writable(data_dir)
    database_path = data_dir / "nutrition.db"
    if not database_path.is_file():
        raise HealthCheckError(f"SQLite database does not exist: {database_path}")

    expected_revisions = _migration_heads(alembic_config_path.resolve())
    database_uri = f"{database_path.resolve().as_uri()}?mode=ro"
    try:
        with sqlite3.connect(
            database_uri,
            uri=True,
            timeout=database_timeout_seconds,
        ) as connection:
            integrity = connection.execute("PRAGMA quick_check(1)").fetchone()
            if integrity != ("ok",):
                raise HealthCheckError("SQLite quick check failed")
            applied_revisions = {
                row[0] for row in connection.execute("SELECT version_num FROM alembic_version")
            }
    except HealthCheckError:
        raise
    except sqlite3.Error as exc:
        raise HealthCheckError("SQLite database health query failed") from exc

    if applied_revisions != expected_revisions:
        raise HealthCheckError(
            "database migration revision does not match the packaged migration head"
        )


def main() -> int:
    data_dir = Path(os.environ.get("NUTRITION_BOT_DATA_DIR", "/data"))
    try:
        database_timeout_seconds = _positive_float_environment(
            "NUTRITION_BOT_HEALTHCHECK_DATABASE_TIMEOUT_SECONDS",
            default=2.0,
        )
        check_health(
            data_dir,
            database_timeout_seconds=database_timeout_seconds,
        )
    except HealthCheckError as exc:
        print(f"unhealthy: {exc}", file=sys.stderr)
        return 1
    print("healthy")
    return 0


def _positive_float_environment(name: str, *, default: float) -> float:
    raw_value = os.environ.get(name, str(default))
    try:
        value = float(raw_value)
    except ValueError as exc:
        raise HealthCheckError(f"{name} must be a positive number") from exc
    if value <= 0:
        raise HealthCheckError(f"{name} must be a positive number")
    return value


if __name__ == "__main__":
    raise SystemExit(main())
