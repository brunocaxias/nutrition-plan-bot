"""Supported deterministic nutrition domain API."""

from .documents import (
    EncryptedPdfError,
    ExtractedDocument,
    ExtractedPage,
    ExtractionMethod,
    PdfExtractionError,
    PdfResourceLimitError,
    PdfStorageError,
    PdfTooLargeError,
    UnusablePdfPageError,
)
from .groceries import GroceryLine, GroceryPortion, aggregate_groceries
from .nutrition import (
    MacroComparison,
    MacroDifference,
    MacroProfile,
    compare_macros,
)
from .plan_content import (
    IncompleteMacroProfileError,
    ParsedMacros,
    ParsedMeal,
    ParsedMealItem,
    ParsedMealOption,
    ParsedPlanAmbiguity,
    ParsedPlanDraft,
    ParsedPlanRule,
)
from .plans import (
    InvalidPlanTransitionError,
    PlanNotFoundError,
    PlanSource,
    PlanStatus,
    PlanVersion,
)

__all__ = [
    "EncryptedPdfError",
    "ExtractedDocument",
    "ExtractedPage",
    "ExtractionMethod",
    "GroceryLine",
    "GroceryPortion",
    "MacroComparison",
    "MacroDifference",
    "MacroProfile",
    "InvalidPlanTransitionError",
    "IncompleteMacroProfileError",
    "PlanNotFoundError",
    "ParsedMacros",
    "ParsedMeal",
    "ParsedMealItem",
    "ParsedMealOption",
    "ParsedPlanAmbiguity",
    "ParsedPlanDraft",
    "ParsedPlanRule",
    "PlanSource",
    "PlanStatus",
    "PlanVersion",
    "PdfExtractionError",
    "PdfResourceLimitError",
    "PdfStorageError",
    "PdfTooLargeError",
    "UnusablePdfPageError",
    "aggregate_groceries",
    "compare_macros",
]
