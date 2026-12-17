from datetime import datetime

import boto3
from botocore.stub import Stubber

from app.infrastructure.aws.s3_upload_repository import S3UploadRepository, UploadOwnershipError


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
