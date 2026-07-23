from dataclasses import dataclass

from .ports import PersonalDataStore, PlanDocumentStore, PlanRepository


@dataclass(frozen=True, slots=True)
class PersonalDataPurger:
    repository: PlanRepository
    document_store: PlanDocumentStore
    additional_stores: tuple[PersonalDataStore, ...] = ()

    def execute(self) -> None:
        self.repository.delete_all()
        for store in self.additional_stores:
            store.delete_personal_data()
        self.document_store.delete_all()
