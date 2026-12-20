from typing import Protocol

from app.domain.entities.venue import Venue


class VenueRepository(Protocol):
    def save(self, venue: Venue) -> Venue: ...

    def create(self, venue: Venue) -> Venue: ...

    def get_by_id(self, venue_id: str) -> Venue | None: ...

    def list_by_organization(self, organization_id: str) -> list[Venue]: ...

    def list_active(
        self,
        search: str | None,
        limit: int,
        next_token: str | None,
    ) -> tuple[list[Venue], str | None]: ...
