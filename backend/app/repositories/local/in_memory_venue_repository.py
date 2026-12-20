from app.domain.entities.venue import Venue


class InMemoryVenueRepository:
    def __init__(self) -> None:
        self._venues = {
            "campus-main": Venue(
                venue_id="campus-main",
                name="Main Campus",
                organization_type="UNIVERSITY",
                organization_id="demo-parul-university",
            )
        }

    def save(self, venue: Venue) -> Venue:
        self._venues[venue.venue_id] = venue
        return venue

    def create(self, venue: Venue) -> Venue:
        if venue.venue_id in self._venues:
            raise ValueError("Venue already exists")
        self._venues[venue.venue_id] = venue
        return venue

    def get_by_id(self, venue_id: str) -> Venue | None:
        return self._venues.get(venue_id)

    def list_active(
        self,
        search: str | None,
        limit: int,
        next_token: str | None,
    ) -> tuple[list[Venue], str | None]:
        venues = sorted(
            (
                venue
                for venue in self._venues.values()
                if venue.is_active
                and (not search or venue.name.casefold().startswith(search.casefold()))
            ),
            key=lambda venue: (venue.name.casefold(), venue.venue_id),
        )
        offset = int(next_token) if next_token else 0
        page = venues[offset : offset + limit]
        next_offset = offset + len(page)
        return page, str(next_offset) if next_offset < len(venues) else None

    def list_by_organization(self, organization_id: str) -> list[Venue]:
        return sorted(
            (
                venue
                for venue in self._venues.values()
                if venue.is_active and venue.organization_id == organization_id
            ),
            key=lambda venue: (venue.name.casefold(), venue.venue_id),
        )
