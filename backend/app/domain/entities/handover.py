from dataclasses import dataclass, field
from datetime import datetime
from uuid import uuid4


@dataclass(frozen=True, slots=True)
class HandoverSession:
    found_report_id: str
    claim_id: str
    venue_id: str
    code_hash: str
    expires_at: datetime
    session_id: str = field(default_factory=lambda: str(uuid4()))
    completed: bool = False
    completed_at: datetime | None = None
    completed_by: str | None = None
    attempt_count: int = 0
