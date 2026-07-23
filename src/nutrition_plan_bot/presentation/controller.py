import hashlib
from dataclasses import dataclass
from decimal import Decimal

from nutrition_plan_bot.application.diet_chat import DietChatOutputError, DietChatService
from nutrition_plan_bot.application.natural_language import (
    NaturalLanguageOutputError,
    NaturalLanguageRouter,
)
from nutrition_plan_bot.application.personal_data import PersonalDataPurger
from nutrition_plan_bot.application.plan_advice import PlanAdviceService
from nutrition_plan_bot.application.plan_groceries import PlanGroceryService
from nutrition_plan_bot.application.plan_import import (
    PlanImportProgressCallback,
    PlanImportService,
)
from nutrition_plan_bot.application.plan_questions import (
    PlanQuestionOutputError,
    PlanQuestionService,
)
from nutrition_plan_bot.application.plan_review import PlanReviewService
from nutrition_plan_bot.application.ports import FoodCatalog, PlanRepository
from nutrition_plan_bot.application.profile import ProfileService, format_profile
from nutrition_plan_bot.application.substitutions import SubstitutionService
from nutrition_plan_bot.domain.foods import FoodDataSource, FoodItem
from nutrition_plan_bot.domain.groceries import GroceryLine
from nutrition_plan_bot.domain.nutrition import MacroProfile
from nutrition_plan_bot.domain.plans import PlanStatus
from nutrition_plan_bot.domain.substitutions import SubstitutionResult

from .plan_views import (
    format_plan_index,
    format_plan_meal,
    format_review_issue,
    format_review_summary,
    format_technical_review,
)


@dataclass(frozen=True, slots=True)
class BotServices:
    plan_import: PlanImportService
    plan_review: PlanReviewService
    plan_groceries: PlanGroceryService
    plan_advice: PlanAdviceService
    substitutions: SubstitutionService
    natural_language: NaturalLanguageRouter
    repository: PlanRepository
    food_catalog: FoodCatalog
    personal_data_purger: PersonalDataPurger
    plan_questions: PlanQuestionService | None = None
    diet_chat: DietChatService | None = None
    profile: ProfileService | None = None


