from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import uuid4

from app.domain.enums import MatchStatus


@dataclass(frozen=True, slots=True)
class Match:
    lost_report_id: str
    found_report_id: str
    score: float
    score_breakdown: dict[str, float]
    matching_reasons: tuple[str, ...]
    conflicting_attributes: tuple[str, ...]
    missing_information: tuple[str, ...]
    matching_method: str
    match_id: str = field(default_factory=lambda: str(uuid4()))
    explanation: str = ""
    match_status: MatchStatus = MatchStatus.SUGGESTED
    status_history: tuple[str, ...] = (MatchStatus.SUGGESTED.value,)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
