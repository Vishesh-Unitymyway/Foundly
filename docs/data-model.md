# Foundly Data Model

## Logical DynamoDB Tables

### Users

- Primary key: `PK = USER#<user_id>`, `SK = PROFILE`
- Attributes: email, display name, application role, authorised venue IDs,
  authorised organization IDs, created timestamp, and updated timestamp.
- Access pattern: fetch a user by Cognito subject.

### Venues

- Primary key: `PK = VENUE#<venue_id>`, `SK = PROFILE`
- Public fields: name, organization ID, type, address, website, and public
  Lost & Found instructions.
- Access pattern: fetch one physical venue or query active venues by
  `GSI1PK = ORG_STATUS#ACTIVE` and normalized name sort key. Organization
  administration filters this active-venue index by the stored
  `organization_id`.
- Organization-admin scope is stored as organization IDs in the
  server-managed user profile; linked active venues are resolved through GSI1.
  It is not inferred from a visitor's report selection.

The local adapter contains the existing `campus-main` fixture. DynamoDB mode
reads the `VenuesTable`; it does not fabricate a directory entry when the table
is empty. An organization appears in public venue discovery only after its
verified application is approved and at least one active physical Venue is
created.

### Organizations

- Primary key: `PK = ORGANIZATION#<organization_id>`, `SK = PROFILE`.
- Stores the verified organization and representative details independently
  of physical locations.
- Approval creates this record and adds the organization ID to the
  representative's server-managed scope. Venue creation remains a separate
  operation; one organization can own multiple venues.

### Organization Applications

- Primary key: `PK = APPLICATION#<application_id>`, `SK = APPLICATION`.
- `GSI1PK = STATUS#<status>` and `GSI1SK = <created_at>#<application_id>`
  support the pending Platform Admin review queue.
- Verification tokens are stored as SHA-256 hashes with an explicit expiry;
  successful verification conditionally removes the token and advances the
  application status.
- Supporting-document metadata is stored with the application. Document
  objects use the private S3 `organization-submissions/<user_id>/` prefix.
- Approval is one DynamoDB transaction that marks the application `VERIFIED`,
  creates an Organization, assigns the representative's
  `ORGANIZATION_ADMIN` role and organization scope, appends the audit event,
  and persists the email notification intent.
- Pending applications are separate from Venues and are never returned by
  public organization discovery.

### Email notification outbox

- Primary key: `PK = NOTIFICATION#<notification_id>`, `SK = OUTBOX`.
- GSI1 partitions on `STATUS#PENDING`, `STATUS#SENT`, or `STATUS#FAILED` and
  sorts by the next attempt or final update time.
- Application, verification, approval, and rejection transactions insert the
  notification intent before SES delivery is attempted.
- Transient failures use bounded exponential retry. Permanent failures or
  exhausted attempts become `FAILED`; Platform Admins can inspect and retry
  those records. Terminal records expire after 90 days.
- Delivery is at-least-once: a process crash after SES accepts an email but
  before the outbox records `SENT` can produce a duplicate on retry. Claim
  leases prevent concurrent delivery in normal operation.

### Reports

- Primary key: `PK = REPORT#<report_id>`, `SK = METADATA`
- Store public and private report attributes separately in the item.
- Every new report stores the verified `organization_id` and physical
  `venue_id`, plus `item_name` and an optional `item_date`. The API validates
  that the venue is active and belongs to the verified organization.
- Legacy reports without `organization_id` remain readable but are excluded
  from matching. Backfill existing reports from their authoritative venue
  association before enabling organization-scoped matching in production.
- GSIs:
  - `GSI1`: venue ID partition key and creation timestamp sort key; supports
    reports by venue.
  - `GSI2`: report type plus active status partition key and creation
    timestamp sort key; supports active opposite-type candidate retrieval.
  - `GSI3`: created-by user ID partition key and creation timestamp sort key;
    supports report history.
  - `GSI4`: category partition key and venue ID/creation timestamp sort key;
    supports category-compatible candidate retrieval.

Candidate retrieval gets the active venues for the report's organization and
queries Reports GSI1 by venue and opposite report type. It does not scan the
Reports table or query a platform-wide active-report index.

### Matches

- Stored twice for report lookup: `PK = REPORT#<report_id>`,
  `SK = MATCH#<score>#<match_id>`. One item is indexed under each report.
- Match replacement uses batch writes; match scores and explanations contain
  only public matching data.
- Match pairs have stable IDs and retain status history. Candidates must be
  active and in the same organization; item name/category, description, brand,
  colour, features, location, and optional date contribute evidence. A
  configured Bedrock embedding can add semantic similarity; deterministic
  scoring remains available when Bedrock is disabled or unavailable.
- A match is a ranking suggestion, never an ownership decision. Private clues
  and evidence do not enter match records or user-facing explanations.

### Claims

- Claims use `PK = REPORT#<found_report_id>` and
  `SK = CLAIM#<created_at>#<claim_id>` for consistent report-specific queries.
- A `PK = CLAIM#<claim_id>`, `SK = LOOKUP` locator points to the claim record,
  allowing a strongly consistent claim-ID lookup. Claim creation writes both
  records transactionally.
- `GSI2` lists claims by claimant, `GSI4` lists handover sessions by report,
  and `GSI5` lists claims by organization. Claim-ID and session-ID reads use
  strongly consistent base-table keys, so their proposed `GSI1` and `GSI3`
  indexes were redundant and are not provisioned. Normal workflows use keyed
  queries, not table scans.
- A report-scoped counter is incremented with claim creation and decremented
  when active claims become terminal. The DynamoDB transaction limit requires
  a maximum of 98 active claims per report for atomically rejecting all
  remaining eligible claims during approval.
- Handover sessions use `PK = SESSION#<session_id>`, `SK = METADATA`.
  `GSI4` lists sessions for a report. A report-scoped `HANDOVER_ACTIVE` item
  prevents concurrent active sessions.
- Approval transactionally updates the chosen claim, rejects other eligible
  claims, reserves the report only from `IN_CUSTODY`, and updates the counter.
  Claims link to a lost report owned by the claimant and a persisted same-
  organization match. Handover completion transactionally completes the
  session, returns the found report only from `RESERVED`, resolves the linked
  lost report, and releases its active-session lock.
- DynamoDB mode uses the persistent adapter; the in-memory implementation is
  selected only for local development and tests.
- The `infra/claims_gsi_migrate.py` helper adds these indexes cumulatively from
  the latest original stack template, one per isolated CloudFormation update.

### AuditEvents

- Primary key: `PK = ENTITY#<entity_id>`, `SK = EVENT#<timestamp>#<event_id>`
- Application append-only event design.

### Notifications

- In-app notifications are partitioned by recipient user ID and ordered by
  creation time. Read state is updated only by the authenticated recipient.
- Match and claim events use stable event-derived IDs. Email delivery intents
  are written to the existing durable outbox and retried independently of the
  committed report or claim state.

Reports, user profiles, venues, organizations, matches, claims, handover
sessions, notifications, organization applications, email outbox, and audit
events have DynamoDB adapters in the current source. These source and
infrastructure changes have not been deployed to AWS.
