from decimal import Decimal

from pydantic import ValidationError

from nutrition_plan_bot.domain._decimal import domain_decimal_context
from nutrition_plan_bot.domain.nutrition import MacroProfile, compare_macros
from nutrition_plan_bot.domain.plan_content import ParsedPlanDraft
from nutrition_plan_bot.domain.substitutions import (
    ResolvedRecipeIngredient,
    SavedSubstitution,
    SubstitutionCandidate,
    SubstitutionResult,
)

from .ports import FoodCatalog, PlanRepository, SubstitutionRepository


class NoActivePlanError(LookupError):
    pass


class MealNotFoundError(LookupError):
    pass


class SubstitutionService:
    def __init__(
        self,
        repository: PlanRepository,
        food_catalog: FoodCatalog,
        history: SubstitutionRepository,
        *,
        recent_limit: int = 20,
    ) -> None:
        if recent_limit <= 0:
            raise ValueError("recent_limit must be positive")
        self._repository = repository
        self._food_catalog = food_catalog
        self._history = history
        self._recent_limit = recent_limit

    def evaluate(
        self,
        meal_name: str,
        candidates: tuple[SubstitutionCandidate, ...],
    ) -> tuple[SubstitutionResult, ...]:
        active = self._repository.get_active()
        if active is None:
            raise NoActivePlanError("there is no active plan")
        try:
            plan = ParsedPlanDraft.model_validate(active.payload)
        except ValidationError as exc:
            raise ValueError("active plan payload is invalid") from exc
        matches = [meal for meal in plan.meals if meal.name.casefold() == meal_name.casefold()]
        if len(matches) != 1:
            raise MealNotFoundError(f"meal {meal_name!r} was not found")
        target_macros = matches[0].target_macros
        if target_macros is None:
            raise ValueError(
                "target meal has no confirmed macros; review it before comparing substitutions"
            )
        target = target_macros.to_macro_profile()
        results = tuple(
            self._evaluate_candidate(
                target,
                candidate,
                target_source_pages=matches[0].source_pages,
            )
            for candidate in candidates
        )
        ranked = tuple(
            sorted(
                results,
                key=lambda result: (
                    not result.comparison.is_equivalent,
                    abs(result.comparison.differences["calories"].delta),
                    result.candidate.name.casefold(),
                ),
            )
        )
        self._history.save_evaluation(active.id, matches[0].name, ranked)
        return ranked

    def recent(self, *, limit: int | None = None) -> tuple[SavedSubstitution, ...]:
        resolved_limit = self._recent_limit if limit is None else limit
        if resolved_limit <= 0:
            raise ValueError("limit must be positive")
        return self._history.list_recent(limit=resolved_limit)

    def _evaluate_candidate(
        self,
        target: MacroProfile,
        candidate: SubstitutionCandidate,
        *,
        target_source_pages: tuple[int, ...],
    ) -> SubstitutionResult:
        resolved: list[ResolvedRecipeIngredient] = []
        for ingredient in candidate.ingredients:
            food = self._food_catalog.resolve(
                ingredient.food_name,
                preparation=ingredient.preparation,
            )
            macros = food.macros_for_grams(ingredient.quantity_g)
            resolved.append(
                ResolvedRecipeIngredient(
                    food_key=food.key,
                    name=food.name,
                    quantity_g=ingredient.quantity_g,
                    preparation=food.preparation,
                    source=food.source,
                    source_reference=food.source_reference,
                    macros=macros,
                )
            )
        result = _sum_macros(tuple(item.macros for item in resolved))
        return SubstitutionResult(
            candidate=candidate,
            target=target,
            result=result,
            comparison=compare_macros(target, result),
            ingredients=tuple(resolved),
            target_source_pages=target_source_pages,
        )


def _sum_macros(profiles: tuple[MacroProfile, ...]) -> MacroProfile:
    values = tuple(
        value
        for profile in profiles
        for value in (
            profile.calories,
            profile.protein_g,
            profile.carbohydrates_g,
            profile.fat_g,
        )
    )
    with domain_decimal_context(Decimal("0"), *values):
        return MacroProfile(
            calories=sum((profile.calories for profile in profiles), Decimal("0")),
            protein_g=sum((profile.protein_g for profile in profiles), Decimal("0")),
            carbohydrates_g=sum((profile.carbohydrates_g for profile in profiles), Decimal("0")),
            fat_g=sum((profile.fat_g for profile in profiles), Decimal("0")),
        )
