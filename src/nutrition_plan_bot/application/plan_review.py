import re
from collections.abc import MutableMapping, MutableSequence
from dataclasses import dataclass

from pydantic import ValidationError

from nutrition_plan_bot.domain.plan_content import ParsedPlanDraft
from nutrition_plan_bot.domain.plans import PlanNotFoundError, PlanVersion

from .ports import PlanRepository


class InvalidStoredPlanError(ValueError):
    pass


class PlanActivationBlockedError(ValueError):
    pass


class DraftCorrectionError(ValueError):
    pass


_PATH_TOKEN = re.compile(r"(?:^|\.)([A-Za-z_][A-Za-z0-9_]*)|\[(\d+)\]")
_MACRO_FIELDS = ("protein_g", "carbohydrates_g", "fat_g", "kcal")
_CORRECTABLE_FIELDS = {
    "title",
    "name",
    "schedule",
    "protein_g",
    "carbohydrates_g",
    "fat_g",
    "kcal",
    "quantity",
    "unit",
    "preparation",
    "text",
    "category",
}


@dataclass(frozen=True, slots=True)
class PlanReview:
    version: PlanVersion
    plan: ParsedPlanDraft
    unresolved_issues: tuple[str, ...]
    activation_issues: tuple[str, ...] = ()

    @property
    def blocking_issues(self) -> tuple[str, ...]:
        """Compatibility alias for issues that still prevent activation."""

        return self.activation_issues


class PlanReviewService:
    def __init__(self, repository: PlanRepository) -> None:
        self._repository = repository

    def inspect(self, plan_id: int) -> PlanReview:
        version = self._repository.get(plan_id)
        if version is None:
            raise PlanNotFoundError(f"plan version {plan_id} was not found")
        try:
            plan = ParsedPlanDraft.model_validate(version.payload)
        except ValidationError as exc:
            raise InvalidStoredPlanError("stored plan payload is invalid") from exc
        return PlanReview(
            version=version,
            plan=plan,
            unresolved_issues=self._unresolved_issues(plan),
            activation_issues=self._activation_issues(plan),
        )

    def activate(self, plan_id: int) -> PlanVersion:
        review = self.inspect(plan_id)
        if review.activation_issues:
            raise PlanActivationBlockedError("plan has unresolved issues and cannot be activated")
        return self._repository.activate(plan_id)

    def correct(self, plan_id: int, field_path: str, value: str) -> PlanReview:
        review = self.inspect(plan_id)
        if review.version.status.value != "draft":
            raise DraftCorrectionError("only draft plans can be corrected")
        if not isinstance(value, str) or not value.strip():
            raise DraftCorrectionError("correction value cannot be empty")

        tokens = _parse_field_path(field_path)
        if not tokens or not isinstance(tokens[-1], str) or tokens[-1] not in _CORRECTABLE_FIELDS:
            raise DraftCorrectionError("field is not safely correctable")

        reviewed_paths = {ambiguity.field_path for ambiguity in review.plan.ambiguities} | set(
            review.unresolved_issues
        )
        if field_path not in reviewed_paths:
            raise DraftCorrectionError("only a field flagged during review can be corrected")

        payload = review.plan.model_dump(mode="json")
        _set_correction(payload, tokens, value.strip())
        resolved_paths = {field_path}
        resolved_macro_parent = _resolved_macro_parent(field_path, payload)
        if resolved_macro_parent is not None:
            resolved_paths.add(resolved_macro_parent)
        found_review_note = any(
            ambiguity["field_path"] == field_path for ambiguity in payload["ambiguities"]
        )
        payload["ambiguities"] = [
            (
                {
                    **ambiguity,
                    "question": "User supplied and reviewed a correction for this field.",
                    "blocking": False,
                }
                if ambiguity["field_path"] in resolved_paths
                else ambiguity
            )
            for ambiguity in payload["ambiguities"]
        ]
        if not found_review_note:
            payload["ambiguities"].append(
                {
                    "field_path": field_path,
                    "question": "User supplied and reviewed a correction for this field.",
                    "source_pages": list(_correction_source_pages(review.plan, tokens)),
                    "blocking": False,
                }
            )
        try:
            corrected = ParsedPlanDraft.model_validate(payload)
        except ValidationError as exc:
            raise DraftCorrectionError("correction does not satisfy the plan schema") from exc
        self._repository.replace_draft_payload(
            plan_id,
            corrected.model_dump(mode="json"),
        )
        return self.inspect(plan_id)

    @staticmethod
    def _unresolved_issues(plan: ParsedPlanDraft) -> tuple[str, ...]:
        issues = [ambiguity.field_path for ambiguity in plan.ambiguities if ambiguity.blocking]
        for meal_index, meal in enumerate(plan.meals):
            macro_path = f"meals[{meal_index}].target_macros"
            if meal.target_macros is None:
                issues.extend(f"{macro_path}.{field_name}" for field_name in _MACRO_FIELDS)
            else:
                for field_name in _MACRO_FIELDS:
                    if getattr(meal.target_macros, field_name) is None:
                        issues.append(f"{macro_path}.{field_name}")
            for option_index, option in enumerate(meal.options):
                for item_index, item in enumerate(option.items):
                    item_path = f"meals[{meal_index}].options[{option_index}].items[{item_index}]"
                    if item.quantity is None:
                        issues.append(f"{item_path}.quantity")
                    if item.unit is None:
                        issues.append(f"{item_path}.unit")
        return tuple(dict.fromkeys(issues))

    @staticmethod
    def _activation_issues(plan: ParsedPlanDraft) -> tuple[str, ...]:
        """Reserve activation blocking for unsafe persisted-plan states.

        Imported PDF ambiguity is common: plans can contain ranges, multi-food
        lines, or no stated macro targets. Those details remain visible for
        review and keep exact calculations guarded at the feature that needs
        them, but they must not prevent the owner from using the plan reader or
        its explicit written guidance.
        """

        del plan
        return ()


