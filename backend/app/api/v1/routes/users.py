from fastapi import APIRouter, Depends

from app.api.v1.dependencies import get_current_user
from app.domain.entities.user import User
from app.schemas.user import UserProfileResponse

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserProfileResponse)
async def get_my_profile(actor: User = Depends(get_current_user)) -> UserProfileResponse:
    return UserProfileResponse(
        user_id=actor.user_id,
        email=actor.email,
        display_name=actor.display_name,
        application_role=actor.application_role,
        authorised_venue_ids=sorted(actor.authorised_venue_ids),
        authorised_organization_ids=sorted(actor.authorised_organization_ids),
    )
