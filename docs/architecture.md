# FOUNDLY Architecture

FOUNDLY is a modular serverless monolith for lost-and-found reporting.

## Runtime Components

- React and Vite frontend hosted on AWS Amplify.
- FastAPI application deployed to Lambda through Mangum.
- Amazon API Gateway HTTP API with Cognito JWT authorization.
- Amazon DynamoDB for application data.
- Amazon S3 for private images and evidence.
- Amazon SES for organization application verification and review notifications,
  backed by a DynamoDB transactional outbox and scheduled retry worker.
- Amazon Bedrock and Strands Agents for report understanding and embeddings.

## Dependency Direction

HTTP routes depend on schemas and application services. Application services
depend on repository interfaces and domain rules. DynamoDB and AWS integrations
are infrastructure implementations behind those boundaries.

## Implemented

- React frontend with Cognito sign-in, report creation, and report history.
- FastAPI backend with verified Cognito identity in AWS mode.
- DynamoDB report storage and server-managed user authorization profiles.
- Public active-organization discovery from the DynamoDB Venues table.
- Public users can report to an active organization without organization membership.
- Private S3 uploads and report image ownership checks.
- Candidate retrieval, deterministic matching, and public match explanations.
- Organization-scoped Lost & Found reports, stable match pairs, persistent
  user notifications, and optional Bedrock semantic embeddings with a
  deterministic fallback.
- DynamoDB-backed claims and handover sessions with transaction-based claim
  approval, report reservation, and atomic found/lost report completion.
- In-memory claims and handover repositories for local development and tests.
- DynamoDB match and audit adapters in the current source.
- Organization applications stored separately from public Venues, with an
  indexed review queue, single-use email verification, private document uploads,
  and audited Platform Admin decisions.
- Organizations are independent verified domain entities. Organization
  approval creates an Organization and provisions the representative's
  server-managed `ORGANIZATION_ADMIN` role and organization scope; it does not
  create a physical Venue.
- Physical Venues are created separately and linked to an Organization.
  `VenuesTable` GSI1 supports public active-venue discovery; organization
  administration filters that index by its server-managed organization ID.
  Organization admins can manage multiple venues belonging only to their
  authorized organizations.
- Email notification intent is written in the same DynamoDB transaction as
  onboarding state changes. A scheduled worker retries transient SES failures;
  Platform Admins can inspect and retry terminal failures.

## Deployment and Persistence Boundaries

A development stack exists in `ap-south-1`, but the current source changes are
not deployed. In particular, the deployed Cognito client has not received the
local attribute restrictions, and the deployed API/frontend do not include the
latest server-managed authorization or report persistence fixes.

Organization application review and provisioning are implemented in local
source and SAM, but are not deployed or verified against live AWS resources.
Claims/handover persistence and transaction changes are implemented in source
and SAM, but have not been deployed or verified against a live DynamoDB table.
The deployment must apply the ClaimsTable indexes before the Lambda adapter can
use those access patterns.
The current candidate query also depends on the ReportsTable venue GSI1 and
the OrganizationsTable status/name GSI1. Verify the deployed index definitions
and backfill readiness before deploying the matching routes.

New reports require an organization, a venue belonging to that verified
organization, and an item name. Candidate matching queries only active reports
from active venues in the same organization. Legacy reports without an
organization association remain accessible but are intentionally excluded
from matches until backfilled.

Bedrock is configured as a deterministic fallback in the deployed dev stack.
The health endpoint reports application availability, not dependency readiness.
See `docs/data-model.md`, `docs/handover.md`, and `infra/README.md` for the
remaining gaps and exact deployment status.
