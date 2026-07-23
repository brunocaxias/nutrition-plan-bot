from dataclasses import replace
from decimal import Decimal, InvalidOperation

from nutrition_plan_bot.domain.chat_context import UserProfile

from .ports import PersonalProfileStore

_PROFILE_FIELDS = {
    "weight_kg",
    "body_fat_pct",
    "height_cm",
    "goal",
    "preferences",
    "avoid",
}
_MEASUREMENT_FIELDS = {"weight_kg", "body_fat_pct", "height_cm"}


class ProfileService:
    def __init__(self, store: PersonalProfileStore) -> None:
        self._store = store

    def get(self) -> UserProfile:
        return self._store.get_profile()

    def update(self, specification: str) -> UserProfile:
        updates = _parse_updates(specification)
        current = self._store.get_profile()
        return self._store.save_profile(replace(current, **updates))


def format_profile(profile: UserProfile) -> str:
    fields = (
        ("Weight", profile.weight_kg, " kg"),
        ("Body fat", profile.body_fat_pct, "%"),
        ("Height", profile.height_cm, " cm"),
        ("Goal", profile.goal, ""),
        ("Preferences", profile.preferences, ""),
        ("Avoid", profile.avoid, ""),
    )
    saved = [f"- {label}: {value}{suffix}" for label, value, suffix in fields if value]
    body = "\n".join(saved) if saved else "No profile data saved yet."
    return (
        f"Your profile:\n{body}\n\n"
        "Update it with /profile key=value; key=value\n"
        "Keys: weight_kg, body_fat_pct, height_cm, goal, preferences, avoid"
    )


def _parse_updates(specification: str) -> dict[str, str | None]:
    parts = [part.strip() for part in specification.split(";") if part.strip()]
    if not parts:
        raise ValueError("use /profile key=value; key=value")
    updates: dict[str, str | None] = {}
    for part in parts:
        key, separator, value = part.partition("=")
        key = key.strip().casefold()
        value = value.strip()
        if not separator or key not in _PROFILE_FIELDS:
            raise ValueError("unknown profile field; use /profile without arguments for valid keys")
        if value.casefold() in {"clear", "remove"}:
            updates[key] = None
            continue
        if not value:
            raise ValueError("profile values cannot be empty")
        if key in _MEASUREMENT_FIELDS:
            try:
                number = Decimal(value)
            except InvalidOperation as exc:
                raise ValueError(f"{key} must be a positive number") from exc
            if number <= 0 or not number.is_finite():
                raise ValueError(f"{key} must be a positive number")
        updates[key] = value
    return updates
