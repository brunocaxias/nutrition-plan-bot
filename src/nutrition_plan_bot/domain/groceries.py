from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from ._decimal import domain_decimal_context


@dataclass(frozen=True, slots=True)
class GroceryPortion:
    food_key: str
    name: str
    quantity: Decimal
    unit: str
    preparation_state: str | None = None

    def __post_init__(self) -> None:
        for field_name in ("food_key", "name", "unit"):
            value = getattr(self, field_name)
            if not isinstance(value, str):
                raise TypeError(f"{field_name} must be a string")
            if not value.strip():
                raise ValueError(f"{field_name} cannot be empty")
        if self.preparation_state is not None:
            if not isinstance(self.preparation_state, str):
                raise TypeError("preparation_state must be a string or None")
            if not self.preparation_state.strip():
                raise ValueError("preparation_state cannot be empty")
        if not isinstance(self.quantity, Decimal):
            raise TypeError("quantity must be a Decimal")
        if not self.quantity.is_finite():
            raise ValueError("quantity must be finite")
        if self.quantity <= 0:
            raise ValueError("quantity must be positive")


@dataclass(frozen=True, slots=True)
class GroceryLine:
    food_key: str
    name: str
    quantity: Decimal
    unit: str
    preparation_state: str | None = None


def aggregate_groceries(
    portions: Iterable[GroceryPortion],
    *,
    days: int,
) -> tuple[GroceryLine, ...]:
    if isinstance(days, bool) or not isinstance(days, int):
        raise TypeError("days must be an integer")
    if days < 0:
        raise ValueError("days cannot be negative")
    if days == 0:
        return ()

    names_by_food_key: dict[str, str] = {}
    grouped: dict[tuple[str, str, str | None], GroceryLine] = {}
    for portion in portions:
        known_name = names_by_food_key.setdefault(portion.food_key, portion.name)
        if known_name != portion.name:
            raise ValueError(f"conflicting names for food identity {portion.food_key!r}")

        key = (portion.food_key, portion.unit, portion.preparation_state)
        current = grouped.get(key)
        current_quantity = current.quantity if current else Decimal("0")
        with domain_decimal_context(portion.quantity, current_quantity, Decimal(days)):
            quantity = (portion.quantity * days) + (current_quantity)
        grouped[key] = GroceryLine(
            food_key=portion.food_key,
            name=current.name if current else portion.name,
            quantity=quantity,
            unit=portion.unit,
            preparation_state=portion.preparation_state,
        )
    return tuple(
        sorted(
            grouped.values(),
            key=lambda line: (
                line.name.casefold(),
                line.food_key,
                line.unit,
                line.preparation_state or "",
            ),
        )
    )
