import re
import unicodedata
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from types import MappingProxyType

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    Engine,
    ForeignKey,
    Index,
    Integer,
    String,
    create_engine,
    delete,
    event,
    func,
    select,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from nutrition_plan_bot.domain.chat_context import (
    ConversationMemory,
    PlanSourcePage,
    UserProfile,
)
from nutrition_plan_bot.domain.documents import ExtractedDocument
from nutrition_plan_bot.domain.foods import (
    AmbiguousFoodError,
    FoodDataSource,
    FoodItem,
    FoodNotFoundError,
)
from nutrition_plan_bot.domain.nutrition import MacroComparison, MacroDifference, MacroProfile
from nutrition_plan_bot.domain.plans import (
    InvalidPlanTransitionError,
    PlanNotFoundError,
    PlanSource,
    PlanStatus,
    PlanVersion,
)
from nutrition_plan_bot.domain.substitutions import (
    RecipeIngredient,
    ResolvedRecipeIngredient,
    SavedSubstitution,
    SubstitutionCandidate,
    SubstitutionResult,
)


class Base(DeclarativeBase):
    pass


class PlanVersionRow(Base):
    __tablename__ = "plan_versions"
    __table_args__ = (
        CheckConstraint("version_number > 0", name="ck_plan_versions_version_positive"),
        CheckConstraint("source_size_bytes > 0", name="ck_plan_versions_size_positive"),
        CheckConstraint(
            "status IN ('draft', 'active', 'superseded')",
            name="ck_plan_versions_status",
        ),
        CheckConstraint(
            "(status = 'draft' AND activated_at IS NULL) OR "
            "(status IN ('active', 'superseded') AND activated_at IS NOT NULL)",
            name="ck_plan_versions_lifecycle",
        ),
        Index(
            "uq_plan_versions_one_active",
            "status",
            unique=True,
            sqlite_where=text("status = 'active'"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    source_filename: Mapped[str] = mapped_column(String, nullable=False)
    source_pdf_sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    source_pdf_path: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    source_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FoodItemRow(Base):
    __tablename__ = "food_items"

    key: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    normalized_name: Mapped[str] = mapped_column(String, nullable=False, index=True)
    preparation: Mapped[str] = mapped_column(String, nullable=False)
    normalized_preparation: Mapped[str] = mapped_column(String, nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    source_reference: Mapped[str] = mapped_column(String, nullable=False)
    calories_per_100g: Mapped[str] = mapped_column(String, nullable=False)
    protein_per_100g: Mapped[str] = mapped_column(String, nullable=False)
    carbohydrates_per_100g: Mapped[str] = mapped_column(String, nullable=False)
    fat_per_100g: Mapped[str] = mapped_column(String, nullable=False)
    aliases: Mapped[list[str]] = mapped_column(JSON, nullable=False)


class SavedSubstitutionRow(Base):
    __tablename__ = "saved_substitutions"
    __table_args__ = (
        Index(
            "ix_saved_substitutions_plan_created",
            "plan_version_id",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plan_version_id: Mapped[int] = mapped_column(
        ForeignKey("plan_versions.id", ondelete="CASCADE"),
        nullable=False,
    )
    meal_name: Mapped[str] = mapped_column(String, nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PlanSourcePageRow(Base):
    __tablename__ = "plan_source_pages"

    source_pdf_sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    page_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    text: Mapped[str] = mapped_column(String, nullable=False)


class UserProfileRow(Base):
    __tablename__ = "user_profile"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    payload: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ConversationMemoryRow(Base):
    __tablename__ = "conversation_memory"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    summary: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


def create_sqlite_engine(url: str) -> Engine:
    engine = create_engine(url)

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


def create_schema(engine: Engine) -> None:
    Base.metadata.create_all(engine)


def _mutable_json(value: object) -> object:
    if isinstance(value, Mapping):
        return {key: _mutable_json(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_mutable_json(item) for item in value]
    return value


def _aware_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _to_domain(row: PlanVersionRow) -> PlanVersion:
    return PlanVersion(
        id=row.id,
        version_number=row.version_number,
        status=PlanStatus(row.status),
        source=PlanSource(
            filename=row.source_filename,
            sha256=row.source_pdf_sha256,
            stored_path=row.source_pdf_path,
            size_bytes=row.source_size_bytes,
        ),
        payload=row.payload,
        created_at=_aware_utc(row.created_at),
        activated_at=_aware_utc(row.activated_at),
    )


class SqlAlchemyPlanRepository:
    def __init__(self, engine: Engine) -> None:
        self._sessions = sessionmaker(engine, expire_on_commit=False)

    def create_draft(
        self,
        source: PlanSource,
        payload: Mapping[str, object],
    ) -> PlanVersion:
        with self._sessions.begin() as session:
            existing = session.scalar(
                select(PlanVersionRow).where(PlanVersionRow.source_pdf_sha256 == source.sha256)
            )
            if existing is not None:
                return _to_domain(existing)

            version_number = (
                session.scalar(select(func.max(PlanVersionRow.version_number))) or 0
            ) + 1
            row = PlanVersionRow(
                version_number=version_number,
                status=PlanStatus.DRAFT.value,
                source_filename=source.filename,
                source_pdf_sha256=source.sha256,
                source_pdf_path=source.stored_path,
                source_size_bytes=source.size_bytes,
                payload=_mutable_json(payload),
                created_at=datetime.now(UTC),
                activated_at=None,
            )
            session.add(row)
            session.flush()
            return _to_domain(row)

    def list_versions(self) -> tuple[PlanVersion, ...]:
        with self._sessions() as session:
            rows = session.scalars(select(PlanVersionRow).order_by(PlanVersionRow.version_number))
            return tuple(_to_domain(row) for row in rows)

    def get(self, plan_id: int) -> PlanVersion | None:
        with self._sessions() as session:
            row = session.get(PlanVersionRow, plan_id)
            return _to_domain(row) if row is not None else None

    def get_by_pdf_hash(self, sha256: str) -> PlanVersion | None:
        with self._sessions() as session:
            row = session.scalar(
                select(PlanVersionRow).where(PlanVersionRow.source_pdf_sha256 == sha256)
            )
            return _to_domain(row) if row is not None else None

    def get_active(self) -> PlanVersion | None:
        with self._sessions() as session:
            row = session.scalar(
                select(PlanVersionRow).where(PlanVersionRow.status == PlanStatus.ACTIVE.value)
            )
            return _to_domain(row) if row is not None else None

    def activate(self, plan_id: int) -> PlanVersion:
        with self._sessions.begin() as session:
            target = session.get(PlanVersionRow, plan_id)
            if target is None:
                raise PlanNotFoundError(f"plan version {plan_id} was not found")
            if target.status != PlanStatus.DRAFT.value:
                raise InvalidPlanTransitionError(
                    f"only draft plans can be activated, got {target.status}"
                )

            current = session.scalar(
                select(PlanVersionRow).where(PlanVersionRow.status == PlanStatus.ACTIVE.value)
            )
            if current is not None:
                current.status = PlanStatus.SUPERSEDED.value
                session.flush()

            target.status = PlanStatus.ACTIVE.value
            target.activated_at = datetime.now(UTC)
            session.flush()
            return _to_domain(target)

    def replace_draft_payload(
        self,
        plan_id: int,
        payload: Mapping[str, object],
    ) -> PlanVersion:
        with self._sessions.begin() as session:
            target = session.get(PlanVersionRow, plan_id)
            if target is None:
                raise PlanNotFoundError(f"plan version {plan_id} was not found")
            if target.status != PlanStatus.DRAFT.value:
                raise InvalidPlanTransitionError("only draft plans can be corrected")
            target.payload = _mutable_json(payload)
            session.flush()
            return _to_domain(target)

    def delete_all(self) -> None:
        with self._sessions.begin() as session:
            session.execute(delete(PlanVersionRow))


class SqlAlchemyChatContextStore:
    def __init__(self, engine: Engine) -> None:
        self._sessions = sessionmaker(engine, expire_on_commit=False)

    def save_source_pages(self, source_sha256: str, document: ExtractedDocument) -> None:
        with self._sessions.begin() as session:
            session.execute(
                delete(PlanSourcePageRow).where(
                    PlanSourcePageRow.source_pdf_sha256 == source_sha256
                )
            )
            session.add_all(
                PlanSourcePageRow(
                    source_pdf_sha256=source_sha256,
                    page_number=page.page_number,
                    text=page.text,
                )
                for page in document.pages
                if page.text.strip()
            )

    def search_source_pages(
        self,
        source_sha256: str,
        query: str,
        *,
        limit: int,
    ) -> tuple[PlanSourcePage, ...]:
        if limit <= 0:
            raise ValueError("limit must be positive")
        query_words = set(_normalize_food_text(query).split())
        with self._sessions() as session:
            rows = tuple(
                session.scalars(
                    select(PlanSourcePageRow).where(
                        PlanSourcePageRow.source_pdf_sha256 == source_sha256
                    )
                )
            )
        ranked = sorted(
            rows,
            key=lambda row: (
                -sum(word in _normalize_food_text(row.text) for word in query_words),
                row.page_number,
            ),
        )
        return tuple(
            PlanSourcePage(
                row.source_pdf_sha256,
                row.page_number,
                _source_excerpt(row.text, query_words),
            )
            for row in ranked[:limit]
        )

    def get_profile(self) -> UserProfile:
        with self._sessions() as session:
            row = session.get(UserProfileRow, 1)
            if row is None:
                return UserProfile()
            return _profile_from_row(row)

    def save_profile(self, profile: UserProfile) -> UserProfile:
        now = datetime.now(UTC)
        payload = {
            "weight_kg": profile.weight_kg,
            "body_fat_pct": profile.body_fat_pct,
            "height_cm": profile.height_cm,
            "goal": profile.goal,
            "preferences": profile.preferences,
            "avoid": profile.avoid,
        }
        with self._sessions.begin() as session:
            row = session.get(UserProfileRow, 1)
            if row is None:
                row = UserProfileRow(id=1, payload=payload, updated_at=now)
                session.add(row)
            else:
                row.payload = payload
                row.updated_at = now
            session.flush()
            return _profile_from_row(row)

    def get_memory(self) -> ConversationMemory | None:
        with self._sessions() as session:
            row = session.get(ConversationMemoryRow, 1)
            if row is None:
                return None
            updated_at = _aware_utc(row.updated_at)
            if updated_at is None:
                raise ValueError("conversation memory timestamp is missing")
            return ConversationMemory(row.summary, updated_at)

    def save_memory(self, summary: str) -> ConversationMemory:
        summary = summary.strip()
        if not summary:
            raise ValueError("conversation memory cannot be empty")
        now = datetime.now(UTC)
        with self._sessions.begin() as session:
            row = session.get(ConversationMemoryRow, 1)
            if row is None:
                row = ConversationMemoryRow(id=1, summary=summary, updated_at=now)
                session.add(row)
            else:
                row.summary = summary
                row.updated_at = now
            session.flush()
            return ConversationMemory(row.summary, now)

    def delete_personal_data(self) -> None:
        with self._sessions.begin() as session:
            session.execute(delete(PlanSourcePageRow))
            session.execute(delete(UserProfileRow))
            session.execute(delete(ConversationMemoryRow))


def _profile_from_row(row: UserProfileRow) -> UserProfile:
    payload = row.payload
    updated_at = _aware_utc(row.updated_at)
    return UserProfile(
        weight_kg=_optional_profile_text(payload.get("weight_kg")),
        body_fat_pct=_optional_profile_text(payload.get("body_fat_pct")),
        height_cm=_optional_profile_text(payload.get("height_cm")),
        goal=_optional_profile_text(payload.get("goal")),
        preferences=_optional_profile_text(payload.get("preferences")),
        avoid=_optional_profile_text(payload.get("avoid")),
        updated_at=updated_at,
    )


def _optional_profile_text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _source_excerpt(text: str, query_words: set[str], *, maximum: int = 2_000) -> str:
    if len(text) <= maximum or not query_words:
        return text[:maximum]
    normalized = _normalize_food_text(text)
    first_match = next((word for word in query_words if word in normalized), None)
    if first_match is None:
        return text[:maximum]
    position = text.casefold().find(first_match)
    if position < 0:
        return text[:maximum]
    start = max(0, position - maximum // 3)
    end = min(len(text), start + maximum)
    return text[start:end]


def _normalize_food_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    without_accents = "".join(
        character for character in decomposed if not unicodedata.combining(character)
    )
    return " ".join(re.sub(r"[^a-z0-9]+", " ", without_accents).split())


def _food_to_domain(row: FoodItemRow) -> FoodItem:
    return FoodItem(
        key=row.key,
        name=row.name,
        preparation=row.preparation,
        macros_per_100g=MacroProfile(
            calories=Decimal(row.calories_per_100g),
            protein_g=Decimal(row.protein_per_100g),
            carbohydrates_g=Decimal(row.carbohydrates_per_100g),
            fat_g=Decimal(row.fat_per_100g),
        ),
        source=FoodDataSource(row.source),
        source_reference=row.source_reference,
        aliases=tuple(row.aliases),
    )


class SqlAlchemyFoodCatalog:
    def __init__(self, engine: Engine) -> None:
        self._sessions = sessionmaker(engine, expire_on_commit=False)

    def upsert(self, item: FoodItem) -> None:
        values = {
            "name": item.name,
            "normalized_name": _normalize_food_text(item.name),
            "preparation": item.preparation,
            "normalized_preparation": _normalize_food_text(item.preparation),
            "source": item.source.value,
            "source_reference": item.source_reference,
            "calories_per_100g": str(item.macros_per_100g.calories),
            "protein_per_100g": str(item.macros_per_100g.protein_g),
            "carbohydrates_per_100g": str(item.macros_per_100g.carbohydrates_g),
            "fat_per_100g": str(item.macros_per_100g.fat_g),
            "aliases": list(item.aliases),
        }
        with self._sessions.begin() as session:
            row = session.get(FoodItemRow, item.key)
            if row is None:
                session.add(FoodItemRow(key=item.key, **values))
            else:
                for field_name, value in values.items():
                    setattr(row, field_name, value)

    def resolve(self, name: str, *, preparation: str | None = None) -> FoodItem:
        normalized_name = _normalize_food_text(name)
        normalized_preparation = (
            _normalize_food_text(preparation) if preparation is not None else None
        )
        with self._sessions() as session:
            rows = tuple(session.scalars(select(FoodItemRow)))
        candidates = [
            row
            for row in rows
            if normalized_name
            in {
                row.normalized_name,
                *(_normalize_food_text(alias) for alias in row.aliases),
            }
            and (
                normalized_preparation is None
                or row.normalized_preparation == normalized_preparation
            )
        ]
        if not candidates:
            raise FoodNotFoundError(f"food {name!r} was not found")
        if normalized_preparation is None:
            preparations = {row.normalized_preparation for row in candidates}
            if len(preparations) > 1:
                raise AmbiguousFoodError("food preparation must be specified")
        source_rank = {FoodDataSource.CUSTOM_LABEL.value: 0, FoodDataSource.TACO.value: 1}
        best_rank = min(source_rank[row.source] for row in candidates)
        preferred = [row for row in candidates if source_rank[row.source] == best_rank]
        if len(preferred) != 1:
            raise AmbiguousFoodError("food reference is ambiguous")
        return _food_to_domain(preferred[0])

    def count_source(self, source: FoodDataSource) -> int:
        with self._sessions() as session:
            return (
                session.scalar(
                    select(func.count())
                    .select_from(FoodItemRow)
                    .where(FoodItemRow.source == source.value)
                )
                or 0
            )

    def delete_personal_data(self) -> None:
        with self._sessions.begin() as session:
            session.execute(
                delete(FoodItemRow).where(FoodItemRow.source == FoodDataSource.CUSTOM_LABEL.value)
            )


def _macro_to_payload(profile: MacroProfile) -> dict[str, str]:
    return {
        "calories": str(profile.calories),
        "protein_g": str(profile.protein_g),
        "carbohydrates_g": str(profile.carbohydrates_g),
        "fat_g": str(profile.fat_g),
    }


def _macro_from_payload(payload: Mapping[str, object]) -> MacroProfile:
    return MacroProfile(
        calories=Decimal(str(payload["calories"])),
        protein_g=Decimal(str(payload["protein_g"])),
        carbohydrates_g=Decimal(str(payload["carbohydrates_g"])),
        fat_g=Decimal(str(payload["fat_g"])),
    )


def _substitution_to_payload(result: SubstitutionResult) -> dict[str, object]:
    return {
        "candidate": {
            "name": result.candidate.name,
            "ingredients": [
                {
                    "food_name": ingredient.food_name,
                    "quantity_g": str(ingredient.quantity_g),
                    "preparation": ingredient.preparation,
                }
                for ingredient in result.candidate.ingredients
            ],
        },
        "target": _macro_to_payload(result.target),
        "target_source_pages": list(result.target_source_pages),
        "result": _macro_to_payload(result.result),
        "comparison": {
            name: {
                "target": str(difference.target),
                "result": str(difference.result),
                "delta": str(difference.delta),
                "relative_delta": (
                    str(difference.relative_delta)
                    if difference.relative_delta is not None
                    else None
                ),
                "within_tolerance": difference.within_tolerance,
            }
            for name, difference in result.comparison.differences.items()
        },
        "ingredients": [
            {
                "food_key": ingredient.food_key,
                "name": ingredient.name,
                "quantity_g": str(ingredient.quantity_g),
                "preparation": ingredient.preparation,
                "source": ingredient.source.value,
                "source_reference": ingredient.source_reference,
                "macros": _macro_to_payload(ingredient.macros),
            }
            for ingredient in result.ingredients
        ],
    }


def _substitution_from_payload(payload: Mapping[str, object]) -> SubstitutionResult:
    candidate_payload = payload["candidate"]
    if not isinstance(candidate_payload, Mapping):
        raise ValueError("saved substitution candidate is invalid")
    candidate_ingredients = candidate_payload["ingredients"]
    if not isinstance(candidate_ingredients, list):
        raise ValueError("saved substitution candidate ingredients are invalid")
    candidate = SubstitutionCandidate(
        name=str(candidate_payload["name"]),
        ingredients=tuple(
            RecipeIngredient(
                food_name=str(item["food_name"]),
                quantity_g=Decimal(str(item["quantity_g"])),
                preparation=(str(item["preparation"]) if item["preparation"] is not None else None),
            )
            for item in candidate_ingredients
            if isinstance(item, Mapping)
        ),
    )
    comparison_payload = payload["comparison"]
    if not isinstance(comparison_payload, Mapping):
        raise ValueError("saved substitution comparison is invalid")
    differences: dict[str, MacroDifference] = {}
    for name, item in comparison_payload.items():
        if not isinstance(name, str) or not isinstance(item, Mapping):
            raise ValueError("saved substitution difference is invalid")
        relative = item["relative_delta"]
        differences[name] = MacroDifference(
            target=Decimal(str(item["target"])),
            result=Decimal(str(item["result"])),
            delta=Decimal(str(item["delta"])),
            relative_delta=Decimal(str(relative)) if relative is not None else None,
            within_tolerance=bool(item["within_tolerance"]),
        )
    ingredient_payloads = payload["ingredients"]
    if not isinstance(ingredient_payloads, list):
        raise ValueError("saved substitution ingredients are invalid")
    resolved = tuple(
        ResolvedRecipeIngredient(
            food_key=str(item["food_key"]),
            name=str(item["name"]),
            quantity_g=Decimal(str(item["quantity_g"])),
            preparation=str(item["preparation"]),
            source=FoodDataSource(str(item["source"])),
            source_reference=str(item["source_reference"]),
            macros=_macro_from_payload(item["macros"]),
        )
        for item in ingredient_payloads
        if isinstance(item, Mapping) and isinstance(item.get("macros"), Mapping)
    )
    target_payload = payload["target"]
    result_payload = payload["result"]
    if not isinstance(target_payload, Mapping) or not isinstance(result_payload, Mapping):
        raise ValueError("saved substitution macros are invalid")
    return SubstitutionResult(
        candidate=candidate,
        target=_macro_from_payload(target_payload),
        result=_macro_from_payload(result_payload),
        comparison=MacroComparison(MappingProxyType(differences)),
        ingredients=resolved,
        target_source_pages=tuple(int(page) for page in payload.get("target_source_pages", [])),
    )


def _saved_substitution_to_domain(row: SavedSubstitutionRow) -> SavedSubstitution:
    created_at = _aware_utc(row.created_at)
    if created_at is None:
        raise ValueError("saved substitution timestamp is missing")
    return SavedSubstitution(
        id=row.id,
        plan_version_id=row.plan_version_id,
        meal_name=row.meal_name,
        evaluation=_substitution_from_payload(row.payload),
        created_at=created_at,
    )


class SqlAlchemySubstitutionRepository:
    def __init__(self, engine: Engine) -> None:
        self._sessions = sessionmaker(engine, expire_on_commit=False)

    def save_evaluation(
        self,
        plan_version_id: int,
        meal_name: str,
        results: tuple[SubstitutionResult, ...],
    ) -> tuple[SavedSubstitution, ...]:
        if not results:
            return ()
        now = datetime.now(UTC)
        with self._sessions.begin() as session:
            rows = [
                SavedSubstitutionRow(
                    plan_version_id=plan_version_id,
                    meal_name=meal_name,
                    payload=_substitution_to_payload(result),
                    created_at=now,
                )
                for result in results
            ]
            session.add_all(rows)
            session.flush()
            return tuple(_saved_substitution_to_domain(row) for row in rows)

    def list_recent(self, *, limit: int = 20) -> tuple[SavedSubstitution, ...]:
        if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
            raise ValueError("history limit must be a positive integer")
        with self._sessions() as session:
            rows = session.scalars(
                select(SavedSubstitutionRow)
                .order_by(
                    SavedSubstitutionRow.created_at.desc(),
                    SavedSubstitutionRow.id.desc(),
                )
                .limit(limit)
            )
            return tuple(_saved_substitution_to_domain(row) for row in rows)
