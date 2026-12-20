from copy import deepcopy
from dataclasses import replace

from app.core.exceptions import MatchConflictError
from app.domain.entities.match import Match
from app.domain.enums import MatchStatus


class InMemoryMatchRepository:
    def __init__(self) -> None:
        self._matches: dict[str, Match] = {}

    def replace_for_report(self, report_id: str, matches: list[Match]) -> list[Match]:
        for match in matches:
            existing = self._matches.get(match.match_id)
            current = (
                replace(
                    match,
                    match_status=existing.match_status,
                    status_history=existing.status_history,
                    created_at=existing.created_at,
                )
                if existing
                else match
            )
            self._matches[match.match_id] = deepcopy(current)
        return deepcopy(matches)

    def list_for_report(self, report_id: str) -> list[Match]:
        matches = [
            deepcopy(match)
            for match in self._matches.values()
            if match.lost_report_id == report_id or match.found_report_id == report_id
        ]
        return sorted(matches, key=lambda match: match.score, reverse=True)

    def update_status_for_report(
        self,
        report_id: str,
        match_id: str,
        status: MatchStatus,
    ) -> Match:
        match = self._matches.get(match_id)
        if match is None or report_id not in {match.lost_report_id, match.found_report_id}:
            raise MatchConflictError
        if match.match_status == status:
            return deepcopy(match)
        updated = replace(
            match,
            match_status=status,
            status_history=(*match.status_history, status.value),
        )
        self._matches[match_id] = deepcopy(updated)
        return deepcopy(updated)
