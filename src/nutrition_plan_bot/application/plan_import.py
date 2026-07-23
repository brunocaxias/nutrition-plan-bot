import asyncio
import hashlib
import logging
from collections.abc import Awaitable, Callable
from enum import StrEnum
from pathlib import Path

from nutrition_plan_bot.domain.plans import PlanVersion

from .ports import (
    PlanContextStore,
    PlanDocumentStore,
    PlanDraftParser,
    PlanRepository,
    PlanTextExtractor,
)

LOGGER = logging.getLogger(__name__)
DEFAULT_PLAN_IMPORT_TIMEOUT_SECONDS = 600.0


class PlanImportStage(StrEnum):
    CHECKING_EXISTING = "checking_existing"
    VALIDATING_DOCUMENT = "validating_document"
    EXTRACTING_TEXT = "extracting_text"
    STRUCTURING_PLAN = "structuring_plan"
    SAVING_DRAFT = "saving_draft"


PlanImportProgressCallback = Callable[[PlanImportStage], Awaitable[None]]


class PlanImportService:
    def __init__(
        self,
        repository: PlanRepository,
        document_store: PlanDocumentStore,
        text_extractor: PlanTextExtractor,
        parser: PlanDraftParser,
        *,
        context_store: PlanContextStore | None = None,
        import_timeout_seconds: float = DEFAULT_PLAN_IMPORT_TIMEOUT_SECONDS,
    ) -> None:
        if import_timeout_seconds <= 0:
            raise ValueError("import_timeout_seconds must be positive")
        self._repository = repository
        self._document_store = document_store
        self._text_extractor = text_extractor
        self._parser = parser
        self._context_store = context_store
        self._import_timeout_seconds = import_timeout_seconds

    async def execute(
        self,
        filename: str,
        content: bytes,
        *,
        on_progress: PlanImportProgressCallback | None = None,
    ) -> PlanVersion:
        await _report_progress(on_progress, PlanImportStage.CHECKING_EXISTING)
        digest = hashlib.sha256(content).hexdigest()
        existing = self._repository.get_by_pdf_hash(digest)
        if existing is not None:
            return existing

        source = None
        try:
            async with asyncio.timeout(self._import_timeout_seconds):
                await _report_progress(
                    on_progress,
                    PlanImportStage.VALIDATING_DOCUMENT,
                )
                source = await self._document_store.save(filename, content)
                await _report_progress(on_progress, PlanImportStage.EXTRACTING_TEXT)
                document = await self._text_extractor.extract(Path(source.stored_path))
                await _report_progress(on_progress, PlanImportStage.STRUCTURING_PLAN)
                parsed = await self._parser.parse(document)
            await _report_progress(on_progress, PlanImportStage.SAVING_DRAFT)
            if self._context_store is not None:
                self._context_store.save_source_pages(source.sha256, document)
            return self._repository.create_draft(
                source,
                parsed.model_dump(mode="json"),
            )
        except TimeoutError as exc:
            if source is not None:
                self._document_store.delete(source)
            raise PlanImportTimeoutError("plan import exceeded its total time limit") from exc
        except BaseException:
            if source is not None:
                self._document_store.delete(source)
            raise


class PlanImportTimeoutError(ValueError):
    pass


async def _report_progress(
    callback: PlanImportProgressCallback | None,
    stage: PlanImportStage,
) -> None:
    if callback is None:
        return
    try:
        await callback(stage)
    except Exception as exc:
        LOGGER.warning(
            "plan_import_progress_callback_failed",
            extra={"error_type": type(exc).__name__, "stage": stage.value},
        )
