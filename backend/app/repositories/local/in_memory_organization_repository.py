from app.domain.entities.organization import Organization
from app.domain.enums import OrganizationStatus


class InMemoryOrganizationRepository:
    def __init__(self, organizations: dict[str, Organization]) -> None:
        self._organizations = organizations

    def get_by_id(self, organization_id: str) -> Organization | None:
        return self._organizations.get(organization_id)

    def list_by_status(
        self,
        status: OrganizationStatus,
        search: str | None,
        limit: int,
        next_token: str | None,
    ) -> tuple[list[Organization], str | None]:
        prefix = search.strip().casefold() if search else ""
        organizations = sorted(
            (
                organization
                for organization in self._organizations.values()
                if organization.status == status and organization.name.casefold().startswith(prefix)
            ),
            key=lambda organization: (organization.name.casefold(), organization.organization_id),
        )
        offset = int(next_token) if next_token else 0
        page = organizations[offset : offset + limit]
        next_offset = offset + len(page)
        return page, str(next_offset) if next_offset < len(organizations) else None
