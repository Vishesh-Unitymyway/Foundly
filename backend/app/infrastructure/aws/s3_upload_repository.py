from datetime import UTC, datetime, timedelta
from uuid import uuid4

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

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

    def presign_report_image_download(
        self,
        user_id: str,
        object_key: str,
        expires_in: int = 300,
    ) -> tuple[str, datetime]:
        if not object_key.startswith(f"users/{user_id}/reports/") or not 1 <= expires_in <= 300:
            raise UploadOwnershipError
        try:
            self._client.head_object(Bucket=self._bucket_name, Key=object_key)
            url = self._client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self._bucket_name, "Key": object_key},
                ExpiresIn=expires_in,
            )
        except ClientError as error:
            raise UploadValidationError from error
        return url, datetime.now(UTC) + timedelta(seconds=expires_in)

    def presign_organization_document(
        self,
        user_id: str,
        mime_type: str,
        size_bytes: int,
    ) -> tuple[str, str, datetime]:
        extension = {
            "application/pdf": ".pdf",
            "image/jpeg": ".jpg",
            "image/png": ".png",
        }.get(mime_type)
        if extension is None or not 1 <= size_bytes <= 10 * 1024 * 1024:
            raise UploadValidationError

        object_key = f"organization-submissions/{user_id}/{uuid4().hex}{extension}"
        expires_in = 600
        url = self._client.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self._bucket_name,
                "Key": object_key,
                "ContentType": mime_type,
                "ContentLength": size_bytes,
                "Tagging": "lifecycle=staged",
            },
            ExpiresIn=expires_in,
        )
        return object_key, url, datetime.now(UTC) + timedelta(seconds=expires_in)

    def validate_organization_document(self, object_key: str, user_id: str) -> tuple[str, int]:
        if not object_key.startswith(f"organization-submissions/{user_id}/"):
            raise UploadOwnershipError
        try:
            head = self._client.head_object(Bucket=self._bucket_name, Key=object_key)
            size = int(head.get("ContentLength", 0))
            mime_type = head.get("ContentType")
            if size <= 0 or size > 10 * 1024 * 1024:
                raise UploadValidationError
            if mime_type not in {"application/pdf", "image/jpeg", "image/png"}:
                raise UploadValidationError
            response = self._client.get_object(
                Bucket=self._bucket_name,
                Key=object_key,
                Range="bytes=0-15",
            )
            content = response["Body"].read(16)
            response["Body"].close()
        except (BotoCoreError, ClientError) as error:
            raise UploadValidationError from error
        if not self._valid_organization_document_content(mime_type, content):
            raise UploadValidationError
        return mime_type, size

    def set_organization_document_retention(
        self,
        object_keys: list[str],
        state: str,
    ) -> None:
        if state not in {"submitted", "approved", "rejected"}:
            raise ValueError("Unsupported organization document retention state")
        for object_key in object_keys:
            if not object_key.startswith("organization-submissions/"):
                raise UploadOwnershipError
            self._client.put_object_tagging(
                Bucket=self._bucket_name,
                Key=object_key,
                Tagging={"TagSet": [{"Key": "lifecycle", "Value": state}]},
            )

    def presign_organization_document_download(
        self,
        object_key: str,
        expires_in: int = 300,
    ) -> tuple[str, datetime]:
        if not object_key.startswith("organization-submissions/") or not 1 <= expires_in <= 300:
            raise UploadValidationError
        url = self._client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": self._bucket_name,
                "Key": object_key,
                "ResponseContentDisposition": "inline",
            },
            ExpiresIn=expires_in,
        )
        return url, datetime.now(UTC) + timedelta(seconds=expires_in)

    @staticmethod
    def _valid_organization_document_content(mime_type: str, content: bytes) -> bool:
        if mime_type == "application/pdf":
            return content.startswith(b"%PDF-")
        if mime_type == "image/jpeg":
            return content.startswith(b"\xff\xd8\xff")
        if mime_type == "image/png":
            return content.startswith(b"\x89PNG\r\n\x1a\n")
        return False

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
