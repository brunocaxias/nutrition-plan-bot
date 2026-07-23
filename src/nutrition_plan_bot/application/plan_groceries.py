from collections.abc import Mapping
from decimal import Decimal

from pydantic import ValidationError

from nutrition_plan_bot.domain.groceries import GroceryLine, GroceryPortion, aggregate_groceries
from nutrition_plan_bot.domain.plan_content import ParsedMealOption, ParsedPlanDraft

from .ports import PlanRepository
from .substitutions import NoActivePlanError


class MenuSelectionRequiredError(ValueError):
    pass


class MenuSelectionNotFoundError(ValueError):
    pass


class PlanGroceryService:
    def __init__(self, repository: PlanRepository) -> None:
        self._repository = repository

    def generate(
        self,
        *,
        days: int,
        selections: Mapping[str, str],
    ) -> tuple[GroceryLine, ...]:
        if isinstance(days, bool) or not isinstance(days, int):
            raise TypeError("grocery day count must be an integer")
        if days <= 0:
            raise ValueError("grocery day count must be positive")
        active = self._repository.get_active()
        if active is None:
            raise NoActivePlanError("there is no active plan")
        try:
            plan = ParsedPlanDraft.model_validate(active.payload)
        except ValidationError as exc:
            raise ValueError("active plan payload is invalid") from exc

        normalized_selections = {name.casefold(): value for name, value in selections.items()}
        known_meals = {meal.name.casefold() for meal in plan.meals}
        unknown_meals = set(normalized_selections) - known_meals
        if unknown_meals:
            raise MenuSelectionNotFoundError("menu selection references an unknown meal")

        portions: list[GroceryPortion] = []
        for meal in plan.meals:
            selected = self._select_option(
                meal.name,
                meal.options,
                normalized_selections.get(meal.name.casefold()),
            )
            for item in selected.items:
                if item.quantity is None or item.unit is None:
                    raise ValueError(
                        "selected meal option has an unresolved quantity; "
                        "review it before creating a grocery list"
                    )
                portions.append(
                    GroceryPortion(
                        food_key=_plan_food_key(item.name),
                        name=item.name,
                        quantity=Decimal(item.quantity),
                        unit=item.unit,
                        preparation_state=item.preparation,
                    )
                )
        return aggregate_groceries(portions, days=days)

    @staticmethod
    def _select_option(
        meal_name: str,
        options: tuple[ParsedMealOption, ...],
        selection: str | None,
    ) -> ParsedMealOption:
        if selection is None:
            if len(options) == 1:
                return options[0]
            raise MenuSelectionRequiredError(f"select one option for {meal_name}")
        matches = [option for option in options if option.name.casefold() == selection.casefold()]
        if len(matches) != 1:
            raise MenuSelectionNotFoundError(
                f"option {selection!r} was not found for meal {meal_name}"
            )
        return matches[0]


def _plan_food_key(name: str) -> str:
    return "plan:" + "-".join(name.casefold().split())
