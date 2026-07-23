import hashlib
import os
import tempfile
from pathlib import Path
from typing import cast

import fitz

from nutrition_plan_bot.domain.documents import (
    EncryptedPdfError,
    PdfExtractionError,
    PdfResourceLimitError,
    PdfStorageError,
    PdfTooLargeError,
)
from nutrition_plan_bot.domain.plans import PlanSource

from .processes import IsolatedProcessError, run_in_isolated_process

MAX_PDF_BYTES = 20 * 1024 * 1024
MAX_PDF_PAGES = 200


class LocalPlanDocumentStore:
    def __init__(
        self,
        root: Path,
        *,
        max_pdf_bytes: int = MAX_PDF_BYTES,
        max_pages: int = MAX_PDF_PAGES,
    ) -> None:
        if max_pdf_bytes <= 0:
            raise ValueError("max_pdf_bytes must be positive")
        if max_pages <= 0:
            raise ValueError("max_pages must be positive")
        self._root = root.resolve()
        self._max_pdf_bytes = max_pdf_bytes
        self._max_pages = max_pages

    def save(self, filename: str, content: bytes) -> PlanSource:
        safe_filename = filename.replace("\\", "/").rsplit("/", 1)[-1]
        if not safe_filename.strip():
            raise ValueError("filename cannot be empty")
        if len(content) > self._max_pdf_bytes:
            raise PdfTooLargeError("PDF exceeds the configured size limit")
        if b"%PDF-" not in content[:1024]:
            raise PdfExtractionError("content is not a valid PDF")
        digest = hashlib.sha256(content).hexdigest()
        destination = self._root / f"{digest}.pdf"
        try:
            self._root.mkdir(parents=True, exist_ok=True, mode=0o700)
            self._root.chmod(0o700)
        except OSError as exc:
            raise PdfStorageError("PDF storage is unavailable") from exc

        if destination.parent != self._root or destination.is_symlink():
            raise PdfStorageError("managed PDF path is unsafe")
        if destination.exists() and not destination.is_file():
            raise PdfStorageError("managed PDF path is unsafe")

        if not destination.exists():
            try:
                descriptor, temporary_name = tempfile.mkstemp(
                    prefix=".upload-",
                    suffix=".tmp",
                    dir=self._root,
                )
            except OSError as exc:
                raise PdfStorageError("PDF could not be stored") from exc
            temporary_path = Path(temporary_name)
            try:
                with os.fdopen(descriptor, "wb") as temporary_file:
                    temporary_file.write(content)
                    temporary_file.flush()
                    os.fsync(temporary_file.fileno())
                temporary_path.chmod(0o600)
                self._validate_pdf(temporary_path)
                temporary_path.replace(destination)
                destination.chmod(0o600)
            except (PdfExtractionError, PdfStorageError):
                temporary_path.unlink(missing_ok=True)
                raise
            except OSError as exc:
                temporary_path.unlink(missing_ok=True)
                raise PdfStorageError("PDF could not be stored") from exc
            except BaseException:
                temporary_path.unlink(missing_ok=True)
                raise

        return PlanSource(
            filename=safe_filename,
            sha256=digest,
            stored_path=str(destination),
            size_bytes=len(content),
        )

    def delete_all(self) -> None:
        if not self._root.exists():
            return
        for path in self._root.iterdir():
            if path.is_file() or path.is_symlink():
                try:
                    path.unlink()
                except OSError as exc:
                    raise PdfStorageError("managed PDFs could not be deleted") from exc

    def delete(self, source: PlanSource) -> None:
        path = self._root / f"{source.sha256}.pdf"
        if path.parent != self._root:
            raise PdfStorageError("managed PDF path is unsafe")
        if path.exists() and not path.is_file() and not path.is_symlink():
            raise PdfStorageError("managed PDF path is unsafe")
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            raise PdfStorageError("managed PDF could not be deleted") from exc

    def _validate_pdf(self, path: Path) -> None:
        try:
            document = fitz.open(path)
        except (fitz.FileDataError, RuntimeError) as exc:
            raise PdfExtractionError("content is not a valid PDF") from exc

        with document:
            if document.needs_pass:
                raise EncryptedPdfError("password-protected PDFs are not supported")
            if document.page_count > self._max_pages:
                raise PdfResourceLimitError("PDF page count exceeds the configured limit")
            if document.page_count == 0:
                raise PdfExtractionError("PDF has no pages")

    def cleanup_pending_uploads(self) -> None:
        if not self._root.exists():
            return
        for path in self._root.glob(".upload-*.tmp"):
            path.unlink(missing_ok=True)

    def cleanup_failed_save(self, digest: str) -> None:
        self.cleanup_pending_uploads()
        (self._root / f"{digest}.pdf").unlink(missing_ok=True)


class ProcessPlanDocumentStore:
    """Run PDF structure validation outside the bot process."""

    def __init__(self, store: LocalPlanDocumentStore) -> None:
        self._store = store

    async def save(self, filename: str, content: bytes) -> PlanSource:
        digest = hashlib.sha256(content).hexdigest()
        try:
            result = await run_in_isolated_process(
                _save_document_in_process,
                self._store,
                filename,
                content,
                process_name="plan-pdf-validation",
            )
        except BaseException as exc:
            self._store.cleanup_failed_save(digest)
            if isinstance(exc, IsolatedProcessError):
                raise PdfStorageError("PDF validation process failed") from exc
            raise
        return cast(PlanSource, result)

    def delete(self, source: PlanSource) -> None:
        self._store.delete(source)

    def delete_all(self) -> None:
        self._store.delete_all()


def _save_document_in_process(
    store: LocalPlanDocumentStore,
    filename: str,
    content: bytes,
) -> PlanSource:
    return store.save(filename, content)
