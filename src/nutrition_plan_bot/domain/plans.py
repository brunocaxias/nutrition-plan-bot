from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite
from string import hexdigits
from types import MappingProxyType


class PlanStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    SUPERSEDED = "superseded"


class PlanNotFoundError(LookupError):
    pass


class InvalidPlanTransitionError(ValueError):
    pass


def _freeze_json(value: object) -> object:
    if isinstance(value, Mapping):
        if any(not isinstance(key, str) for key in value):
            raise TypeError("plan payload keys must be strings")
        return MappingProxyType({key: _freeze_json(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_json(item) for item in value)
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if isinstance(value, float) and isfinite(value):
        return value
    raise TypeError("plan payload must contain only finite JSON values")


@dataclass(frozen=True, slots=True)
class PlanSource:
    filename: str
    sha256: str
    stored_path: str
    size_bytes: int

    def __post_init__(self) -> None:
        if not self.filename.strip():
            raise ValueError("filename cannot be empty")
        if len(self.sha256) != 64 or any(character not in hexdigits for character in self.sha256):
            raise ValueError("sha256 must be 64 hexadecimal characters")
        if not self.stored_path.strip():
            raise ValueError("stored_path cannot be empty")
        if self.size_bytes <= 0:
            raise ValueError("size_bytes must be positive")


@dataclass(frozen=True, slots=True)
class PlanVersion:
    id: int
    version_number: int
    status: PlanStatus
    source: PlanSource
    payload: Mapping[str, object]
    created_at: datetime
    activated_at: datetime | None

    def __post_init__(self) -> None:
        if self.id <= 0:
            raise ValueError("id must be positive")
        if self.version_number <= 0:
            raise ValueError("version_number must be positive")
        if self.created_at.utcoffset() is None:
            raise ValueError("created_at must include a timezone")
        if self.activated_at is not None and self.activated_at.utcoffset() is None:
            raise ValueError("activated_at must include a timezone")
        if self.status is PlanStatus.DRAFT and self.activated_at is not None:
            raise ValueError("draft cannot be activated")
        if self.status is not PlanStatus.DRAFT and self.activated_at is None:
            raise ValueError(f"{self.status.value} plan requires activated_at")
        if not isinstance(self.payload, Mapping):
            raise TypeError("plan payload must be a mapping")
        object.__setattr__(self, "payload", _freeze_json(self.payload))
