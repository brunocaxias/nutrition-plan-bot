from pathlib import Path

import fitz
import pytest


def _pdf_api():
    from nutrition_plan_bot.adapters.pdf import PyMuPdfTextExtractor
    from nutrition_plan_bot.domain.documents import ExtractionMethod

    return ExtractionMethod, PyMuPdfTextExtractor


def _write_text_pdf(path: Path, text: str) -> None:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    document.save(path)
    document.close()


def _write_blank_pdf(path: Path) -> None:
    document = fitz.open()
    document.new_page()
    document.save(path)
    document.close()


def _draw_two_column_table(page: fitz.Page, *, top: float = 100) -> None:
    bottom = top + 80
    page.draw_rect(fitz.Rect(72, top, 372, bottom))
    page.draw_line((222, top), (222, bottom))
    page.draw_line((72, top + 40), (372, top + 40))
    for point, text in (
        ((82, top + 22), "Option 1"),
        ((232, top + 22), "Chicken 150 g"),
        ((82, top + 62), "Option 2"),
        ((232, top + 62), "Fish 180 g"),
    ):
        page.insert_text(point, text)


def test_pdf_extractor_preserves_native_text_and_page_number(tmp_path: Path) -> None:
    ExtractionMethod, PyMuPdfTextExtractor = _pdf_api()
    pdf_path = tmp_path / "plan.pdf"
    _write_text_pdf(pdf_path, "Lunch: rice, beans, and chicken")
    extractor = PyMuPdfTextExtractor(min_text_characters=10)

    result = extractor.extract(pdf_path)

    assert result.page_count == 1
    assert result.pages[0].page_number == 1
    assert result.pages[0].method is ExtractionMethod.NATIVE_TEXT
    assert "rice, beans" in result.pages[0].text


def test_pdf_extractor_orders_native_text_by_visual_position(tmp_path: Path) -> None:
    _, PyMuPdfTextExtractor = _pdf_api()
    pdf_path = tmp_path / "visual-order.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 220), "Visually last meal note")
    page.insert_text((72, 72), "Visually first meal note")
    document.save(pdf_path)
    document.close()

    text = PyMuPdfTextExtractor(min_text_characters=10).extract(pdf_path).pages[0].text

    assert text.index("Visually first") < text.index("Visually last")


def test_pdf_extractor_preserves_two_column_table_rows_without_duplicate_text(
    tmp_path: Path,
) -> None:
    _, PyMuPdfTextExtractor = _pdf_api()
    pdf_path = tmp_path / "options-table.pdf"
    document = fitz.open()
    page = document.new_page()
    _draw_two_column_table(page)
    document.save(pdf_path)
    document.close()

    text = PyMuPdfTextExtractor(min_text_characters=10).extract(pdf_path).pages[0].text

    assert text.count("[[TABLE_START]]") == 1
    assert text.count("[[ROW_START]]") == 2
    assert text.count("Option 1") == 1
    assert text.count("Chicken 150 g") == 1
    assert text.count("Option 2") == 1
    assert text.count("Fish 180 g") == 1
    first_row = text[text.index("[[ROW_START]]") : text.index("[[ROW_END]]")]
    assert first_row.index("Option 1") < first_row.index("Chicken 150 g")


def test_pdf_extractor_merges_prose_and_tables_in_visual_order(tmp_path: Path) -> None:
    _, PyMuPdfTextExtractor = _pdf_api()
    pdf_path = tmp_path / "mixed-layout.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 40), "Instructions before choices")
    _draw_two_column_table(page, top=80)
    page.insert_text((72, 210), "Instructions after choices")
    document.save(pdf_path)
    document.close()

    text = PyMuPdfTextExtractor(min_text_characters=10).extract(pdf_path).pages[0].text

    assert (
        text.index("Instructions before")
        < text.index("[[TABLE_START]]")
        < text.index("Instructions after")
    )


def test_pdf_extractor_rejects_sparse_table_detection_without_losing_text(
    tmp_path: Path,
) -> None:
    _, PyMuPdfTextExtractor = _pdf_api()
    pdf_path = tmp_path / "sparse-grid.pdf"
    document = fitz.open()
    page = document.new_page()
    page.draw_rect(fitz.Rect(72, 80, 372, 160))
    page.draw_line((222, 80), (222, 160))
    page.draw_line((72, 120), (372, 120))
    page.insert_text((82, 102), "Breakfast details")
    page.insert_text((82, 142), "Dinner details")
    document.save(pdf_path)
    document.close()

    text = PyMuPdfTextExtractor(min_text_characters=10).extract(pdf_path).pages[0].text

    assert "[[TABLE_START]]" not in text
    assert "Breakfast details" in text
    assert "Dinner details" in text


