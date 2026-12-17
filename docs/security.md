# FOUNDLY Security Review

## Authentication

Production routes derive identity from the API Gateway-verified Cognito JWT.
Application role and venue scope are loaded from the server-managed DynamoDB
user profile; JWT custom attributes and client-supplied role values are not
authorization sources. New users receive the current default `campus-main`
membership as a regular member. Admin access must be provisioned by a trusted
operator in the users table.

## Authorization

The backend verifies:

- Authenticated session presence.
- Report ownership.
- Application role.
- Assigned venue scope.
- Custody and reservation state.

Frontend route guards improve user experience but are not authorization.

## Privacy

Private report attributes and claim answers are excluded from public DTOs,
match responses, public listing responses, and matching explanations.

## Uploads

MIME and image signature validation are enforced. Upload keys are random and
scoped under `users/{user_id}/reports/`. Production S3 buckets must remain
private and public access must stay blocked.

## Handover

Only an approved claim for an in-custody/reserved item can start handover.
Six-digit codes are generated with cryptographic randomness and stored only as
SHA-256 hashes. Expiry, five-attempt limits, one-time use, and reuse prevention
are enforced.

## Known AWS Hardening Tasks

Real AWS deployment still requires:

- Cognito custom attribute policy review.
- DynamoDB transactional reservation implementation.
- CloudWatch alarms and log retention.
- WAF or API Gateway throttling policy review.
- KMS-backed evidence storage if customer policy requires it.
- AWS Bedrock model approval and least-privilege model ARNs.
