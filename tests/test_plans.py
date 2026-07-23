from datetime import UTC, datetime
from types import MappingProxyType

import pytest


def _plan_api():
    try:
        from nutrition_plan_bot.domain.plans import (
            PlanSource,
            PlanStatus,
            PlanVersion,
        )
    except ImportError as exc:
        pytest.fail(f"plan domain API is not implemented: {exc}")
    return PlanSource, PlanStatus, PlanVersion


def test_plan_version_represents_an_inactive_draft() -> None:
    PlanSource, PlanStatus, PlanVersion = _plan_api()
    source = PlanSource(
        filename="plan.pdf",
        sha256="a" * 64,
        stored_path="plans/aaaaaaaa.pdf",
        size_bytes=1024,
    )

    plan = PlanVersion(
        id=1,
        version_number=1,
        status=PlanStatus.DRAFT,
        source=source,
        payload={"meals": []},
        created_at=datetime(2026, 7, 16, tzinfo=UTC),
        activated_at=None,
    )

    assert plan.status is PlanStatus.DRAFT
    assert plan.activated_at is None
    assert isinstance(plan.payload, MappingProxyType)


@pytest.mark.parametrize(
    ("status_name", "activated_at", "message"),
    [
        ("draft", datetime(2026, 7, 16, tzinfo=UTC), "draft cannot be activated"),
        ("active", None, "active plan requires activated_at"),
        ("superseded", None, "superseded plan requires activated_at"),
    ],
)
def test_plan_version_rejects_inconsistent_lifecycle_state(
    status_name: str,
    activated_at: datetime | None,
    message: str,
) -> None:
    PlanSource, PlanStatus, PlanVersion = _plan_api()
    source = PlanSource(
        filename="plan.pdf",
        sha256="a" * 64,
        stored_path="plans/aaaaaaaa.pdf",
        size_bytes=1024,
    )

    with pytest.raises(ValueError, match=message):
        PlanVersion(
            id=1,
            version_number=1,
            status=PlanStatus(status_name),
            source=source,
            payload={"meals": []},
            created_at=datetime(2026, 7, 16, tzinfo=UTC),
            activated_at=activated_at,
        )


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("filename", " ", "filename cannot be empty"),
        ("sha256", "not-a-hash", "sha256 must be 64 hexadecimal characters"),
        ("stored_path", " ", "stored_path cannot be empty"),
        ("size_bytes", 0, "size_bytes must be positive"),
    ],
)
def test_plan_source_rejects_invalid_metadata(
    field: str,
    value: object,
    message: str,
) -> None:
    PlanSource, _, _ = _plan_api()
    values = {
        "filename": "plan.pdf",
        "sha256": "a" * 64,
        "stored_path": "plans/aaaaaaaa.pdf",
        "size_bytes": 1024,
    }
    values[field] = value

    with pytest.raises(ValueError, match=message):
        PlanSource(**values)


def test_plan_payload_is_deeply_immutable_json_data() -> None:
    PlanSource, PlanStatus, PlanVersion = _plan_api()
    plan = PlanVersion(
        id=1,
        version_number=1,
        status=PlanStatus.DRAFT,
        source=PlanSource(
            filename="plan.pdf",
            sha256="a" * 64,
            stored_path="plans/aaaaaaaa.pdf",
            size_bytes=1024,
        ),
        payload={"meals": [{"name": "Lunch"}]},
        created_at=datetime(2026, 7, 16, tzinfo=UTC),
        activated_at=None,
    )

    assert isinstance(plan.payload["meals"], tuple)
    assert isinstance(plan.payload["meals"][0], MappingProxyType)
    with pytest.raises(TypeError):
        plan.payload["meals"][0]["name"] = "Dinner"


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("id", 0, "id must be positive"),
        ("version_number", 0, "version_number must be positive"),
        ("created_at", datetime(2026, 7, 16), "created_at must include a timezone"),
    ],
)
def test_plan_version_rejects_invalid_identity_or_timestamp(
    field: str,
    value: object,
    message: str,
) -> None:
    PlanSource, PlanStatus, PlanVersion = _plan_api()
    values = {
        "id": 1,
        "version_number": 1,
        "status": PlanStatus.DRAFT,
        "source": PlanSource(
            filename="plan.pdf",
            sha256="a" * 64,
            stored_path="plans/aaaaaaaa.pdf",
            size_bytes=1024,
        ),
        "payload": {"meals": []},
        "created_at": datetime(2026, 7, 16, tzinfo=UTC),
        "activated_at": None,
    }
    values[field] = value

    with pytest.raises(ValueError, match=message):
        PlanVersion(**values)
