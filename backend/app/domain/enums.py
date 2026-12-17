from enum import StrEnum


class ApplicationRole(StrEnum):
    MEMBER = "MEMBER"
    VENUE_ADMIN = "VENUE_ADMIN"


class ReportType(StrEnum):
    LOST = "LOST"
    FOUND = "FOUND"


class LostReportStatus(StrEnum):
    ACTIVE = "ACTIVE"
    RESOLVED = "RESOLVED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class FoundReportStatus(StrEnum):
    REPORTED = "REPORTED"
    IN_CUSTODY = "IN_CUSTODY"
    RESERVED = "RESERVED"
    RETURNED = "RETURNED"
    UNCLAIMED = "UNCLAIMED"
    CANCELLED = "CANCELLED"


class MatchStatus(StrEnum):
    SUGGESTED = "SUGGESTED"
    DISMISSED = "DISMISSED"
    CLAIMED = "CLAIMED"
    RESOLVED = "RESOLVED"


class ClaimStatus(StrEnum):
    SUBMITTED = "SUBMITTED"
    UNDER_REVIEW = "UNDER_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    WITHDRAWN = "WITHDRAWN"
    DISPUTED = "DISPUTED"
