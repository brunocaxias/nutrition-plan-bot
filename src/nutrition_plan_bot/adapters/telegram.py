import inspect
import logging
from collections.abc import Awaitable, Callable
from io import BytesIO

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.filters import BaseFilter, Command, CommandStart
from aiogram.types import KeyboardButton, Message, ReplyKeyboardMarkup

from nutrition_plan_bot.application.ai import AiCompletionError
from nutrition_plan_bot.application.plan_import import PlanImportStage
from nutrition_plan_bot.presentation.controller import BotController

MAX_TELEGRAM_PDF_BYTES = 20 * 1024 * 1024
MAX_TELEGRAM_MESSAGE_CHARACTERS = 4096
LOGGER = logging.getLogger(__name__)

PLAN_IMPORT_PROGRESS_TEXT = {
    PlanImportStage.CHECKING_EXISTING: (
        "PDF downloaded. Checking whether it was already imported..."
    ),
    PlanImportStage.VALIDATING_DOCUMENT: "Checking and safely storing the PDF...",
    PlanImportStage.EXTRACTING_TEXT: "Extracting text and using OCR where needed...",
    PlanImportStage.STRUCTURING_PLAN: "Structuring the nutrition plan with AI...",
    PlanImportStage.SAVING_DRAFT: "Saving the plan as a reviewable draft...",
}
MENU_MY_PLAN = "📋 My plan"
MENU_REVIEW = "⚠️ Review draft"
MENU_GROCERIES = "🛒 Groceries"
MENU_HELP = "❓ Help"
MAIN_MENU = ReplyKeyboardMarkup(
    keyboard=(
        (KeyboardButton(text=MENU_MY_PLAN), KeyboardButton(text=MENU_REVIEW)),
        (KeyboardButton(text=MENU_GROCERIES), KeyboardButton(text=MENU_HELP)),
    ),
    resize_keyboard=True,
    input_field_placeholder="Choose an action",
)


class AuthorizedUserFilter(BaseFilter):
    def __init__(self, authorized_user_id: int) -> None:
        self._authorized_user_id = authorized_user_id

    async def __call__(self, message: Message) -> bool:
        return (
            message.from_user is not None
            and message.from_user.id == self._authorized_user_id
            and message.chat.type == ChatType.PRIVATE
            and message.chat.id == self._authorized_user_id
        )


