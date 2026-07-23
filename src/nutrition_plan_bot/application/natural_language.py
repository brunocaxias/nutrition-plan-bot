import json
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from nutrition_plan_bot.domain.plan_content import DecimalText, NonEmptyText
from nutrition_plan_bot.domain.substitutions import RecipeIngredient, SubstitutionCandidate

from .ports import JsonCompletionClient

INTENT_SYSTEM_PROMPT = """Classify one user message into a plan-bound logistics intent.

Return JSON only.

Allowed intents: skipped_meal, groceries, substitution, unknown.
- Extract only values explicitly written by the user. Never invent quantities, foods, meal names,
  menu selections, nutrition values, or medical advice.
- For groceries, extract a positive integer day count and any explicit meal-to-option selections.
- For substitutions, extract the target meal and one or more candidate recipes. Every ingredient
  requires an explicit quantity in grams. Put missing or conflicting details in ambiguities.
- Medical, treatment, diagnosis, supplementation, or unrelated requests are unknown.

Return exactly this JSON shape with every field present:
{
  "intent": "skipped_meal|groceries|substitution|unknown",
  "days": "positive integer or null",
  "selections": {"meal name": "option name"},
  "meal_name": "string or null",
  "candidates": [{
    "name": "string",
    "ingredients": [{
      "food_name": "string",
      "quantity_g": "positive decimal string",
      "preparation": "string or null"
    }]
  }],
  "ambiguities": ["string"]
}"""


class NaturalLanguageOutputError(ValueError):
    pass


class _IntentModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class IntentIngredient(_IntentModel):
    food_name: NonEmptyText
    quantity_g: DecimalText
    preparation: NonEmptyText | None


class IntentCandidate(_IntentModel):
    name: NonEmptyText
    ingredients: Annotated[tuple[IntentIngredient, ...], Field(min_length=1)]


class RoutedIntent(_IntentModel):
    intent: Literal["skipped_meal", "groceries", "substitution", "unknown"]
    days: Annotated[int, Field(strict=True, gt=0)] | None
    selections: dict[NonEmptyText, NonEmptyText]
    meal_name: NonEmptyText | None
    candidates: tuple[IntentCandidate, ...]
    ambiguities: tuple[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)], ...]

    @model_validator(mode="after")
    def _intent_fields_must_be_consistent(self) -> "RoutedIntent":
        if self.intent == "groceries":
            if self.meal_name is not None or self.candidates:
                raise ValueError("groceries intent contains substitution fields")
            if self.days is None and not self.ambiguities:
                raise ValueError("groceries intent requires days or an ambiguity")
        elif self.intent == "substitution":
            if self.days is not None or self.selections:
                raise ValueError("substitution intent contains grocery fields")
            incomplete = self.meal_name is None or not self.candidates
            if incomplete and not self.ambiguities:
                raise ValueError("substitution intent requires details or an ambiguity")
        elif any(
            (
                self.days is not None,
                bool(self.selections),
                self.meal_name is not None,
                bool(self.candidates),
            )
        ):
            raise ValueError(f"{self.intent} intent contains unrelated fields")
        return self

    def to_substitution_candidates(self) -> tuple[SubstitutionCandidate, ...]:
        if self.intent != "substitution" or self.ambiguities:
            raise ValueError("intent is not a complete substitution request")
        return tuple(
            SubstitutionCandidate(
                name=candidate.name,
                ingredients=tuple(
                    RecipeIngredient(
                        food_name=ingredient.food_name,
                        quantity_g=Decimal(ingredient.quantity_g),
                        preparation=ingredient.preparation,
                    )
                    for ingredient in candidate.ingredients
                ),
            )
            for candidate in self.candidates
        )


class NaturalLanguageRouter:
    def __init__(self, client: JsonCompletionClient) -> None:
        self._client = client

    async def route(self, text: str) -> RoutedIntent:
        output = await self._client.complete_json(
            system_prompt=INTENT_SYSTEM_PROMPT,
            user_prompt="USER_MESSAGE=" + json.dumps(text, ensure_ascii=False),
        )
        try:
            return RoutedIntent.model_validate(output)
        except ValidationError as exc:
            raise NaturalLanguageOutputError("AI intent output failed strict validation") from exc
