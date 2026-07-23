from decimal import Decimal, localcontext

import pytest


def _grocery_api():
    try:
        from nutrition_plan_bot.domain.groceries import (
            GroceryPortion,
            aggregate_groceries,
        )
    except ImportError as exc:
        pytest.fail(f"grocery domain API is not implemented: {exc}")
    return GroceryPortion, aggregate_groceries


def test_grocery_aggregation_sums_matching_portions() -> None:
    GroceryPortion, aggregate_groceries = _grocery_api()
    portions = [
        GroceryPortion(
            food_key="white-rice",
            name="White rice",
            quantity=Decimal("100"),
            unit="g",
            preparation_state="cooked",
        ),
        GroceryPortion(
            food_key="white-rice",
            name="White rice",
            quantity=Decimal("150"),
            unit="g",
            preparation_state="cooked",
        ),
    ]

    result = aggregate_groceries(portions, days=1)

    assert isinstance(result, tuple)
    assert len(result) == 1
    assert result[0].quantity == Decimal("250")


def test_grocery_aggregation_multiplies_a_resolved_daily_menu() -> None:
    GroceryPortion, aggregate_groceries = _grocery_api()
    portions = [
        GroceryPortion(
            food_key="white-rice",
            name="White rice",
            quantity=Decimal("100"),
            unit="g",
            preparation_state="cooked",
        ),
        GroceryPortion(
            food_key="white-rice",
            name="White rice",
            quantity=Decimal("50"),
            unit="g",
            preparation_state="cooked",
        ),
    ]

    result = aggregate_groceries(portions, days=7)

    assert result[0].quantity == Decimal("1050")


def test_grocery_portion_rejects_non_positive_quantity() -> None:
    GroceryPortion, _ = _grocery_api()

    with pytest.raises(ValueError, match="quantity must be positive"):
        GroceryPortion(
            food_key="white-rice",
            name="White rice",
            quantity=Decimal("0"),
            unit="g",
            preparation_state="cooked",
        )


def test_zero_days_returns_an_empty_grocery_list() -> None:
    GroceryPortion, aggregate_groceries = _grocery_api()
    portion = GroceryPortion(
        food_key="white-rice",
        name="White rice",
        quantity=Decimal("100"),
        unit="g",
        preparation_state="cooked",
    )

    assert aggregate_groceries([portion], days=0) == ()


@pytest.mark.parametrize(
    ("days", "exception", "message"),
    [
        (-1, ValueError, "days cannot be negative"),
        (1.5, TypeError, "days must be an integer"),
        (True, TypeError, "days must be an integer"),
    ],
)
def test_grocery_aggregation_rejects_invalid_day_counts(
    days: object,
    exception: type[Exception],
    message: str,
) -> None:
    _, aggregate_groceries = _grocery_api()

    with pytest.raises(exception, match=message):
        aggregate_groceries([], days=days)


@pytest.mark.parametrize(
    ("quantity", "exception", "message"),
    [
        (100.0, TypeError, "quantity must be a Decimal"),
        (Decimal("NaN"), ValueError, "quantity must be finite"),
        (Decimal("Infinity"), ValueError, "quantity must be finite"),
    ],
)
def test_grocery_portion_rejects_invalid_numeric_values(
    quantity: object,
    exception: type[Exception],
    message: str,
) -> None:
    GroceryPortion, _ = _grocery_api()

    with pytest.raises(exception, match=message):
        GroceryPortion(
            food_key="white-rice",
            name="White rice",
            quantity=quantity,
            unit="g",
            preparation_state="cooked",
        )


@pytest.mark.parametrize("field", ["food_key", "name", "unit"])
def test_grocery_portion_requires_identity_and_display_fields(field: str) -> None:
    GroceryPortion, _ = _grocery_api()
    values = {
        "food_key": "white-rice",
        "name": "White rice",
        "quantity": Decimal("100"),
        "unit": "g",
        "preparation_state": "cooked",
    }
    values[field] = " "

    with pytest.raises(ValueError, match=f"{field} cannot be empty"):
        GroceryPortion(**values)


