from datetime import UTC, datetime

import pytest

from nutrition_plan_bot.domain.plans import PlanSource


def _source() -> PlanSource:
    return PlanSource(
        filename="plan.pdf",
        sha256="a" * 64,
        stored_path="pdfs/plan.pdf",
        size_bytes=100,
    )


def _payload() -> dict[str, object]:
    return {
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
        "rules": [],
        "ambiguities": [],
    }


def _repository():
    from nutrition_plan_bot.adapters.sqlite import (
        SqlAlchemyPlanRepository,
        create_schema,
        create_sqlite_engine,
    )

    engine = create_sqlite_engine("sqlite+pysqlite:///:memory:")
    create_schema(engine)
    return SqlAlchemyPlanRepository(engine)


def test_plan_review_inspects_and_activates_a_reviewed_draft() -> None:
    from nutrition_plan_bot.application.plan_review import PlanReviewService
    from nutrition_plan_bot.domain.plans import PlanStatus

    repository = _repository()
    draft = repository.create_draft(_source(), _payload())
    service = PlanReviewService(repository)

    review = service.inspect(draft.id)
    active = service.activate(draft.id)

    assert review.version.id == draft.id
    assert review.plan.meals[0].name == "Lunch"
    assert review.blocking_issues == ()
    assert active.status is PlanStatus.ACTIVE
    assert active.activated_at is not None
    assert active.activated_at <= datetime.now(UTC)


def test_plan_review_allows_activation_with_a_parser_ambiguity() -> None:
    from nutrition_plan_bot.application.plan_review import PlanReviewService
    from nutrition_plan_bot.domain.plans import PlanStatus

    payload = _payload()
    payload["ambiguities"] = [
        {
            "field_path": "meals[0].options[0].items[0].quantity",
            "question": "Is this 150 g?",
            "source_pages": [1],
            "blocking": True,
        }
    ]
    repository = _repository()
    draft = repository.create_draft(_source(), payload)

    service = PlanReviewService(repository)
    review = service.inspect(draft.id)
    active = service.activate(draft.id)

    assert review.unresolved_issues == ("meals[0].options[0].items[0].quantity",)
    assert active.status is PlanStatus.ACTIVE


def test_plan_review_allows_activation_with_missing_macro_but_keeps_review_note() -> None:
    from nutrition_plan_bot.application.plan_review import PlanReviewService
    from nutrition_plan_bot.domain.plans import PlanStatus

    payload = _payload()
    payload["meals"][0]["target_macros"]["protein_g"] = None
    repository = _repository()
    draft = repository.create_draft(_source(), payload)

    review = PlanReviewService(repository).inspect(draft.id)

    assert "meals[0].target_macros.protein_g" in review.unresolved_issues
    assert PlanReviewService(repository).activate(draft.id).status is PlanStatus.ACTIVE


def test_plan_review_keeps_missing_calories_for_substitution_review() -> None:
    from nutrition_plan_bot.application.plan_review import PlanReviewService
    from nutrition_plan_bot.domain.plans import PlanStatus

    payload = _payload()
    payload["meals"][0]["target_macros"]["kcal"] = None
    repository = _repository()
    draft = repository.create_draft(_source(), payload)

    review = PlanReviewService(repository).inspect(draft.id)

    assert "meals[0].target_macros.kcal" in review.unresolved_issues
    assert PlanReviewService(repository).activate(draft.id).status is PlanStatus.ACTIVE


def test_user_can_correct_a_blocking_draft_field_then_activate() -> None:
    from nutrition_plan_bot.application.plan_review import PlanReviewService
    from nutrition_plan_bot.domain.plans import PlanStatus

    payload = _payload()
    payload["meals"][0]["target_macros"]["protein_g"] = None
    payload["ambiguities"] = [
        {
            "field_path": "meals[0].target_macros.protein_g",
            "question": "Confirm protein",
            "source_pages": [1],
            "blocking": True,
        }
    ]
    repository = _repository()
    draft = repository.create_draft(_source(), payload)
    service = PlanReviewService(repository)

    corrected = service.correct(draft.id, "meals[0].target_macros.protein_g", "40")
    active = service.activate(draft.id)

    assert corrected.plan.meals[0].target_macros.protein_g == "40"
    assert corrected.plan.ambiguities[0].blocking is False
    assert "User supplied" in corrected.plan.ambiguities[0].question
    assert corrected.unresolved_issues == ()
    assert active.status is PlanStatus.ACTIVE


def test_user_can_rebuild_an_entire_missing_macro_block() -> None:
    from nutrition_plan_bot.application.plan_review import PlanReviewService
    from nutrition_plan_bot.domain.plans import PlanStatus

    payload = _payload()
    payload["meals"][0]["target_macros"] = None
    payload["ambiguities"] = [
        {
            "field_path": "meals[0].target_macros",
            "question": "Confirm all target macros",
            "source_pages": [1],
            "blocking": True,
        }
    ]
    repository = _repository()
    draft = repository.create_draft(_source(), payload)
    service = PlanReviewService(repository)

    review = service.inspect(draft.id)
    assert set(review.unresolved_issues) >= {
        "meals[0].target_macros.protein_g",
        "meals[0].target_macros.carbohydrates_g",
        "meals[0].target_macros.fat_g",
        "meals[0].target_macros.kcal",
    }

    for field_name, value in (
        ("protein_g", "40"),
        ("carbohydrates_g", "50"),
        ("fat_g", "10"),
        ("kcal", "450"),
    ):
        review = service.correct(
            draft.id,
            f"meals[0].target_macros.{field_name}",
            value,
        )

    active = service.activate(draft.id)
    assert review.unresolved_issues == ()
    assert review.plan.ambiguities[0].blocking is False
    assert active.status is PlanStatus.ACTIVE


def test_correction_rejects_unsafe_or_nonexistent_paths() -> None:
    from nutrition_plan_bot.application.plan_review import (
        DraftCorrectionError,
        PlanReviewService,
    )

    repository = _repository()
    draft = repository.create_draft(_source(), _payload())

    with pytest.raises(DraftCorrectionError, match="safely correctable"):
        PlanReviewService(repository).correct(draft.id, "schema_version", "2")
    with pytest.raises(DraftCorrectionError, match="flagged during review"):
        PlanReviewService(repository).correct(draft.id, "meals[99].name", "Dinner")
