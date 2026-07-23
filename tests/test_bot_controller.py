import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace


def _controller(**overrides):
    from nutrition_plan_bot.presentation.controller import BotController, BotServices

    defaults = {
        "plan_import": SimpleNamespace(),
        "plan_review": SimpleNamespace(),
        "plan_groceries": SimpleNamespace(),
        "plan_advice": SimpleNamespace(),
        "substitutions": SimpleNamespace(),
        "natural_language": SimpleNamespace(),
        "repository": SimpleNamespace(),
        "food_catalog": SimpleNamespace(),
        "personal_data_purger": SimpleNamespace(),
    }
    defaults.update(overrides)
    return BotController(BotServices(**defaults))


def test_bot_controller_upload_reports_draft_without_activating() -> None:
    from nutrition_plan_bot.domain.plans import PlanSource, PlanStatus, PlanVersion

    draft = PlanVersion(
        id=3,
        version_number=2,
        status=PlanStatus.DRAFT,
        source=PlanSource("plan.pdf", "a" * 64, "pdfs/plan.pdf", 100),
        payload={"meals": []},
        created_at=datetime.now(UTC),
        activated_at=None,
    )

    class ImportService:
        async def execute(self, filename: str, content: bytes):
            assert filename == "plan.pdf"
            assert content == b"pdf"
            return draft

    response = asyncio.run(_controller(plan_import=ImportService()).upload_plan("plan.pdf", b"pdf"))

    assert "Draft #3" in response
    assert "not active" in response.lower()
    assert "/review 3" in response


def test_duplicate_upload_reports_existing_active_status_truthfully() -> None:
    from nutrition_plan_bot.domain.plans import PlanSource, PlanStatus, PlanVersion

    active = PlanVersion(
        id=3,
        version_number=2,
        status=PlanStatus.ACTIVE,
        source=PlanSource("plan.pdf", "a" * 64, "pdfs/plan.pdf", 100),
        payload={"meals": []},
        created_at=datetime.now(UTC),
        activated_at=datetime.now(UTC),
    )

    class ImportService:
        async def execute(self, _filename: str, _content: bytes):
            return active

    response = asyncio.run(_controller(plan_import=ImportService()).upload_plan("plan.pdf", b"pdf"))

    assert "already imported" in response
    assert "currently active" in response
    assert "Draft" not in response


def test_duplicate_upload_reports_existing_superseded_status_truthfully() -> None:
    from nutrition_plan_bot.domain.plans import PlanSource, PlanStatus, PlanVersion

    superseded = PlanVersion(
        id=1,
        version_number=1,
        status=PlanStatus.SUPERSEDED,
        source=PlanSource("old.pdf", "a" * 64, "pdfs/old.pdf", 100),
        payload={"meals": []},
        created_at=datetime.now(UTC),
        activated_at=datetime.now(UTC),
    )

    class ImportService:
        async def execute(self, _filename: str, _content: bytes):
            return superseded

    response = asyncio.run(_controller(plan_import=ImportService()).upload_plan("old.pdf", b"pdf"))

    assert "already imported" in response
    assert "superseded historical version" in response
    assert "/activate" not in response


def test_bot_controller_routes_natural_skipped_meal_to_plan_advice() -> None:
    from nutrition_plan_bot.application.natural_language import RoutedIntent
    from nutrition_plan_bot.application.plan_advice import PlanAdvice

    class NaturalLanguage:
        async def route(self, text: str):
            assert "missed lunch" in text
            return RoutedIntent.model_validate(
                {
                    "intent": "skipped_meal",
                    "days": None,
                    "selections": {},
                    "meal_name": None,
                    "candidates": [],
                    "ambiguities": [],
                }
            )

    class Advice:
        def for_skipped_meal(self):
            return PlanAdvice(rules=(), escalated=True, message="Ask your nutritionist.")

    response = asyncio.run(
        _controller(
            natural_language=NaturalLanguage(),
            plan_advice=Advice(),
        ).handle_text("I missed lunch")
    )

    assert response == "Ask your nutritionist."


