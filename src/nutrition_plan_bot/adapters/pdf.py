import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import fitz
import pytesseract
from PIL import Image

from nutrition_plan_bot.domain.documents import (
    EncryptedPdfError,
    ExtractedDocument,
    ExtractedPage,
    ExtractionMethod,
    PdfExtractionError,
    PdfResourceLimitError,
    PdfTooLargeError,
    UnusablePdfPageError,
)

from .processes import IsolatedProcessError, run_in_isolated_process

MAX_PDF_BYTES = 20 * 1024 * 1024
MAX_PDF_PAGES = 200
MAX_OCR_PIXELS = 20_000_000
OCR_TIMEOUT_SECONDS = 30.0
OCR_SCALE = 2.0
MAX_EXTRACTION_SECONDS = 120.0

TABLE_START = "[[TABLE_START]]"
TABLE_END = "[[TABLE_END]]"
ROW_START = "[[ROW_START]]"
ROW_END = "[[ROW_END]]"
CELL_START = "[[CELL_START]]"
CELL_END = "[[CELL_END]]"
TABLE_MARKERS = (TABLE_START, TABLE_END, ROW_START, ROW_END, CELL_START, CELL_END)
_PYMUPDF_LAYOUT_SUGGESTION_ENV = "PYMUPDF_SUGGEST_LAYOUT_ANALYZER"


@dataclass(frozen=True, slots=True)
class _LayoutItem:
    bbox: tuple[float, float, float, float]
    text: str


@dataclass(frozen=True, slots=True)
class _NativeTable:
    bbox: tuple[float, float, float, float]
    rows: tuple[tuple[str, ...], ...]


@dataclass(frozen=True, slots=True)
class PdfExtractionOptions:
    max_pdf_bytes: int = MAX_PDF_BYTES
    max_pages: int = MAX_PDF_PAGES
    max_ocr_pixels: int = MAX_OCR_PIXELS
    min_text_characters: int = 20
    ocr_scale: float = OCR_SCALE
    ocr_languages: str = "por+eng"
    ocr_timeout_seconds: float = OCR_TIMEOUT_SECONDS
    max_extraction_seconds: float = MAX_EXTRACTION_SECONDS


