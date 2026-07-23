import pytest


def test_domain_package_exports_the_supported_api() -> None:
    try:
        from nutrition_plan_bot.domain import (
            ExtractedDocument,
            ExtractionMethod,
            GroceryLine,
            GroceryPortion,
            MacroComparison,
            MacroDifference,
            MacroProfile,
            ParsedPlanDraft,
            PdfResourceLimitError,
            PlanSource,
            PlanStatus,
            PlanVersion,
            aggregate_groceries,
            compare_macros,
        )
    except ImportError as exc:
        pytest.fail(f"domain API is not exported: {exc}")

    assert all(
        item is not None
        for item in (
            ExtractedDocument,
            ExtractionMethod,
            GroceryLine,
            GroceryPortion,
            MacroComparison,
            MacroDifference,
            MacroProfile,
            ParsedPlanDraft,
            PdfResourceLimitError,
            PlanSource,
            PlanStatus,
            PlanVersion,
            aggregate_groceries,
            compare_macros,
        )
    )
