from decimal import Decimal
from types import SimpleNamespace


def _active_repository(
    database_url: str = "sqlite+pysqlite:///:memory:",
    *,
    missing_macros: bool = False,
):
    from nutrition_plan_bot.adapters.sqlite import (
        SqlAlchemyPlanRepository,
        create_schema,
        create_sqlite_engine,
    )
    from nutrition_plan_bot.domain.plans import PlanSource

    engine = create_sqlite_engine(database_url)
    create_schema(engine)
    repository = SqlAlchemyPlanRepository(engine)
    draft = repository.create_draft(
        PlanSource("plan.pdf", "a" * 64, "pdfs/plan.pdf", 100),
        {
            "schema_version": "1",
            "title": "Plan",
            "meals": [
                {
                    "name": "Lunch",
                    "schedule": None,
                    "target_macros": (
                        None
                        if missing_macros
                        else {
                            "protein_g": "10",
                            "carbohydrates_g": "20",
                            "fat_g": "5",
                            "kcal": "100",
                        }
                    ),
                    "options": [
                        {
                            "name": "Default",
                            "items": [
                                {
                                    "name": "Original",
                                    "quantity": "100",
                                    "unit": "g",
                                    "preparation": "prepared",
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
            "rules": [],
            "ambiguities": [],
        },
    )
    repository.activate(draft.id)
    return engine, repository


def _food(key: str, name: str, *, calories: str, protein: str):
    from nutrition_plan_bot.domain.foods import FoodDataSource, FoodItem
    from nutrition_plan_bot.domain.nutrition import MacroProfile

    return FoodItem(
        key=key,
        name=name,
        preparation="prepared",
        macros_per_100g=MacroProfile(
            calories=Decimal(calories),
            protein_g=Decimal(protein),
            carbohydrates_g=Decimal("20"),
            fat_g=Decimal("5"),
        ),
        source=FoodDataSource.TACO,
        source_reference=f"TACO:{key}",
    )


def test_substitutions_gate_main_macros_and_rank_equivalent_by_kcal_closeness() -> None:
    from nutrition_plan_bot.adapters.sqlite import (
        SqlAlchemyFoodCatalog,
        SqlAlchemySubstitutionRepository,
    )
    from nutrition_plan_bot.application.substitutions import SubstitutionService
    from nutrition_plan_bot.domain.substitutions import (
        RecipeIngredient,
        SubstitutionCandidate,
    )

    engine, repository = _active_repository()
    catalog = SqlAlchemyFoodCatalog(engine)
    catalog.upsert(_food("far", "Far kcal", calories="110", protein="10"))
    catalog.upsert(_food("close", "Close kcal", calories="102", protein="10"))
    catalog.upsert(_food("bad", "Bad protein", calories="100", protein="12"))
    candidates = tuple(
        SubstitutionCandidate(
            name=name,
            ingredients=(
                RecipeIngredient(food_name=food, quantity_g=Decimal("100"), preparation="prepared"),
            ),
        )
        for name, food in (
            ("Far", "Far kcal"),
            ("Bad", "Bad protein"),
            ("Close", "Close kcal"),
        )
    )

    history = SqlAlchemySubstitutionRepository(engine)
    service = SubstitutionService(repository, catalog, history)

    results = service.evaluate("Lunch", candidates)

    assert [result.candidate.name for result in results] == ["Close", "Far", "Bad"]
    assert results[0].comparison.is_equivalent is True
    assert results[1].comparison.is_equivalent is True
    assert results[2].comparison.is_equivalent is False
    assert results[0].comparison.differences["calories"].delta == Decimal("2")
    assert results[0].target_source_pages == (1,)
    assert results[0].ingredients[0].source_reference == "TACO:close"
    saved = service.recent()
    assert [item.evaluation.candidate.name for item in saved] == ["Bad", "Far", "Close"]
    assert saved[-1].evaluation.ingredients[0].source_reference == "TACO:close"
    assert saved[-1].evaluation.target_source_pages == (1,)


def test_recent_substitution_history_uses_configured_limit() -> None:
    from nutrition_plan_bot.application.substitutions import SubstitutionService

    class History:
        def __init__(self) -> None:
            self.limit = None

        def list_recent(self, *, limit: int):
            self.limit = limit
            return ()

    history = History()
    service = SubstitutionService(
        SimpleNamespace(),
        SimpleNamespace(),
        history,
        recent_limit=7,
    )

    assert service.recent() == ()
    assert history.limit == 7


def test_substitution_requires_confirmed_macro_target_for_the_selected_meal() -> None:
    import pytest

    from nutrition_plan_bot.application.substitutions import SubstitutionService

    _engine, repository = _active_repository(missing_macros=True)
    service = SubstitutionService(repository, SimpleNamespace(), SimpleNamespace())

    with pytest.raises(ValueError, match="no confirmed macros"):
        service.evaluate("Lunch", ())


def test_saved_substitutions_survive_restart_and_delete_with_plan(tmp_path) -> None:
    from nutrition_plan_bot.adapters.sqlite import (
        SqlAlchemyFoodCatalog,
        SqlAlchemyPlanRepository,
        SqlAlchemySubstitutionRepository,
        create_sqlite_engine,
    )
    from nutrition_plan_bot.application.substitutions import SubstitutionService
    from nutrition_plan_bot.domain.foods import FoodDataSource
    from nutrition_plan_bot.domain.substitutions import RecipeIngredient, SubstitutionCandidate

    database_url = f"sqlite+pysqlite:///{tmp_path / 'history.db'}"
    first_engine, repository = _active_repository(database_url)
    catalog = SqlAlchemyFoodCatalog(first_engine)
    catalog.upsert(_food("close", "Close kcal", calories="102", protein="10"))
    history = SqlAlchemySubstitutionRepository(first_engine)
    SubstitutionService(repository, catalog, history).evaluate(
        "Lunch",
        (
            SubstitutionCandidate(
                name="Close",
                ingredients=(
                    RecipeIngredient(
                        food_name="Close kcal",
                        quantity_g=Decimal("100"),
                        preparation="prepared",
                    ),
                ),
            ),
        ),
    )

    assert history.list_recent()[0].evaluation.ingredients[0].source is FoodDataSource.TACO
    first_engine.dispose()

    second_engine = create_sqlite_engine(database_url)
    restarted_history = SqlAlchemySubstitutionRepository(second_engine)
    restarted_repository = SqlAlchemyPlanRepository(second_engine)
    assert restarted_history.list_recent()[0].evaluation.candidate.name == "Close"
    assert restarted_history.list_recent()[0].evaluation.target_source_pages == (1,)

    restarted_repository.delete_all()

    assert restarted_history.list_recent() == ()
    second_engine.dispose()
