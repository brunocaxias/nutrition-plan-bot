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
            "title": "Plano",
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


def test_diet_chat_uses_plan_profile_and_source_page() -> None:
    from nutrition_plan_bot.application.diet_chat import DietChatService
    from nutrition_plan_bot.domain.chat_context import PlanSourcePage, UserProfile

    class Repository:
        def get_active(self):
            return _active_plan()

    class Context:
        def search_source_pages(self, _hash, query, *, limit):
            assert "café" in query
            assert limit == 4
            return (PlanSourcePage("a" * 64, 1, "Desjejum: ovos."),)

    class Profile:
        def get_profile(self):
            return UserProfile(preferences="menos ultraprocessados")

    class Memory:
        def get_memory(self):
            return None

        def save_memory(self, summary):
            raise AssertionError(summary)

    class Client:
        async def complete_json(self, **kwargs) -> Mapping[str, object]:
            assert "menos ultraprocessados" in kwargs["user_prompt"]
            return {
                "answer": "No café da manhã, a opção é ovos.",
                "plan_pages": [1],
                "requires_web": False,
                "web_query": None,
                "memory_update": None,
                "needs_nutritionist": False,
                "profile_update": {},
            }

    service = DietChatService(Repository(), Context(), Profile(), Memory(), Client())
    response = asyncio.run(service.answer("Qual meu café?"))

    assert "ovos" in response
    assert "Plano: página 1" in response


def test_diet_chat_uses_web_only_after_the_model_requests_it() -> None:
    from nutrition_plan_bot.application.diet_chat import DietChatService
    from nutrition_plan_bot.domain.chat_context import PlanSourcePage, UserProfile, WebSearchResult

    class Repository:
        def get_active(self):
            return _active_plan()

    class Context:
        def search_source_pages(self, *_args, **_kwargs):
            return (PlanSourcePage("a" * 64, 1, "Desjejum: ovos."),)

    class Profile:
        def get_profile(self):
            return UserProfile(weight_kg="80", preferences="menos ultraprocessados")

    class Memory:
        def get_memory(self):
            return None

        def save_memory(self, _summary):
            pass

    class Search:
        async def search(self, query, *, max_results):
            assert query == "McDonald's Brasil tabela nutricional"
            assert max_results == 3
            return (
                WebSearchResult(
                    "McDonald's",
                    "https://mcdonalds.example/menu",
                    "Tabela oficial.",
                ),
            )

    class Client:
        def __init__(self):
            self.calls = 0

        async def complete_json(self, **kwargs) -> Mapping[str, object]:
            self.calls += 1
            if self.calls == 1:
                return {
                    "answer": "Vou consultar uma fonte atual.",
                    "plan_pages": [1],
                    "requires_web": True,
                    "web_query": "McDonald's Brasil tabela nutricional",
                    "memory_update": None,
                    "needs_nutritionist": False,
                    "profile_update": {},
                }
            assert "80" not in kwargs["user_prompt"]
            assert "mcdonalds.example" in kwargs["user_prompt"]
            return {
                "answer": "A opção encontrada deve ser comparada com seu desjejum.",
                "plan_pages": [1],
                "requires_web": False,
                "web_query": None,
                "memory_update": None,
                "needs_nutritionist": False,
                "profile_update": {},
            }

    service = DietChatService(
        Repository(),
        Context(),
        Profile(),
        Memory(),
        Client(),
        web_search=Search(),
    )
    response = asyncio.run(service.answer("O que posso pedir no McDonald's?"))

    assert "Pesquisa online" in response
    assert "https://mcdonalds.example/menu" in response


def test_diet_chat_rebuilds_context_from_an_existing_saved_pdf_once() -> None:
    from nutrition_plan_bot.application.diet_chat import DietChatService
    from nutrition_plan_bot.domain.chat_context import PlanSourcePage, UserProfile
    from nutrition_plan_bot.domain.documents import (
        ExtractedDocument,
        ExtractedPage,
        ExtractionMethod,
    )

    class Repository:
        def get_active(self):
            return _active_plan()

    class Context:
        def __init__(self):
            self.pages = ()

        def search_source_pages(self, _hash, _query, *, limit):
            assert limit == 4
            return self.pages

        def save_source_pages(self, source_hash, document):
            self.pages = tuple(
                PlanSourcePage(source_hash, page.page_number, page.text) for page in document.pages
            )

    class Extractor:
        async def extract(self, path):
            assert path.as_posix() == "pdfs/plan.pdf"
            return ExtractedDocument((ExtractedPage(1, "Desjejum: ovos.", ExtractionMethod.OCR),))

    class Profile:
        def get_profile(self):
            return UserProfile()

    class Memory:
        def get_memory(self):
            return None

        def save_memory(self, _summary):
            pass

    class Client:
        async def complete_json(self, **kwargs) -> Mapping[str, object]:
            assert "Desjejum: ovos." in kwargs["user_prompt"]
            return {
                "answer": "O café da manhã tem ovos.",
                "plan_pages": [1],
                "requires_web": False,
                "web_query": None,
                "memory_update": None,
                "needs_nutritionist": False,
                "profile_update": {},
            }

    service = DietChatService(
        Repository(),
        Context(),
        Profile(),
        Memory(),
        Client(),
        source_extractor=Extractor(),
    )
    response = asyncio.run(service.answer("Qual meu café?"))

    assert "ovos" in response
