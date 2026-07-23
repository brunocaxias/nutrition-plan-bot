from collections.abc import Mapping
from pathlib import Path
from typing import Protocol, runtime_checkable

from nutrition_plan_bot.domain.chat_context import (
    ConversationMemory,
    PlanSourcePage,
    UserProfile,
    WebSearchResult,
)
from nutrition_plan_bot.domain.documents import ExtractedDocument
from nutrition_plan_bot.domain.foods import FoodDataSource, FoodItem
from nutrition_plan_bot.domain.plan_content import ParsedPlanDraft
from nutrition_plan_bot.domain.plans import PlanSource, PlanVersion
from nutrition_plan_bot.domain.substitutions import SavedSubstitution, SubstitutionResult


@runtime_checkable
class JsonCompletionClient(Protocol):
    async def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
    ) -> Mapping[str, object]: ...


@runtime_checkable
class PlanRepository(Protocol):
    def create_draft(
        self,
        source: PlanSource,
        payload: Mapping[str, object],
    ) -> PlanVersion: ...

    def get(self, plan_id: int) -> PlanVersion | None: ...

    def get_by_pdf_hash(self, sha256: str) -> PlanVersion | None: ...

    def list_versions(self) -> tuple[PlanVersion, ...]: ...

    def get_active(self) -> PlanVersion | None: ...

    def activate(self, plan_id: int) -> PlanVersion: ...

    def replace_draft_payload(
        self,
        plan_id: int,
        payload: Mapping[str, object],
    ) -> PlanVersion: ...

    def delete_all(self) -> None: ...


@runtime_checkable
class PlanTextExtractor(Protocol):
    async def extract(self, path: Path) -> ExtractedDocument: ...


@runtime_checkable
class PlanDraftParser(Protocol):
    async def parse(self, document: ExtractedDocument) -> ParsedPlanDraft: ...


@runtime_checkable
class PlanDocumentStore(Protocol):
    async def save(self, filename: str, content: bytes) -> PlanSource: ...

    def delete(self, source: PlanSource) -> None: ...

    def delete_all(self) -> None: ...


@runtime_checkable
class FoodCatalog(Protocol):
    def upsert(self, item: FoodItem) -> None: ...

    def resolve(self, name: str, *, preparation: str | None = None) -> FoodItem: ...

    def count_source(self, source: FoodDataSource) -> int: ...

    def delete_personal_data(self) -> None: ...


@runtime_checkable
class SubstitutionRepository(Protocol):
    def save_evaluation(
        self,
        plan_version_id: int,
        meal_name: str,
        results: tuple[SubstitutionResult, ...],
    ) -> tuple[SavedSubstitution, ...]: ...

    def list_recent(self, *, limit: int = 20) -> tuple[SavedSubstitution, ...]: ...


@runtime_checkable
class PersonalDataStore(Protocol):
    def delete_personal_data(self) -> None: ...


@runtime_checkable
class PlanContextStore(PersonalDataStore, Protocol):
    def save_source_pages(self, source_sha256: str, document: ExtractedDocument) -> None: ...

    def search_source_pages(
        self,
        source_sha256: str,
        query: str,
        *,
        limit: int,
    ) -> tuple[PlanSourcePage, ...]: ...


@runtime_checkable
class PersonalProfileStore(PersonalDataStore, Protocol):
    def get_profile(self) -> UserProfile: ...

    def save_profile(self, profile: UserProfile) -> UserProfile: ...


@runtime_checkable
class ConversationMemoryStore(PersonalDataStore, Protocol):
    def get_memory(self) -> ConversationMemory | None: ...

    def save_memory(self, summary: str) -> ConversationMemory: ...


@runtime_checkable
class WebSearchClient(Protocol):
    async def search(self, query: str, *, max_results: int) -> tuple[WebSearchResult, ...]: ...