def test_bot_controller_falls_back_to_a_grounded_plan_question_when_intent_is_invalid() -> None:
    from nutrition_plan_bot.application.natural_language import NaturalLanguageOutputError

    class NaturalLanguage:
        async def route(self, _text: str):
            raise NaturalLanguageOutputError("AI intent output failed strict validation")

    class Questions:
        async def answer(self, text: str):
            assert text == "Liste meu café da manhã"
            return "Opção 1: ovos.\n\nPlan source: page 1."

    response = asyncio.run(
        _controller(
            natural_language=NaturalLanguage(),
            plan_questions=Questions(),
        ).handle_text("Liste meu café da manhã")
    )

    assert response == "Opção 1: ovos.\n\nPlan source: page 1."


def test_bot_controller_routes_unknown_intent_to_a_grounded_plan_question() -> None:
    from nutrition_plan_bot.application.natural_language import RoutedIntent

    class NaturalLanguage:
        async def route(self, _text: str):
            return RoutedIntent.model_validate(
                {
                    "intent": "unknown",
                    "days": None,
                    "selections": {},
                    "meal_name": None,
                    "candidates": [],
                    "ambiguities": ["Not a logistics request"],
                }
            )

    class Questions:
        async def answer(self, _text: str):
            return "Café da manhã: opção 1.\n\nPlan source: page 1."

    response = asyncio.run(
        _controller(
            natural_language=NaturalLanguage(),
            plan_questions=Questions(),
        ).handle_text("Liste meu café da manhã")
    )

    assert response.startswith("Café da manhã")


def test_bot_controller_saves_confirmed_custom_label_values() -> None:
    class Catalog:
        def __init__(self) -> None:
            self.saved = None

        def upsert(self, item) -> None:
            self.saved = item

    catalog = Catalog()

    response = _controller(food_catalog=catalog).add_custom_food(
        "Greek yogurt|ready to eat|97|9|4|5"
    )

    assert "Saved custom label" in response
    assert catalog.saved.name == "Greek yogurt"
    assert str(catalog.saved.macros_per_100g.protein_g) == "9"


def test_plan_reader_and_technical_review_keep_human_and_audit_views_separate() -> None:
    from nutrition_plan_bot.application.plan_review import PlanReview
    from nutrition_plan_bot.domain.plan_content import ParsedPlanDraft
    from nutrition_plan_bot.domain.plans import PlanSource, PlanStatus, PlanVersion

    payload = {
        "schema_version": "1",
        "title": "My plan",
        "meals": [
            {
                "name": "Lunch",
                "schedule": "12:00",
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
                                "preparation": "grilled",
                                "source_pages": [2],
                                "stated_macros": None,
                            }
                        ],
                        "instructions": ["No added oil"],
                        "source_pages": [2],
                    }
                ],
                "instructions": [],
                "source_pages": [2],
            }
        ],
        "rules": [{"category": "skipped_meal", "text": "Do not compensate", "source_pages": [3]}],
        "ambiguities": [],
    }
    version = PlanVersion(
        id=1,
        version_number=1,
        status=PlanStatus.DRAFT,
        source=PlanSource("plan.pdf", "a" * 64, "pdfs/plan.pdf", 100),
        payload=payload,
        created_at=datetime.now(UTC),
        activated_at=None,
    )

    class ReviewService:
        def inspect(self, plan_id: int):
            assert plan_id == 1
            return PlanReview(version, ParsedPlanDraft.model_validate(payload), ())

    controller = _controller(plan_review=ReviewService())
    reader = controller.read_plan(1, 1)
    summary = controller.review_plan(1)
    technical = controller.technical_review(1)

    assert "🍽️ Lunch" in reader
    assert "Chicken — 150 g" in reader
    assert "pages" not in reader
    assert "missing" not in reader
    assert "can be activated" in summary
    assert "protein 40 g" in technical
    assert "Chicken: 150 g, grilled (pages 2)" in technical
    assert "[skipped_meal] Do not compensate (pages 3)" in technical
    assert "Ready for explicit activation" in technical


