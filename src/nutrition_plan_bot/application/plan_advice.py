from dataclasses import dataclass

from pydantic import ValidationError

from nutrition_plan_bot.domain.plan_content import ParsedPlanDraft, ParsedPlanRule

from .ports import PlanRepository
from .substitutions import NoActivePlanError


@dataclass(frozen=True, slots=True)
class PlanAdvice:
    rules: tuple[ParsedPlanRule, ...]
    escalated: bool
    message: str


class PlanAdviceService:
    def __init__(self, repository: PlanRepository) -> None:
        self._repository = repository

    def for_skipped_meal(self) -> PlanAdvice:
        active = self._repository.get_active()
        if active is None:
            raise NoActivePlanError("there is no active plan")
        try:
            plan = ParsedPlanDraft.model_validate(active.payload)
        except ValidationError as exc:
            raise ValueError("active plan payload is invalid") from exc
        rules = tuple(
            rule
            for rule in plan.rules
            if rule.category.casefold().replace("-", "_").replace(" ", "_") == "skipped_meal"
        )
        if not rules:
            return PlanAdvice(
                rules=(),
                escalated=True,
                message=(
                    "The active plan has no skipped-meal instruction. "
                    "Confirm the next step with your nutritionist."
                ),
            )
        return PlanAdvice(
            rules=rules,
            escalated=False,
            message="Follow the explicit skipped-meal rule from the active plan.",
        )
