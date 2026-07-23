from collections.abc import Mapping
from dataclasses import dataclass, fields
from decimal import Decimal
from types import MappingProxyType

from ._decimal import domain_decimal_context

DEFAULT_TOLERANCE = Decimal("0.10")
EQUIVALENCE_NUTRIENTS = ("protein_g", "carbohydrates_g", "fat_g")


@dataclass(frozen=True, slots=True)
class MacroProfile:
    calories: Decimal
    protein_g: Decimal
    carbohydrates_g: Decimal
    fat_g: Decimal

    def __post_init__(self) -> None:
        for field in fields(self):
            value = getattr(self, field.name)
            if not isinstance(value, Decimal):
                raise TypeError(f"{field.name} must be a Decimal")
            if not value.is_finite():
                raise ValueError(f"{field.name} must be finite")
            if value < 0:
                raise ValueError(f"{field.name} cannot be negative")


@dataclass(frozen=True, slots=True)
class MacroDifference:
    target: Decimal
    result: Decimal
    delta: Decimal
    relative_delta: Decimal | None
    within_tolerance: bool


@dataclass(frozen=True, slots=True)
class MacroComparison:
    differences: Mapping[str, MacroDifference]

    @property
    def is_equivalent(self) -> bool:
        return all(
            self.differences[nutrient].within_tolerance for nutrient in EQUIVALENCE_NUTRIENTS
        )


def compare_macros(
    target: MacroProfile,
    result: MacroProfile,
    *,
    tolerance: Decimal = DEFAULT_TOLERANCE,
) -> MacroComparison:
    if not isinstance(tolerance, Decimal):
        raise TypeError("tolerance must be a Decimal")
    if not tolerance.is_finite():
        raise ValueError("tolerance must be finite")
    if tolerance < 0:
        raise ValueError("tolerance cannot be negative")

    compared_values = tuple(
        (field.name, getattr(target, field.name), getattr(result, field.name))
        for field in fields(MacroProfile)
    )
    differences: dict[str, MacroDifference] = {}
    with domain_decimal_context(
        tolerance,
        *(
            value
            for _, target_value, result_value in compared_values
            for value in (target_value, result_value)
        ),
    ):
        for field_name, target_value, result_value in compared_values:
            delta = result_value - target_value
            relative_delta = abs(delta) / abs(target_value) if target_value else None
            differences[field_name] = MacroDifference(
                target=target_value,
                result=result_value,
                delta=delta,
                relative_delta=relative_delta,
                within_tolerance=abs(delta) <= abs(target_value) * tolerance,
            )
    return MacroComparison(differences=MappingProxyType(differences))
