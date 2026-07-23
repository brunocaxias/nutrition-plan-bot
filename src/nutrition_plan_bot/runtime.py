import asyncio

import httpx
from aiogram import Bot, Dispatcher

from nutrition_plan_bot.adapters.deepseek import DeepSeekJsonClient
from nutrition_plan_bot.adapters.documents import (
    LocalPlanDocumentStore,
    ProcessPlanDocumentStore,
)
from nutrition_plan_bot.adapters.migrations import upgrade_database
from nutrition_plan_bot.adapters.pdf import ProcessPdfTextExtractor
from nutrition_plan_bot.adapters.searxng import SearxngWebSearchClient
from nutrition_plan_bot.adapters.sqlite import (
    SqlAlchemyChatContextStore,
    SqlAlchemyFoodCatalog,
    SqlAlchemyPlanRepository,
    SqlAlchemySubstitutionRepository,
    create_sqlite_engine,
)
from nutrition_plan_bot.adapters.taco import bootstrap_bundled_taco_catalog
from nutrition_plan_bot.adapters.telegram import create_router
from nutrition_plan_bot.application.diet_chat import DietChatService
from nutrition_plan_bot.application.natural_language import NaturalLanguageRouter
from nutrition_plan_bot.application.personal_data import PersonalDataPurger
from nutrition_plan_bot.application.plan_advice import PlanAdviceService
from nutrition_plan_bot.application.plan_groceries import PlanGroceryService
from nutrition_plan_bot.application.plan_import import PlanImportService
from nutrition_plan_bot.application.plan_parser import StructuredPlanParser
from nutrition_plan_bot.application.plan_questions import PlanQuestionService
from nutrition_plan_bot.application.plan_review import PlanReviewService
from nutrition_plan_bot.application.profile import ProfileService
from nutrition_plan_bot.application.substitutions import SubstitutionService
from nutrition_plan_bot.observability import configure_logging
from nutrition_plan_bot.presentation.controller import BotController, BotServices
from nutrition_plan_bot.settings import AppSettings


def build_controller(
    settings: AppSettings,
    http_client: httpx.AsyncClient,
) -> BotController:
    settings.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    settings.data_dir.chmod(0o700)
    upgrade_database(settings.data_dir)
    engine = create_sqlite_engine(settings.database_url)
    repository = SqlAlchemyPlanRepository(engine)
    food_catalog = SqlAlchemyFoodCatalog(engine)
    substitution_history = SqlAlchemySubstitutionRepository(engine)
    chat_context = SqlAlchemyChatContextStore(engine)
    bootstrap_bundled_taco_catalog(food_catalog)
    document_store = ProcessPlanDocumentStore(
        LocalPlanDocumentStore(
            settings.pdf_directory,
            max_pdf_bytes=settings.pdf_max_bytes,
            max_pages=settings.pdf_max_pages,
        )
    )
    ai_client = DeepSeekJsonClient(
        api_key=settings.deepseek_api_key.get_secret_value(),
        http_client=http_client,
        base_url=settings.deepseek_base_url,
        model=settings.deepseek_model,
        max_tokens=settings.deepseek_max_tokens,
    )
    pdf_extractor = ProcessPdfTextExtractor(
        max_pdf_bytes=settings.pdf_max_bytes,
        max_pages=settings.pdf_max_pages,
        max_ocr_pixels=settings.pdf_max_ocr_pixels,
        min_text_characters=settings.pdf_min_text_characters,
        ocr_scale=settings.pdf_ocr_scale,
        ocr_languages=settings.pdf_ocr_languages,
        ocr_timeout_seconds=settings.pdf_ocr_timeout_seconds,
        max_extraction_seconds=settings.pdf_extraction_timeout_seconds,
    )
    plan_parser = StructuredPlanParser(
        ai_client,
        max_document_characters=settings.plan_parser_max_document_characters,
        max_attempts=settings.plan_parser_max_attempts,
    )
    web_search = SearxngWebSearchClient(
        base_url=settings.searxng_base_url,
        http_client=http_client,
        request_timeout_seconds=settings.searxng_request_timeout_seconds,
    )
    return BotController(
        BotServices(
            plan_import=PlanImportService(
                repository,
                document_store,
                pdf_extractor,
                plan_parser,
                context_store=chat_context,
                import_timeout_seconds=settings.plan_import_timeout_seconds,
            ),
            plan_review=PlanReviewService(repository),
            plan_groceries=PlanGroceryService(repository),
            plan_advice=PlanAdviceService(repository),
            substitutions=SubstitutionService(
                repository,
                food_catalog,
                substitution_history,
                recent_limit=settings.substitution_history_limit,
            ),
            natural_language=NaturalLanguageRouter(ai_client),
            repository=repository,
            food_catalog=food_catalog,
            personal_data_purger=PersonalDataPurger(
                repository,
                document_store,
                (food_catalog, chat_context),
            ),
            plan_questions=PlanQuestionService(
                repository,
                ai_client,
                max_context_characters=settings.plan_question_max_context_characters,
            ),
            diet_chat=DietChatService(
                repository,
                chat_context,
                chat_context,
                chat_context,
                ai_client,
                web_search=web_search,
                source_extractor=pdf_extractor,
                source_page_limit=settings.chat_source_page_limit,
                web_result_limit=settings.searxng_search_max_results,
            ),
            profile=ProfileService(chat_context),
        )
    )


async def run(settings: AppSettings) -> None:
    timeout = httpx.Timeout(
        settings.deepseek_request_timeout_seconds,
        connect=settings.deepseek_connect_timeout_seconds,
    )
    async with httpx.AsyncClient(timeout=timeout) as http_client:
        controller = build_controller(settings, http_client)
        bot = Bot(token=settings.telegram_bot_token.get_secret_value())
        dispatcher = Dispatcher()
        dispatcher.include_router(
            create_router(
                controller,
                authorized_user_id=settings.authorized_user_id,
                max_pdf_bytes=settings.pdf_max_bytes,
            )
        )
        try:
            await dispatcher.start_polling(
                bot,
                allowed_updates=dispatcher.resolve_used_update_types(),
                tasks_concurrency_limit=settings.telegram_concurrency_limit,
            )
        finally:
            await bot.session.close()


def main() -> None:
    settings = AppSettings()
    configure_logging(settings.log_level)
    asyncio.run(run(settings))