class TelegramHandlers:
    def __init__(
        self,
        controller: BotController,
        *,
        max_pdf_bytes: int = MAX_TELEGRAM_PDF_BYTES,
    ) -> None:
        if max_pdf_bytes <= 0:
            raise ValueError("max_pdf_bytes must be positive")
        if max_pdf_bytes > MAX_TELEGRAM_PDF_BYTES:
            raise ValueError("max_pdf_bytes exceeds the Telegram download limit")
        self._controller = controller
        self._max_pdf_bytes = max_pdf_bytes

    async def help(self, message: Message) -> None:
        await message.answer(self._controller.help_text(), reply_markup=MAIN_MENU)

    async def plans(self, message: Message) -> None:
        await self._answer(message, self._controller.list_plans)

    async def review(self, message: Message) -> None:
        await self._answer(
            message, lambda: self._controller.review_plan(*_review_arguments(message))
        )

    async def review_details(self, message: Message) -> None:
        await self._answer(
            message, lambda: self._controller.technical_review(_integer_argument(message))
        )

    async def plan(self, message: Message) -> None:
        await self._answer(message, lambda: self._controller.read_plan(*_plan_arguments(message)))

    async def activate(self, message: Message) -> None:
        await self._answer(
            message,
            lambda: self._controller.activate_plan(_integer_argument(message)),
        )

    async def correct(self, message: Message) -> None:
        await self._answer(
            message,
            lambda: self._controller.correct_plan(*_correction_arguments(message)),
        )

    async def groceries(self, message: Message) -> None:
        def operation() -> str:
            days, selections = _grocery_arguments(message)
            return self._controller.groceries(days=days, selections=selections)

        await self._answer(message, operation)

    async def skip(self, message: Message) -> None:
        await self._answer(message, self._controller.skipped_meal)

    async def substitutions(self, message: Message) -> None:
        await self._answer(message, self._controller.substitution_history)

    async def delete_all(self, message: Message) -> None:
        await self._answer(
            message,
            lambda: self._controller.delete_all(_text_argument(message)),
        )

    async def add_food(self, message: Message) -> None:
        await self._answer(
            message,
            lambda: self._controller.add_custom_food(_text_argument(message)),
        )

    async def profile(self, message: Message) -> None:
        await self._answer(message, lambda: self._controller.profile(_text_argument(message)))

    async def document(self, message: Message, bot: Bot) -> None:
        document = message.document
        if document is None:
            return
        filename = document.file_name or "plan.pdf"
        if document.mime_type != "application/pdf" and not filename.casefold().endswith(".pdf"):
            await message.answer("Only PDF nutrition plans are supported.")
            return
        if document.file_size is not None and document.file_size > self._max_pdf_bytes:
            await message.answer(_pdf_size_limit_message(self._max_pdf_bytes))
            return
        status_message = await message.answer("PDF received. Downloading it now...")
        try:
            downloaded = await bot.download(document)
        except Exception as exc:
            LOGGER.error(
                "telegram_pdf_download_failed",
                extra={"error_type": type(exc).__name__},
            )
            await _replace_status(
                message,
                status_message,
                "Telegram could not download the PDF. Please send it again.",
            )
            return
        if downloaded is None:
            await _replace_status(
                message,
                status_message,
                "Telegram could not download the PDF. Please send it again.",
            )
            return
        content = _binary_content(downloaded)
        if len(content) > self._max_pdf_bytes:
            await _replace_status(
                message,
                status_message,
                _pdf_size_limit_message(self._max_pdf_bytes),
            )
            return

        async def report_progress(stage: PlanImportStage) -> None:
            await _try_edit_status(status_message, PLAN_IMPORT_PROGRESS_TEXT[stage])

        await self._answer(
            message,
            lambda: self._controller.upload_plan(
                filename,
                content,
                on_progress=report_progress,
            ),
            status_message=status_message,
        )

    async def text(self, message: Message) -> None:
        if message.text is None:
            return
        if message.text == MENU_MY_PLAN:
            await self._answer(message, self._controller.open_current_plan)
            return
        if message.text == MENU_REVIEW:
            await self._answer(message, self._controller.review_current_draft)
            return
        if message.text == MENU_GROCERIES:
            await self._answer(message, self._controller.grocery_help)
            return
        if message.text == MENU_HELP:
            await self.help(message)
            return
        await self._answer(message, lambda: self._controller.handle_text(message.text))

    @staticmethod
    async def _answer(
        message: Message,
        operation: Callable[[], str | Awaitable[str]],
        *,
        status_message: Message | None = None,
    ) -> None:
        try:
            result = operation()
            if inspect.isawaitable(result):
                result = await result
        except (AiCompletionError, LookupError, ValueError) as exc:
            LOGGER.info(
                "request_rejected",
                extra={"error_type": type(exc).__name__, "operation": "telegram_update"},
            )
            await _replace_status(message, status_message, str(exc))
            return
        except Exception as exc:
            LOGGER.error(
                "request_failed",
                extra={"error_type": type(exc).__name__, "operation": "telegram_update"},
            )
            await _replace_status(
                message,
                status_message,
                "The request could not be completed safely. Try again later.",
            )
            return
        chunks = _telegram_chunks(result)
        if status_message is not None:
            await _replace_status(message, status_message, chunks[0])
            chunks = chunks[1:]
        for chunk in chunks:
            await message.answer(chunk)


def create_router(
    controller: BotController,
    *,
    authorized_user_id: int,
    max_pdf_bytes: int = MAX_TELEGRAM_PDF_BYTES,
) -> Router:
    handlers = TelegramHandlers(controller, max_pdf_bytes=max_pdf_bytes)
    router = Router(name="nutrition-plan-bot")
    router.message.filter(AuthorizedUserFilter(authorized_user_id))
    router.message.register(handlers.help, CommandStart())
    router.message.register(handlers.help, Command("help"))
    router.message.register(handlers.plans, Command("plans"))
    router.message.register(handlers.plan, Command("plan"))
    router.message.register(handlers.review, Command("review"))
    router.message.register(handlers.review_details, Command("review_details"))
    router.message.register(handlers.activate, Command("activate"))
    router.message.register(handlers.correct, Command("correct"))
    router.message.register(handlers.groceries, Command("groceries"))
    router.message.register(handlers.skip, Command("skip"))
    router.message.register(handlers.substitutions, Command("substitutions"))
    router.message.register(handlers.delete_all, Command("delete_all"))
    router.message.register(handlers.add_food, Command("add_food"))
    router.message.register(handlers.profile, Command("profile"))
    router.message.register(handlers.document, F.document)
    router.message.register(handlers.text, F.text)
    return router