def test_pdf_table_markers_do_not_make_weak_native_text_usable(tmp_path: Path) -> None:
    from nutrition_plan_bot.adapters.pdf import _extract_layout_aware_native_text

    ExtractionMethod, PyMuPdfTextExtractor = _pdf_api()
    pdf_path = tmp_path / "weak-table.pdf"
    document = fitz.open()
    page = document.new_page()
    page.draw_rect(fitz.Rect(72, 80, 372, 160))
    page.draw_line((222, 80), (222, 160))
    page.draw_line((72, 120), (372, 120))
    for point, text in (
        ((82, 102), "a"),
        ((232, 102), "b"),
        ((82, 142), "c"),
        ((232, 142), "d"),
    ):
        page.insert_text(point, text)
    document.save(pdf_path)
    document.close()

    with fitz.open(pdf_path) as saved_document:
        assert "[[TABLE_START]]" in _extract_layout_aware_native_text(saved_document[0])

    result = PyMuPdfTextExtractor(
        min_text_characters=10,
        ocr_image=lambda _image: "OCR recovered sufficient source text",
    ).extract(pdf_path)

    assert result.pages[0].method is ExtractionMethod.OCR
    assert result.pages[0].text == "OCR recovered sufficient source text"


def test_pdf_table_detection_suppresses_only_pymupdf_layout_suggestion(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    import os

    import pymupdf

    _, PyMuPdfTextExtractor = _pdf_api()
    pdf_path = tmp_path / "table-warning.pdf"
    document = fitz.open()
    page = document.new_page()
    _draw_two_column_table(page)
    document.save(pdf_path)
    document.close()
    monkeypatch.setattr(pymupdf, "_recommend_layout", True)
    monkeypatch.delenv("PYMUPDF_SUGGEST_LAYOUT_ANALYZER", raising=False)
    original_find_tables = fitz.Page.find_tables

    def noisy_find_tables(page, **kwargs):
        print("unrelated-pymupdf-output")
        return original_find_tables(page, **kwargs)

    monkeypatch.setattr(fitz.Page, "find_tables", noisy_find_tables)

    PyMuPdfTextExtractor(min_text_characters=10).extract(pdf_path)

    captured = capsys.readouterr()
    assert "unrelated-pymupdf-output" in captured.out
    assert "Consider using the pymupdf_layout package" not in captured.out
    assert "Consider using the pymupdf_layout package" not in captured.err
    assert os.getenv("PYMUPDF_SUGGEST_LAYOUT_ANALYZER") is None


def test_pdf_extractor_uses_ocr_when_native_text_is_not_usable(tmp_path: Path) -> None:
    ExtractionMethod, PyMuPdfTextExtractor = _pdf_api()
    pdf_path = tmp_path / "scanned-plan.pdf"
    _write_blank_pdf(pdf_path)
    image_sizes: list[tuple[int, int]] = []

    def fake_ocr(image) -> str:
        image_sizes.append(image.size)
        return "Breakfast: eggs and fruit"

    extractor = PyMuPdfTextExtractor(
        min_text_characters=10,
        ocr_image=fake_ocr,
    )

    result = extractor.extract(pdf_path)

    assert result.pages[0].method is ExtractionMethod.OCR
    assert result.pages[0].text == "Breakfast: eggs and fruit"
    assert image_sizes[0][0] > 0


def test_pdf_extractor_implements_the_application_port() -> None:
    from nutrition_plan_bot.adapters.pdf import ProcessPdfTextExtractor
    from nutrition_plan_bot.application.ports import PlanTextExtractor

    assert isinstance(ProcessPdfTextExtractor(), PlanTextExtractor)


def test_process_pdf_extractor_runs_real_extraction(tmp_path: Path) -> None:
    import asyncio

    from nutrition_plan_bot.adapters.pdf import ProcessPdfTextExtractor

    pdf_path = tmp_path / "plan.pdf"
    _write_text_pdf(pdf_path, "Lunch: rice, beans, and chicken")

    result = asyncio.run(ProcessPdfTextExtractor(min_text_characters=10).extract(pdf_path))

    assert result.page_count == 1
    assert "rice, beans" in result.pages[0].text


def test_pdf_extractor_rejects_files_over_twenty_megabyte_boundary(
    tmp_path: Path,
) -> None:
    from nutrition_plan_bot.domain.documents import PdfTooLargeError

    _, PyMuPdfTextExtractor = _pdf_api()
    pdf_path = tmp_path / "plan.pdf"
    _write_text_pdf(pdf_path, "Lunch: rice, beans, and chicken")

    with pytest.raises(PdfTooLargeError, match="size limit"):
        PyMuPdfTextExtractor(max_pdf_bytes=10).extract(pdf_path)


def test_pdf_extractor_accepts_exact_byte_limit_and_rejects_next_byte(
    tmp_path: Path,
) -> None:
    from nutrition_plan_bot.adapters.pdf import MAX_PDF_BYTES
    from nutrition_plan_bot.domain.documents import PdfTooLargeError

    _, PyMuPdfTextExtractor = _pdf_api()
    exact_path = tmp_path / "exact.pdf"
    _write_text_pdf(exact_path, "Lunch: rice, beans, chicken, vegetables, and salad")
    with exact_path.open("ab") as pdf:
        pdf.write(b"\0" * (MAX_PDF_BYTES - exact_path.stat().st_size))

    result = PyMuPdfTextExtractor().extract(exact_path)

    assert result.page_count == 1
    too_large_path = tmp_path / "too-large.pdf"
    too_large_path.write_bytes(exact_path.read_bytes() + b"x")
    with pytest.raises(PdfTooLargeError, match="size limit"):
        PyMuPdfTextExtractor().extract(too_large_path)


def test_pdf_extractor_rejects_page_when_ocr_is_still_unusable(tmp_path: Path) -> None:
    from nutrition_plan_bot.domain.documents import UnusablePdfPageError

    _, PyMuPdfTextExtractor = _pdf_api()
    pdf_path = tmp_path / "blank.pdf"
    _write_blank_pdf(pdf_path)

    with pytest.raises(UnusablePdfPageError, match="page 1"):
        PyMuPdfTextExtractor(
            min_text_characters=10,
            ocr_image=lambda _image: " ",
        ).extract(pdf_path)


def test_pdf_extractor_rejects_corrupt_pdf(tmp_path: Path) -> None:
    from nutrition_plan_bot.domain.documents import PdfExtractionError

    _, PyMuPdfTextExtractor = _pdf_api()
    pdf_path = tmp_path / "corrupt.pdf"
    pdf_path.write_bytes(b"not a pdf")

    with pytest.raises(PdfExtractionError, match="could not be opened"):
        PyMuPdfTextExtractor().extract(pdf_path)


def test_pdf_extractor_rejects_password_protected_pdf(tmp_path: Path) -> None:
    from nutrition_plan_bot.domain.documents import EncryptedPdfError

    _, PyMuPdfTextExtractor = _pdf_api()
    pdf_path = tmp_path / "protected.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Private plan")
    document.save(
        pdf_path,
        encryption=fitz.PDF_ENCRYPT_AES_256,
        owner_pw="owner",
        user_pw="secret",
    )
    document.close()

    with pytest.raises(EncryptedPdfError, match="password-protected"):
        PyMuPdfTextExtractor().extract(pdf_path)


