from datetime import datetime

from pydantic import BaseModel

from app.domain.enums import MatchStatus
from app.schemas.report import ReportResponse


class MatchResponse(BaseModel):
    match_id: str
    lost_report_id: str
    found_report_id: str
    score: float
    score_breakdown: dict[str, float]
    explanation: str
    matching_reasons: list[str]
    conflicting_attributes: list[str]
    missing_information: list[str]
    matching_method: str
    label: str
    suggested_next_action: str
    match_status: MatchStatus
    created_at: datetime
    counterpart_report: ReportResponse | None = None


class MatchNotificationResponse(BaseModel):
    match_id: str
    report_id: str
    counterpart_report_id: str
    counterpart_report_type: str
    counterpart_category: str
    score: float
    label: str
    created_at: datetime
