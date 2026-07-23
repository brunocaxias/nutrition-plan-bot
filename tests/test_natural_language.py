import asyncio
from collections.abc import Mapping
from decimal import Decimal

import pytest
from pydantic import ValidationError


def test_natural_language_router_validates_substitution_recipe() -> None:
    from nutrition_plan_bot.application.natural_language import NaturalLanguageRouter

    class Client:
        async def complete_json(
            self,
            *,
            system_prompt: str,
            user_prompt: str,
        ) -> Mapping[str, object]:
            assert "never invent" in system_prompt.lower()
            assert "replace lunch" in user_prompt.lower()
            return {
                "intent": "substitution",
                "days": None,
                "selections": {},
                "meal_name": "Lunch",
                "candidates": [
                    {
                        "name": "Chicken plate",
                        "ingredients": [
                            {
                                "food_name": "Chicken breast",
                                "quantity_g": "150",
                                "preparation": "grilled",
                            }
                        ],
                    }
                ],
                "ambiguities": [],
            }

    intent = asyncio.run(
        NaturalLanguageRouter(Client()).route("Replace lunch with 150 g grilled chicken breast")
    )
    candidates = intent.to_substitution_candidates()

    assert intent.intent == "substitution"
    assert candidates[0].ingredients[0].quantity_g == Decimal("150")


def test_natural_language_router_preserves_unknown_request_as_unknown() -> None:
    from nutrition_plan_bot.application.natural_language import NaturalLanguageRouter

    class Client:
        async def complete_json(self, **_kwargs) -> Mapping[str, object]:
            return {
                "intent": "unknown",
                "days": None,
                "selections": {},
                "meal_name": None,
                "candidates": [],
                "ambiguities": ["Request is not plan logistics"],
            }

    intent = asyncio.run(NaturalLanguageRouter(Client()).route("Diagnose this symptom"))

    assert intent.intent == "unknown"
    assert intent.ambiguities == ("Request is not plan logistics",)


def test_incomplete_substitution_is_returned_as_a_clarification() -> None:
    from nutrition_plan_bot.application.natural_language import NaturalLanguageRouter

    class Client:
        async def complete_json(self, **_kwargs) -> Mapping[str, object]:
            return {
                "intent": "substitution",
                "days": None,
                "selections": {},
                "meal_name": "Lunch",
                "candidates": [],
                "ambiguities": ["Which foods and gram quantities should be used?"],
            }

    intent = asyncio.run(NaturalLanguageRouter(Client()).route("Replace lunch"))

    assert intent.ambiguities == ("Which foods and gram quantities should be used?",)


def test_intent_rejects_fields_from_an_unrelated_operation() -> None:
    from nutrition_plan_bot.application.natural_language import RoutedIntent

    with pytest.raises(ValidationError, match="unrelated fields"):
        RoutedIntent.model_validate(
            {
                "intent": "unknown",
                "days": 2,
                "selections": {},
                "meal_name": None,
                "candidates": [],
                "ambiguities": [],
            }
        )
