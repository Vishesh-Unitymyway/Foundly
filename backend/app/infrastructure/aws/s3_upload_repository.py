from datetime import UTC, datetime, timedelta
from uuid import uuid4

import boto3
from botocore.config import Config

from app.core.exceptions import FoundlyError


class UploadValidationError(FoundlyError):
    code = "UPLOAD_VALIDATION_FAILED"
    status_code = 400
    message = "The supplied upload is invalid."


class UploadOwnershipError(FoundlyError):
    code = "UPLOAD_OWNER_MISMATCH"
    status_code = 403
    message = "The upload object does not belong to this user."


class S3UploadRepository:
    def __init__(self, bucket_name: str, region_name: str | None = None) -> None:
        self._bucket_name = bucket_name
        region = region_name or "ap-south-1"
        self._client = boto3.client(
            "s3",
            region_name=region,
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "virtual"},
            ),
        )

    def presign(self, user_id: str, filename: str, mime_type: str) -> tuple[str, str, datetime]:
        extension = {
            "image/jpeg": ".jpg",
            "image/png": ".png",
            "image/gif": ".gif",
            "image/webp": ".webp",
        }.get(mime_type)
        if extension is None:
            raise UploadValidationError

        object_key = f"users/{user_id}/reports/{uuid4().hex}{extension}"
        expires_in = 600
        url = self._client.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self._bucket_name,
                "Key": object_key,
            },
            ExpiresIn=expires_in,
        )
        return object_key, url, datetime.now(UTC) + timedelta(seconds=expires_in)

    def validate_completed_upload(self, object_key: str, user_id: str) -> None:
        if not object_key.startswith(f"users/{user_id}/reports/"):
            raise UploadOwnershipError
        try:
            head = self._client.head_object(Bucket=self._bucket_name, Key=object_key)
        except Exception as error:
            raise UploadValidationError from error

        size = int(head.get("ContentLength", 0))
        mime_type = head.get("ContentType")
        if size <= 0 or size > 10 * 1024 * 1024:
            raise UploadValidationError
        if mime_type not in {"image/jpeg", "image/png", "image/gif", "image/webp"}:
            raise UploadValidationError

        response = self._client.get_object(Bucket=self._bucket_name, Key=object_key)
        content = response["Body"].read(12)
        if not self._valid_image_content(mime_type, content):
            raise UploadValidationError

    @staticmethod
    def _valid_image_content(mime_type: str, content: bytes) -> bool:
        if mime_type == "image/jpeg":
            return content.startswith(b"\xff\xd8\xff")
        if mime_type == "image/png":
            return content.startswith(b"\x89PNG\r\n\x1a\n")
        if mime_type == "image/gif":
            return content.startswith((b"GIF87a", b"GIF89a"))
        if mime_type == "image/webp":
            return content.startswith(b"RIFF") and content[8:12] == b"WEBP"
        return False
