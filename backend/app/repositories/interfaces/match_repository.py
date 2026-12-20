from typing import Protocol

from app.domain.entities.match import Match
from app.domain.enums import MatchStatus


class MatchRepository(Protocol):
    def replace_for_report(self, report_id: str, matches: list[Match]) -> list[Match]: ...

    def list_for_report(self, report_id: str) -> list[Match]: ...

    def update_status_for_report(
        self,
        report_id: str,
        match_id: str,
        status: MatchStatus,
    ) -> Match: ...
