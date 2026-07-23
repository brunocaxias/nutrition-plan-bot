from importlib import resources
from pathlib import Path

from alembic import command
from alembic.config import Config


def upgrade_database(data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    data_dir.chmod(0o700)
    project_root = Path(__file__).resolve().parents[3]
    source_config = project_root / "alembic.ini"
    source_migrations = project_root / "migrations"
    if source_config.is_file() and source_migrations.is_dir():
        _upgrade(source_config, source_migrations, data_dir)
        return

    package = resources.files("nutrition_plan_bot")
    config_resource = package.joinpath("alembic.ini")
    migrations_resource = package.joinpath("migrations")
    with (
        resources.as_file(config_resource) as config_path,
        resources.as_file(migrations_resource) as migrations_path,
    ):
        _upgrade(config_path, migrations_path, data_dir)


def _upgrade(config_path: Path, migrations_path: Path, data_dir: Path) -> None:
    config = Config(str(config_path))
    config.attributes["configure_logger"] = False
    config.set_main_option("script_location", str(migrations_path))
    config.set_main_option("nutrition_data_dir", str(data_dir.resolve()))
    command.upgrade(config, "head")
