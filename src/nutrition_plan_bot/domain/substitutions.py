from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from .foods import FoodDataSource
from .nutrition import MacroComparison, MacroProfile


@dataclass(frozen=True, slots=True)
class RecipeIngredient:
    food_name: str
    quantity_g: Decimal
    preparation: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.food_name, str) or not self.food_name.strip():
            raise ValueError("food_name cannot be empty")
        if not isinstance(self.quantity_g, Decimal):
            raise TypeError("quantity_g must be a Decimal")
        if not self.quantity_g.is_finite() or self.quantity_g <= 0:
            raise ValueError("quantity_g must be finite and positive")
        if self.preparation is not None and not self.preparation.strip():
            raise ValueError("preparation cannot be empty")


@dataclass(frozen=True, slots=True)
class SubstitutionCandidate:
    name: str
    ingredients: tuple[RecipeIngredient, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("name cannot be empty")
        if not self.ingredients:
            raise ValueError("candidate requires at least one ingredient")


@dataclass(frozen=True, slots=True)
class ResolvedRecipeIngredient:
    food_key: str
    name: str
    quantity_g: Decimal
    preparation: str
    source: FoodDataSource
    source_reference: str
    macros: MacroProfile


@dataclass(frozen=True, slots=True)
class SubstitutionResult:
    candidate: SubstitutionCandidate
    target: MacroProfile
    result: MacroProfile
    comparison: MacroComparison
    ingredients: tuple[ResolvedRecipeIngredient, ...]
    target_source_pages: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if any(
            isinstance(page, bool) or not isinstance(page, int) or page <= 0
            for page in self.target_source_pages
        ):
            raise ValueError("target source pages must be positive integers")


@dataclass(frozen=True, slots=True)
class SavedSubstitution:
    id: int
    plan_version_id: int
    meal_name: str
    evaluation: SubstitutionResult
    created_at: datetime

    def __post_init__(self) -> None:
        if isinstance(self.id, bool) or not isinstance(self.id, int) or self.id <= 0:
            raise ValueError("id must be a positive integer")
        if (
            isinstance(self.plan_version_id, bool)
            or not isinstance(self.plan_version_id, int)
            or self.plan_version_id <= 0
        ):
            raise ValueError("plan_version_id must be a positive integer")
        if not isinstance(self.meal_name, str) or not self.meal_name.strip():
            raise ValueError("meal_name cannot be empty")
        if not isinstance(self.evaluation, SubstitutionResult):
            raise TypeError("evaluation must be a SubstitutionResult")
        if not isinstance(self.created_at, datetime):
            raise TypeError("created_at must be a datetime")
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")
