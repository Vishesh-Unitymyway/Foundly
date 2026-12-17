from fastapi import APIRouter, Body, Depends, Header

from app.api.v1.container import get_s3_upload_repository, get_upload_service
from app.api.v1.dependencies import get_current_user
from app.core.config import get_settings
from app.core.exceptions import FoundlyError
from app.domain.entities.user import User
from app.schemas.upload import PresignUploadRequest, PresignUploadResponse

router = APIRouter(tags=["uploads"])


class UploadModeNotAvailableError(FoundlyError):
    code = "UPLOAD_MODE_NOT_AVAILABLE"
    status_code = 503
    message = "This upload mode is not enabled for the current environment."


@router.post("/uploads/presign", response_model=PresignUploadResponse)
async def presign_upload(
    request: PresignUploadRequest,
    actor: User = Depends(get_current_user),
) -> PresignUploadResponse:
    settings = get_settings()
    if settings.environment != "local":
        object_key, upload_url, expires_at = get_s3_upload_repository().presign(
            actor.user_id,
            request.filename,
            request.mime_type,
        )
        return PresignUploadResponse(
            object_key=object_key,
            upload_url=upload_url,
            expires_at=expires_at,
        )
    if not settings.mock_auth_enabled:
        raise UploadModeNotAvailableError
    return get_upload_service().create_presigned_upload(request, actor)


@router.put("/uploads/local/{object_key:path}")
async def complete_local_upload(
    object_key: str,
    content: bytes = Body(..., media_type="application/octet-stream"),
    content_type: str | None = Header(default=None),
    actor: User = Depends(get_current_user),
) -> dict[str, str]:
    settings = get_settings()
    if not settings.mock_auth_enabled or settings.environment == "production":
        if settings.data_backend == "s3":
            raise UploadModeNotAvailableError
        raise UploadModeNotAvailableError
    if content_type not in {"image/jpeg", "image/png", "image/gif", "image/webp"}:
        raise UploadModeNotAvailableError

    upload = get_upload_service().complete_local_upload(
        object_key,
        actor,
        content_type,
        content,
    )
    return {"object_key": upload.object_key}
