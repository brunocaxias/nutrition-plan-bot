def _active_repository(rules: list[dict[str, object]]):
    from nutrition_plan_bot.adapters.sqlite import (
        SqlAlchemyPlanRepository,
        create_schema,
        create_sqlite_engine,
    )
    from nutrition_plan_bot.domain.plans import PlanSource

    payload = {
        "schema_version": "1",
        "title": "Plan",
        "meals": [
            {
                "name": "Lunch",
                "schedule": None,
                "target_macros": {
                    "protein_g": "40",
                    "carbohydrates_g": "50",
                    "fat_g": "10",
                    "kcal": "450",
                },
                "options": [
                    {
                        "name": "Default",
                        "items": [
                            {
                                "name": "Chicken",
                                "quantity": "150",
                                "unit": "g",
                                "preparation": None,
                                "source_pages": [1],
                                "stated_macros": None,
                            }
                        ],
                        "instructions": [],
                        "source_pages": [1],
                    }
                ],
                "instructions": [],
                "source_pages": [1],
            }
        ],
        "rules": rules,
        "ambiguities": [],
    }
    engine = create_sqlite_engine("sqlite+pysqlite:///:memory:")
    create_schema(engine)
    repository = SqlAlchemyPlanRepository(engine)
    draft = repository.create_draft(PlanSource("plan.pdf", "a" * 64, "pdfs/plan.pdf", 100), payload)
    repository.activate(draft.id)
    return repository


def test_skipped_meal_advice_returns_only_explicit_plan_rules() -> None:
    from nutrition_plan_bot.application.plan_advice import PlanAdviceService

    repository = _active_repository(
        [
            {
                "category": "skipped_meal",
                "text": "Continue with the next scheduled meal.",
                "source_pages": [2],
            },
            {
                "category": "hydration",
                "text": "Drink water.",
                "source_pages": [3],
            },
        ]
    )

    advice = PlanAdviceService(repository).for_skipped_meal()

    assert advice.escalated is False
    assert [rule.text for rule in advice.rules] == ["Continue with the next scheduled meal."]
    assert advice.rules[0].source_pages == (2,)


def test_skipped_meal_advice_escalates_when_plan_has_no_rule() -> None:
    from nutrition_plan_bot.application.plan_advice import PlanAdviceService

    advice = PlanAdviceService(_active_repository([])).for_skipped_meal()

    assert advice.escalated is True
    assert advice.rules == ()
    assert "nutritionist" in advice.message.lower()
