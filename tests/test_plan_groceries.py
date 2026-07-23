from decimal import Decimal

import pytest


def _repository_with_active_menu(*, unresolved_breakfast: bool = False):
    from nutrition_plan_bot.adapters.sqlite import (
        SqlAlchemyPlanRepository,
        create_schema,
        create_sqlite_engine,
    )
    from nutrition_plan_bot.domain.plans import PlanSource

    def option(name: str, food: str, quantity: str, *, unresolved: bool = False):
        return {
            "name": name,
            "items": [
                {
                    "name": food,
                    "quantity": None if unresolved else quantity,
                    "unit": None if unresolved else "g",
                    "preparation": "prepared",
                    "source_pages": [1],
                    "stated_macros": None,
                }
            ],
            "instructions": [],
            "source_pages": [1],
        }

    payload = {
        "schema_version": "1",
        "title": "Plan",
        "meals": [
            {
                "name": "Breakfast",
                "schedule": None,
                "target_macros": {
                    "protein_g": "10",
                    "carbohydrates_g": "20",
                    "fat_g": "5",
                    "kcal": "165",
                },
                "options": [
                    option("Eggs", "Egg", "100", unresolved=unresolved_breakfast),
                    option("Yogurt", "Yogurt", "200", unresolved=unresolved_breakfast),
                ],
                "instructions": [],
                "source_pages": [1],
            },
            {
                "name": "Lunch",
                "schedule": None,
                "target_macros": {
                    "protein_g": "40",
                    "carbohydrates_g": "50",
                    "fat_g": "10",
                    "kcal": "450",
                },
                "options": [option("Default", "Rice", "150")],
                "instructions": [],
                "source_pages": [1],
            },
        ],
        "rules": [],
        "ambiguities": [],
    }
    engine = create_sqlite_engine("sqlite+pysqlite:///:memory:")
    create_schema(engine)
    repository = SqlAlchemyPlanRepository(engine)
    draft = repository.create_draft(PlanSource("plan.pdf", "a" * 64, "pdfs/plan.pdf", 100), payload)
    repository.activate(draft.id)
    return repository


def test_plan_groceries_include_only_selected_menu_and_repeat_days() -> None:
    from nutrition_plan_bot.application.plan_groceries import PlanGroceryService

    service = PlanGroceryService(_repository_with_active_menu())

    lines = service.generate(days=3, selections={"Breakfast": "Eggs"})

    assert [(line.name, line.quantity) for line in lines] == [
        ("Egg", Decimal("300")),
        ("Rice", Decimal("450")),
    ]
    assert all(line.name != "Yogurt" for line in lines)


def test_plan_groceries_require_selection_for_meal_with_alternatives() -> None:
    from nutrition_plan_bot.application.plan_groceries import (
        MenuSelectionRequiredError,
        PlanGroceryService,
    )

    with pytest.raises(MenuSelectionRequiredError, match="Breakfast"):
        PlanGroceryService(_repository_with_active_menu()).generate(days=2, selections={})


def test_plan_groceries_reject_only_the_selected_unresolved_option() -> None:
    from nutrition_plan_bot.application.plan_groceries import PlanGroceryService

    service = PlanGroceryService(_repository_with_active_menu(unresolved_breakfast=True))

    with pytest.raises(ValueError, match="selected meal option has an unresolved quantity"):
        service.generate(days=2, selections={"Breakfast": "Eggs"})


@pytest.mark.parametrize("days", [0, -1, True, 1.5])
def test_plan_groceries_require_a_positive_integer_day_count(days) -> None:
    from nutrition_plan_bot.application.plan_groceries import PlanGroceryService

    with pytest.raises((TypeError, ValueError), match="day count"):
        PlanGroceryService(_repository_with_active_menu()).generate(
            days=days,
            selections={"Breakfast": "Eggs"},
        )
