from copy import deepcopy

from app.domain.entities.match import Match


class InMemoryMatchRepository:
    def __init__(self) -> None:
        self._matches: dict[str, Match] = {}

    def replace_for_report(self, report_id: str, matches: list[Match]) -> list[Match]:
        for key, match in list(self._matches.items()):
            if match.lost_report_id == report_id or match.found_report_id == report_id:
                del self._matches[key]
        for match in matches:
            self._matches[match.match_id] = deepcopy(match)
        return deepcopy(matches)

    def list_for_report(self, report_id: str) -> list[Match]:
        matches = [
            deepcopy(match)
            for match in self._matches.values()
            if match.lost_report_id == report_id or match.found_report_id == report_id
        ]
        return sorted(matches, key=lambda match: match.score, reverse=True)