def test_pdf_extractor_wraps_ocr_engine_failures(tmp_path: Path) -> None:
    from nutrition_plan_bot.domain.documents import PdfExtractionError

    _, PyMuPdfTextExtractor = _pdf_api()
    pdf_path = tmp_path / "scanned.pdf"
    _write_blank_pdf(pdf_path)

    def failing_ocr(_image) -> str:
        raise RuntimeError("OCR engine is unavailable")

    with pytest.raises(PdfExtractionError, match="OCR failed on page 1"):
        PyMuPdfTextExtractor(ocr_image=failing_ocr).extract(pdf_path)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"max_pdf_bytes": 0}, "max_pdf_bytes must be positive"),
        ({"max_pages": 0}, "max_pages must be positive"),
        ({"max_ocr_pixels": 0}, "max_ocr_pixels must be positive"),
        ({"min_text_characters": 0}, "min_text_characters must be positive"),
        ({"ocr_scale": 0}, "ocr_scale must be positive"),
        ({"ocr_languages": " "}, "ocr_languages cannot be empty"),
        ({"ocr_timeout_seconds": 0}, "ocr_timeout_seconds must be positive"),
        ({"max_extraction_seconds": 0}, "max_extraction_seconds must be positive"),
    ],
)
def test_pdf_extractor_rejects_invalid_configuration(
    kwargs: dict[str, object],
    message: str,
) -> None:
    _, PyMuPdfTextExtractor = _pdf_api()

    with pytest.raises(ValueError, match=message):
        PyMuPdfTextExtractor(**kwargs)