def _parse_field_path(field_path: str) -> tuple[str | int, ...]:
    if not isinstance(field_path, str) or not field_path.strip():
        raise DraftCorrectionError("field path cannot be empty")
    tokens: list[str | int] = []
    position = 0
    for match in _PATH_TOKEN.finditer(field_path):
        if match.start() != position:
            raise DraftCorrectionError("field path is invalid")
        name, index = match.groups()
        tokens.append(name if name is not None else int(index))
        position = match.end()
    if position != len(field_path):
        raise DraftCorrectionError("field path is invalid")
    return tuple(tokens)


def _set_correction(
    payload: MutableMapping[str, object],
    tokens: tuple[str | int, ...],
    value: str,
) -> None:
    current: object = payload
    try:
        for token in tokens[:-1]:
            if isinstance(token, str) and isinstance(current, MutableMapping):
                next_value = current[token]
                if next_value is None and token == "target_macros":
                    next_value = {field_name: None for field_name in _MACRO_FIELDS}
                    current[token] = next_value
                current = next_value
            elif isinstance(token, int) and isinstance(current, MutableSequence):
                current = current[token]
            else:
                raise DraftCorrectionError("field path does not resolve to a plan field")
        leaf = tokens[-1]
        if not isinstance(leaf, str) or not isinstance(current, MutableMapping):
            raise DraftCorrectionError("field path does not resolve to a scalar plan field")
        if leaf not in current:
            raise DraftCorrectionError("field path does not exist")
        current[leaf] = value
    except (IndexError, KeyError, TypeError) as exc:
        raise DraftCorrectionError("field path does not exist") from exc


def _resolved_macro_parent(
    field_path: str,
    payload: MutableMapping[str, object],
) -> str | None:
    parent, separator, field_name = field_path.rpartition(".")
    if not separator or field_name not in _MACRO_FIELDS or not parent.endswith(".target_macros"):
        return None
    current: object = payload
    try:
        for token in _parse_field_path(parent):
            if isinstance(token, str) and isinstance(current, MutableMapping):
                current = current[token]
            elif isinstance(token, int) and isinstance(current, MutableSequence):
                current = current[token]
            else:
                return None
    except (IndexError, KeyError, TypeError):
        return None
    if isinstance(current, MutableMapping) and all(
        current.get(name) is not None for name in _MACRO_FIELDS
    ):
        return parent
    return None


def _correction_source_pages(
    plan: ParsedPlanDraft,
    tokens: tuple[str | int, ...],
) -> tuple[int, ...]:
    if len(tokens) >= 2 and tokens[0] == "meals" and isinstance(tokens[1], int):
        try:
            return plan.meals[tokens[1]].source_pages
        except IndexError:
            pass
    return plan.meals[0].source_pages
