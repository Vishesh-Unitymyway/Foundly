from copy import deepcopy

from app.domain.entities.report import Report
from app.domain.enums import FoundReportStatus, LostReportStatus, ReportType


class InMemoryReportRepository:
    def __init__(self) -> None:
        self._reports: dict[str, Report] = {}
        self._idempotency_keys: dict[str, str] = {}

    def create(self, report: Report, idempotency_key: str | None = None) -> Report:
        if idempotency_key:
            scoped_key = f"{report.created_by}:{idempotency_key}"
            existing_id = self._idempotency_keys.get(scoped_key)
            if existing_id:
                return deepcopy(self._reports[existing_id])
            self._idempotency_keys[scoped_key] = report.report_id

        self._reports[report.report_id] = deepcopy(report)
        return deepcopy(report)

    def get_by_id(self, report_id: str) -> Report | None:
        report = self._reports.get(report_id)
        return deepcopy(report) if report else None

    def list_by_user(self, user_id: str) -> list[Report]:
        return [
            deepcopy(report) for report in self._reports.values() if report.created_by == user_id
        ]

    def list_by_venue(self, venue_id: str) -> list[Report]:
        return [
            deepcopy(report) for report in self._reports.values() if report.venue_id == venue_id
        ]

    def update(self, report: Report) -> Report:
        if report.report_id not in self._reports:
            raise KeyError(report.report_id)
        self._reports[report.report_id] = deepcopy(report)
        return deepcopy(report)

    def list_active_by_venue_and_type(
        self,
        venue_id: str,
        report_type: str,
    ) -> list[Report]:
        target_type = ReportType(report_type)
        if target_type == ReportType.LOST:
            active_statuses = {LostReportStatus.ACTIVE}
        else:
            active_statuses = {
                FoundReportStatus.REPORTED,
                FoundReportStatus.IN_CUSTODY,
            }

        return [
            deepcopy(report)
            for report in self._reports.values()
            if report.venue_id == venue_id
            and report.report_type == target_type
            and report.status in active_statuses
        ]
