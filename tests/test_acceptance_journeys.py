import asyncio
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import fitz
import httpx


def _pdf_bytes(text: str = "Lunch nutrition plan with rice and chicken") -> bytes:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    content = document.tobytes()
    document.close()
    return content


def _plan_payload(*, missing_protein: bool = False, alternatives: bool = False):
    def option(name: str, food: str, quantity: str):
        return {
            "name": name,
            "items": [
                {
                    "name": food,
                    "quantity": quantity,
                    "unit": "g",
                    "preparation": "prepared",
                    "source_pages": [1],
                    "stated_macros": None,
                }
            ],
            "instructions": [],
            "source_pages": [1],
        }

    breakfast_options = [option("Eggs", "Egg", "100")]
    if alternatives:
        breakfast_options.append(option("Yogurt", "Yogurt", "200"))
    return {
        "schema_version": "1",
        "title": "Acceptance plan",
        "meals": [
            {
                "name": "Breakfast",
                "schedule": "08:00",
                "target_macros": {
                    "protein_g": None if missing_protein else "10",
                    "carbohydrates_g": "20",
                    "fat_g": "5",
                    "kcal": "165",
                },
                "options": breakfast_options,
                "instructions": [],
                "source_pages": [1],
            },
            {
                "name": "Lunch",
                "schedule": "12:00",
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
        "ambiguities": (
            [
                {
                    "field_path": "meals[0].target_macros.protein_g",
                    "question": "Confirm breakfast protein",
                    "source_pages": [1],
                    "blocking": True,
                }
            ]
            if missing_protein
            else []
        ),
    }


class _MessageDouble:
    def __init__(self, text: str = "", *, document=None) -> None:
        self.text = text
        self.document = document
        self.answers: list[str] = []

    async def answer(self, text: str) -> None:
        self.answers.append(text)


def _repository_and_engine():
    from nutrition_plan_bot.adapters.sqlite import (
        SqlAlchemyPlanRepository,
        create_schema,
        create_sqlite_engine,
    )

    engine = create_sqlite_engine("sqlite+pysqlite:///:memory:")
    create_schema(engine)
    return engine, SqlAlchemyPlanRepository(engine)


def test_public_upload_review_correction_activation_journey(tmp_path: Path) -> None:
    from nutrition_plan_bot.adapters.documents import (
        LocalPlanDocumentStore,
        ProcessPlanDocumentStore,
    )
    from nutrition_plan_bot.adapters.telegram import TelegramHandlers
    from nutrition_plan_bot.application.plan_import import PlanImportService
    from nutrition_plan_bot.application.plan_review import PlanReviewService
    from nutrition_plan_bot.domain.documents import (
        ExtractedDocument,
        ExtractedPage,
        ExtractionMethod,
    )
    from nutrition_plan_bot.domain.plan_content import ParsedPlanDraft
    from nutrition_plan_bot.domain.plans import PlanStatus
    from nutrition_plan_bot.presentation.controller import BotController, BotServices

    _engine, repository = _repository_and_engine()
    payload = _plan_payload(missing_protein=True)

    class Extractor:
        async def extract(self, _path: Path):
            return ExtractedDocument(
                (ExtractedPage(1, "Lunch plan source text", ExtractionMethod.NATIVE_TEXT),)
            )

    class Parser:
        async def parse(self, _document):
            return ParsedPlanDraft.model_validate(payload)

    controller = BotController(
        BotServices(
            plan_import=PlanImportService(
                repository,
                ProcessPlanDocumentStore(LocalPlanDocumentStore(tmp_path / "pdfs")),
                Extractor(),
                Parser(),
            ),
            plan_review=PlanReviewService(repository),
            plan_groceries=SimpleNamespace(),
            plan_advice=SimpleNamespace(),
            substitutions=SimpleNamespace(),
            natural_language=SimpleNamespace(),
            repository=repository,
            food_catalog=SimpleNamespace(),
            personal_data_purger=SimpleNamespace(),
        )
    )
    handlers = TelegramHandlers(controller)
    upload = _MessageDouble(
        document=SimpleNamespace(
            file_name="plan.pdf",
            mime_type="application/pdf",
            file_size=len(_pdf_bytes()),
        )
    )

    class BotDouble:
        async def download(self, _document):
            return BytesIO(_pdf_bytes())

    asyncio.run(handlers.document(upload, BotDouble()))
    draft = repository.list_versions()[0]
    assert draft.status is PlanStatus.DRAFT
    assert repository.get_active() is None

    review = _MessageDouble(f"/review {draft.id}")
    asyncio.run(handlers.review(review))
    assert "can be activated" in review.answers[0]
    assert "item(s) still need confirmation" in review.answers[0]

    correction = _MessageDouble(f"/correct {draft.id} meals[0].target_macros.protein_g=10")
    asyncio.run(handlers.correct(correction))
    assert "0 review item(s) remain" in correction.answers[0]
    assert repository.get_active() is None

    activation = _MessageDouble(f"/activate {draft.id}")
    asyncio.run(handlers.activate(activation))
    assert repository.get_active().status is PlanStatus.ACTIVE
    assert "now active" in activation.answers[0]


def test_public_grocery_command_selects_only_requested_menu() -> None:
    from nutrition_plan_bot.adapters.telegram import TelegramHandlers
    from nutrition_plan_bot.application.plan_groceries import PlanGroceryService
    from nutrition_plan_bot.domain.plans import PlanSource
    from nutrition_plan_bot.presentation.controller import BotController, BotServices

    _engine, repository = _repository_and_engine()
    draft = repository.create_draft(
        PlanSource("plan.pdf", "a" * 64, "pdfs/plan.pdf", 100),
        _plan_payload(alternatives=True),
    )
    repository.activate(draft.id)
    controller = BotController(
        BotServices(
            plan_import=SimpleNamespace(),
            plan_review=SimpleNamespace(),
            plan_groceries=PlanGroceryService(repository),
            plan_advice=SimpleNamespace(),
            substitutions=SimpleNamespace(),
            natural_language=SimpleNamespace(),
            repository=repository,
            food_catalog=SimpleNamespace(),
            personal_data_purger=SimpleNamespace(),
        )
    )
    message = _MessageDouble("/groceries 3 Breakfast=Eggs")

    asyncio.run(TelegramHandlers(controller).groceries(message))

    assert "Egg: 300 g" in message.answers[0]
    assert "Rice: 450 g" in message.answers[0]
    assert "Yogurt" not in message.answers[0]


def test_confirmed_deletion_clears_all_personal_stores_but_keeps_taco(
    tmp_path: Path,
) -> None:
    from nutrition_plan_bot.adapters.documents import LocalPlanDocumentStore
    from nutrition_plan_bot.adapters.sqlite import (
        SqlAlchemyFoodCatalog,
        SqlAlchemyPlanRepository,
        SqlAlchemySubstitutionRepository,
        create_sqlite_engine,
    )
    from nutrition_plan_bot.adapters.telegram import TelegramHandlers
    from nutrition_plan_bot.application.substitutions import SubstitutionService
    from nutrition_plan_bot.domain.foods import FoodDataSource, FoodItem, FoodNotFoundError
    from nutrition_plan_bot.domain.nutrition import MacroProfile
    from nutrition_plan_bot.domain.substitutions import RecipeIngredient, SubstitutionCandidate
    from nutrition_plan_bot.runtime import build_controller
    from nutrition_plan_bot.settings import AppSettings

    settings = AppSettings(
        _env_file=None,
        telegram_bot_token="123456:abcdefghijklmnopqrstuvwxyzABCDEFG",
        authorized_user_id=123,
        deepseek_api_key="deepseek-secret",
        data_dir=tmp_path / "data",
    )
    http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _request: httpx.Response(500))
    )
    controller = build_controller(settings, http_client)
    engine = create_sqlite_engine(settings.database_url)
    repository = SqlAlchemyPlanRepository(engine)
    documents = LocalPlanDocumentStore(settings.pdf_directory)
    source = documents.save("plan.pdf", _pdf_bytes())
    draft = repository.create_draft(source, _plan_payload())
    repository.activate(draft.id)
    catalog = SqlAlchemyFoodCatalog(engine)

    catalog.upsert(
        FoodItem(
            key="custom:delete",
            name="Custom food",
            preparation="prepared",
            macros_per_100g=MacroProfile(
                calories=Decimal("100"),
                protein_g=Decimal("10"),
                carbohydrates_g=Decimal("10"),
                fat_g=Decimal("2"),
            ),
            source=FoodDataSource.CUSTOM_LABEL,
            source_reference="user label",
        )
    )
    history = SqlAlchemySubstitutionRepository(engine)
    SubstitutionService(repository, catalog, history).evaluate(
        "Breakfast",
        (
            SubstitutionCandidate(
                name="Custom candidate",
                ingredients=(
                    RecipeIngredient(
                        "Custom food",
                        Decimal("100"),
                        preparation="prepared",
                    ),
                ),
            ),
        ),
    )
    taco_count = catalog.count_source(FoodDataSource.TACO)
    handlers = TelegramHandlers(controller)
    rejected = _MessageDouble("/delete_all confirm")
    confirmed = _MessageDouble("/delete_all CONFIRM")

    asyncio.run(handlers.delete_all(rejected))

    assert "cancelled" in rejected.answers[0].lower()
    assert repository.get_active() is not None
    assert history.list_recent()
    assert tuple(settings.pdf_directory.glob("*.pdf"))

    asyncio.run(handlers.delete_all(confirmed))

    assert "has been deleted" in confirmed.answers[0]
    assert "backup archives" in confirmed.answers[0]
    assert repository.list_versions() == ()
    assert history.list_recent() == ()
    assert tuple(settings.pdf_directory.glob("*.pdf")) == ()
    assert catalog.count_source(FoodDataSource.TACO) == taco_count
    try:
        catalog.resolve("Custom food")
    except FoodNotFoundError:
        pass
    else:
        raise AssertionError("custom food survived confirmed deletion")
    asyncio.run(http_client.aclose())
    engine.dispose()
