# FOUNDLY Architecture

FOUNDLY is a modular serverless monolith for lost-and-found reporting.

## Runtime Components

- React and Vite frontend hosted on AWS Amplify.
- FastAPI application deployed to Lambda through Mangum.
- Amazon API Gateway HTTP API with Cognito JWT authorization.
- Amazon DynamoDB for application data.
- Amazon S3 for private images and evidence.
- Amazon Bedrock and Strands Agents for report understanding and embeddings.

## Dependency Direction

HTTP routes depend on schemas and application services. Application services
depend on repository interfaces and domain rules. DynamoDB and AWS integrations
are infrastructure implementations behind those boundaries.

## Implemented

- React frontend with Cognito sign-in, report creation, and report history.
- FastAPI backend with verified Cognito identity in AWS mode.
- DynamoDB report storage and server-managed user authorization profiles.
- Private S3 uploads and report image ownership checks.
- Candidate retrieval, deterministic matching, and public match explanations.
- Claim review, custody, and handover workflows in local/in-memory mode.
- DynamoDB match and audit adapters in the current source.

## Deployment and Persistence Boundaries

A development stack exists in `ap-south-1`, but the current source changes are
not deployed. In particular, the deployed Cognito client has not received the
local attribute restrictions, and the deployed API/frontend do not include the
latest server-managed authorization or report persistence fixes.

Claims and handover sessions still use in-memory repositories in AWS mode.
Approving a claim and returning an item are not atomic across DynamoDB records.
Consequently, a Lambda restart can lose claim/session state and concurrent staff
actions are not safely coordinated. These workflows must not be used for
production until they have durable repositories and tested transaction
semantics.

Bedrock is configured as a deterministic fallback in the deployed dev stack.
The health endpoint reports application availability, not dependency readiness.
See `docs/data-model.md`, `docs/handover.md`, and `infra/README.md` for the
remaining gaps and exact deployment status.
