import pytest

from app.core.exceptions import InvalidStateTransitionError
from app.domain.enums import FoundReportStatus, LostReportStatus, ReportType
from app.domain.rules.report_state import transition_report_status


def test_lost_report_can_be_cancelled() -> None:
    status = transition_report_status(
        ReportType.LOST,
        LostReportStatus.ACTIVE,
        LostReportStatus.CANCELLED,
    )
    assert status == LostReportStatus.CANCELLED


def test_lost_report_cannot_be_cancelled_after_resolution() -> None:
    with pytest.raises(InvalidStateTransitionError):
        transition_report_status(
            ReportType.LOST,
            LostReportStatus.RESOLVED,
            LostReportStatus.CANCELLED,
        )


def test_found_report_requires_custody_before_reservation() -> None:
    with pytest.raises(InvalidStateTransitionError):
        transition_report_status(
            ReportType.FOUND,
            FoundReportStatus.REPORTED,
            FoundReportStatus.RESERVED,
        )