@pytest.mark.parametrize("field", ["food_key", "name", "unit"])
def test_grocery_portion_requires_string_identity_fields(field: str) -> None:
    GroceryPortion, _ = _grocery_api()
    values = {
        "food_key": "white-rice",
        "name": "White rice",
        "quantity": Decimal("100"),
        "unit": "g",
        "preparation_state": "cooked",
    }
    values[field] = 1

    with pytest.raises(TypeError, match=f"{field} must be a string"):
        GroceryPortion(**values)


@pytest.mark.parametrize(
    ("second_unit", "second_preparation"),
    [("g", "cooked"), ("kg", "cooked"), ("g", "raw")],
)
def test_grocery_aggregation_rejects_conflicting_names_for_same_identity(
    second_unit: str,
    second_preparation: str,
) -> None:
    GroceryPortion, aggregate_groceries = _grocery_api()
    portions = [
        GroceryPortion(
            food_key="white-rice",
            name="White rice",
            quantity=Decimal("100"),
            unit="g",
            preparation_state="cooked",
        ),
        GroceryPortion(
            food_key="white-rice",
            name="Brown rice",
            quantity=Decimal("100"),
            unit=second_unit,
            preparation_state=second_preparation,
        ),
    ]

    with pytest.raises(ValueError, match="conflicting names"):
        aggregate_groceries(portions, days=1)


@pytest.mark.parametrize(
    ("preparation_state", "exception", "message"),
    [
        ("", ValueError, "preparation_state cannot be empty"),
        (" ", ValueError, "preparation_state cannot be empty"),
        (1, TypeError, "preparation_state must be a string"),
    ],
)
def test_grocery_portion_rejects_invalid_preparation_state(
    preparation_state: object,
    exception: type[Exception],
    message: str,
) -> None:
    GroceryPortion, _ = _grocery_api()

    with pytest.raises(exception, match=message):
        GroceryPortion(
            food_key="white-rice",
            name="White rice",
            quantity=Decimal("100"),
            unit="g",
            preparation_state=preparation_state,
        )


def test_grocery_output_keeps_preparation_states_separate_and_deterministic() -> None:
    GroceryPortion, aggregate_groceries = _grocery_api()
    raw = GroceryPortion(
        food_key="white-rice",
        name="White rice",
        quantity=Decimal("100"),
        unit="g",
        preparation_state="raw",
    )
    cooked = GroceryPortion(
        food_key="white-rice",
        name="White rice",
        quantity=Decimal("100"),
        unit="g",
        preparation_state="cooked",
    )

    forward = aggregate_groceries([raw, cooked], days=1)
    reverse = aggregate_groceries([cooked, raw], days=1)

    assert forward == reverse
    assert {line.preparation_state for line in forward} == {"raw", "cooked"}


def test_grocery_aggregation_does_not_inherit_ambient_decimal_precision() -> None:
    GroceryPortion, aggregate_groceries = _grocery_api()
    portion = GroceryPortion(
        food_key="white-rice",
        name="White rice",
        quantity=Decimal("1.23"),
        unit="kg",
        preparation_state="raw",
    )

    with localcontext() as context:
        context.prec = 2
        result = aggregate_groceries([portion], days=7)

    assert result[0].quantity == Decimal("8.61")


def test_grocery_aggregation_preserves_high_precision_quantities() -> None:
    GroceryPortion, aggregate_groceries = _grocery_api()
    portion = GroceryPortion(
        food_key="white-rice",
        name="White rice",
        quantity=Decimal("1.234567890123456789012345678901"),
        unit="kg",
        preparation_state="raw",
    )

    result = aggregate_groceries([portion], days=7)

    assert result[0].quantity == Decimal("8.641975230864197523086419752307")