class BotController:
    def __init__(self, services: BotServices) -> None:
        self._services = services

    @staticmethod
    def help_text() -> str:
        return (
            "Send a nutrition-plan PDF, or use the menu below.\n\n"
            "/plans - show saved plans\n"
            "/plan ID [MEAL] - read the plan one meal at a time\n"
            "/review ID [ITEM] - review unresolved draft items\n"
            "/review_details ID - show the technical import audit\n"
            "/activate ID - activate a reviewed draft\n"
            "/groceries DAYS Meal=Option;... - build a grocery list\n"
            "/skip - show plan-bound skipped-meal guidance\n"
            "/substitutions - recent evaluated substitutions\n"
            "/profile - view or edit your personal nutrition context\n"
            "Ask a normal question about your active plan, for example: list my breakfast options\n"
            "/delete_all CONFIRM - delete local personal data"
        )

    async def upload_plan(
        self,
        filename: str,
        content: bytes,
        *,
        on_progress: PlanImportProgressCallback | None = None,
    ) -> str:
        if on_progress is None:
            plan = await self._services.plan_import.execute(filename, content)
        else:
            plan = await self._services.plan_import.execute(
                filename,
                content,
                on_progress=on_progress,
            )
        if plan.status is PlanStatus.ACTIVE:
            return (
                f"Plan #{plan.id} (version {plan.version_number}) was already imported "
                "and is currently active."
            )
        if plan.status is PlanStatus.SUPERSEDED:
            return (
                f"Plan #{plan.id} (version {plan.version_number}) was already imported "
                "and is preserved as a superseded historical version."
            )
        return (
            f"Draft #{plan.id} (version {plan.version_number}) is stored and not active.\n"
            f"Use /review {plan.id}, then /activate {plan.id} after checking it."
        )

    def list_plans(self) -> str:
        versions = self._services.repository.list_versions()
        if not versions:
            return "No plan versions have been imported."
        return "\n".join(
            f"#{version.id} v{version.version_number} - {version.status.value} - "
            f"{version.source.filename}"
            for version in versions
        )

    def review_plan(self, plan_id: int, issue_number: int | None = None) -> str:
        review = self._services.plan_review.inspect(plan_id)
        if issue_number is None:
            return format_review_summary(review)
        return format_review_issue(review, issue_number)

    def technical_review(self, plan_id: int) -> str:
        return format_technical_review(self._services.plan_review.inspect(plan_id))

    def read_plan(self, plan_id: int, meal_number: int | None = None) -> str:
        review = self._services.plan_review.inspect(plan_id)
        if meal_number is None:
            return format_plan_index(review)
        return format_plan_meal(review, meal_number)

    def open_current_plan(self) -> str:
        active = self._services.repository.get_active()
        if active is not None:
            return self.read_plan(active.id)
        drafts = [
            version
            for version in self._services.repository.list_versions()
            if version.status is PlanStatus.DRAFT
        ]
        if not drafts:
            return "No plan has been imported yet. Send your nutrition-plan PDF to begin."
        draft = drafts[-1]
        return "There is no active plan yet. Here is your newest draft:\n\n" + self.read_plan(
            draft.id
        )

    def review_current_draft(self) -> str:
        drafts = [
            version
            for version in self._services.repository.list_versions()
            if version.status is PlanStatus.DRAFT
        ]
        if not drafts:
            return "There are no drafts waiting for review."
        return self.review_plan(drafts[-1].id)

    @staticmethod
    def grocery_help() -> str:
        return "Create a list with: /groceries DAYS Meal=Option;..."

    def activate_plan(self, plan_id: int) -> str:
        active = self._services.plan_review.activate(plan_id)
        return f"Plan #{active.id} is now active."

    def correct_plan(self, plan_id: int, field_path: str, value: str) -> str:
        review = self._services.plan_review.correct(plan_id, field_path, value)
        remaining = len(review.unresolved_issues)
        return (
            f"Corrected {field_path} in draft #{plan_id}. "
            f"{remaining} review item(s) remain. Use /review {plan_id} to verify."
        )

    def groceries(self, *, days: int, selections: dict[str, str]) -> str:
        lines = self._services.plan_groceries.generate(days=days, selections=selections)
        return _format_groceries(lines, days)

    def skipped_meal(self) -> str:
        advice = self._services.plan_advice.for_skipped_meal()
        if advice.rules:
            rules = "\n".join(
                f"- {rule.text} (page {', '.join(map(str, rule.source_pages))})"
                for rule in advice.rules
            )
            return f"{advice.message}\n{rules}"
        return advice.message

    def substitution_history(self) -> str:
        saved = self._services.substitutions.recent()
        if not saved:
            return "No substitution evaluations have been saved."
        return "Recent substitution evaluations:\n" + "\n".join(
            f"- #{item.id} plan #{item.plan_version_id}, {item.meal_name}: "
            f"{item.evaluation.candidate.name} "
            f"({'equivalent' if item.evaluation.comparison.is_equivalent else 'not equivalent'})"
            for item in saved
        )

    def delete_all(self, confirmation: str) -> str:
        if confirmation != "CONFIRM":
            return "Deletion cancelled. Use /delete_all CONFIRM to delete local personal data."
        self._services.personal_data_purger.execute()
        return (
            "All live locally stored personal plan data has been deleted. "
            "Operator-created backup archives are separate and must be deleted manually."
        )

    def add_custom_food(self, specification: str) -> str:
        parts = [part.strip() for part in specification.split("|")]
        if len(parts) != 6 or any(not part for part in parts):
            raise ValueError("use /add_food Name|Preparation|kcal|protein|carbs|fat")
        name, preparation, calories, protein, carbohydrates, fat = parts
        identity = f"{name.casefold()}|{preparation.casefold()}".encode()
        key = "custom:" + hashlib.sha256(identity).hexdigest()[:16]
        item = FoodItem(
            key=key,
            name=name,
            preparation=preparation,
            macros_per_100g=MacroProfile(
                calories=Decimal(calories),
                protein_g=Decimal(protein),
                carbohydrates_g=Decimal(carbohydrates),
                fat_g=Decimal(fat),
            ),
            source=FoodDataSource.CUSTOM_LABEL,
            source_reference="user-confirmed product label per 100 g",
        )
        self._services.food_catalog.upsert(item)
        return f"Saved custom label values for {name} ({preparation}) per 100 g."

    def profile(self, specification: str = "") -> str:
        if self._services.profile is None:
            return "Personal profile is not configured."
        if not specification.strip():
            return format_profile(self._services.profile.get())
        return format_profile(self._services.profile.update(specification))

    async def handle_text(self, text: str) -> str:
        if self._services.diet_chat is not None:
            try:
                return await self._services.diet_chat.answer(text)
            except DietChatOutputError:
                return (
                    "Não consegui responder isso com segurança usando o contexto salvo. "
                    "Tente perguntar de outra forma ou confira o plano com /plan."
                )
        try:
            routed = await self._services.natural_language.route(text)
        except NaturalLanguageOutputError:
            return await self._answer_plan_question(text)
        if routed.intent == "unknown":
            return await self._answer_plan_question(text)
        if routed.ambiguities:
            return "I need clarification:\n- " + "\n- ".join(routed.ambiguities)
        if routed.intent == "skipped_meal":
            return self.skipped_meal()
        if routed.intent == "groceries":
            return self.groceries(days=routed.days, selections=routed.selections)
        if routed.intent == "substitution":
            results = self._services.substitutions.evaluate(
                routed.meal_name,
                routed.to_substitution_candidates(),
            )
            return _format_substitutions(results)
        raise AssertionError("unknown intent should have been handled before this point")

    async def _answer_plan_question(self, text: str) -> str:
        service = self._services.plan_questions
        if service is None:
            return (
                "I can only answer plan-bound substitution, grocery, and skipped-meal logistics. "
                "For medical or treatment questions, contact your nutritionist."
            )
        try:
            return await service.answer(text)
        except PlanQuestionOutputError:
            return (
                "I could not safely answer that from the stored plan. "
                "Try /plan to read it directly, or ask your nutritionist if the PDF is unclear."
            )


