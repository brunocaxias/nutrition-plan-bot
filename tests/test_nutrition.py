from decimal import Decimal, localcontext

import pytest


def _nutrition_api():
    try:
        from nutrition_plan_bot.domain.nutrition import MacroProfile, compare_macros
    except ImportError as exc:
        pytest.fail(f"nutrition domain API is not implemented: {exc}")
    return MacroProfile, compare_macros


def test_macro_equivalence_includes_the_exact_ten_percent_boundary() -> None:
    MacroProfile, compare_macros = _nutrition_api()
    target = MacroProfile(
        calories=Decimal("100"),
        protein_g=Decimal("10"),
        carbohydrates_g=Decimal("20"),
        fat_g=Decimal("5"),
    )
    result = MacroProfile(
        calories=Decimal("110"),
        protein_g=Decimal("11"),
        carbohydrates_g=Decimal("22"),
        fat_g=Decimal("5.5"),
    )

    report = compare_macros(target, result)

    assert report.is_equivalent is True


def test_macro_equivalence_reports_which_nutrient_exceeds_tolerance() -> None:
    MacroProfile, compare_macros = _nutrition_api()
    target = MacroProfile(
        calories=Decimal("100"),
        protein_g=Decimal("10"),
        carbohydrates_g=Decimal("20"),
        fat_g=Decimal("5"),
    )
    result = MacroProfile(
        calories=Decimal("105"),
        protein_g=Decimal("11.01"),
        carbohydrates_g=Decimal("20"),
        fat_g=Decimal("5"),
    )

    report = compare_macros(target, result)

    assert report.is_equivalent is False
    assert getattr(report, "differences", None) is not None
    protein = report.differences["protein_g"]
    assert protein.target == Decimal("10")
    assert protein.result == Decimal("11.01")
    assert protein.delta == Decimal("1.01")
    assert protein.relative_delta == Decimal("0.101")
    assert protein.within_tolerance is False


def test_calories_are_reported_but_do_not_gate_macro_equivalence() -> None:
    MacroProfile, compare_macros = _nutrition_api()
    target = MacroProfile(
        calories=Decimal("100"),
        protein_g=Decimal("10"),
        carbohydrates_g=Decimal("20"),
        fat_g=Decimal("5"),
    )
    result = MacroProfile(
        calories=Decimal("150"),
        protein_g=Decimal("10"),
        carbohydrates_g=Decimal("20"),
        fat_g=Decimal("5"),
    )

    report = compare_macros(target, result)

    assert report.is_equivalent is True
    assert report.differences["calories"].delta == Decimal("50")
    assert report.differences["calories"].relative_delta == Decimal("0.5")


def test_macro_profile_rejects_negative_values() -> None:
    MacroProfile, _ = _nutrition_api()

    with pytest.raises(ValueError, match="cannot be negative"):
        MacroProfile(
            calories=Decimal("100"),
            protein_g=Decimal("-1"),
            carbohydrates_g=Decimal("20"),
            fat_g=Decimal("5"),
        )


def test_macro_profile_requires_decimal_values() -> None:
    MacroProfile, _ = _nutrition_api()

    with pytest.raises(TypeError, match="must be a Decimal"):
        MacroProfile(
            calories=100.0,
            protein_g=Decimal("10"),
            carbohydrates_g=Decimal("20"),
            fat_g=Decimal("5"),
        )


@pytest.mark.parametrize("value", [Decimal("NaN"), Decimal("Infinity")])
def test_macro_profile_rejects_non_finite_values(value: Decimal) -> None:
    MacroProfile, _ = _nutrition_api()

    with pytest.raises(ValueError, match="must be finite"):
        MacroProfile(
            calories=value,
            protein_g=Decimal("10"),
            carbohydrates_g=Decimal("20"),
            fat_g=Decimal("5"),
        )


@pytest.mark.parametrize(
    ("tolerance", "exception", "message"),
    [
        (0.1, TypeError, "tolerance must be a Decimal"),
        (Decimal("-0.1"), ValueError, "tolerance cannot be negative"),
        (Decimal("NaN"), ValueError, "tolerance must be finite"),
    ],
)
def test_macro_comparison_rejects_invalid_tolerance(
    tolerance: object,
    exception: type[Exception],
    message: str,
) -> None:
    MacroProfile, compare_macros = _nutrition_api()
    profile = MacroProfile(
        calories=Decimal("100"),
        protein_g=Decimal("10"),
        carbohydrates_g=Decimal("20"),
        fat_g=Decimal("5"),
    )

    with pytest.raises(exception, match=message):
        compare_macros(profile, profile, tolerance=tolerance)


