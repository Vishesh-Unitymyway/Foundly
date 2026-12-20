from datetime import datetime
from typing import Protocol


class OrganizationDocumentStorage(Protocol):
    def presign_organization_document(
        self,
        user_id: str,
        mime_type: str,
        size_bytes: int,
    ) -> tuple[str, str, datetime]: ...

    def validate_organization_document(self, object_key: str, user_id: str) -> tuple[str, int]: ...

    def set_organization_document_retention(
        self,
        object_keys: list[str],
        state: str,
    ) -> None: ...

    def presign_organization_document_download(
        self,
        object_key: str,
        expires_in: int = 300,
    ) -> tuple[str, datetime]: ...
