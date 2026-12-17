from datetime import UTC, datetime, timedelta
from pathlib import PurePosixPath
from uuid import uuid4

from app.core.config import get_settings
from app.core.exceptions import FoundlyError
from app.domain.entities.user import User
from app.repositories.local.in_memory_upload_repository import (
    InMemoryUploadRepository,
    StoredUpload,
)
from app.schemas.upload import PresignUploadRequest, PresignUploadResponse


class UploadValidationError(FoundlyError):
    code = "UPLOAD_VALIDATION_FAILED"
    status_code = 400
    message = "The supplied upload is invalid."


class UploadOwnershipError(FoundlyError):
    code = "UPLOAD_OWNER_MISMATCH"
    status_code = 403
    message = "The upload object does not belong to this user."


class UploadNotCompleteError(FoundlyError):
    code = "UPLOAD_NOT_COMPLETE"
    status_code = 400
    message = "The image upload is missing or incomplete."


class UploadService:
    def __init__(self, repository: InMemoryUploadRepository) -> None:
        self._repository = repository

    def create_presigned_upload(
        self, request: PresignUploadRequest, actor: User
    ) -> PresignUploadResponse:
        settings = get_settings()
        if not settings.mock_auth_enabled or settings.environment == "production":
            raise UploadValidationError

        extension = {
            "image/jpeg": ".jpg",
            "image/png": ".png",
            "image/gif": ".gif",
            "image/webp": ".webp",
        }[request.mime_type]
        safe_name = PurePosixPath(request.filename).name
        del safe_name
        object_key = f"users/{actor.user_id}/reports/{uuid4().hex}{extension}"
        expires_at = datetime.now(UTC) + timedelta(minutes=10)
        upload_url = f"http://127.0.0.1:8000/api/v1/uploads/local/{object_key}"
        return PresignUploadResponse(
            object_key=object_key,
            upload_url=upload_url,
            expires_at=expires_at,
        )

    def complete_local_upload(
        self,
        object_key: str,
        actor: User,
        mime_type: str,
        content: bytes,
    ) -> StoredUpload:
        if not object_key.startswith(f"users/{actor.user_id}/reports/"):
            raise UploadOwnershipError
        if len(content) > get_settings().local_upload_limit_bytes:
            raise UploadValidationError
        if not self._valid_image_content(mime_type, content):
            raise UploadValidationError

        upload = StoredUpload(
            object_key=object_key,
            owner_user_id=actor.user_id,
            mime_type=mime_type,
            size_bytes=len(content),
        )
        return self._repository.save(upload)

    def require_completed_uploads(self, object_keys: list[str], actor: User) -> None:
        for object_key in object_keys:
            upload = self._repository.get(object_key)
            if upload is None:
                raise UploadNotCompleteError
            if upload.owner_user_id != actor.user_id:
                raise UploadOwnershipError

    @staticmethod
    def _valid_image_content(mime_type: str, content: bytes) -> bool:
        if len(content) < 12:
            return False
        if mime_type == "image/jpeg":
            return content.startswith(b"\xff\xd8\xff")
        if mime_type == "image/png":
            return content.startswith(b"\x89PNG\r\n\x1a\n")
        if mime_type == "image/gif":
            return content.startswith((b"GIF87a", b"GIF89a"))
        if mime_type == "image/webp":
            return content.startswith(b"RIFF") and content[8:12] == b"WEBP"
        return False