def test_plan_review_shows_one_human_readable_blocking_item_at_a_time() -> None:
    from nutrition_plan_bot.application.plan_review import PlanReview
    from nutrition_plan_bot.domain.plan_content import ParsedPlanDraft
    from nutrition_plan_bot.domain.plans import PlanSource, PlanStatus, PlanVersion

    payload = {
        "schema_version": "1",
        "title": "My plan",
        "meals": [
            {
                "name": "Lunch",
                "schedule": None,
                "target_macros": None,
                "options": [
                    {
                        "name": "Option 1",
                        "items": [
                            {
                                "name": "Chicken with rice",
                                "quantity": None,
                                "unit": None,
                                "preparation": None,
                                "source_pages": [2],
                                "stated_macros": None,
                            }
                        ],
                        "instructions": [],
                        "source_pages": [2],
                    }
                ],
                "instructions": [],
                "source_pages": [2],
            }
        ],
        "rules": [],
        "ambiguities": [
            {
                "field_path": "meals[0].options[0].items[0].quantity",
                "question": "Confirm the amount from the PDF.",
                "source_pages": [2],
                "blocking": True,
            }
        ],
    }
    version = PlanVersion(
        id=1,
        version_number=1,
        status=PlanStatus.DRAFT,
        source=PlanSource("plan.pdf", "a" * 64, "pdfs/plan.pdf", 100),
        payload=payload,
        created_at=datetime.now(UTC),
        activated_at=None,
    )

    class ReviewService:
        def inspect(self, _plan_id: int):
            return PlanReview(
                version,
                ParsedPlanDraft.model_validate(payload),
                ("meals[0].options[0].items[0].quantity",),
            )

    controller = _controller(plan_review=ReviewService())

    summary = controller.review_plan(1)
    issue = controller.review_plan(1, 1)

    assert "1 item(s) still need confirmation" in summary
    assert "Lunch — Option 1: confirm quantity" in issue
    assert "Chicken with rice" in issue
    assert "Confirm the amount from the PDF." in issue
    assert "/correct 1 meals[0].options[0].items[0].quantity=VALUE" in issue


def test_controller_lists_saved_substitution_history() -> None:
    from decimal import Decimal

    from nutrition_plan_bot.domain.nutrition import MacroProfile, compare_macros
    from nutrition_plan_bot.domain.substitutions import (
        RecipeIngredient,
        SavedSubstitution,
        SubstitutionCandidate,
        SubstitutionResult,
    )

    profile = MacroProfile(
        calories=Decimal("450"),
        protein_g=Decimal("40"),
        carbohydrates_g=Decimal("50"),
        fat_g=Decimal("10"),
    )
    saved = SavedSubstitution(
        id=4,
        plan_version_id=2,
        meal_name="Lunch",
        evaluation=SubstitutionResult(
            candidate=SubstitutionCandidate(
                name="Chicken plate",
                ingredients=(RecipeIngredient("Chicken", Decimal("150")),),
            ),
            target=profile,
            result=profile,
            comparison=compare_macros(profile, profile),
            ingredients=(),
        ),
        created_at=datetime.now(UTC),
    )

    class Substitutions:
        def recent(self):
            return (saved,)

    response = _controller(substitutions=Substitutions()).substitution_history()

    assert "#4 plan #2, Lunch: Chicken plate (equivalent)" in response


def test_substitution_output_includes_target_and_food_sources() -> None:
    from decimal import Decimal

    from nutrition_plan_bot.domain.foods import FoodDataSource
    from nutrition_plan_bot.domain.nutrition import MacroProfile, compare_macros
    from nutrition_plan_bot.domain.substitutions import (
        RecipeIngredient,
        ResolvedRecipeIngredient,
        SubstitutionCandidate,
        SubstitutionResult,
    )
    from nutrition_plan_bot.presentation.controller import _format_substitutions

    profile = MacroProfile(
        calories=Decimal("450"),
        protein_g=Decimal("40"),
        carbohydrates_g=Decimal("50"),
        fat_g=Decimal("10"),
    )
    candidate = SubstitutionCandidate(
        "Chicken plate",
        (RecipeIngredient("Chicken", Decimal("150")),),
    )
    result = SubstitutionResult(
        candidate=candidate,
        target=profile,
        result=profile,
        comparison=compare_macros(profile, profile),
        ingredients=(
            ResolvedRecipeIngredient(
                food_key="taco:1",
                name="Chicken",
                quantity_g=Decimal("150"),
                preparation="grilled",
                source=FoodDataSource.TACO,
                source_reference="TACO row 1",
                macros=profile,
            ),
        ),
        target_source_pages=(2,),
    )

    response = _format_substitutions((result,))

    assert "Target source pages: 2" in response
    assert "150 g Chicken [TACO row 1]" in response
