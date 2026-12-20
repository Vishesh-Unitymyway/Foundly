from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.api.v1.container import (
    get_audit_repository,
    get_organization_repository,
    get_venue_repository,
)
from app.api.v1.dependencies import get_current_user
from app.domain.entities.audit import AuditEvent
from app.domain.entities.user import User
from app.domain.entities.venue import Venue
from app.domain.enums import ApplicationRole, OrganizationStatus

router = APIRouter(tags=["venues"])
organization_router = APIRouter(prefix="/organizations", tags=["organization-venues"])


class VenueResponse(BaseModel):
    venue_id: str
    name: str
    organization_type: str | None = None
    address: str | None = None
    website: str | None = None
    lost_found_info: str | None = None


class VenueListResponse(BaseModel):
    items: list[VenueResponse]
    next_token: str | None = None


class VenueCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    address: str | None = Field(default=None, max_length=240)
    lost_found_info: str | None = Field(default=None, max_length=2000)


class OrganizationSummary(BaseModel):
    organization_id: str
    name: str
    organization_type: str
    city: str
    state: str
    venues: list[VenueResponse]


class OrganizationDirectoryResponse(BaseModel):
    items: list[OrganizationSummary]
    next_token: str | None = None


def _require_organization_admin(organization_id: str, actor: User) -> None:
    if (
        actor.application_role != ApplicationRole.ORGANIZATION_ADMIN
        or organization_id not in actor.authorised_organization_ids
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Organization administrator access is required.",
        )


@organization_router.get("", response_model=OrganizationDirectoryResponse)
async def list_verified_organizations(
    search: str | None = Query(default=None, min_length=1, max_length=128),
    limit: int = Query(default=20, ge=1, le=100),
    next_token: str | None = Query(default=None, max_length=2048),
) -> OrganizationDirectoryResponse:
    organizations, token = get_organization_repository().list_by_status(
        OrganizationStatus.VERIFIED,
        search,
        limit,
        next_token,
    )
    venues = get_venue_repository()
    return OrganizationDirectoryResponse(
        items=[
            OrganizationSummary(
                organization_id=organization.organization_id,
                name=organization.name,
                organization_type=organization.organization_type,
                city=organization.city,
                state=organization.state,
                venues=[
                    VenueResponse(
                        venue_id=venue.venue_id,
                        name=venue.name,
                        organization_type=venue.organization_type,
                        address=venue.address,
                        website=venue.website,
                        lost_found_info=venue.lost_found_info,
                    )
                    for venue in venues.list_by_organization(organization.organization_id)
                ],
            )
            for organization in organizations
        ],
        next_token=token,
    )


@organization_router.get("/{organization_id}/venues", response_model=list[VenueResponse])
async def list_organization_venues(
    organization_id: str,
) -> list[VenueResponse]:
    organization = get_organization_repository().get_by_id(organization_id)
    if organization is None or organization.status != OrganizationStatus.VERIFIED:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Verified organization was not found.",
        )
    return [
        VenueResponse(
            venue_id=venue.venue_id,
            name=venue.name,
            organization_type=venue.organization_type,
            address=venue.address,
            website=venue.website,
            lost_found_info=venue.lost_found_info,
        )
        for venue in get_venue_repository().list_by_organization(organization_id)
    ]


@organization_router.post(
    "/{organization_id}/venues",
    response_model=VenueResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_organization_venue(
    organization_id: str,
    request: VenueCreateRequest,
    actor: User = Depends(get_current_user),
) -> VenueResponse:
    _require_organization_admin(organization_id, actor)
    organization = get_organization_repository().get_by_id(organization_id)
    if organization is None or organization.status != OrganizationStatus.VERIFIED:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Verified organization was not found.",
        )
    venue = Venue(
        venue_id=str(uuid4()),
        name=request.name.strip(),
        organization_type=organization.organization_type,
        address=request.address.strip() if request.address else None,
        website=organization.website,
        lost_found_info=request.lost_found_info.strip() if request.lost_found_info else None,
        organization_id=organization_id,
    )
    get_venue_repository().create(venue)
    get_audit_repository().append(
        AuditEvent(
            entity_id=venue.venue_id,
            actor_id=actor.user_id,
            event_type="ORGANIZATION_VENUE_CREATED",
            previous_status=None,
            new_status="ACTIVE",
            metadata={"organization_id": organization_id},
        )
    )
    return VenueResponse(
        venue_id=venue.venue_id,
        name=venue.name,
        organization_type=venue.organization_type,
        address=venue.address,
        website=venue.website,
        lost_found_info=venue.lost_found_info,
    )


@router.get("/venues", response_model=VenueListResponse)
async def list_venues(
    search: str | None = Query(default=None, min_length=1, max_length=128),
    limit: int = Query(default=20, ge=1, le=100),
    next_token: str | None = Query(default=None, max_length=2048),
) -> VenueListResponse:
    venues, token = get_venue_repository().list_active(search, limit, next_token)
    return VenueListResponse(
        items=[
            VenueResponse(
                venue_id=venue.venue_id,
                name=venue.name,
                organization_type=venue.organization_type,
                address=venue.address,
                website=venue.website,
                lost_found_info=venue.lost_found_info,
            )
            for venue in venues
        ],
        next_token=token,
    )
