from pydantic import BaseModel

from app.domain.enums import ApplicationRole


class UserProfileResponse(BaseModel):
    user_id: str
    email: str
    display_name: str
    application_role: ApplicationRole
    authorised_venue_ids: list[str]
