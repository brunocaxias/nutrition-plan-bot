from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from .nutrition import MacroProfile

NonEmptyText = Annotated[
    str,
    Field(strict=True),
    StringConstraints(strip_whitespace=True, min_length=1),
]
DecimalText = Annotated[
    str,
    Field(strict=True),
    StringConstraints(
        strip_whitespace=True,
        pattern=r"^(?:0|[1-9]\d*)(?:\.\d+)?$",
    ),
]
PositivePage = Annotated[int, Field(strict=True, ge=1)]
SourcePages = Annotated[tuple[PositivePage, ...], Field(min_length=1)]


class _StrictPlanModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class IncompleteMacroProfileError(ValueError):
    pass


class ParsedMacros(_StrictPlanModel):
    protein_g: DecimalText | None
    carbohydrates_g: DecimalText | None
    fat_g: DecimalText | None
    kcal: DecimalText | None

    @property
    def protein_decimal(self) -> Decimal | None:
        return Decimal(self.protein_g) if self.protein_g is not None else None

    @property
    def carbohydrates_decimal(self) -> Decimal | None:
        return Decimal(self.carbohydrates_g) if self.carbohydrates_g is not None else None

    @property
    def fat_decimal(self) -> Decimal | None:
        return Decimal(self.fat_g) if self.fat_g is not None else None

    def to_macro_profile(self) -> MacroProfile:
        values = {
            "protein_g": self.protein_decimal,
            "carbohydrates_g": self.carbohydrates_decimal,
            "fat_g": self.fat_decimal,
            "kcal": Decimal(self.kcal) if self.kcal is not None else None,
        }
        missing = next((name for name, value in values.items() if value is None), None)
        if missing is not None:
            raise IncompleteMacroProfileError(f"{missing} is missing from the source plan")
        return MacroProfile(
            calories=values["kcal"],
            protein_g=values["protein_g"],
            carbohydrates_g=values["carbohydrates_g"],
            fat_g=values["fat_g"],
        )


class ParsedMealItem(_StrictPlanModel):
    name: NonEmptyText
    quantity: DecimalText | None
    unit: NonEmptyText | None
    preparation: NonEmptyText | None
    source_pages: SourcePages
    stated_macros: ParsedMacros | None

    @field_validator("quantity")
    @classmethod
    def _quantity_must_be_positive(cls, value: str | None) -> str | None:
        if value is not None and Decimal(value) <= 0:
            raise ValueError("quantity must be greater than zero")
        return value


class ParsedMealOption(_StrictPlanModel):
    name: NonEmptyText
    items: Annotated[tuple[ParsedMealItem, ...], Field(min_length=1)]
    instructions: tuple[NonEmptyText, ...]
    source_pages: SourcePages


class ParsedMeal(_StrictPlanModel):
    name: NonEmptyText
    schedule: NonEmptyText | None
    target_macros: ParsedMacros | None
    options: Annotated[tuple[ParsedMealOption, ...], Field(min_length=1)]
    instructions: tuple[NonEmptyText, ...]
    source_pages: SourcePages


class ParsedPlanRule(_StrictPlanModel):
    category: NonEmptyText
    text: NonEmptyText
    source_pages: SourcePages


class ParsedPlanAmbiguity(_StrictPlanModel):
    field_path: NonEmptyText
    question: NonEmptyText
    source_pages: SourcePages
    blocking: Annotated[bool, Field(strict=True)]


class ParsedPlanDraft(_StrictPlanModel):
    schema_version: Literal["1"]
    title: NonEmptyText | None
    meals: Annotated[tuple[ParsedMeal, ...], Field(min_length=1)]
    rules: tuple[ParsedPlanRule, ...]
    ambiguities: tuple[ParsedPlanAmbiguity, ...]
