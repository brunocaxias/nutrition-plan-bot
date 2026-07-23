def test_personal_data_purge_deletes_database_before_documents() -> None:
    from nutrition_plan_bot.application.personal_data import PersonalDataPurger

    calls: list[str] = []

    class Repository:
        def delete_all(self) -> None:
            calls.append("database")

    class DocumentStore:
        def delete_all(self) -> None:
            calls.append("documents")

    PersonalDataPurger(Repository(), DocumentStore()).execute()

    assert calls == ["database", "documents"]


def test_personal_data_purge_includes_additional_personal_stores() -> None:
    from nutrition_plan_bot.application.personal_data import PersonalDataPurger

    calls: list[str] = []

    class Repository:
        def delete_all(self) -> None:
            calls.append("plans")

    class CustomFoods:
        def delete_personal_data(self) -> None:
            calls.append("custom-foods")

    class Documents:
        def delete_all(self) -> None:
            calls.append("documents")

    PersonalDataPurger(Repository(), Documents(), (CustomFoods(),)).execute()

    assert calls == ["plans", "custom-foods", "documents"]
