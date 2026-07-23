from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook


def _catalog():
    from nutrition_plan_bot.adapters.sqlite import (
        SqlAlchemyFoodCatalog,
        create_schema,
        create_sqlite_engine,
    )

    engine = create_sqlite_engine("sqlite+pysqlite:///:memory:")
    create_schema(engine)
    return SqlAlchemyFoodCatalog(engine)


def _workbook(path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "CMVCol taco3"
    sheet.append([None] * 9)
    sheet.append([None] * 9)
    sheet.append([None] * 9)
    sheet.append(["Cereais e derivados"] + [None] * 8)
    sheet.append([1, "Arroz, integral, cozido", 70, 123.5, 516, 2.58, 1.04, "NA", 25.81])
    sheet["D5"].number_format = "0"
    for coordinate in ("F5", "G5", "I5"):
        sheet[coordinate].number_format = "0.0"
    sheet.append([2, "Produto, cru", 10, "*", 0, "NA", "Tr", "NA", None])
    workbook.save(path)


def test_taco_importer_uses_display_precision_and_skips_unknown_macros(
    tmp_path: Path,
) -> None:
    from nutrition_plan_bot.adapters.taco import TacoWorkbookImporter
    from nutrition_plan_bot.domain.foods import FoodDataSource

    path = tmp_path / "taco.xlsx"
    _workbook(path)
    catalog = _catalog()

    report = TacoWorkbookImporter(catalog).import_file(path)

    assert report.source_rows == 2
    assert report.imported_rows == 1
    assert report.skipped_rows == 1
    assert catalog.count_source(FoodDataSource.TACO) == 1
    food = catalog.resolve("arroz integral cozido")
    assert food.name == "Arroz integral"
    assert food.preparation == "cozido"
    assert food.macros_per_100g.calories == Decimal("124")
    assert food.macros_per_100g.protein_g == Decimal("2.6")
    assert food.macros_per_100g.carbohydrates_g == Decimal("25.8")
    assert food.macros_per_100g.fat_g == Decimal("1.0")


def test_bundled_taco_catalog_imports_all_usable_official_rows() -> None:
    from nutrition_plan_bot.adapters.taco import (
        TACO_IMPORTABLE_ROWS,
        bootstrap_bundled_taco_catalog,
    )
    from nutrition_plan_bot.domain.foods import FoodDataSource

    catalog = _catalog()

    report = bootstrap_bundled_taco_catalog(catalog)

    assert report is not None
    assert report.source_rows == 597
    assert report.imported_rows == TACO_IMPORTABLE_ROWS
    assert report.skipped_rows == 15
    assert catalog.count_source(FoodDataSource.TACO) == TACO_IMPORTABLE_ROWS
    assert bootstrap_bundled_taco_catalog(catalog) is None


def test_food_matching_ignores_accents_and_punctuation() -> None:
    from nutrition_plan_bot.adapters.taco import bootstrap_bundled_taco_catalog

    catalog = _catalog()
    bootstrap_bundled_taco_catalog(catalog)

    food = catalog.resolve("acai polpa com xarope de guarana e glucose")

    assert "Açaí" in food.name