def test_pdf_extractor_handles_mixed_native_and_scanned_pages(tmp_path: Path) -> None:
    ExtractionMethod, PyMuPdfTextExtractor = _pdf_api()
    pdf_path = tmp_path / "mixed.pdf"
    document = fitz.open()
    text_page = document.new_page()
    text_page.insert_text((72, 72), "Lunch: rice, beans, and chicken")
    document.new_page()
    document.save(pdf_path)
    document.close()

    result = PyMuPdfTextExtractor(
        min_text_characters=10,
        ocr_image=lambda _image: "Dinner: fish and potatoes",
    ).extract(pdf_path)

    assert [page.method for page in result.pages] == [
        ExtractionMethod.NATIVE_TEXT,
        ExtractionMethod.OCR,
    ]


def test_pdf_extractor_rejects_excessive_page_count(tmp_path: Path) -> None:
    from nutrition_plan_bot.domain.documents import PdfResourceLimitError

    _, PyMuPdfTextExtractor = _pdf_api()
    pdf_path = tmp_path / "many-pages.pdf"
    document = fitz.open()
    for _ in range(3):
        document.new_page()
    document.save(pdf_path)
    document.close()

    with pytest.raises(PdfResourceLimitError, match="page count"):
        PyMuPdfTextExtractor(max_pages=2, ocr_image=lambda _image: "text").extract(pdf_path)


def test_pdf_extractor_accepts_exact_200_page_limit(tmp_path: Path) -> None:
    _, PyMuPdfTextExtractor = _pdf_api()
    pdf_path = tmp_path / "200-pages.pdf"
    document = fitz.open()
    for index in range(200):
        page = document.new_page()
        page.insert_text((72, 72), f"Meal page {index + 1}: rice, beans, protein, and vegetables")
    document.save(pdf_path)
    document.close()

    result = PyMuPdfTextExtractor().extract(pdf_path)

    assert result.page_count == 200


def test_pdf_extractor_rejects_201_pages_with_default_limit(tmp_path: Path) -> None:
    from nutrition_plan_bot.domain.documents import PdfResourceLimitError

    _, PyMuPdfTextExtractor = _pdf_api()
    pdf_path = tmp_path / "201-pages.pdf"
    document = fitz.open()
    for _ in range(201):
        document.new_page()
    document.save(pdf_path)
    document.close()

    with pytest.raises(PdfResourceLimitError, match="page count"):
        PyMuPdfTextExtractor().extract(pdf_path)


def test_pdf_extractor_enforces_cumulative_time_budget(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from nutrition_plan_bot.domain.documents import PdfResourceLimitError

    _, PyMuPdfTextExtractor = _pdf_api()
    pdf_path = tmp_path / "plan.pdf"
    _write_text_pdf(pdf_path, "Lunch: rice, beans, chicken, vegetables, and salad")
    times = iter((0.0, 2.0))
    monkeypatch.setattr(
        "nutrition_plan_bot.adapters.pdf.time.monotonic",
        lambda: next(times),
    )

    with pytest.raises(PdfResourceLimitError, match="cumulative time limit"):
        PyMuPdfTextExtractor(max_extraction_seconds=1.0).extract(pdf_path)


def test_pdf_extractor_caps_ocr_rendered_pixels(tmp_path: Path) -> None:
    from nutrition_plan_bot.domain.documents import PdfResourceLimitError

    _, PyMuPdfTextExtractor = _pdf_api()
    pdf_path = tmp_path / "large-page.pdf"
    _write_blank_pdf(pdf_path)

    with pytest.raises(PdfResourceLimitError, match="render limit"):
        PyMuPdfTextExtractor(
            max_ocr_pixels=100,
            ocr_image=lambda _image: "text",
        ).extract(pdf_path)


def test_default_ocr_uses_configured_timeout(tmp_path: Path, monkeypatch) -> None:
    _, PyMuPdfTextExtractor = _pdf_api()
    pdf_path = tmp_path / "scanned.pdf"
    _write_blank_pdf(pdf_path)
    captured: dict[str, object] = {}

    def fake_tesseract(image, *, lang: str, timeout: float) -> str:
        captured.update(image=image, lang=lang, timeout=timeout)
        return "Breakfast: eggs and fruit"

    monkeypatch.setattr(
        "nutrition_plan_bot.adapters.pdf.pytesseract.image_to_string",
        fake_tesseract,
    )

    PyMuPdfTextExtractor(ocr_timeout_seconds=3.0).extract(pdf_path)

    assert captured["lang"] == "por+eng"
    assert captured["timeout"] == 3.0
