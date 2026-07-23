import pytest

from nutrition_plan_bot.domain.plans import PlanSource, PlanStatus


def _repository_api():
    from nutrition_plan_bot.adapters.sqlite import (
        SqlAlchemyPlanRepository,
        create_schema,
        create_sqlite_engine,
    )

    return SqlAlchemyPlanRepository, create_schema, create_sqlite_engine


def _repository():
    SqlAlchemyPlanRepository, create_schema, create_sqlite_engine = _repository_api()
    engine = create_sqlite_engine("sqlite+pysqlite:///:memory:")
    create_schema(engine)
    return SqlAlchemyPlanRepository(engine)


def _source(marker: str) -> PlanSource:
    return PlanSource(
        filename=f"plan-{marker}.pdf",
        sha256=marker * 64,
        stored_path=f"plans/{marker * 8}.pdf",
        size_bytes=1024,
    )


def test_create_draft_is_idempotent_for_the_same_pdf_hash() -> None:
    repository = _repository()

    first = repository.create_draft(_source("a"), {"meals": [{"name": "Lunch"}]})
    duplicate = repository.create_draft(_source("a"), {"meals": [{"name": "Changed"}]})

    assert first.id == duplicate.id
    assert first.status is PlanStatus.DRAFT
    assert duplicate.payload["meals"][0]["name"] == "Lunch"
    assert len(repository.list_versions()) == 1


def test_activation_atomically_supersedes_the_previous_active_plan() -> None:
    repository = _repository()
    first = repository.create_draft(_source("a"), {"meals": []})
    second = repository.create_draft(_source("b"), {"meals": []})

    first_active = repository.activate(first.id)
    second_active = repository.activate(second.id)

    versions = repository.list_versions()
    assert first_active.status is PlanStatus.ACTIVE
    assert second_active.status is PlanStatus.ACTIVE
    assert versions[0].status is PlanStatus.SUPERSEDED
    assert versions[1].status is PlanStatus.ACTIVE
    assert versions[0].activated_at is not None
    assert repository.get_active().id == second.id


def test_repository_rejects_reactivation_without_changing_the_active_plan() -> None:
    from nutrition_plan_bot.domain.plans import InvalidPlanTransitionError

    repository = _repository()
    draft = repository.create_draft(_source("a"), {"meals": []})
    repository.activate(draft.id)

    with pytest.raises(InvalidPlanTransitionError, match="only draft plans"):
        repository.activate(draft.id)

    assert repository.get_active().id == draft.id


def test_repository_retrieval_and_delete_all() -> None:
    repository = _repository()
    draft = repository.create_draft(_source("a"), {"meals": []})

    assert repository.get(draft.id) == draft
    assert repository.get_by_pdf_hash(draft.source.sha256) == draft

    repository.delete_all()

    assert repository.list_versions() == ()
    assert repository.get_active() is None


def test_repository_replaces_only_draft_payloads() -> None:
    from nutrition_plan_bot.domain.plans import InvalidPlanTransitionError

    repository = _repository()
    draft = repository.create_draft(_source("a"), {"title": "Old"})

    corrected = repository.replace_draft_payload(draft.id, {"title": "Corrected"})
    repository.activate(draft.id)

    assert corrected.payload == {"title": "Corrected"}
    with pytest.raises(InvalidPlanTransitionError, match="only draft plans"):
        repository.replace_draft_payload(draft.id, {"title": "Too late"})


def test_sqlite_repository_implements_the_application_port() -> None:
    from nutrition_plan_bot.application.ports import PlanRepository

    assert isinstance(_repository(), PlanRepository)


def test_repository_survives_engine_restart(tmp_path) -> None:
    SqlAlchemyPlanRepository, create_schema, create_sqlite_engine = _repository_api()
    database_url = f"sqlite+pysqlite:///{tmp_path / 'plans.db'}"
    first_engine = create_sqlite_engine(database_url)
    create_schema(first_engine)
    first_repository = SqlAlchemyPlanRepository(first_engine)
    draft = first_repository.create_draft(_source("a"), {"meals": []})
    first_repository.activate(draft.id)
    first_engine.dispose()

    second_engine = create_sqlite_engine(database_url)
    second_repository = SqlAlchemyPlanRepository(second_engine)

    assert second_repository.get_active().source.sha256 == "a" * 64
    second_engine.dispose()


def test_activation_rejects_unknown_plan_id() -> None:
    from nutrition_plan_bot.domain.plans import PlanNotFoundError

    with pytest.raises(PlanNotFoundError, match="was not found"):
        _repository().activate(999)