def test_macro_comparison_exposes_read_only_differences() -> None:
    MacroProfile, compare_macros = _nutrition_api()
    profile = MacroProfile(
        calories=Decimal("100"),
        protein_g=Decimal("10"),
        carbohydrates_g=Decimal("20"),
        fat_g=Decimal("5"),
    )
    report = compare_macros(profile, profile)

    with pytest.raises(TypeError):
        report.differences["calories"] = report.differences["protein_g"]


def test_zero_target_and_zero_result_pass_without_a_relative_delta() -> None:
    MacroProfile, compare_macros = _nutrition_api()
    profile = MacroProfile(
        calories=Decimal("0"),
        protein_g=Decimal("0"),
        carbohydrates_g=Decimal("0"),
        fat_g=Decimal("0"),
    )

    report = compare_macros(profile, profile)

    assert report.is_equivalent is True
    assert all(difference.relative_delta is None for difference in report.differences.values())


def test_positive_result_for_a_zero_macro_target_fails_equivalence() -> None:
    MacroProfile, compare_macros = _nutrition_api()
    target = MacroProfile(
        calories=Decimal("0"),
        protein_g=Decimal("0"),
        carbohydrates_g=Decimal("0"),
        fat_g=Decimal("0"),
    )
    result = MacroProfile(
        calories=Decimal("0"),
        protein_g=Decimal("0.1"),
        carbohydrates_g=Decimal("0"),
        fat_g=Decimal("0"),
    )

    report = compare_macros(target, result)

    assert report.is_equivalent is False
    assert report.differences["protein_g"].relative_delta is None


def test_result_at_zero_is_a_full_relative_difference_from_positive_target() -> None:
    MacroProfile, compare_macros = _nutrition_api()
    target = MacroProfile(
        calories=Decimal("100"),
        protein_g=Decimal("10"),
        carbohydrates_g=Decimal("20"),
        fat_g=Decimal("5"),
    )
    result = MacroProfile(
        calories=Decimal("0"),
        protein_g=Decimal("0"),
        carbohydrates_g=Decimal("0"),
        fat_g=Decimal("0"),
    )

    report = compare_macros(target, result)

    assert report.is_equivalent is False
    assert report.differences["protein_g"].relative_delta == Decimal("1")


@pytest.mark.parametrize("nutrient", ["protein_g", "carbohydrates_g", "fat_g"])
@pytest.mark.parametrize(
    ("factor", "expected"),
    [
        (Decimal("0.899"), False),
        (Decimal("0.900"), True),
        (Decimal("0.901"), True),
        (Decimal("1.099"), True),
        (Decimal("1.100"), True),
        (Decimal("1.101"), False),
    ],
)
def test_each_gated_macro_obeys_the_symmetric_ten_percent_boundary(
    nutrient: str,
    factor: Decimal,
    expected: bool,
) -> None:
    MacroProfile, compare_macros = _nutrition_api()
    target_values = {
        "calories": Decimal("100"),
        "protein_g": Decimal("100"),
        "carbohydrates_g": Decimal("100"),
        "fat_g": Decimal("100"),
    }
    result_values = target_values.copy()
    result_values[nutrient] *= factor

    report = compare_macros(MacroProfile(**target_values), MacroProfile(**result_values))

    assert report.is_equivalent is expected


def test_macro_comparison_does_not_inherit_ambient_decimal_precision() -> None:
    MacroProfile, compare_macros = _nutrition_api()
    target = MacroProfile(
        calories=Decimal("100"),
        protein_g=Decimal("10"),
        carbohydrates_g=Decimal("20"),
        fat_g=Decimal("5"),
    )
    result = MacroProfile(
        calories=Decimal("100"),
        protein_g=Decimal("11.01"),
        carbohydrates_g=Decimal("20"),
        fat_g=Decimal("5"),
    )

    with localcontext() as context:
        context.prec = 2
        report = compare_macros(target, result)

    assert report.is_equivalent is False
    assert report.differences["protein_g"].delta == Decimal("1.01")


def test_macro_comparison_preserves_input_precision_above_context_default() -> None:
    MacroProfile, compare_macros = _nutrition_api()
    target = MacroProfile(
        calories=Decimal("100"),
        protein_g=Decimal("1.000000000000000000000000000000"),
        carbohydrates_g=Decimal("20"),
        fat_g=Decimal("5"),
    )
    result = MacroProfile(
        calories=Decimal("100"),
        protein_g=Decimal("1.100000000000000000000000000001"),
        carbohydrates_g=Decimal("20"),
        fat_g=Decimal("5"),
    )

    report = compare_macros(target, result)

    assert report.is_equivalent is False
    assert report.differences["protein_g"].delta == Decimal("0.100000000000000000000000000001")