class PyMuPdfTextExtractor:
    def __init__(
        self,
        *,
        max_pdf_bytes: int = MAX_PDF_BYTES,
        max_pages: int = MAX_PDF_PAGES,
        max_ocr_pixels: int = MAX_OCR_PIXELS,
        min_text_characters: int = 20,
        ocr_scale: float = OCR_SCALE,
        ocr_image: Callable[[Image.Image], str] | None = None,
        ocr_languages: str = "por+eng",
        ocr_timeout_seconds: float = OCR_TIMEOUT_SECONDS,
        max_extraction_seconds: float = MAX_EXTRACTION_SECONDS,
    ) -> None:
        if max_pdf_bytes <= 0:
            raise ValueError("max_pdf_bytes must be positive")
        if min_text_characters <= 0:
            raise ValueError("min_text_characters must be positive")
        if ocr_scale <= 0:
            raise ValueError("ocr_scale must be positive")
        if max_pages <= 0:
            raise ValueError("max_pages must be positive")
        if max_ocr_pixels <= 0:
            raise ValueError("max_ocr_pixels must be positive")
        if ocr_timeout_seconds <= 0:
            raise ValueError("ocr_timeout_seconds must be positive")
        if max_extraction_seconds <= 0:
            raise ValueError("max_extraction_seconds must be positive")
        if not ocr_languages.strip():
            raise ValueError("ocr_languages cannot be empty")
        self._max_pdf_bytes = max_pdf_bytes
        self._max_pages = max_pages
        self._max_ocr_pixels = max_ocr_pixels
        self._min_text_characters = min_text_characters
        self._ocr_scale = ocr_scale
        self._max_extraction_seconds = max_extraction_seconds
        self._ocr_image = ocr_image or (
            lambda image: pytesseract.image_to_string(
                image,
                lang=ocr_languages,
                timeout=ocr_timeout_seconds,
            )
        )

    def extract(self, path: Path) -> ExtractedDocument:
        deadline = time.monotonic() + self._max_extraction_seconds
        if not path.is_file():
            raise PdfExtractionError("PDF file does not exist")
        if path.stat().st_size > self._max_pdf_bytes:
            raise PdfTooLargeError("PDF exceeds the configured size limit")

        try:
            document = fitz.open(path)
        except (fitz.FileDataError, RuntimeError) as exc:
            raise PdfExtractionError("PDF could not be opened") from exc

        with document:
            if document.needs_pass:
                raise EncryptedPdfError("password-protected PDFs are not supported")
            if document.page_count > self._max_pages:
                raise PdfResourceLimitError("PDF page count exceeds the configured limit")

            pages: list[ExtractedPage] = []
            for page_index, page in enumerate(document, start=1):
                self._ensure_within_deadline(deadline)
                try:
                    text = _extract_layout_aware_native_text(page).strip()
                except Exception as exc:
                    raise PdfExtractionError(
                        f"PDF text extraction failed on page {page_index}"
                    ) from exc
                method = ExtractionMethod.NATIVE_TEXT
                if not self._is_usable(text):
                    self._ensure_within_deadline(deadline)
                    try:
                        text = self._extract_page_with_ocr(page).strip()
                    except PdfResourceLimitError:
                        raise
                    except Exception as exc:
                        raise PdfExtractionError(f"OCR failed on page {page_index}") from exc
                    method = ExtractionMethod.OCR
                self._ensure_within_deadline(deadline)
                if not self._is_usable(text):
                    raise UnusablePdfPageError(f"page {page_index} has no usable text")
                pages.append(
                    ExtractedPage(
                        page_number=page_index,
                        text=text,
                        method=method,
                    )
                )
        return ExtractedDocument(pages=tuple(pages))

    @staticmethod
    def _ensure_within_deadline(deadline: float) -> None:
        if time.monotonic() > deadline:
            raise PdfResourceLimitError("PDF extraction exceeded its cumulative time limit")

    def _is_usable(self, text: str) -> bool:
        source_text = text
        for marker in TABLE_MARKERS:
            source_text = source_text.replace(marker, "")
        return len("".join(source_text.split())) >= self._min_text_characters

    def _extract_page_with_ocr(self, page: fitz.Page) -> str:
        rendered_width = int(page.rect.width * self._ocr_scale + 0.999)
        rendered_height = int(page.rect.height * self._ocr_scale + 0.999)
        if rendered_width * rendered_height > self._max_ocr_pixels:
            raise PdfResourceLimitError("PDF page exceeds the OCR render limit")
        pixmap = page.get_pixmap(
            matrix=fitz.Matrix(self._ocr_scale, self._ocr_scale),
            colorspace=fitz.csRGB,
            alpha=False,
        )
        image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
        return self._ocr_image(image)


class ProcessPdfTextExtractor:
    """Run the non-thread-safe PyMuPDF adapter outside the bot process."""

    def __init__(self, **options: object) -> None:
        self._options = PdfExtractionOptions(**options)
        _build_extractor(self._options)

    async def extract(self, path: Path) -> ExtractedDocument:
        try:
            result = await run_in_isolated_process(
                _extract_pdf_in_process,
                str(path),
                self._options,
                process_name="plan-pdf-extraction",
            )
        except IsolatedProcessError as exc:
            raise PdfExtractionError("PDF extraction process failed") from exc
        return cast(ExtractedDocument, result)


def _build_extractor(options: PdfExtractionOptions) -> PyMuPdfTextExtractor:
    return PyMuPdfTextExtractor(
        max_pdf_bytes=options.max_pdf_bytes,
        max_pages=options.max_pages,
        max_ocr_pixels=options.max_ocr_pixels,
        min_text_characters=options.min_text_characters,
        ocr_scale=options.ocr_scale,
        ocr_languages=options.ocr_languages,
        ocr_timeout_seconds=options.ocr_timeout_seconds,
        max_extraction_seconds=options.max_extraction_seconds,
    )


def _extract_pdf_in_process(
    path: str,
    options: PdfExtractionOptions,
) -> ExtractedDocument:
    return _build_extractor(options).extract(Path(path))


