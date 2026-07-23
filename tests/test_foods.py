from decimal import Decimal

import pytest


def _food(key: str, source_name: str, *, preparation: str = "grilled"):
    from nutrition_plan_bot.domain.foods import FoodDataSource, FoodItem
    from nutrition_plan_bot.domain.nutrition import MacroProfile

    source = FoodDataSource(source_name)
    return FoodItem(
        key=key,
        name="Chicken breast",
        preparation=preparation,
        macros_per_100g=MacroProfile(
            calories=Decimal("159"),
            protein_g=Decimal("32"),
            carbohydrates_g=Decimal("0"),
            fat_g=Decimal("2.5"),
        ),
        source=source,
        source_reference=f"source:{key}",
        aliases=("chicken",),
    )


def test_food_item_calculates_traceable_macros_for_grams() -> None:
    from nutrition_plan_bot.domain.foods import FoodDataSource, FoodItem
    from nutrition_plan_bot.domain.nutrition import MacroProfile

    item = FoodItem(
        key="taco:123",
        name="Chicken breast",
        preparation="grilled",
        macros_per_100g=MacroProfile(
            calories=Decimal("159"),
            protein_g=Decimal("32"),
            carbohydrates_g=Decimal("0"),
            fat_g=Decimal("2.5"),
        ),
        source=FoodDataSource.TACO,
        source_reference="TACO 4ed item 123",
        aliases=("chicken",),
    )

    macros = item.macros_for_grams(Decimal("150"))

    assert macros.calories == Decimal("238.5")
    assert macros.protein_g == Decimal("48.0")
    assert macros.carbohydrates_g == Decimal("0.0")
    assert macros.fat_g == Decimal("3.75")


def test_sqlite_food_catalog_prefers_custom_label_over_taco() -> None:
    from nutrition_plan_bot.adapters.sqlite import (
        SqlAlchemyFoodCatalog,
        create_schema,
        create_sqlite_engine,
    )
    from nutrition_plan_bot.domain.foods import FoodDataSource

    engine = create_sqlite_engine("sqlite+pysqlite:///:memory:")
    create_schema(engine)
    catalog = SqlAlchemyFoodCatalog(engine)
    catalog.upsert(_food("taco:123", FoodDataSource.TACO.value))
    catalog.upsert(_food("custom:chicken", FoodDataSource.CUSTOM_LABEL.value))

    resolved = catalog.resolve("chicken", preparation="grilled")

    assert resolved.key == "custom:chicken"
    assert resolved.source is FoodDataSource.CUSTOM_LABEL


def test_food_catalog_requires_preparation_when_matches_are_ambiguous() -> None:
    from nutrition_plan_bot.adapters.sqlite import (
        SqlAlchemyFoodCatalog,
        create_schema,
        create_sqlite_engine,
    )
    from nutrition_plan_bot.domain.foods import AmbiguousFoodError, FoodDataSource

    engine = create_sqlite_engine("sqlite+pysqlite:///:memory:")
    create_schema(engine)
    catalog = SqlAlchemyFoodCatalog(engine)
    catalog.upsert(_food("taco:raw", FoodDataSource.TACO.value, preparation="raw"))
    catalog.upsert(_food("taco:cooked", FoodDataSource.TACO.value, preparation="cooked"))

    with pytest.raises(AmbiguousFoodError, match="preparation"):
        catalog.resolve("chicken")


def test_food_catalog_personal_data_purge_keeps_taco_and_removes_custom() -> None:
    from nutrition_plan_bot.adapters.sqlite import (
        SqlAlchemyFoodCatalog,
        create_schema,
        create_sqlite_engine,
    )
    from nutrition_plan_bot.domain.foods import FoodDataSource

    engine = create_sqlite_engine("sqlite+pysqlite:///:memory:")
    create_schema(engine)
    catalog = SqlAlchemyFoodCatalog(engine)
    catalog.upsert(_food("taco:123", FoodDataSource.TACO.value))
    catalog.upsert(_food("custom:chicken", FoodDataSource.CUSTOM_LABEL.value))

    catalog.delete_personal_data()

    assert catalog.resolve("chicken", preparation="grilled").source is FoodDataSource.TACO
