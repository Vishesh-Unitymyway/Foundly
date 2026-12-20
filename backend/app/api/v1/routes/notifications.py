from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.api.v1.container import get_notification_repository
from app.api.v1.dependencies import get_current_user
from app.core.exceptions import NotificationNotFoundError
from app.domain.entities.user import User

router = APIRouter(prefix="/notifications", tags=["notifications"])


class NotificationResponse(BaseModel):
    notification_id: str
    event_type: str
    title: str
    body: str
    resource_path: str
    related_entity_id: str
    created_at: datetime
    read_at: datetime | None


class NotificationPageResponse(BaseModel):
    items: list[NotificationResponse]
    next_token: str | None = None


@router.get("", response_model=NotificationPageResponse)
async def list_notifications(
    limit: int = Query(default=25, ge=1, le=100),
    next_token: str | None = Query(default=None, max_length=2048),
    actor: User = Depends(get_current_user),
) -> NotificationPageResponse:
    items, token = get_notification_repository().list_for_user(
        actor.user_id,
        limit,
        next_token,
    )
    return NotificationPageResponse(
        items=[
            NotificationResponse(
                notification_id=item.notification_id,
                event_type=item.event_type,
                title=item.title,
                body=item.body,
                resource_path=item.resource_path,
                related_entity_id=item.related_entity_id,
                created_at=item.created_at,
                read_at=item.read_at,
            )
            for item in items
        ],
        next_token=token,
    )


@router.post("/{notification_id}/read", response_model=NotificationResponse)
async def mark_notification_read(
    notification_id: str,
    actor: User = Depends(get_current_user),
) -> NotificationResponse:
    item = get_notification_repository().mark_read(actor.user_id, notification_id)
    if item is None:
        raise NotificationNotFoundError
    return NotificationResponse(
        notification_id=item.notification_id,
        event_type=item.event_type,
        title=item.title,
        body=item.body,
        resource_path=item.resource_path,
        related_entity_id=item.related_entity_id,
        created_at=item.created_at,
        read_at=item.read_at,
    )
