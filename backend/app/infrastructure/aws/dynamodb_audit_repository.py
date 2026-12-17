import boto3
from boto3.dynamodb.conditions import Key

from app.domain.entities.audit import AuditEvent


class DynamoDbAuditRepository:
    def __init__(self, table_name: str, region_name: str | None = None) -> None:
        dynamodb = boto3.resource("dynamodb", region_name=region_name)
        self._table = dynamodb.Table(table_name)

    def append(self, event: AuditEvent) -> AuditEvent:
        self._table.put_item(
            Item={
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
            },
            ConditionExpression="attribute_not_exists(PK)",
        )
        return event

    def list_for_entity(self, entity_id: str) -> list[AuditEvent]:
        events: list[AuditEvent] = []
        query = {
            "KeyConditionExpression": Key("PK").eq(f"ENTITY#{entity_id}"),
            "ConsistentRead": True,
        }
        response = self._table.query(**query)
        events.extend(self._deserialize(item) for item in response.get("Items", []))
        while response.get("LastEvaluatedKey"):
            response = self._table.query(
                **query,
                ExclusiveStartKey=response["LastEvaluatedKey"],
            )
            events.extend(self._deserialize(item) for item in response.get("Items", []))
        return events

    @staticmethod
    def _deserialize(item: dict) -> AuditEvent:
        from datetime import datetime

        return AuditEvent(
            entity_id=item["entity_id"],
            actor_id=item["actor_id"],
            event_type=item["event_type"],
            previous_status=item.get("previous_status"),
            new_status=item.get("new_status"),
            metadata=dict(item.get("metadata", {})),
            event_id=item["event_id"],
            timestamp=datetime.fromisoformat(item["timestamp"]),
        )
