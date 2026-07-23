"""Human-facing plan and review messages, separate from stored plan data."""

import re
from dataclasses import dataclass

from nutrition_plan_bot.application.plan_review import PlanReview
from nutrition_plan_bot.domain.plan_content import ParsedMealItem, ParsedPlanDraft

_ITEM_PATH = re.compile(r"^meals\[(\d+)]\.options\[(\d+)]\.items\[(\d+)]\.(quantity|unit)$")
_MACRO_PATH = re.compile(r"^meals\[(\d+)]\.target_macros\.(protein_g|carbohydrates_g|fat_g|kcal)$")
_MACRO_LABELS = {
    "protein_g": "protein",
    "carbohydrates_g": "carbohydrates",
    "fat_g": "fat",
    "kcal": "kcal",
}


@dataclass(frozen=True, slots=True)
class ReviewIssue:
    field_path: str
    label: str
    source_text: str | None
    source_pages: tuple[int, ...]
    question: str


def format_plan_index(review: PlanReview) -> str:
    """Render a compact, navigable index for one plan version."""

    title = review.plan.title or "Nutrition plan"
    lines = [f"📋 {title}", "Choose a meal:"]
    for number, meal in enumerate(review.plan.meals, start=1):
        schedule = f" · {meal.schedule}" if meal.schedule else ""
        lines.append(f"{number}. {meal.name}{schedule}")
    lines.append("")
    lines.append(f"Open a meal: /plan {review.version.id} NUMBER")
    return "\n".join(lines)


def format_plan_meal(review: PlanReview, meal_number: int) -> str:
    """Render one meal as a clean reader card with no technical diagnostics."""

    if not 1 <= meal_number <= len(review.plan.meals):
        raise ValueError(f"meal number must be between 1 and {len(review.plan.meals)}")
    meal = review.plan.meals[meal_number - 1]
    lines = [f"🍽️ {meal.name}"]
    if meal.schedule:
        lines.append(meal.schedule)
    if meal.target_macros is not None and any(
        getattr(meal.target_macros, field) is not None for field in _MACRO_LABELS
    ):
        values = [
            f"{label} {getattr(meal.target_macros, field)}" + (" g" if field != "kcal" else "")
            for field, label in _MACRO_LABELS.items()
            if getattr(meal.target_macros, field) is not None
        ]
        lines.append(" · ".join(values))
    if meal.instructions:
        lines.append("")
        lines.append("Notes:")
        lines.extend(f"• {instruction}" for instruction in meal.instructions)
    lines.append("")
    lines.append("Choose one option:")
    for option_number, option in enumerate(meal.options, start=1):
        lines.append(f"{option_number}. {option.name}")
        lines.extend(f"   • {_format_reader_item(item)}" for item in option.items)
        lines.extend(f"   ℹ️ {instruction}" for instruction in option.instructions)
    lines.append("")
    lines.append(f"Meal {meal_number} of {len(review.plan.meals)}")
    if meal_number > 1:
        lines.append(f"Previous: /plan {review.version.id} {meal_number - 1}")
    if meal_number < len(review.plan.meals):
        lines.append(f"Next: /plan {review.version.id} {meal_number + 1}")
    lines.append(f"All meals: /plan {review.version.id}")
    return "\n".join(lines)


def format_review_summary(review: PlanReview) -> str:
    """Summarize only unresolved items; never dump the full parsed plan."""

    issues = review_issues(review)
    status = "is active" if review.version.status.value == "active" else "can be activated"
    if not issues:
        return (
            f"✅ Plan #{review.version.id} {status}.\n"
            f"Use /activate {review.version.id} when you are ready."
        )
    lines = [
        f"📋 Plan #{review.version.id} {status}",
        f"{len(issues)} item(s) still need confirmation for exact calculations.",
        "",
        "First items:",
    ]
    for number, issue in enumerate(issues[:5], start=1):
        lines.append(f"{number}. {issue.label}")
    if len(issues) > 5:
        lines.append(f"… and {len(issues) - 5} more.")
    lines.extend(
        (
            "",
            f"Open one item: /review {review.version.id} NUMBER",
            f"Technical details: /review_details {review.version.id}",
        )
    )
    if review.version.status.value != "active":
        lines.append(f"Activate it now: /activate {review.version.id}")
    return "\n".join(lines)


def format_review_issue(review: PlanReview, issue_number: int) -> str:
    """Render a single actionable review card."""

    issues = review_issues(review)
    if not 1 <= issue_number <= len(issues):
        raise ValueError(f"review item number must be between 1 and {len(issues)}")
    issue = issues[issue_number - 1]
    lines = [f"⚠️ Review item {issue_number} of {len(issues)}", issue.label]
    if issue.source_text:
        lines.extend(("", f"From the plan: {issue.source_text}"))
    lines.extend(("", f"Why it needs review: {issue.question}"))
    if issue.source_pages:
        lines.append("Source page: " + ", ".join(map(str, issue.source_pages)))
    lines.extend(
        (
            "",
            f"To correct it: /correct {review.version.id} {issue.field_path}=VALUE",
        )
    )
    if issue_number < len(issues):
        lines.append(f"Next item: /review {review.version.id} {issue_number + 1}")
    return "\n".join(lines)


