# AWS Infrastructure

`template.yaml` defines the development infrastructure as code:

- Cognito User Pool and web app client.
- HTTP API with a Cognito JWT authorizer.
- Lambda FastAPI application.
- DynamoDB users, venues, reports, matches, claims, and audit tables.
- Private S3 uploads bucket with public access blocked.
- Least-privilege baseline DynamoDB and S3 permissions.

The `foundly-dev` stack is deployed. The current local template and application
source contain changes that have **not** been deployed; do not infer live
behavior from the local files.

Expected AWS resources are billable under the user's account. Deploy only after
region, account, cost, and permission approval.

Before deployment, obtain explicit approval for:

- AWS account and region.
- Cognito, Lambda, API Gateway, DynamoDB, S3, CloudWatch, and IAM costs.
- Cognito email configuration and sign-in policy.
- Amplify Hosting configuration and frontend environment variables.
- Bedrock access, which is not provisioned in this phase.

After installing AWS CLI and SAM CLI and starting Docker:

```bash
sam validate --template-file infra/template.yaml
sam build --template-file infra/template.yaml
sam deploy --guided --template-file infra/template.yaml
```

These commands are examples only. Review a CloudFormation changeset and confirm
the account, region, permissions, and cost before deployment.

## Deployed Dev Environment

Region: `ap-south-1`

CloudFormation stack: `foundly-dev`

API: `https://b6v5wkykd9.execute-api.ap-south-1.amazonaws.com`

Amplify: `https://main.d231r4qzom1ynt.amplifyapp.com`

Cognito User Pool: `ap-south-1_Ksurv3tPa`

Verified live:

- Cognito JWT authentication.
- DynamoDB report creation/listing/matching.
- Private S3 presign and direct upload.
- Found report, claim, custody, handover, and reuse rejection.
- Amplify public hosting and SPA routes.
- API CORS preflight.

The live stack is a dev sandbox, not production. Only the S3 CORS adjustment
described below was applied during the latest troubleshooting. The local
server-managed user authorization, Cognito app-client attribute restrictions,
DynamoDB report idempotency/pagination fixes, and match/audit persistence have
not been deployed. The live Cognito app client still has unrestricted
`ReadAttributes`/`WriteAttributes` settings.

The available AWS CLI profile was `default` and resolved to the AWS root user.
Do not use it for a broad application deployment. Configure an IAM Identity
Center or other scoped deployment role, review the changeset, and provision
authorized administrator profiles before applying the server-managed role
model. Never share passwords, access keys, or MFA codes.

Production blockers include in-memory claims and handover sessions, missing
atomic reservation/completion transactions, missing operational alarms and
retention/backup policy review, lack of authenticated end-to-end testing after
the latest code changes, and Bedrock remaining on deterministic fallback.

The template and live uploads bucket restrict browser photo uploads to the
configured `WebOrigin` and the S3 `PUT` method. The S3 preflight was verified
against the live bucket and returned HTTP 200.

Bedrock remains blocked by AWS account verification and is using the
deterministic fallback in the deployed environment.
