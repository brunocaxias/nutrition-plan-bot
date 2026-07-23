from dataclasses import dataclass
from enum import StrEnum


class ExtractionMethod(StrEnum):
    NATIVE_TEXT = "native_text"
    OCR = "ocr"


class PdfExtractionError(ValueError):
    pass


class PdfTooLargeError(PdfExtractionError):
    pass


class PdfResourceLimitError(PdfExtractionError):
    pass


class PdfStorageError(PdfExtractionError):
    pass


class EncryptedPdfError(PdfExtractionError):
    pass


class UnusablePdfPageError(PdfExtractionError):
    pass


@dataclass(frozen=True, slots=True)
class ExtractedPage:
    page_number: int
    text: str
    method: ExtractionMethod


@dataclass(frozen=True, slots=True)
class ExtractedDocument:
    pages: tuple[ExtractedPage, ...]

    @property
    def page_count(self) -> int:
        return len(self.pages)
