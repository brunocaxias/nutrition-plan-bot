from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_initial_migration_builds_and_removes_complete_schema(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir = tmp_path / "data"
    monkeypatch.setenv("NUTRITION_BOT_DATA_DIR", str(data_dir))
    config = Config(str(PROJECT_ROOT / "alembic.ini"))

    command.upgrade(config, "head")

    engine = sa.create_engine(f"sqlite+pysqlite:///{data_dir / 'nutrition.db'}")
    inspector = sa.inspect(engine)
    assert set(inspector.get_table_names()) == {
        "alembic_version",
        "conversation_memory",
        "food_items",
        "plan_source_pages",
        "plan_versions",
        "saved_substitutions",
        "user_profile",
    }
    assert {index["name"] for index in inspector.get_indexes("food_items")} == {
        "ix_food_items_normalized_name",
        "ix_food_items_normalized_preparation",
    }
    assert "uq_plan_versions_one_active" in {
        index["name"] for index in inspector.get_indexes("plan_versions")
    }
    assert {index["name"] for index in inspector.get_indexes("saved_substitutions")} == {
        "ix_saved_substitutions_plan_created"
    }
    with engine.connect() as connection:
        assert connection.scalar(sa.text("SELECT version_num FROM alembic_version")) == (
            "0002_add_chat_context"
        )
    engine.dispose()
    command.check(config)

    command.downgrade(config, "base")

    downgraded_engine = sa.create_engine(f"sqlite+pysqlite:///{data_dir / 'nutrition.db'}")
    assert sa.inspect(downgraded_engine).get_table_names() == ["alembic_version"]
    downgraded_engine.dispose()
