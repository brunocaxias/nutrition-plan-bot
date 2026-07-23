from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class PlanSourcePage:
    source_sha256: str
    page_number: int
    text: str

    def __post_init__(self) -> None:
        if len(self.source_sha256) != 64:
            raise ValueError("source_sha256 must be a SHA-256 digest")
        if self.page_number <= 0:
            raise ValueError("page_number must be positive")
        if not self.text.strip():
            raise ValueError("source page text cannot be empty")


@dataclass(frozen=True, slots=True)
class UserProfile:
    weight_kg: str | None = None
    body_fat_pct: str | None = None
    height_cm: str | None = None
    goal: str | None = None
    preferences: str | None = None
    avoid: str | None = None
    updated_at: datetime | None = None

    def relevant_fields(self, question: str) -> dict[str, str]:
        normalized = question.casefold()
        fields = {
            "goal": self.goal,
            "preferences": self.preferences,
            "avoid": self.avoid,
        }
        if any(word in normalized for word in ("peso", "weight", "gordura", "body fat")):
            fields.update(
                {
                    "weight_kg": self.weight_kg,
                    "body_fat_pct": self.body_fat_pct,
                    "height_cm": self.height_cm,
                }
            )
        return {name: value for name, value in fields.items() if value is not None}


@dataclass(frozen=True, slots=True)
class ConversationMemory:
    summary: str
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class WebSearchResult:
    title: str
    url: str
    content: str
