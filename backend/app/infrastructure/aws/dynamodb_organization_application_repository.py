import base64
import json
from datetime import UTC, datetime
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import ClientError

from app.core.exceptions import (
    OrganizationApplicationConflictError,
    OrganizationApplicationNotFoundError,
)
from app.domain.entities.audit import AuditEvent
from app.domain.entities.email_notification import EmailNotification
from app.domain.entities.organization import Organization
from app.domain.entities.organization_application import (
    OrganizationApplication,
    OrganizationDocument,
)
from app.domain.enums import ApplicationRole, OrganizationApplicationStatus, OrganizationStatus


class DynamoDbOrganizationApplicationRepository:
    def __init__(
        self,
        applications_table_name: str,
        organizations_table_name: str,
        users_table_name: str,
        audit_events_table_name: str,
        notifications_table_name: str,
        region_name: str | None = None,
    ) -> None:
        dynamodb = boto3.resource("dynamodb", region_name=region_name)
        self._applications_table = dynamodb.Table(applications_table_name)
        self._applications_table_name = applications_table_name
        self._organizations_table_name = organizations_table_name
        self._users_table_name = users_table_name
        self._audit_events_table_name = audit_events_table_name
        self._notifications_table_name = notifications_table_name
        self._client = boto3.client("dynamodb", region_name=region_name)
        self._serializer = TypeSerializer()

    def create(
        self,
        application: OrganizationApplication,
        notification: EmailNotification | None = None,
    ) -> OrganizationApplication:
        item = self._serialize_item(self._application_item(application))
        event = AuditEvent(
            entity_id=application.application_id,
            actor_id=application.applicant_user_id,
            event_type="ORGANIZATION_APPLICATION_SUBMITTED",
            previous_status=None,
            new_status=application.status.value,
            metadata={"organization_name": application.organization_name},
            timestamp=application.created_at,
        )
        actions = [
            {
                "Put": {
                    "TableName": self._applications_table_name,
                    "Item": item,
                    "ConditionExpression": "attribute_not_exists(PK)",
                }
            },
            {"Put": self._audit_put(event)},
        ]
        if notification is not None:
            actions.append({"Put": self._notification_put(notification)})
        self._transact(actions)
        return application

    def get_by_id(self, application_id: str) -> OrganizationApplication | None:
        response = self._applications_table.get_item(
            Key={"PK": f"APPLICATION#{application_id}", "SK": "APPLICATION"},
            ConsistentRead=True,
        )
        item = response.get("Item")
        return self._deserialize(item) if item else None

    def list_by_status(
        self,
        status: OrganizationApplicationStatus,
        limit: int,
        next_token: str | None,
    ) -> tuple[list[OrganizationApplication], str | None]:
        query: dict[str, Any] = {
            "IndexName": "GSI1",
            "KeyConditionExpression": Key("GSI1PK").eq(f"STATUS#{status.value}"),
            "Limit": limit,
            "ScanIndexForward": False,
        }
        if next_token:
            query["ExclusiveStartKey"] = self._decode_token(next_token)
        response = self._applications_table.query(**query)
        applications = [self._deserialize(item) for item in response.get("Items", [])]
        last_key = response.get("LastEvaluatedKey")
        return applications, self._encode_token(last_key) if last_key else None

    def rotate_verification_token(
        self,
        application_id: str,
        token_hash: str,
        expires_at: int,
        sent_at: int,
        notification: EmailNotification | None = None,
    ) -> OrganizationApplication:
        application = self._require_application(application_id)
        event = AuditEvent(
            entity_id=application_id,
            actor_id=application.applicant_user_id,
            event_type="ORGANIZATION_EMAIL_VERIFICATION_RESENT",
            previous_status=application.status.value,
            new_status=application.status.value,
            timestamp=datetime.fromtimestamp(sent_at, UTC),
        )
        actions = [
            {
                "Update": {
                    "TableName": self._applications_table_name,
                    "Key": self._serialize_item(
                        {"PK": f"APPLICATION#{application_id}", "SK": "APPLICATION"}
                    ),
                    "UpdateExpression": (
                        "SET verification_token_hash = :token_hash, "
                        "verification_token_expires_at = :expires_at, "
                        "verification_last_sent_at = :sent_at, updated_at = :updated_at"
                    ),
                    "ConditionExpression": (
                        "#status = :pending AND "
                        "(attribute_not_exists(verification_last_sent_at) OR "
                        "verification_last_sent_at <= :cooldown_threshold)"
                    ),
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": self._serialize_item(
                        {
                            ":token_hash": token_hash,
                            ":expires_at": expires_at,
                            ":sent_at": sent_at,
                            ":updated_at": datetime.fromtimestamp(sent_at, UTC).isoformat(),
                            ":pending": (
                                OrganizationApplicationStatus.PENDING_EMAIL_VERIFICATION.value
                            ),
                            ":cooldown_threshold": sent_at - 60,
                        }
                    ),
                }
            },
            {"Put": self._audit_put(event)},
        ]
        if notification is not None:
            actions.append({"Put": self._notification_put(notification)})
        self._transact(actions)
        updated = self.get_by_id(application_id)
        if updated is None:
            raise OrganizationApplicationNotFoundError
        return updated

    def verify_email(
        self,
        application_id: str,
        token_hash: str,
        verified_at: str,
        now_epoch: int,
        notification: EmailNotification | None = None,
    ) -> OrganizationApplication:
        application = self._require_application(application_id)
        verified_time = datetime.fromisoformat(verified_at)
        event = AuditEvent(
            entity_id=application_id,
            actor_id=application.applicant_user_id,
            event_type="ORGANIZATION_EMAIL_VERIFIED",
            previous_status=application.status.value,
            new_status=OrganizationApplicationStatus.PENDING_VERIFICATION.value,
            metadata={"verified_email": application.official_email},
            timestamp=verified_time,
        )
        actions = [
            {
                "Update": {
                    "TableName": self._applications_table_name,
                    "Key": self._serialize_item(
                        {"PK": f"APPLICATION#{application_id}", "SK": "APPLICATION"}
                    ),
                    "UpdateExpression": (
                        "SET #status = :next_status, GSI1PK = :status_key, "
                        "verified_email = :email, email_verified_at = :verified_at, "
                        "updated_at = :verified_at REMOVE "
                        "verification_token_hash, verification_token_expires_at"
                    ),
                    "ConditionExpression": (
                        "#status = :pending AND verification_token_hash = :token_hash "
                        "AND verification_token_expires_at > :now"
                    ),
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": self._serialize_item(
                        {
                            ":next_status": (
                                OrganizationApplicationStatus.PENDING_VERIFICATION.value
                            ),
                            ":status_key": "STATUS#PENDING_VERIFICATION",
                            ":email": application.official_email,
                            ":verified_at": verified_at,
                            ":pending": (
                                OrganizationApplicationStatus.PENDING_EMAIL_VERIFICATION.value
                            ),
                            ":token_hash": token_hash,
                            ":now": now_epoch,
                        }
                    ),
                }
            },
            {"Put": self._audit_put(event)},
        ]
        if notification is not None:
            actions.append({"Put": self._notification_put(notification)})
        self._transact(actions)
        updated = self.get_by_id(application_id)
        if updated is None:
            raise OrganizationApplicationNotFoundError
        return updated

    def approve(
        self,
        application_id: str,
        reviewer_id: str,
        reviewed_at: str,
        notification: EmailNotification | None = None,
    ) -> OrganizationApplication:
        application = self._require_application(application_id)
        if application.status != OrganizationApplicationStatus.PENDING_VERIFICATION:
            raise OrganizationApplicationConflictError
        if application.verified_email != application.official_email:
            raise OrganizationApplicationConflictError

        organization_id = application.application_id
        organization = Organization(
            organization_id=organization_id,
            name=application.organization_name,
            organization_type=application.organization_type,
            official_email=application.official_email,
            representative_user_id=application.applicant_user_id,
            representative_name=application.representative_name,
            designation=application.designation,
            contact_phone=application.contact_phone,
            address=application.address,
            city=application.city,
            state=application.state,
            website=application.website,
            description=application.description,
            status=OrganizationStatus.VERIFIED,
            created_at=datetime.fromisoformat(reviewed_at),
            updated_at=datetime.fromisoformat(reviewed_at),
        )
        organization_item: dict[str, Any] = {
            "PK": f"ORGANIZATION#{organization_id}",
            "SK": "PROFILE",
            "organization_id": organization_id,
            "name": organization.name,
            "GSI1PK": f"STATUS#{organization.status.value}",
            "GSI1SK": f"{organization.name.casefold()}#{organization_id}",
            "organization_type": application.organization_type,
            "official_email": organization.official_email,
            "representative_user_id": organization.representative_user_id,
            "representative_name": organization.representative_name,
            "designation": organization.designation,
            "contact_phone": organization.contact_phone,
            "address": organization.address,
            "city": organization.city,
            "state": organization.state,
            "description": organization.description,
            "status": organization.status.value,
            "created_at": reviewed_at,
            "updated_at": reviewed_at,
        }
        if application.website:
            organization_item["website"] = application.website

        event = AuditEvent(
            entity_id=application_id,
            actor_id=reviewer_id,
            event_type="ORGANIZATION_APPLICATION_APPROVED",
            previous_status=application.status.value,
            new_status=OrganizationApplicationStatus.VERIFIED.value,
            metadata={
                "organization_id": organization_id,
                "representative_user_id": application.applicant_user_id,
            },
            timestamp=datetime.fromisoformat(reviewed_at),
        )
        actions = [
            {
                "Update": {
                    "TableName": self._applications_table_name,
                    "Key": self._serialize_item(
                        {"PK": f"APPLICATION#{application_id}", "SK": "APPLICATION"}
                    ),
                    "UpdateExpression": (
                        "SET #status = :verified, GSI1PK = :status_key, "
                        "reviewed_by = :reviewer, reviewed_at = :reviewed_at, "
                        "updated_at = :reviewed_at"
                    ),
                    "ConditionExpression": ("#status = :pending AND verified_email = :email"),
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": self._serialize_item(
                        {
                            ":verified": OrganizationApplicationStatus.VERIFIED.value,
                            ":status_key": "STATUS#VERIFIED",
                            ":reviewer": reviewer_id,
                            ":reviewed_at": reviewed_at,
                            ":pending": (OrganizationApplicationStatus.PENDING_VERIFICATION.value),
                            ":email": application.official_email,
                        }
                    ),
                }
            },
            {
                "Put": {
                    "TableName": self._organizations_table_name,
                    "Item": self._serialize_item(organization_item),
                    "ConditionExpression": "attribute_not_exists(PK)",
                }
            },
            {
                "Update": {
                    "TableName": self._users_table_name,
                    "Key": self._serialize_item(
                        {
                            "PK": f"USER#{application.applicant_user_id}",
                            "SK": "PROFILE",
                        }
                    ),
                    "UpdateExpression": (
                        "SET application_role = :role, "
                        "authorised_organization_ids = list_append("
                        "if_not_exists(authorised_organization_ids, :empty), :org_ids), "
                        "updated_at = :reviewed_at"
                    ),
                    "ConditionExpression": (
                        "attribute_exists(PK) AND "
                        "(application_role = :member OR application_role = :org_admin) AND "
                        "(attribute_not_exists(authorised_organization_ids) OR "
                        "NOT contains(authorised_organization_ids, :organization_id))"
                    ),
                    "ExpressionAttributeValues": self._serialize_item(
                        {
                            ":role": ApplicationRole.ORGANIZATION_ADMIN.value,
                            ":empty": [],
                            ":org_ids": [organization_id],
                            ":reviewed_at": reviewed_at,
                            ":member": ApplicationRole.MEMBER.value,
                            ":org_admin": ApplicationRole.ORGANIZATION_ADMIN.value,
                            ":organization_id": organization_id,
                        }
                    ),
                }
            },
            {"Put": self._audit_put(event)},
        ]
        if notification is not None:
            actions.append({"Put": self._notification_put(notification)})
        self._transact(actions)
        updated = self.get_by_id(application_id)
        if updated is None:
            raise OrganizationApplicationNotFoundError
        return updated

    def reject(
        self,
        application_id: str,
        reviewer_id: str,
        reason: str,
        reviewed_at: str,
        notification: EmailNotification | None = None,
    ) -> OrganizationApplication:
        application = self._require_application(application_id)
        event = AuditEvent(
            entity_id=application_id,
            actor_id=reviewer_id,
            event_type="ORGANIZATION_APPLICATION_REJECTED",
            previous_status=application.status.value,
            new_status=OrganizationApplicationStatus.REJECTED.value,
            metadata={"reason": reason},
            timestamp=datetime.fromisoformat(reviewed_at),
        )
        actions = [
            {
                "Update": {
                    "TableName": self._applications_table_name,
                    "Key": self._serialize_item(
                        {"PK": f"APPLICATION#{application_id}", "SK": "APPLICATION"}
                    ),
                    "UpdateExpression": (
                        "SET #status = :rejected, GSI1PK = :status_key, "
                        "reviewed_by = :reviewer, reviewed_at = :reviewed_at, "
                        "rejection_reason = :reason, updated_at = :reviewed_at"
                    ),
                    "ConditionExpression": ("#status = :pending AND verified_email = :email"),
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": self._serialize_item(
                        {
                            ":rejected": OrganizationApplicationStatus.REJECTED.value,
                            ":status_key": "STATUS#REJECTED",
                            ":reviewer": reviewer_id,
                            ":reviewed_at": reviewed_at,
                            ":reason": reason,
                            ":pending": (OrganizationApplicationStatus.PENDING_VERIFICATION.value),
                            ":email": application.official_email,
                        }
                    ),
                }
            },
            {"Put": self._audit_put(event)},
        ]
        if notification is not None:
            actions.append({"Put": self._notification_put(notification)})
        self._transact(actions)
        updated = self.get_by_id(application_id)
        if updated is None:
            raise OrganizationApplicationNotFoundError
        return updated

    def _require_application(self, application_id: str) -> OrganizationApplication:
        application = self.get_by_id(application_id)
        if application is None:
            raise OrganizationApplicationNotFoundError
        return application

    def _transact(self, actions: list[dict[str, Any]]) -> None:
        try:
            self._client.transact_write_items(TransactItems=actions)
        except ClientError as error:
            code = error.response.get("Error", {}).get("Code")
            reasons = error.response.get("CancellationReasons", [])
            if code == "ConditionalCheckFailedException" or any(
                reason.get("Code") == "ConditionalCheckFailed" for reason in reasons
            ):
                raise OrganizationApplicationConflictError from error
            raise

    def _audit_put(self, event: AuditEvent) -> dict[str, Any]:
        item = {
            "PK": f"ENTITY#{event.entity_id}",
            "SK": f"EVENT#{event.timestamp.isoformat()}#{event.event_id}",
            "event_id": event.event_id,
            "entity_id": event.entity_id,
            "actor_id": event.actor_id,
            "event_type": event.event_type,
            "previous_status": event.previous_status,
            "new_status": event.new_status,
            "metadata": event.metadata,
            "timestamp": event.timestamp.isoformat(),
        }
        return {
            "TableName": self._audit_events_table_name,
            "Item": self._serialize_item(item),
            "ConditionExpression": "attribute_not_exists(PK)",
        }

    def _notification_put(self, notification: EmailNotification) -> dict[str, Any]:
        next_attempt_at = int(notification.created_at.timestamp())
        item = {
            "PK": f"NOTIFICATION#{notification.notification_id}",
            "SK": "OUTBOX",
            "notification_id": notification.notification_id,
            "event_type": notification.event_type,
            "recipient": notification.recipient,
            "subject": notification.subject,
            "text_body": notification.text_body,
            "html_body": notification.html_body,
            "status": "PENDING",
            "GSI1PK": "STATUS#PENDING",
            "GSI1SK": f"{next_attempt_at:010d}#{notification.notification_id}",
            "attempt_count": 0,
            "next_attempt_at": next_attempt_at,
            "created_at": notification.created_at.isoformat(),
            "updated_at": notification.created_at.isoformat(),
        }
        if notification.valid_until_epoch is not None:
            item["valid_until_epoch"] = notification.valid_until_epoch
        return {
            "TableName": self._notifications_table_name,
            "Item": self._serialize_item(item),
            "ConditionExpression": "attribute_not_exists(PK)",
        }

    def _application_item(self, application: OrganizationApplication) -> dict[str, Any]:
        item: dict[str, Any] = {
            "PK": f"APPLICATION#{application.application_id}",
            "SK": "APPLICATION",
            "application_id": application.application_id,
            "applicant_user_id": application.applicant_user_id,
            "organization_name": application.organization_name,
            "organization_type": application.organization_type,
            "official_email": application.official_email,
            "representative_name": application.representative_name,
            "designation": application.designation,
            "contact_phone": application.contact_phone,
            "address": application.address,
            "city": application.city,
            "state": application.state,
            "description": application.description,
            "documents": [
                {
                    "document_id": document.document_id,
                    "object_key": document.object_key,
                    "filename": document.filename,
                    "content_type": document.content_type,
                    "size_bytes": document.size_bytes,
                }
                for document in application.documents
            ],
            "status": application.status.value,
            "GSI1PK": f"STATUS#{application.status.value}",
            "GSI1SK": f"{application.created_at.isoformat()}#{application.application_id}",
            "created_at": application.created_at.isoformat(),
            "updated_at": application.updated_at.isoformat(),
        }
        if application.website:
            item["website"] = application.website
        if application.verified_email:
            item["verified_email"] = application.verified_email
        if application.email_verified_at:
            item["email_verified_at"] = application.email_verified_at.isoformat()
        if application.reviewed_by:
            item["reviewed_by"] = application.reviewed_by
        if application.reviewed_at:
            item["reviewed_at"] = application.reviewed_at.isoformat()
        if application.rejection_reason:
            item["rejection_reason"] = application.rejection_reason
        if application.verification_token_hash:
            item["verification_token_hash"] = application.verification_token_hash
        if application.verification_token_expires_at is not None:
            item["verification_token_expires_at"] = application.verification_token_expires_at
        if application.verification_last_sent_at is not None:
            item["verification_last_sent_at"] = application.verification_last_sent_at
        return item

    def _deserialize(self, item: dict[str, Any]) -> OrganizationApplication:
        documents = tuple(
            OrganizationDocument(
                document_id=str(document["document_id"]),
                object_key=str(document["object_key"]),
                filename=str(document["filename"]),
                content_type=str(document["content_type"]),
                size_bytes=int(document["size_bytes"]),
            )
            for document in item.get("documents", [])
        )
        return OrganizationApplication(
            application_id=str(item["application_id"]),
            applicant_user_id=str(item["applicant_user_id"]),
            organization_name=str(item["organization_name"]),
            organization_type=str(item["organization_type"]),
            official_email=str(item["official_email"]),
            representative_name=str(item["representative_name"]),
            designation=str(item["designation"]),
            contact_phone=str(item["contact_phone"]),
            address=str(item["address"]),
            city=str(item["city"]),
            state=str(item["state"]),
            website=item.get("website"),
            description=str(item["description"]),
            documents=documents,
            status=OrganizationApplicationStatus(str(item["status"])),
            verified_email=item.get("verified_email"),
            email_verified_at=(
                datetime.fromisoformat(str(item["email_verified_at"]))
                if item.get("email_verified_at")
                else None
            ),
            verification_token_hash=item.get("verification_token_hash"),
            verification_token_expires_at=(
                int(item["verification_token_expires_at"])
                if item.get("verification_token_expires_at") is not None
                else None
            ),
            verification_last_sent_at=(
                int(item["verification_last_sent_at"])
                if item.get("verification_last_sent_at") is not None
                else None
            ),
            reviewed_by=item.get("reviewed_by"),
            reviewed_at=(
                datetime.fromisoformat(str(item["reviewed_at"]))
                if item.get("reviewed_at")
                else None
            ),
            rejection_reason=item.get("rejection_reason"),
            created_at=datetime.fromisoformat(str(item["created_at"])),
            updated_at=datetime.fromisoformat(str(item["updated_at"])),
        )

    def _serialize_item(self, item: dict[str, Any]) -> dict[str, dict[str, Any]]:
        return {key: self._serializer.serialize(value) for key, value in item.items()}

    @staticmethod
    def _encode_token(key: dict[str, Any]) -> str:
        encoded = json.dumps(key, separators=(",", ":"), sort_keys=True).encode()
        return base64.urlsafe_b64encode(encoded).decode().rstrip("=")

    @staticmethod
    def _decode_token(token: str) -> dict[str, Any]:
        padding = "=" * (-len(token) % 4)
        decoded = base64.urlsafe_b64decode(token + padding)
        key = json.loads(decoded)
        required = {"PK", "SK", "GSI1PK", "GSI1SK"}
        if not isinstance(key, dict) or not required <= key.keys():
            raise ValueError("Invalid organization application pagination token")
        return key
