from pydantic import BaseModel, Field

from app.domain.enums import ApplicationRole


class UserProfileResponse(BaseModel):
    user_id: str
    email: str
    display_name: str
    application_role: ApplicationRole
    authorised_venue_ids: list[str]
    authorised_organization_ids: list[str] = Field(default_factory=list)
