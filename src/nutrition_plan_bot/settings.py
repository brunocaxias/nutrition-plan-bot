from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from nutrition_plan_bot.application.plan_import import DEFAULT_PLAN_IMPORT_TIMEOUT_SECONDS
from nutrition_plan_bot.application.urls import (
    require_http_or_https_base_url,
    require_https_base_url,
)

TELEGRAM_MAX_PDF_SIZE_MB = 20


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="NUTRITION_BOT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    telegram_bot_token: SecretStr
    authorized_user_id: int = Field(gt=0)
    deepseek_api_key: SecretStr
    data_dir: Path = Path("data")
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-v4-pro"
    deepseek_max_tokens: int = Field(default=8192, gt=0)
    deepseek_request_timeout_seconds: float = Field(default=90.0, gt=0)
    deepseek_connect_timeout_seconds: float = Field(default=15.0, gt=0)
    searxng_base_url: str = "http://searxng:8080"
    searxng_search_max_results: int = Field(default=3, gt=0, le=10)
    searxng_request_timeout_seconds: float = Field(default=20.0, gt=0)
    pdf_max_size_mb: int = Field(default=20, gt=0, le=TELEGRAM_MAX_PDF_SIZE_MB)
    pdf_max_pages: int = Field(default=200, gt=0)
    pdf_max_ocr_pixels: int = Field(default=20_000_000, gt=0)
    pdf_min_text_characters: int = Field(default=20, gt=0)
    pdf_ocr_scale: float = Field(default=2.0, gt=0)
    pdf_ocr_languages: str = "por+eng"
    pdf_ocr_timeout_seconds: float = Field(default=30.0, gt=0)
    pdf_extraction_timeout_seconds: float = Field(default=120.0, gt=0)
    plan_parser_max_document_characters: int = Field(default=200_000, gt=0)
    plan_parser_max_attempts: int = Field(default=2, gt=0)
    plan_question_max_context_characters: int = Field(default=100_000, gt=0)
    chat_source_page_limit: int = Field(default=4, gt=0, le=20)
    plan_import_timeout_seconds: float = Field(
        default=DEFAULT_PLAN_IMPORT_TIMEOUT_SECONDS,
        gt=0,
    )
    substitution_history_limit: int = Field(default=20, gt=0)
    telegram_concurrency_limit: int = Field(default=1, gt=0)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    @field_validator("telegram_bot_token", "deepseek_api_key")
    @classmethod
    def _secret_cannot_be_blank(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("secret cannot be empty")
        return value

    @field_validator("deepseek_model", "pdf_ocr_languages")
    @classmethod
    def _text_cannot_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value cannot be empty")
        return value

    @field_validator("deepseek_base_url")
    @classmethod
    def _deepseek_url_must_be_https(cls, value: str) -> str:
        return require_https_base_url(value)

    @field_validator("searxng_base_url")
    @classmethod
    def _searxng_url_must_be_http_or_https(cls, value: str) -> str:
        return require_http_or_https_base_url(value)

    @property
    def database_path(self) -> Path:
        return self.data_dir / "nutrition.db"

    @property
    def pdf_directory(self) -> Path:
        return self.data_dir / "pdfs"

    @property
    def pdf_max_bytes(self) -> int:
        return self.pdf_max_size_mb * 1024 * 1024

    @property
    def database_url(self) -> str:
        return f"sqlite+pysqlite:///{self.database_path.as_posix()}"