def _extract_layout_aware_native_text(page: fitz.Page) -> str:
    tables = _find_credible_tables(page)
    words = page.get_text("words", sort=False)
    prose = _prose_layout_items(words, tables)
    table_items = [
        _LayoutItem(bbox=table.bbox, text=_serialize_table(table.rows)) for table in tables
    ]
    items = sorted((*prose, *table_items), key=lambda item: (item.bbox[1], item.bbox[0]))
    return "\n".join(item.text for item in items if item.text)


def _find_credible_tables(page: fitz.Page) -> tuple[_NativeTable, ...]:
    try:
        detected_tables = _find_tables_without_layout_suggestion(page).tables
    except Exception:
        return ()

    accepted: list[_NativeTable] = []
    for table in detected_tables:
        try:
            bbox = tuple(float(value) for value in table.bbox)
            extracted_rows = table.extract()
        except Exception:
            continue
        rows = _credible_table_rows(extracted_rows)
        if rows is None or len(bbox) != 4:
            continue
        table_rect = fitz.Rect(bbox)
        overlaps_accepted = any(table_rect.intersects(fitz.Rect(item.bbox)) for item in accepted)
        if table_rect.is_empty or overlaps_accepted:
            continue
        accepted.append(_NativeTable(bbox=bbox, rows=rows))
    return tuple(accepted)


def _find_tables_without_layout_suggestion(page: fitz.Page):
    previous = os.environ.get(_PYMUPDF_LAYOUT_SUGGESTION_ENV)
    os.environ[_PYMUPDF_LAYOUT_SUGGESTION_ENV] = "0"
    try:
        return page.find_tables()
    finally:
        if previous is None:
            os.environ.pop(_PYMUPDF_LAYOUT_SUGGESTION_ENV, None)
        else:
            os.environ[_PYMUPDF_LAYOUT_SUGGESTION_ENV] = previous


def _credible_table_rows(rows: object) -> tuple[tuple[str, ...], ...] | None:
    if not isinstance(rows, list) or len(rows) < 2:
        return None
    if not all(isinstance(row, list) for row in rows):
        return None
    column_count = max((len(row) for row in rows), default=0)
    if column_count < 2:
        return None

    normalized = tuple(
        tuple(_cell_text(row[index]) if index < len(row) else "" for index in range(column_count))
        for row in rows
    )
    non_empty_by_row = [sum(bool(cell) for cell in row) for row in normalized]
    non_empty_cells = sum(non_empty_by_row)
    cell_count = len(normalized) * column_count
    populated_columns = sum(any(row[index] for row in normalized) for index in range(column_count))
    if (
        non_empty_cells < 4
        or non_empty_cells / cell_count < 0.5
        or sum(count >= 2 for count in non_empty_by_row) < 2
        or populated_columns < 2
    ):
        return None
    return normalized


def _cell_text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _prose_layout_items(
    words: list[tuple[object, ...]],
    tables: tuple[_NativeTable, ...],
) -> tuple[_LayoutItem, ...]:
    lines: dict[tuple[int, int], list[tuple[float, float, float, float, str]]] = {}
    table_rects = tuple(fitz.Rect(table.bbox) for table in tables)
    for word in words:
        if len(word) < 8 or not isinstance(word[4], str):
            continue
        x0, y0, x1, y1 = (float(word[index]) for index in range(4))
        midpoint = fitz.Point((x0 + x1) / 2, (y0 + y1) / 2)
        if any(rect.contains(midpoint) for rect in table_rects):
            continue
        key = (int(word[5]), int(word[6]))
        lines.setdefault(key, []).append((x0, y0, x1, y1, word[4]))

    items: list[_LayoutItem] = []
    for line_words in lines.values():
        ordered = sorted(line_words, key=lambda word: word[0])
        items.append(
            _LayoutItem(
                bbox=(
                    min(word[0] for word in ordered),
                    min(word[1] for word in ordered),
                    max(word[2] for word in ordered),
                    max(word[3] for word in ordered),
                ),
                text=" ".join(word[4] for word in ordered),
            )
        )
    return tuple(items)


def _serialize_table(rows: tuple[tuple[str, ...], ...]) -> str:
    parts = [TABLE_START]
    for row in rows:
        parts.append(ROW_START)
        for cell in row:
            parts.extend((CELL_START, cell, CELL_END))
        parts.append(ROW_END)
    parts.append(TABLE_END)
    return "\n".join(parts)
