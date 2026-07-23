from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from ._decimal import domain_decimal_context
from .nutrition import MacroProfile


class FoodDataSource(StrEnum):
    CUSTOM_LABEL = "custom_label"
    TACO = "taco"


class FoodNotFoundError(LookupError):
    pass


class AmbiguousFoodError(LookupError):
    pass


@dataclass(frozen=True, slots=True)
class FoodItem:
    key: str
    name: str
    preparation: str
    macros_per_100g: MacroProfile
    source: FoodDataSource
    source_reference: str
    aliases: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for field_name in ("key", "name", "preparation", "source_reference"):
            value = getattr(self, field_name)
            if not isinstance(value, str):
                raise TypeError(f"{field_name} must be a string")
            if not value.strip():
                raise ValueError(f"{field_name} cannot be empty")
        if not isinstance(self.source, FoodDataSource):
            raise TypeError("source must be a FoodDataSource")
        if not isinstance(self.aliases, tuple):
            raise TypeError("aliases must be a tuple")
        if any(not isinstance(alias, str) or not alias.strip() for alias in self.aliases):
            raise ValueError("aliases must contain non-empty strings")

    def macros_for_grams(self, quantity_g: Decimal) -> MacroProfile:
        if not isinstance(quantity_g, Decimal):
            raise TypeError("quantity_g must be a Decimal")
        if not quantity_g.is_finite():
            raise ValueError("quantity_g must be finite")
        if quantity_g <= 0:
            raise ValueError("quantity_g must be positive")
        with domain_decimal_context(
            quantity_g,
            self.macros_per_100g.calories,
            self.macros_per_100g.protein_g,
            self.macros_per_100g.carbohydrates_g,
            self.macros_per_100g.fat_g,
        ):
            factor = quantity_g / Decimal("100")
            return MacroProfile(
                calories=self.macros_per_100g.calories * factor,
                protein_g=self.macros_per_100g.protein_g * factor,
                carbohydrates_g=self.macros_per_100g.carbohydrates_g * factor,
                fat_g=self.macros_per_100g.fat_g * factor,
            )
