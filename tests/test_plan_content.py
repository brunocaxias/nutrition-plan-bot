from decimal import Decimal

import pytest


def test_plan_draft_accepts_exact_string_macros_and_converts_to_profile() -> None:
    from nutrition_plan_bot.domain.plan_content import ParsedPlanDraft

    draft = ParsedPlanDraft.model_validate(
        {
            "schema_version": "1",
            "title": "Nutrition Plan",
            "meals": [
                {
                    "name": "Lunch",
                    "schedule": "12:00",
                    "target_macros": {
                        "protein_g": "40.0",
                        "carbohydrates_g": "55.5",
                        "fat_g": "12.0",
                        "kcal": "490",
                    },
                    "options": [
                        {
                            "name": "Rice, beans, and chicken",
                            "items": [
                                {
                                    "name": "Chicken breast",
                                    "quantity": "150",
                                    "unit": "g",
                                    "preparation": "grilled",
                                    "source_pages": [1],
                                    "stated_macros": None,
                                }
                            ],
                            "instructions": [],
                            "source_pages": [1],
                        }
                    ],
                    "instructions": ["Use cooked weights"],
                    "source_pages": [1],
                }
            ],
            "rules": [],
            "ambiguities": [],
        }
    )

    profile = draft.meals[0].target_macros.to_macro_profile()

    assert profile.protein_g == Decimal("40.0")
    assert profile.carbohydrates_g == Decimal("55.5")
    assert profile.fat_g == Decimal("12.0")
    assert profile.calories == Decimal("490")


def test_plan_draft_rejects_zero_item_quantity() -> None:
    from pydantic import ValidationError

    from nutrition_plan_bot.domain.plan_content import ParsedMealItem

    with pytest.raises(ValidationError, match="greater than zero"):
        ParsedMealItem.model_validate(
            {
                "name": "Chicken breast",
                "quantity": "0",
                "unit": "g",
                "preparation": None,
                "source_pages": [1],
                "stated_macros": None,
            }
        )


def test_parsed_macros_reject_json_numbers_and_missing_main_macro() -> None:
    from pydantic import ValidationError

    from nutrition_plan_bot.domain.plan_content import ParsedMacros

    with pytest.raises(ValidationError):
        ParsedMacros.model_validate(
            {
                "protein_g": 40,
                "carbohydrates_g": "50",
                "fat_g": "10",
                "kcal": "450",
            }
        )

    with pytest.raises(ValidationError):
        ParsedMacros.model_validate(
            {
                "protein_g": "40",
                "carbohydrates_g": "50",
                "kcal": "450",
            }
        )


def test_parsed_macros_preserve_main_three_when_kcal_is_missing() -> None:
    from nutrition_plan_bot.domain.plan_content import (
        IncompleteMacroProfileError,
        ParsedMacros,
    )

    macros = ParsedMacros.model_validate(
        {
            "protein_g": "40",
            "carbohydrates_g": "50",
            "fat_g": "10",
            "kcal": None,
        }
    )

    assert macros.protein_decimal == Decimal("40")
    assert macros.carbohydrates_decimal == Decimal("50")
    assert macros.fat_decimal == Decimal("10")
    with pytest.raises(IncompleteMacroProfileError, match="kcal is missing"):
        macros.to_macro_profile()


def test_parsed_macros_preserve_known_values_when_main_macro_is_explicitly_null() -> None:
    from nutrition_plan_bot.domain.plan_content import (
        IncompleteMacroProfileError,
        ParsedMacros,
    )

    macros = ParsedMacros.model_validate(
        {
            "protein_g": None,
            "carbohydrates_g": "50",
            "fat_g": "10",
            "kcal": "450",
        }
    )

    assert macros.protein_decimal is None
    assert macros.carbohydrates_decimal == Decimal("50")
    assert macros.fat_decimal == Decimal("10")
    with pytest.raises(IncompleteMacroProfileError, match="protein_g is missing"):
        macros.to_macro_profile()


def test_plan_models_forbid_extra_fields_and_empty_source_pages() -> None:
    from pydantic import ValidationError

    from nutrition_plan_bot.domain.plan_content import ParsedPlanRule

    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        ParsedPlanRule.model_validate(
            {
                "category": "constraint",
                "text": "Drink water",
                "source_pages": [1],
                "invented": True,
            }
        )

    with pytest.raises(ValidationError, match="at least 1 item"):
        ParsedPlanRule.model_validate(
            {
                "category": "constraint",
                "text": "Drink water",
                "source_pages": [],
            }
        )
