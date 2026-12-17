from app.core.exceptions import InvalidStateTransitionError
from app.domain.enums import FoundReportStatus, LostReportStatus, ReportType

LOST_TRANSITIONS: dict[LostReportStatus, frozenset[LostReportStatus]] = {
    LostReportStatus.ACTIVE: frozenset(
        {
            LostReportStatus.RESOLVED,
            LostReportStatus.EXPIRED,
            LostReportStatus.CANCELLED,
        }
    ),
    LostReportStatus.RESOLVED: frozenset(),
    LostReportStatus.EXPIRED: frozenset(),
    LostReportStatus.CANCELLED: frozenset(),
}

FOUND_TRANSITIONS: dict[FoundReportStatus, frozenset[FoundReportStatus]] = {
    FoundReportStatus.REPORTED: frozenset(
        {FoundReportStatus.IN_CUSTODY, FoundReportStatus.CANCELLED}
    ),
    FoundReportStatus.IN_CUSTODY: frozenset(
        {FoundReportStatus.RESERVED, FoundReportStatus.UNCLAIMED, FoundReportStatus.CANCELLED}
    ),
    FoundReportStatus.RESERVED: frozenset(
        {FoundReportStatus.IN_CUSTODY, FoundReportStatus.RETURNED, FoundReportStatus.CANCELLED}
    ),
    FoundReportStatus.RETURNED: frozenset(),
    FoundReportStatus.UNCLAIMED: frozenset(),
    FoundReportStatus.CANCELLED: frozenset(),
}


def transition_report_status(
    report_type: ReportType,
    current_status: LostReportStatus | FoundReportStatus,
    new_status: LostReportStatus | FoundReportStatus,
) -> LostReportStatus | FoundReportStatus:
    if report_type == ReportType.LOST:
        if not isinstance(current_status, LostReportStatus) or not isinstance(
            new_status, LostReportStatus
        ):
            raise InvalidStateTransitionError(str(current_status), str(new_status))
        allowed = LOST_TRANSITIONS[current_status]
    else:
        if not isinstance(current_status, FoundReportStatus) or not isinstance(
            new_status, FoundReportStatus
        ):
            raise InvalidStateTransitionError(str(current_status), str(new_status))
        allowed = FOUND_TRANSITIONS[current_status]

    if new_status not in allowed:
        raise InvalidStateTransitionError(str(current_status), str(new_status))

    return new_status
