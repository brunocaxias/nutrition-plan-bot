import asyncio
from datetime import UTC, datetime
from io import BytesIO
from types import SimpleNamespace

from aiogram import Dispatcher
from aiogram.types import Chat, Message, Update, User


def _message(user_id: int | None) -> Message:
    user = User(id=user_id, is_bot=False, first_name="User") if user_id is not None else None
    return Message(
        message_id=1,
        date=datetime.now(UTC),
        chat=Chat(id=user_id or 10, type="private"),
        from_user=user,
        text="hello",
    )


def test_authorized_user_filter_allows_only_configured_telegram_id() -> None:
    from nutrition_plan_bot.adapters.telegram import AuthorizedUserFilter

    filter_ = AuthorizedUserFilter(123)

    assert asyncio.run(filter_(_message(123))) is True
    assert asyncio.run(filter_(_message(456))) is False
    assert asyncio.run(filter_(_message(None))) is False

    group_message = _message(123).model_copy(
        update={"chat": Chat(id=-100123, type="supergroup", title="Private group")}
    )
    assert asyncio.run(filter_(group_message)) is False


def test_telegram_router_registers_only_message_updates() -> None:
    from nutrition_plan_bot.adapters.telegram import create_router

    router = create_router(SimpleNamespace(), authorized_user_id=123)

    assert router.resolve_used_update_types() == ["message"]


def test_router_filter_blocks_unauthorized_updates_before_any_handler() -> None:
    from nutrition_plan_bot.adapters.telegram import create_router

    class Controller:
        def __init__(self) -> None:
            self.calls = 0

        def help_text(self) -> str:
            self.calls += 1
            return "Authorized help"

    class BotDouble:
        id = 999

        def __init__(self) -> None:
            self.methods = []

        async def __call__(self, method, request_timeout=None):
            self.methods.append(method)
            return None

    async def execute():
        controller = Controller()
        bot = BotDouble()
        dispatcher = Dispatcher()
        dispatcher.include_router(create_router(controller, authorized_user_id=123))
        for update_id, user_id in ((1, 456), (2, 123)):
            message = _message(user_id).model_copy(update={"text": "/help"})
            await dispatcher.feed_update(
                bot,
                Update(update_id=update_id, message=message),
            )
        return controller, bot

    controller, bot = asyncio.run(execute())

    assert controller.calls == 1
    assert len(bot.methods) == 1


def test_document_handler_downloads_pdf_and_passes_bytes_to_controller() -> None:
    from nutrition_plan_bot.adapters.telegram import TelegramHandlers
    from nutrition_plan_bot.application.plan_import import PlanImportStage

    events: list[str] = []

    class Controller:
        async def upload_plan(self, filename: str, content: bytes, *, on_progress) -> str:
            assert filename == "plan.pdf"
            assert content == b"pdf-content"
            for stage in PlanImportStage:
                await on_progress(stage)
            return "Draft created"

    class StatusMessageDouble:
        def __init__(self) -> None:
            self.edits: list[str] = []

        async def edit_text(self, text: str) -> None:
            self.edits.append(text)
            events.append(f"edit:{text}")

    class MessageDouble:
        document = SimpleNamespace(
            file_name="plan.pdf",
            mime_type="application/pdf",
            file_size=11,
        )

        def __init__(self) -> None:
            self.answers: list[str] = []
            self.status = StatusMessageDouble()

        async def answer(self, text: str):
            self.answers.append(text)
            events.append(f"answer:{text}")
            return self.status

    class BotDouble:
        async def download(self, _document):
            events.append("download")
            return BytesIO(b"pdf-content")

    message = MessageDouble()

    asyncio.run(TelegramHandlers(Controller()).document(message, BotDouble()))

    assert message.answers == ["PDF received. Downloading it now..."]
    assert events[0:2] == ["answer:PDF received. Downloading it now...", "download"]
    assert message.status.edits == [
        "PDF downloaded. Checking whether it was already imported...",
        "Checking and safely storing the PDF...",
        "Extracting text and using OCR where needed...",
        "Structuring the nutrition plan with AI...",
        "Saving the plan as a reviewable draft...",
        "Draft created",
    ]


def test_document_handler_accepts_exact_20_mb_and_rejects_next_byte() -> None:
    from nutrition_plan_bot.adapters.telegram import (
        MAX_TELEGRAM_PDF_BYTES,
        TelegramHandlers,
    )

    class Controller:
        def __init__(self) -> None:
            self.received_size = 0

        async def upload_plan(self, _filename: str, content: bytes, *, on_progress) -> str:
            self.received_size = len(content)
            return "accepted"

    class StatusMessageDouble:
        def __init__(self) -> None:
            self.edits: list[str] = []

        async def edit_text(self, text: str) -> None:
            self.edits.append(text)

    class MessageDouble:
        def __init__(self, size: int) -> None:
            self.document = SimpleNamespace(
                file_name="plan.pdf",
                mime_type="application/pdf",
                file_size=size,
            )
            self.answers: list[str] = []
            self.status = StatusMessageDouble()

        async def answer(self, text: str):
            self.answers.append(text)
            return self.status

    class BotDouble:
        def __init__(self) -> None:
            self.downloads = 0

        async def download(self, _document):
            self.downloads += 1
            return BytesIO(b"%PDF-" + b"\0" * (MAX_TELEGRAM_PDF_BYTES - 5))

    controller = Controller()
    bot = BotDouble()
    exact = MessageDouble(MAX_TELEGRAM_PDF_BYTES)
    oversized = MessageDouble(MAX_TELEGRAM_PDF_BYTES + 1)
    handlers = TelegramHandlers(controller)

    asyncio.run(handlers.document(exact, bot))
    asyncio.run(handlers.document(oversized, bot))

    assert controller.received_size == MAX_TELEGRAM_PDF_BYTES
    assert exact.answers == ["PDF received. Downloading it now..."]
    assert exact.status.edits == ["accepted"]
    assert oversized.answers == ["PDF exceeds the configured 20 MB size limit."]
    assert bot.downloads == 1


