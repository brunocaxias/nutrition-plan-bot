import re
import unicodedata
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from importlib import resources
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.cell.cell import Cell
from openpyxl.cell.read_only import ReadOnlyCell

from nutrition_plan_bot.application.ports import FoodCatalog
from nutrition_plan_bot.domain.foods import FoodDataSource, FoodItem
from nutrition_plan_bot.domain.nutrition import MacroProfile

TACO_EDITION = "4"
TACO_WORKSHEET = "CMVCol taco3"
TACO_TOTAL_ROWS = 597
TACO_IMPORTABLE_ROWS = 582
TACO_SOURCE_URL = (
    "https://www.nepa.unicamp.br/wp-content/uploads/sites/27/2023/10/Taco-4a-Edicao.xlsx"
)

_PREPARATION_PATTERN = re.compile(
    r"(?:cru(?:a|as)?|cozid[ao]|assad[ao]|frit[ao]|grelhad[ao]|refogad[ao]|"
    r"congelad[ao]|drenad[ao]|enlatad[ao]|desidratad[ao]|torrad[ao]|"
    r"em conserva|em calda|no vapor|saute|à milanesa|pre-cozid[ao])"
)


class TacoImportError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class TacoImportReport:
    source_rows: int
    imported_rows: int
    skipped_rows: int


def _search_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    return "".join(character for character in decomposed if not unicodedata.combining(character))


def _split_description(description: str) -> tuple[str, str, tuple[str, ...]]:
    parts = tuple(part.strip() for part in description.split(",") if part.strip())
    if not parts:
        raise TacoImportError("TACO food description cannot be blank")

    last_part = parts[-1]
    has_preparation = len(parts) > 1 and _PREPARATION_PATTERN.search(_search_text(last_part))
    if has_preparation:
        name = " ".join(parts[:-1])
        preparation = last_part
    else:
        name = " ".join(parts)
        preparation = "conforme descrito na TACO"

    variants = (description, " ".join(parts), parts[0])
    aliases = tuple(dict.fromkeys(variant for variant in variants if variant != name))
    return name, preparation, aliases


def _decimal_from_cell(cell: Cell | ReadOnlyCell) -> tuple[Decimal | None, bool]:
    value = cell.value
    if value == "Tr":
        return Decimal("0"), True
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return None, False
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None, False
    if not number.is_finite():
        return None, False

    number_format = cell.number_format
    if number_format == "0":
        number = number.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    elif number_format == "0.0":
        number = number.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return number, False


class TacoWorkbookImporter:
    def __init__(self, catalog: FoodCatalog) -> None:
        self._catalog = catalog

    def import_file(self, workbook_path: Path) -> TacoImportReport:
        try:
            workbook = load_workbook(workbook_path, data_only=True, read_only=True)
        except Exception as exc:
            raise TacoImportError("could not read the TACO workbook") from exc

        try:
            if TACO_WORKSHEET not in workbook.sheetnames:
                raise TacoImportError(f"missing TACO worksheet {TACO_WORKSHEET!r}")
            worksheet = workbook[TACO_WORKSHEET]
            source_rows = 0
            imported_rows = 0
            for row in worksheet.iter_rows(min_row=5):
                identifier = row[0].value
                if not isinstance(identifier, int) or isinstance(identifier, bool):
                    continue
                source_rows += 1
                description = row[1].value
                if not isinstance(description, str) or not description.strip():
                    continue

                macro_cells = (row[3], row[5], row[8], row[6])
                converted = tuple(_decimal_from_cell(cell) for cell in macro_cells)
                if any(number is None for number, _trace in converted):
                    continue
                calories, protein, carbohydrates, fat = (number for number, _trace in converted)
                trace_present = any(trace for _number, trace in converted)
                name, preparation, aliases = _split_description(description.strip())
                trace_note = "; trace values represented as 0" if trace_present else ""
                self._catalog.upsert(
                    FoodItem(
                        key=f"taco:{TACO_EDITION}:{identifier}",
                        name=name,
                        preparation=preparation,
                        macros_per_100g=MacroProfile(
                            calories=calories,
                            protein_g=protein,
                            carbohydrates_g=carbohydrates,
                            fat_g=fat,
                        ),
                        source=FoodDataSource.TACO,
                        source_reference=(
                            f"TACO 4a edicao, alimento {identifier}, per 100 g; "
                            f"{TACO_SOURCE_URL}{trace_note}"
                        ),
                        aliases=aliases,
                    )
                )
                imported_rows += 1
            return TacoImportReport(
                source_rows=source_rows,
                imported_rows=imported_rows,
                skipped_rows=source_rows - imported_rows,
            )
        finally:
            workbook.close()


def bootstrap_bundled_taco_catalog(catalog: FoodCatalog) -> TacoImportReport | None:
    if catalog.count_source(FoodDataSource.TACO) == TACO_IMPORTABLE_ROWS:
        return None
    workbook_resource = resources.files("nutrition_plan_bot.resources").joinpath("taco-4a.xlsx")
    with resources.as_file(workbook_resource) as workbook_path:
        report = TacoWorkbookImporter(catalog).import_file(workbook_path)
    if report.source_rows != TACO_TOTAL_ROWS or report.imported_rows != TACO_IMPORTABLE_ROWS:
        raise TacoImportError("bundled TACO workbook did not produce the expected catalog")
    return report
