from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class PresignUploadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(min_length=1, max_length=255)
    mime_type: str = Field(pattern=r"^image/(jpeg|png|gif|webp)$")
    size_bytes: int = Field(gt=0, le=10 * 1024 * 1024)


class PresignUploadResponse(BaseModel):
    object_key: str
    upload_url: str
    expires_at: datetime
