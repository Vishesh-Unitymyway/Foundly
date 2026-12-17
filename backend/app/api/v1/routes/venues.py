from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(tags=["venues"])


class VenueResponse(BaseModel):
    venue_id: str
    name: str


@router.get("/venues", response_model=list[VenueResponse])
async def list_venues() -> list[VenueResponse]:
    return [
        VenueResponse(venue_id="campus-main", name="Main Campus"),
    ]