def _format_groceries(lines: tuple[GroceryLine, ...], days: int) -> str:
    if not lines:
        return f"Grocery list for {days} days is empty."
    body = "\n".join(
        f"- {line.name}: {line.quantity} {line.unit}"
        + (f" ({line.preparation_state})" if line.preparation_state else "")
        for line in lines
    )
    return f"Grocery list for {days} days:\n{body}"


def _format_substitutions(results: tuple[SubstitutionResult, ...]) -> str:
    if not results:
        return "No substitution candidates were supplied."
    sections: list[str] = []
    for result in results:
        status = "equivalent" if result.comparison.is_equivalent else "not equivalent"
        ingredients = ", ".join(
            f"{item.quantity_g} g {item.name} [{item.source_reference}]"
            for item in result.ingredients
        )
        deltas = ", ".join(
            f"{name} {difference.delta:+}"
            for name, difference in result.comparison.differences.items()
        )
        sections.append(
            f"{result.candidate.name}: {status}\n"
            f"Target source pages: {', '.join(map(str, result.target_source_pages))}\n"
            f"Target P/C/F/kcal: {result.target.protein_g}/"
            f"{result.target.carbohydrates_g}/{result.target.fat_g}/{result.target.calories}\n"
            f"Result P/C/F/kcal: {result.result.protein_g}/"
            f"{result.result.carbohydrates_g}/{result.result.fat_g}/{result.result.calories}\n"
            f"Deltas: {deltas}\nIngredients: {ingredients}"
        )
    return "\n\n".join(sections)
