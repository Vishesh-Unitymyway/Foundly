# FOUNDLY Security Review

## Authentication

Production routes derive identity from the API Gateway-verified Cognito JWT.
Application role and organization-admin scope are loaded from the
server-managed DynamoDB user profile; JWT custom attributes and client-supplied
role values are not authorization sources. Ordinary users do not need an
organization membership to submit a report to an active organization.
Organization-admin access must be provisioned by a trusted operator.

## Authorization

The backend verifies:

- Authenticated session presence.
- Report ownership.
- Application role.
- Assigned venue scope.
- Active organization validation for report creation.
- Custody and reservation state.
- `PLATFORM_ADMIN` authorization for organization application review.
- Organization-admin checks against server-managed organization membership;
  managed venue IDs are derived only from venues linked to those organizations.
- Applicant ownership checks for application status and authenticated Cognito
  `email_verified` for submission.
- Report creation checks the verified organization and confirms that the
  selected active physical venue belongs to it.
- Claim submission checks that the claimant owns an active lost report in the
  same organization and that a persisted match links it to the found report.
- Organization dashboard match and claim access is filtered to the
  administrator's server-managed venue scope.

Frontend route guards improve user experience but are not authorization.
Report matching remains scoped to the same organization, and report owners
receive only public-safe counterpart fields.

## Privacy

Private report attributes and claim answers are excluded from public DTOs,
match responses, public listing responses, and matching explanations.
Match scores and semantic embeddings are advisory only; they never authorize
ownership, expose private attributes, or replace a human-reviewed claim and
supervised handover.

## Uploads

MIME and image signature validation are enforced. Upload keys are random and
scoped under `users/{user_id}/reports/`. Production S3 buckets must remain
private and public access must stay blocked.

Organization registration documents use a separate private
`organization-submissions/{user_id}/` prefix. Uploads are limited to PDF, JPEG,
and PNG, capped at 10 MB, and checked by content signature. Only a
Platform-Admin-authorized review action can issue a signed preview URL; it
expires within five minutes. Verification tokens are random, stored only as
SHA-256 hashes, single-use, and expire after one hour. Public organization
discovery reads only approved active Venue records.

Approval uses a DynamoDB transaction to update the application, create an
independent Organization record, assign the representative's canonical
`ORGANIZATION_ADMIN` role and organization scope, write an audit event, and
persist a notification intent. It does not create a physical Venue. Venue
creation is a separate organization-scoped operation and writes an audit event.
The SES sender, Platform Admin notification recipient, and trusted IAM/Cognito
bootstrap operator identities must be supplied through deployment
configuration; no administrator address or operator identity is embedded in
source.

Organization document uploads carry a private `lifecycle=staged` tag and are
deleted after seven days if abandoned. Submission changes the tag to
`submitted`; approval retains evidence for seven years and rejection for 90
days. These lifecycle periods are operational defaults and must be approved
against Foundly's legal and privacy retention obligations before production.
Email outbox entries contain notification payloads and recipient information,
are limited to the onboarding workflow, and expire 90 days after terminal
delivery/failure. SES delivery is at-least-once, not exactly-once.

## Handover

Only an approved claim for an in-custody/reserved item can start handover.
Six-digit codes are generated with cryptographic randomness and stored only as
SHA-256 hashes. Expiry, five-attempt limits, one-time use, and reuse prevention
are enforced.

## Known AWS Hardening Tasks

Real AWS deployment still requires:

- Trusted one-time bootstrap of the configured first Platform Admin profile,
  and verified SES sender/recipient identities before onboarding is enabled.
- Production verification of the organization application transaction,
  private document access, and notification delivery.
- Approval of the document retention durations and any separate retention
  policy for organization application and notification records.
- Cognito custom attribute policy review.
- Deployment of the ClaimsTable indexes and corresponding Lambda permissions,
  followed by live DynamoDB transaction/concurrency verification.
- CloudWatch alarms and log retention.
- WAF or API Gateway throttling policy review.
- KMS-backed evidence storage if customer policy requires it.
- AWS Bedrock model approval and least-privilege model ARNs.
