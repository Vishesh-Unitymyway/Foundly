from typing import Protocol

from app.domain.entities.report import Report


class ReportRepository(Protocol):
    def create(self, report: Report, idempotency_key: str | None = None) -> Report: ...

    def get_by_id(self, report_id: str) -> Report | None: ...

    def list_by_user(self, user_id: str) -> list[Report]: ...

    def list_by_venue(self, venue_id: str) -> list[Report]: ...

    def update(self, report: Report) -> Report: ...

    def list_active_by_venue_and_type(
        self,
        venue_id: str,
        report_type: str,
    ) -> list[Report]: ...
