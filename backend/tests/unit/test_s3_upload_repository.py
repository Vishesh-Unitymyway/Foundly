from datetime import datetime
from io import BytesIO

import boto3
import pytest
from botocore.stub import Stubber

from app.infrastructure.aws.s3_upload_repository import (
    S3UploadRepository,
    UploadOwnershipError,
    UploadValidationError,
)


def test_s3_presign_returns_user_scoped_random_key(monkeypatch) -> None:
    client = boto3.client(
        "s3",
        region_name="us-east-1",
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
    )
    stubber = Stubber(client)
    stubber.activate()

    monkeypatch.setattr(boto3, "client", lambda *_args, **_kwargs: client)
    repository = S3UploadRepository("foundly-test", "us-east-1")

    object_key, url, expires_at = repository.presign(
        "member-1",
        "wallet.png",
        "image/png",
    )

    assert object_key.startswith("users/member-1/reports/")
    assert object_key.endswith(".png")
    assert url.startswith("https://")
    assert isinstance(expires_at, datetime)


def test_s3_upload_rejects_another_users_object_key() -> None:
    client = boto3.client(
        "s3",
        region_name="us-east-1",
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
    )
    repository = S3UploadRepository.__new__(S3UploadRepository)
    repository._bucket_name = "foundly-test"
    repository._client = client

    try:
        repository.validate_completed_upload(
            "users/member-2/reports/object.png",
            "member-1",
        )
    except UploadOwnershipError:
        return
    raise AssertionError("Expected UploadOwnershipError")


def test_s3_repository_rejects_invalid_mime_signature() -> None:
    assert not S3UploadRepository._valid_image_content("image/png", b"not an image")


def test_organization_document_presign_is_user_scoped_and_limits_file_types() -> None:
    class PresigningClient:
        def generate_presigned_url(self, operation, Params, ExpiresIn):
            assert operation == "put_object"
            assert Params["Bucket"] == "foundly-test"
            assert Params["ContentType"] == "application/pdf"
            assert Params["ContentLength"] == 1024
            assert Params["Tagging"] == "lifecycle=staged"
            assert ExpiresIn == 600
            return "https://private-upload.example/signed"

    repository = S3UploadRepository.__new__(S3UploadRepository)
    repository._bucket_name = "foundly-test"
    repository._client = PresigningClient()

    object_key, url, expires_at = repository.presign_organization_document(
        "representative-1",
        "application/pdf",
        1024,
    )
    assert object_key.startswith("organization-submissions/representative-1/")
    assert object_key.endswith(".pdf")
    assert url.startswith("https://")
    assert isinstance(expires_at, datetime)
    with pytest.raises(UploadValidationError):
        repository.presign_organization_document(
            "representative-1",
            "image/svg+xml",
            1024,
        )
    with pytest.raises(UploadValidationError):
        repository.presign_organization_document(
            "representative-1",
            "application/pdf",
            10 * 1024 * 1024 + 1,
        )


def test_organization_document_retention_tags_are_scoped_and_validated() -> None:
    class TaggingClient:
        def __init__(self):
            self.calls = []

        def put_object_tagging(self, **kwargs):
            self.calls.append(kwargs)

    client = TaggingClient()
    repository = S3UploadRepository.__new__(S3UploadRepository)
    repository._bucket_name = "foundly-test"
    repository._client = client

    repository.set_organization_document_retention(
        ["organization-submissions/user-1/document.pdf"],
        "approved",
    )
    assert client.calls[0]["Tagging"] == {"TagSet": [{"Key": "lifecycle", "Value": "approved"}]}
    with pytest.raises(UploadOwnershipError):
        repository.set_organization_document_retention(["users/user-1/private.png"], "approved")
    with pytest.raises(ValueError):
        repository.set_organization_document_retention(
            ["organization-submissions/user-1/document.pdf"],
            "unknown",
        )


def test_organization_document_validation_checks_owner_size_and_magic_bytes() -> None:
    class ObjectBody(BytesIO):
        def close(self):
            super().close()

    class StorageClient:
        def head_object(self, **_kwargs):
            return {"ContentLength": 1024, "ContentType": "application/pdf"}

        def get_object(self, **_kwargs):
            return {"Body": ObjectBody(b"%PDF-1.7 registration")}

    repository = S3UploadRepository.__new__(S3UploadRepository)
    repository._bucket_name = "foundly-test"
    repository._client = StorageClient()
    result = repository.validate_organization_document(
        "organization-submissions/representative-1/document.pdf",
        "representative-1",
    )
    assert result == ("application/pdf", 1024)
    with pytest.raises(UploadOwnershipError):
        repository.validate_organization_document(
            "organization-submissions/someone-else/document.pdf",
            "representative-1",
        )

    class OversizedClient(StorageClient):
        def head_object(self, **_kwargs):
            return {"ContentLength": 10 * 1024 * 1024 + 1, "ContentType": "application/pdf"}

    repository._client = OversizedClient()
    with pytest.raises(UploadValidationError):
        repository.validate_organization_document(
            "organization-submissions/representative-1/document.pdf",
            "representative-1",
        )

    class InvalidSignatureClient(StorageClient):
        def get_object(self, **_kwargs):
            return {"Body": ObjectBody(b"not a PDF document")}

    repository._client = InvalidSignatureClient()
    with pytest.raises(UploadValidationError):
        repository.validate_organization_document(
            "organization-submissions/representative-1/document.pdf",
            "representative-1",
        )


def test_organization_document_download_is_short_lived_and_scoped() -> None:
    class PresigningClient:
        def generate_presigned_url(self, operation, Params, ExpiresIn):
            assert operation == "get_object"
            assert Params == {
                "Bucket": "foundly-test",
                "Key": "organization-submissions/representative-1/document.pdf",
                "ResponseContentDisposition": "inline",
            }
            assert ExpiresIn == 300
            return "https://private-download.example/signed"

    repository = S3UploadRepository.__new__(S3UploadRepository)
    repository._bucket_name = "foundly-test"
    repository._client = PresigningClient()
    url, expires_at = repository.presign_organization_document_download(
        "organization-submissions/representative-1/document.pdf",
    )
    assert url.startswith("https://")
    assert isinstance(expires_at, datetime)
    with pytest.raises(UploadValidationError):
        repository.presign_organization_document_download(
            "users/representative-1/document.pdf",
        )