def format_technical_review(review: PlanReview) -> str:
    """Keep a full audit view available without making it the default interface."""

    lines = [
        f"Plan #{review.version.id} - {review.version.status.value}",
        f"Title: {review.plan.title or 'Untitled'}",
    ]
    for meal in review.plan.meals:
        pages = ", ".join(map(str, meal.source_pages))
        schedule = f" at {meal.schedule}" if meal.schedule else ""
        lines.append(f"Meal: {meal.name}{schedule} (pages {pages})")
        lines.append(f"  Target: {_format_parsed_macros(meal.target_macros)}")
        for instruction in meal.instructions:
            lines.append(f"  Instruction: {instruction}")
        for option in meal.options:
            option_pages = ", ".join(map(str, option.source_pages))
            lines.append(f"  Option: {option.name} (pages {option_pages})")
            for item in option.items:
                quantity = item.quantity or "missing"
                unit = item.unit or "unit missing"
                preparation = f", {item.preparation}" if item.preparation else ""
                item_pages = ", ".join(map(str, item.source_pages))
                lines.append(
                    f"    - {item.name}: {quantity} {unit}{preparation} (pages {item_pages})"
                )
                if item.stated_macros is not None:
                    lines.append(
                        f"      Stated macros: {_format_parsed_macros(item.stated_macros)}"
                    )
            for instruction in option.instructions:
                lines.append(f"    Instruction: {instruction}")
    if review.plan.rules:
        lines.append("Plan rules:")
        lines.extend(
            f"- [{rule.category}] {rule.text} (pages {', '.join(map(str, rule.source_pages))})"
            for rule in review.plan.rules
        )
    if review.plan.ambiguities:
        lines.append("Ambiguities:")
        lines.extend(
            f"- {item.question} [{item.field_path}; "
            f"pages {', '.join(map(str, item.source_pages))}; "
            f"{'blocking' if item.blocking else 'non-blocking'}]"
            for item in review.plan.ambiguities
        )
    if review.activation_issues:
        lines.append("Activation blocked by: " + ", ".join(review.activation_issues))
    elif review.unresolved_issues:
        lines.append(
            "Ready to activate; exact calculations remain limited by: "
            + ", ".join(review.unresolved_issues)
        )
    else:
        lines.append(f"Ready for explicit activation with /activate {review.version.id}")
    return "\n".join(lines)


def review_issues(review: PlanReview) -> tuple[ReviewIssue, ...]:
    """Resolve technical review paths into short, human-readable review items."""

    notes = {ambiguity.field_path: ambiguity for ambiguity in review.plan.ambiguities}
    return tuple(
        _review_issue(review.plan, field_path, notes.get(field_path))
        for field_path in review.unresolved_issues
    )


def _review_issue(plan: ParsedPlanDraft, field_path: str, note) -> ReviewIssue:
    label, source_text, source_pages = _review_context(plan, field_path)
    question = (
        note.question
        if note is not None
        else "This value is required before the plan can be activated."
    )
    if note is not None:
        source_pages = note.source_pages
    return ReviewIssue(field_path, label, source_text, source_pages, question)


def _review_context(
    plan: ParsedPlanDraft,
    field_path: str,
) -> tuple[str, str | None, tuple[int, ...]]:
    item_match = _ITEM_PATH.fullmatch(field_path)
    if item_match:
        meal_index, option_index, item_index = map(int, item_match.groups()[:3])
        field_name = item_match.group(4)
        meal = plan.meals[meal_index]
        option = meal.options[option_index]
        item = option.items[item_index]
        label = f"{meal.name} — {option.name}: confirm {field_name}"
        return label, item.name, item.source_pages
    macro_match = _MACRO_PATH.fullmatch(field_path)
    if macro_match:
        meal_index = int(macro_match.group(1))
        field_name = macro_match.group(2)
        meal = plan.meals[meal_index]
        return f"{meal.name}: confirm {_MACRO_LABELS[field_name]}", None, meal.source_pages
    return "Confirm plan information", None, ()


def _format_reader_item(item: ParsedMealItem) -> str:
    if item.quantity is None:
        return item.name
    amount = item.quantity + (f" {item.unit}" if item.unit else "")
    compact_amount = amount.replace(" ", "").casefold()
    compact_name = item.name.replace(" ", "").casefold()
    if compact_amount and compact_amount in compact_name:
        return item.name
    return f"{item.name} — {amount}"


def _format_parsed_macros(macros) -> str:
    if macros is None:
        return "not stated"
    return (
        f"protein {macros.protein_g or 'missing'} g; "
        f"carbs {macros.carbohydrates_g or 'missing'} g; "
        f"fat {macros.fat_g or 'missing'} g; "
        f"kcal {macros.kcal or 'missing'}"
    )
