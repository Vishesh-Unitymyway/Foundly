from typing import Protocol

from app.domain.entities.organization import Organization
from app.domain.enums import OrganizationStatus


class OrganizationRepository(Protocol):
    def get_by_id(self, organization_id: str) -> Organization | None: ...

    def list_by_status(
        self,
        status: OrganizationStatus,
        search: str | None,
        limit: int,
        next_token: str | None,
    ) -> tuple[list[Organization], str | None]: ...
