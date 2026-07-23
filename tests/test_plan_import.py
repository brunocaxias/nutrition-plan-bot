import multiprocessing
import time
from pathlib import Path
from types import SimpleNamespace

import fitz
import pytest


def _pdf_bytes(text: str = "Lunch: chicken, rice, beans, and vegetables") -> bytes:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    content = document.tobytes()
    document.close()
    return content


def _parsed_plan():
    from nutrition_plan_bot.domain.plan_content import ParsedPlanDraft

    return ParsedPlanDraft.model_validate(
        {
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
                                    "preparation": "grilled",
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
    )


def _local_dependencies(tmp_path: Path):
    from nutrition_plan_bot.adapters.documents import LocalPlanDocumentStore
    from nutrition_plan_bot.adapters.pdf import PyMuPdfTextExtractor
    from nutrition_plan_bot.adapters.sqlite import (
        SqlAlchemyPlanRepository,
        create_schema,
        create_sqlite_engine,
    )

    engine = create_sqlite_engine("sqlite+pysqlite:///:memory:")
    create_schema(engine)
    local_store = LocalPlanDocumentStore(tmp_path / "pdfs")

    class AsyncDocumentStore:
        async def save(self, filename: str, content: bytes):
            return local_store.save(filename, content)

        def delete(self, source) -> None:
            local_store.delete(source)

        def delete_all(self) -> None:
            local_store.delete_all()

    class AsyncExtractor:
        async def extract(self, path: Path):
            return PyMuPdfTextExtractor().extract(path)

    return (
        SqlAlchemyPlanRepository(engine),
        AsyncDocumentStore(),
        AsyncExtractor(),
    )


def test_plan_import_creates_an_inactive_draft_and_is_idempotent(tmp_path: Path) -> None:
    from nutrition_plan_bot.application.plan_import import PlanImportService, PlanImportStage
    from nutrition_plan_bot.domain.plans import PlanStatus

    repository, document_store, extractor = _local_dependencies(tmp_path)

    class Parser:
        def __init__(self) -> None:
            self.calls = 0

        async def parse(self, _document):
            self.calls += 1
            return _parsed_plan()

    parser = Parser()
    service = PlanImportService(repository, document_store, extractor, parser)
    content = _pdf_bytes()
    first_stages: list[PlanImportStage] = []
    duplicate_stages: list[PlanImportStage] = []

    async def report_first(stage: PlanImportStage) -> None:
        first_stages.append(stage)

    async def report_duplicate(stage: PlanImportStage) -> None:
        duplicate_stages.append(stage)

    import asyncio

    first = asyncio.run(service.execute("plan.pdf", content, on_progress=report_first))
    duplicate = asyncio.run(service.execute("renamed.pdf", content, on_progress=report_duplicate))

    assert first.status is PlanStatus.DRAFT
    assert first.id == duplicate.id
    assert first.payload["meals"][0]["source_pages"] == (1,)
    assert parser.calls == 1
    assert len(tuple((tmp_path / "pdfs").glob("*.pdf"))) == 1
    assert first_stages == list(PlanImportStage)
    assert duplicate_stages == [PlanImportStage.CHECKING_EXISTING]


def test_plan_import_ignores_progress_callback_failure(tmp_path: Path) -> None:
    import asyncio

    from nutrition_plan_bot.application.plan_import import PlanImportService

    repository, document_store, extractor = _local_dependencies(tmp_path)

    class Parser:
        async def parse(self, _document):
            return _parsed_plan()

    async def failing_progress(_stage) -> None:
        raise RuntimeError("status channel unavailable")

    service = PlanImportService(repository, document_store, extractor, Parser())

    imported = asyncio.run(service.execute("plan.pdf", _pdf_bytes(), on_progress=failing_progress))

    assert imported.id == 1


def test_plan_import_removes_new_pdf_when_parsing_fails(tmp_path: Path) -> None:
    from nutrition_plan_bot.application.plan_import import PlanImportService

    repository, document_store, extractor = _local_dependencies(tmp_path)

    class FailingParser:
        async def parse(self, _document):
            raise RuntimeError("provider unavailable")

    service = PlanImportService(repository, document_store, extractor, FailingParser())

    import asyncio

    with pytest.raises(RuntimeError, match="provider unavailable"):
        asyncio.run(service.execute("plan.pdf", _pdf_bytes()))

    assert repository.list_versions() == ()
    assert tuple((tmp_path / "pdfs").glob("*.pdf")) == ()


@pytest.mark.parametrize("failure_stage", ["extractor", "parser"])
def test_failed_replacement_preserves_active_plan_history_and_pdf(
    tmp_path: Path,
    failure_stage: str,
) -> None:
    import asyncio

    from nutrition_plan_bot.application.plan_import import PlanImportService

    repository, document_store, real_extractor = _local_dependencies(tmp_path)

    class Extractor:
        calls = 0

        async def extract(self, path: Path):
            self.calls += 1
            if failure_stage == "extractor" and self.calls == 2:
                raise RuntimeError("extractor failed")
            return await real_extractor.extract(path)

    class Parser:
        calls = 0

        async def parse(self, _document):
            self.calls += 1
            if failure_stage == "parser" and self.calls == 2:
                raise RuntimeError("provider failed")
            return _parsed_plan()

    service = PlanImportService(repository, document_store, Extractor(), Parser())
    active = asyncio.run(service.execute("current.pdf", _pdf_bytes()))
    repository.activate(active.id)
    active_pdf = Path(repository.get_active().source.stored_path)

    with pytest.raises(RuntimeError, match="failed"):
        asyncio.run(
            service.execute(
                "replacement.pdf",
                _pdf_bytes("Dinner: fish, potatoes, salad, and vegetables"),
            )
        )

    versions = repository.list_versions()
    assert len(versions) == 1
    assert repository.get_active().id == active.id
    assert active_pdf.is_file()
    assert tuple((tmp_path / "pdfs").glob("*.pdf")) == (active_pdf,)


def test_plan_import_enforces_total_timeout_and_removes_pending_pdf(tmp_path: Path) -> None:
    import asyncio

    from nutrition_plan_bot.adapters.processes import run_in_isolated_process
    from nutrition_plan_bot.application.plan_import import (
        PlanImportService,
        PlanImportTimeoutError,
    )

    repository, document_store, _extractor = _local_dependencies(tmp_path)

    class NonReturningProcessExtractor:
        async def extract(self, _path: Path):
            return await run_in_isolated_process(
                time.sleep,
                60.0,
                process_name="test-non-returning-extraction",
            )

    service = PlanImportService(
        repository,
        document_store,
        NonReturningProcessExtractor(),
        SimpleNamespace(),
        import_timeout_seconds=0.05,
    )
    existing_children = {child.pid for child in multiprocessing.active_children()}
    started_at = time.monotonic()

    with pytest.raises(PlanImportTimeoutError, match="total time limit"):
        asyncio.run(service.execute("slow.pdf", _pdf_bytes()))

    assert time.monotonic() - started_at < 2.0
    assert {child.pid for child in multiprocessing.active_children()} <= existing_children
    assert repository.list_versions() == ()
    assert tuple((tmp_path / "pdfs").glob("*.pdf")) == ()


def test_plan_import_timeout_covers_document_validation(tmp_path: Path) -> None:
    import asyncio

    from nutrition_plan_bot.adapters.processes import run_in_isolated_process
    from nutrition_plan_bot.application.plan_import import (
        PlanImportService,
        PlanImportTimeoutError,
    )

    repository, _document_store, extractor = _local_dependencies(tmp_path)

    class NonReturningDocumentStore:
        async def save(self, _filename: str, _content: bytes):
            return await run_in_isolated_process(
                time.sleep,
                60.0,
                process_name="test-non-returning-validation",
            )

        def delete(self, _source) -> None:
            raise AssertionError("no completed source should require deletion")

    service = PlanImportService(
        repository,
        NonReturningDocumentStore(),
        extractor,
        SimpleNamespace(),
        import_timeout_seconds=0.05,
    )
    started_at = time.monotonic()

    with pytest.raises(PlanImportTimeoutError, match="total time limit"):
        asyncio.run(service.execute("slow.pdf", _pdf_bytes()))

    assert time.monotonic() - started_at < 2.0
    assert repository.list_versions() == ()
