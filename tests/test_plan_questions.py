import asyncio
from collections.abc import Mapping
from datetime import UTC, datetime


def _active_plan():
    from nutrition_plan_bot.domain.plans import PlanSource, PlanStatus, PlanVersion

    return PlanVersion(
        id=1,
        version_number=1,
        status=PlanStatus.ACTIVE,
        source=PlanSource("plan.pdf", "a" * 64, "pdfs/plan.pdf", 100),
        payload={
            "schema_version": "1",
            "title": "Plano alimentar",
            "meals": [
                {
                    "name": "Desjejum",
                    "schedule": "07:30",
                    "target_macros": None,
                    "options": [
                        {
                            "name": "Opção 1",
                            "items": [
                                {
                                    "name": "Ovos",
                                    "quantity": "2",
                                    "unit": "unidades",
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
        },
        created_at=datetime.now(UTC),
        activated_at=datetime.now(UTC),
    )


def test_plan_question_answers_only_from_active_plan_with_source_page() -> None:
    from nutrition_plan_bot.application.plan_questions import PlanQuestionService

    class Repository:
        def get_active(self):
            return _active_plan()

    class Client:
        async def complete_json(
            self,
            *,
            system_prompt: str,
            user_prompt: str,
        ) -> Mapping[str, object]:
            assert "only factual source" in system_prompt
            assert "café da manhã" in user_prompt
            assert '"name":"Desjejum"' in user_prompt
            return {
                "answer": "No desjejum, você tem a Opção 1: 2 unidades de ovos.",
                "source_pages": [1],
                "cannot_answer": False,
                "needs_nutritionist": False,
            }

    response = asyncio.run(
        PlanQuestionService(Repository(), Client()).answer("Liste meu café da manhã")
    )

    assert "Opção 1" in response
    assert "page 1" in response


def test_plan_question_rejects_citations_not_present_in_the_plan() -> None:
    import pytest

    from nutrition_plan_bot.application.plan_questions import (
        PlanQuestionOutputError,
        PlanQuestionService,
    )

    class Repository:
        def get_active(self):
            return _active_plan()

    class Client:
        async def complete_json(self, **_kwargs) -> Mapping[str, object]:
            return {
                "answer": "Invented source.",
                "source_pages": [99],
                "cannot_answer": False,
                "needs_nutritionist": False,
            }

    with pytest.raises(PlanQuestionOutputError, match="unknown source page"):
        asyncio.run(PlanQuestionService(Repository(), Client()).answer("What is breakfast?"))


def test_plan_question_does_not_require_a_page_when_the_plan_cannot_answer() -> None:
    from nutrition_plan_bot.application.plan_questions import PlanQuestionService

    class Repository:
        def get_active(self):
            return _active_plan()

    class Client:
        async def complete_json(self, **_kwargs) -> Mapping[str, object]:
            return {
                "answer": "O plano não informa isso.",
                "source_pages": [],
                "cannot_answer": True,
                "needs_nutritionist": False,
            }

    response = asyncio.run(PlanQuestionService(Repository(), Client()).answer("Posso trocar?"))

    assert response == "O plano não informa isso."
