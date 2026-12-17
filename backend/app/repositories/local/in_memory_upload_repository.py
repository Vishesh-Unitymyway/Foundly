from copy import deepcopy
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class StoredUpload:
    object_key: str
    owner_user_id: str
    mime_type: str
    size_bytes: int


class InMemoryUploadRepository:
    def __init__(self) -> None:
        self._uploads: dict[str, StoredUpload] = {}

    def save(self, upload: StoredUpload) -> StoredUpload:
        self._uploads[upload.object_key] = deepcopy(upload)
        return deepcopy(upload)

    def get(self, object_key: str) -> StoredUpload | None:
        upload = self._uploads.get(object_key)
        return deepcopy(upload) if upload else None