def _text_argument(message: Message) -> str:
    text = message.text or ""
    parts = text.split(maxsplit=1)
    return parts[1].strip() if len(parts) == 2 else ""


def _integer_argument(message: Message) -> int:
    argument = _text_argument(message)
    if not argument:
        raise ValueError("command requires a numeric plan ID")
    try:
        return int(argument)
    except ValueError as exc:
        raise ValueError("plan ID must be an integer") from exc


def _review_arguments(message: Message) -> tuple[int, int | None]:
    values = _positive_integer_arguments(
        message,
        maximum=2,
        usage="use /review ID [ITEM]",
    )
    return values[0], values[1] if len(values) == 2 else None


def _plan_arguments(message: Message) -> tuple[int, int | None]:
    values = _positive_integer_arguments(
        message,
        maximum=2,
        usage="use /plan ID [MEAL]",
    )
    return values[0], values[1] if len(values) == 2 else None


def _positive_integer_arguments(
    message: Message,
    *,
    maximum: int,
    usage: str,
) -> tuple[int, ...]:
    parts = _text_argument(message).split()
    if not parts or len(parts) > maximum:
        raise ValueError(usage)
    try:
        values = tuple(int(part) for part in parts)
    except ValueError as exc:
        raise ValueError(usage) from exc
    if any(value <= 0 for value in values):
        raise ValueError(usage)
    return values


def _grocery_arguments(message: Message) -> tuple[int, dict[str, str]]:
    argument = _text_argument(message)
    if not argument:
        raise ValueError("use /groceries DAYS Meal=Option;...")
    day_text, _, selection_text = argument.partition(" ")
    try:
        days = int(day_text)
    except ValueError as exc:
        raise ValueError("grocery day count must be an integer") from exc
    selections: dict[str, str] = {}
    for part in selection_text.split(";"):
        if not part.strip():
            continue
        meal, separator, option = part.partition("=")
        if not separator or not meal.strip() or not option.strip():
            raise ValueError("menu selections must use Meal=Option")
        selections[meal.strip()] = option.strip()
    return days, selections


def _correction_arguments(message: Message) -> tuple[int, str, str]:
    argument = _text_argument(message)
    plan_text, separator, correction = argument.partition(" ")
    if not separator:
        raise ValueError("use /correct ID FIELD_PATH=VALUE")
    try:
        plan_id = int(plan_text)
    except ValueError as exc:
        raise ValueError("plan ID must be an integer") from exc
    field_path, equals, value = correction.partition("=")
    if not equals or not field_path.strip() or not value.strip():
        raise ValueError("correction must use FIELD_PATH=VALUE")
    return plan_id, field_path.strip(), value.strip()


def _binary_content(downloaded) -> bytes:
    if isinstance(downloaded, BytesIO):
        return downloaded.getvalue()
    downloaded.seek(0)
    content = downloaded.read()
    if not isinstance(content, bytes):
        raise ValueError("Telegram download did not return bytes")
    return content


def _pdf_size_limit_message(max_pdf_bytes: int) -> str:
    size_mb = max_pdf_bytes / (1024 * 1024)
    display_size = f"{size_mb:g}"
    return f"PDF exceeds the configured {display_size} MB size limit."


async def _try_edit_status(status_message: Message | None, text: str) -> None:
    if status_message is None:
        return
    try:
        await status_message.edit_text(text)
    except Exception as exc:
        LOGGER.warning(
            "telegram_progress_update_failed",
            extra={"error_type": type(exc).__name__},
        )


async def _replace_status(
    message: Message,
    status_message: Message | None,
    text: str,
) -> None:
    if status_message is not None:
        try:
            await status_message.edit_text(text)
            return
        except Exception as exc:
            LOGGER.warning(
                "telegram_status_replacement_failed",
                extra={"error_type": type(exc).__name__},
            )
    await message.answer(text)


def _telegram_chunks(
    text: str,
    *,
    limit: int = MAX_TELEGRAM_MESSAGE_CHARACTERS,
) -> tuple[str, ...]:
    if not isinstance(text, str) or not text:
        raise ValueError("Telegram response cannot be empty")
    if limit <= 0:
        raise ValueError("Telegram message limit must be positive")
    chunks: list[str] = []
    remainder = text
    while len(remainder) > limit:
        boundary = remainder.rfind("\n", 0, limit + 1)
        if boundary <= 0:
            boundary = limit
        chunks.append(remainder[:boundary])
        remainder = remainder[boundary:].lstrip("\n")
    if remainder:
        chunks.append(remainder)
    return tuple(chunks)
