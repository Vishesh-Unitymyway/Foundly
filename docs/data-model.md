# Foundly Phase 2 Data Model

## Logical DynamoDB Tables

### Users

- Primary key: `PK = USER#<user_id>`, `SK = PROFILE`
- Attributes: email, display name, application role, authorised venue IDs,
  created timestamp, and updated timestamp.
- Access pattern: fetch a user by Cognito subject.

### Venues

- Primary key: `PK = VENUE#<venue_id>`, `SK = PROFILE`
- Access pattern: fetch one venue or list active venues.

### Reports

- Primary key: `PK = REPORT#<report_id>`, `SK = METADATA`
- Store public and private report attributes separately in the item.
- GSIs:
  - `GSI1`: venue ID partition key and creation timestamp sort key; supports
    reports by venue.
  - `GSI2`: report type plus active status partition key and creation
    timestamp sort key; supports active opposite-type candidate retrieval.
  - `GSI3`: created-by user ID partition key and creation timestamp sort key;
    supports report history.
  - `GSI4`: category partition key and venue ID/creation timestamp sort key;
    supports category-compatible candidate retrieval.

No MVP matching implementation will scan the Reports table.

### Matches

- Stored twice for report lookup: `PK = REPORT#<report_id>`,
  `SK = MATCH#<score>#<match_id>`. One item is indexed under each report.
- Match replacement uses batch writes; match scores and explanations contain
  only public matching data.

### Claims

- The table is declared in the SAM template but the application currently uses
  an in-memory repository for claims and handover sessions.
- No production access pattern, GSI, or transactional reservation implementation
  is currently wired for this table.

### AuditEvents

- Primary key: `PK = ENTITY#<entity_id>`, `SK = EVENT#<timestamp>#<event_id>`
- Application append-only event design.

Reports, user profiles, matches, and audit events have DynamoDB adapters in the
current source. Only reports and user profiles are part of the previously
deployed stack behavior; newer adapter and authorization changes remain
undeployed. Claims/handover persistence and atomic transitions remain required
before production use.
