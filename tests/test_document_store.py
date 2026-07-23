import hashlib
import stat
from pathlib import Path

import fitz
import pytest


def _pdf_bytes() -> bytes:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Nutrition plan")
    content = document.tobytes()
    document.close()
    return content


def _pdf_with_pages(page_count: int) -> bytes:
    document = fitz.open()
    for _ in range(page_count):
        document.new_page()
    content = document.tobytes()
    document.close()
    return content


def test_local_document_store_saves_pdf_by_content_hash(tmp_path: Path) -> None:
    from nutrition_plan_bot.adapters.documents import LocalPlanDocumentStore

    root = tmp_path / "plans"
    store = LocalPlanDocumentStore(root)
    content = _pdf_bytes()

    first = store.save("../../nutrition-plan.pdf", content)
    duplicate = store.save("nutrition-plan.pdf", content)

    stored_path = Path(first.stored_path)
    assert first.filename == "nutrition-plan.pdf"
    assert stored_path.parent == root
    assert stored_path.name == f"{first.sha256}.pdf"
    assert stored_path.read_bytes() == content
    assert duplicate.stored_path == first.stored_path
    assert len(tuple(root.glob("*.pdf"))) == 1


def test_local_document_store_rejects_oversized_pdf(tmp_path: Path) -> None:
    from nutrition_plan_bot.adapters.documents import LocalPlanDocumentStore
    from nutrition_plan_bot.domain.documents import PdfTooLargeError

    content = _pdf_bytes()
    store = LocalPlanDocumentStore(tmp_path / "plans", max_pdf_bytes=len(content) - 1)

    with pytest.raises(PdfTooLargeError, match="size limit"):
        store.save("plan.pdf", content)


def test_local_document_store_accepts_exact_size_limit_and_rejects_next_byte(
    tmp_path: Path,
) -> None:
    from nutrition_plan_bot.adapters.documents import MAX_PDF_BYTES, LocalPlanDocumentStore
    from nutrition_plan_bot.domain.documents import PdfTooLargeError

    content = _pdf_bytes()
    exact = content + (b"\0" * (MAX_PDF_BYTES - len(content)))
    store = LocalPlanDocumentStore(tmp_path / "plans")

    source = store.save("exact.pdf", exact)

    assert source.size_bytes == MAX_PDF_BYTES
    with pytest.raises(PdfTooLargeError, match="size limit"):
        store.save("too-large.pdf", exact + b"x")


def test_local_document_store_accepts_200_pages_and_rejects_201(tmp_path: Path) -> None:
    from nutrition_plan_bot.adapters.documents import LocalPlanDocumentStore
    from nutrition_plan_bot.domain.documents import PdfResourceLimitError

    store = LocalPlanDocumentStore(tmp_path / "plans")

    source = store.save("200-pages.pdf", _pdf_with_pages(200))

    assert Path(source.stored_path).is_file()
    with pytest.raises(PdfResourceLimitError, match="page count"):
        store.save("201-pages.pdf", _pdf_with_pages(201))


def test_local_document_store_rejects_non_pdf_content(tmp_path: Path) -> None:
    from nutrition_plan_bot.adapters.documents import LocalPlanDocumentStore
    from nutrition_plan_bot.domain.documents import PdfExtractionError

    with pytest.raises(PdfExtractionError, match="valid PDF"):
        LocalPlanDocumentStore(tmp_path / "plans").save("plan.pdf", b"not a pdf")


def test_local_document_store_validates_structure_before_persistence(
    tmp_path: Path,
) -> None:
    from nutrition_plan_bot.adapters.documents import LocalPlanDocumentStore
    from nutrition_plan_bot.domain.documents import PdfExtractionError

    root = tmp_path / "plans"
    with pytest.raises(PdfExtractionError, match="valid PDF"):
        LocalPlanDocumentStore(root).save("plan.pdf", b"%PDF-1.7\ncorrupt")

    assert tuple(root.glob("*.pdf")) == ()


def test_local_document_store_rejects_encrypted_pdf_before_persistence(
    tmp_path: Path,
) -> None:
    from nutrition_plan_bot.adapters.documents import LocalPlanDocumentStore
    from nutrition_plan_bot.domain.documents import EncryptedPdfError

    document = fitz.open()
    document.new_page()
    content = document.tobytes(
        encryption=fitz.PDF_ENCRYPT_AES_256,
        owner_pw="owner",
        user_pw="secret",
    )
    document.close()
    root = tmp_path / "plans"

    with pytest.raises(EncryptedPdfError, match="password-protected"):
        LocalPlanDocumentStore(root).save("plan.pdf", content)

    assert tuple(root.glob("*.pdf")) == ()


def test_local_document_store_refuses_a_hash_path_symlink(tmp_path: Path) -> None:
    from nutrition_plan_bot.adapters.documents import LocalPlanDocumentStore
    from nutrition_plan_bot.domain.documents import PdfStorageError

    root = tmp_path / "plans"
    root.mkdir()
    content = _pdf_bytes()
    digest = hashlib.sha256(content).hexdigest()
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"do not overwrite")
    (root / f"{digest}.pdf").symlink_to(outside)

    with pytest.raises(PdfStorageError, match="unsafe"):
        LocalPlanDocumentStore(root).save("plan.pdf", content)

    assert outside.read_bytes() == b"do not overwrite"


def test_local_document_store_uses_private_permissions(tmp_path: Path) -> None:
    from nutrition_plan_bot.adapters.documents import LocalPlanDocumentStore

    root = tmp_path / "plans"
    source = LocalPlanDocumentStore(root).save("plan.pdf", _pdf_bytes())

    assert stat.S_IMODE(root.stat().st_mode) == 0o700
    assert stat.S_IMODE(Path(source.stored_path).stat().st_mode) == 0o600


def test_local_document_store_deletes_all_managed_documents(tmp_path: Path) -> None:
    from nutrition_plan_bot.adapters.documents import LocalPlanDocumentStore

    root = tmp_path / "plans"
    store = LocalPlanDocumentStore(root)
    store.save("plan.pdf", _pdf_bytes())

    store.delete_all()

    assert tuple(root.glob("*.pdf")) == ()


def test_local_document_store_implements_application_port(tmp_path: Path) -> None:
    from nutrition_plan_bot.adapters.documents import (
        LocalPlanDocumentStore,
        ProcessPlanDocumentStore,
    )
    from nutrition_plan_bot.application.ports import PlanDocumentStore

    assert isinstance(
        ProcessPlanDocumentStore(LocalPlanDocumentStore(tmp_path / "plans")),
        PlanDocumentStore,
    )