def test_document_handler_rejects_underreported_download_over_20_mb() -> None:
    from nutrition_plan_bot.adapters.telegram import (
        MAX_TELEGRAM_PDF_BYTES,
        TelegramHandlers,
    )

    class Controller:
        async def upload_plan(self, _filename: str, _content: bytes) -> str:
            raise AssertionError("oversized content reached the controller")

    class MessageDouble:
        document = SimpleNamespace(
            file_name="plan.pdf",
            mime_type="application/pdf",
            file_size=None,
        )

        def __init__(self) -> None:
            self.answers: list[str] = []

            class StatusMessageDouble:
                def __init__(self) -> None:
                    self.edits: list[str] = []

                async def edit_text(self, text: str) -> None:
                    self.edits.append(text)

            self.status = StatusMessageDouble()

        async def answer(self, text: str):
            self.answers.append(text)
            return self.status

    class BotDouble:
        async def download(self, _document):
            return BytesIO(b"x" * (MAX_TELEGRAM_PDF_BYTES + 1))

    message = MessageDouble()

    asyncio.run(TelegramHandlers(Controller()).document(message, BotDouble()))

    assert message.answers == ["PDF received. Downloading it now..."]
    assert message.status.edits == ["PDF exceeds the configured 20 MB size limit."]


def test_document_handler_uses_configured_pdf_size_limit() -> None:
    from nutrition_plan_bot.adapters.telegram import TelegramHandlers

    class MessageDouble:
        document = SimpleNamespace(
            file_name="plan.pdf",
            mime_type="application/pdf",
            file_size=2 * 1024 * 1024,
        )

        def __init__(self) -> None:
            self.answers: list[str] = []

        async def answer(self, text: str) -> None:
            self.answers.append(text)

    class BotDouble:
        async def download(self, _document):
            raise AssertionError("oversized metadata should prevent download")

    message = MessageDouble()

    asyncio.run(
        TelegramHandlers(SimpleNamespace(), max_pdf_bytes=1024 * 1024).document(
            message,
            BotDouble(),
        )
    )

    assert message.answers == ["PDF exceeds the configured 1 MB size limit."]


def test_telegram_rejects_pdf_configuration_above_platform_limit() -> None:
    import pytest

    from nutrition_plan_bot.adapters.telegram import (
        MAX_TELEGRAM_PDF_BYTES,
        TelegramHandlers,
    )

    with pytest.raises(ValueError, match="Telegram download limit"):
        TelegramHandlers(
            SimpleNamespace(),
            max_pdf_bytes=MAX_TELEGRAM_PDF_BYTES + 1,
        )


def test_document_progress_edit_failure_does_not_cancel_import() -> None:
    from nutrition_plan_bot.adapters.telegram import TelegramHandlers
    from nutrition_plan_bot.application.plan_import import PlanImportStage

    class Controller:
        async def upload_plan(self, _filename: str, _content: bytes, *, on_progress) -> str:
            await on_progress(PlanImportStage.EXTRACTING_TEXT)
            return "Draft created"

    class BrokenStatusMessage:
        async def edit_text(self, _text: str) -> None:
            raise RuntimeError("Telegram edit unavailable")

    class MessageDouble:
        document = SimpleNamespace(
            file_name="plan.pdf",
            mime_type="application/pdf",
            file_size=11,
        )

        def __init__(self) -> None:
            self.answers: list[str] = []

        async def answer(self, text: str):
            self.answers.append(text)
            return BrokenStatusMessage()

    class BotDouble:
        async def download(self, _document):
            return BytesIO(b"pdf-content")

    message = MessageDouble()

    asyncio.run(TelegramHandlers(Controller()).document(message, BotDouble()))

    assert message.answers == [
        "PDF received. Downloading it now...",
        "Draft created",
    ]


def test_long_telegram_responses_are_split_at_line_boundaries() -> None:
    from nutrition_plan_bot.adapters.telegram import _telegram_chunks

    text = ("a" * 3000) + "\n" + ("b" * 3000) + "\n" + ("c" * 3000)

    chunks = _telegram_chunks(text)

    assert "".join(chunks) == text.replace("\n", "")
    assert len(chunks) == 3
    assert all(len(chunk) <= 4096 for chunk in chunks)


def test_correction_command_parses_plan_path_and_value() -> None:
    from nutrition_plan_bot.adapters.telegram import _correction_arguments

    message = SimpleNamespace(text="/correct 3 meals[0].target_macros.protein_g=42.5")

    assert _correction_arguments(message) == (
        3,
        "meals[0].target_macros.protein_g",
        "42.5",
    )


def test_plan_and_review_commands_accept_an_optional_reader_position() -> None:
    from nutrition_plan_bot.adapters.telegram import _plan_arguments, _review_arguments

    assert _plan_arguments(SimpleNamespace(text="/plan 3")) == (3, None)
    assert _plan_arguments(SimpleNamespace(text="/plan 3 2")) == (3, 2)
    assert _review_arguments(SimpleNamespace(text="/review 3")) == (3, None)
    assert _review_arguments(SimpleNamespace(text="/review 3 4")) == (3, 4)
