# AWS Infrastructure

`template.yaml` defines the development infrastructure as code:

- Cognito User Pool and web app client.
- HTTP API with a Cognito JWT authorizer.
- Lambda FastAPI application.
- DynamoDB users, venues, reports, matches, claims, organization applications,
  organizations, email outbox, and audit tables.
- Private S3 uploads bucket with public access blocked.
- SES-backed organization email verification and review notifications, with a
  durable outbox and scheduled retry worker.
- Least-privilege baseline DynamoDB and S3 permissions.

The `foundly-dev` development stack is deployed.

The latest GitHub `main` commit is
`ec7df42d6e362085f3c982519fc3cf6ad07c4292`. Amplify Job #4 successfully
deployed this commit to `https://main.d1h6x2ar0lufg9.amplifyapp.com`.

The live Lambda `foundly-dev-api` was last modified at
`2026-12-20T15:04:16Z`; the stack was last updated at
`2026-12-20T15:03:16Z`. Both timestamps precede the latest source commit.
The exact Lambda artifact has not yet been matched against that commit.
Therefore, latest backend source parity is **not verified**. Do not infer
that local backend changes are live until the deployed artifact is verified.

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
The deployment example is for a new stack. Do not use a one-shot SAM update
against the existing zero-index `foundly-dev` stack; use the migration helper
below.

## Organization Onboarding Configuration

The current source and template include a separate Organization table, an
organization application table with a pending-review index, a durable email
outbox, private S3 document storage, and SES notifications. The required
operator parameters are intentionally unset:

- `SesFromEmail` — an email identity verified in the target SES region.
- `PlatformAdminVerificationEmail` — the configured review-team recipient.
- `PlatformAdminBootstrapOperatorRoleArn` — exact IAM role authorized to
  bootstrap/recover the initial administrator.
- `PlatformAdminBootstrapOperatorUserSub` — the Cognito `sub` for that trusted
  operator.

Do not substitute an invented or personal administrator address. Configure
all four values through the approved deployment workflow, and bootstrap the
first `PLATFORM_ADMIN` profile through the configured operator before enabling
review. The admin role is not assignable through a public API.
The public email-verification API route is intentionally unauthenticated so
recipients can consume the expiring token; all review, approval, rejection, and
document-preview operations require the server-managed Platform Admin role.
Notification intent is written transactionally with onboarding state. SES
delivery is at-least-once; terminal failures are available to Platform Admins
for inspection and manual retry. A crash after SES accepts an email but before
the outbox records success may cause a duplicate.

### Initial Platform Admin Bootstrap and Recovery

The template's two bootstrap parameters must identify the trusted operator's
IAM role and Cognito `sub`. Run the utility with credentials that assume only
that configured IAM role. The utility checks the stack environment, caller
role, target `sub`, confirmed Cognito account, and verified email; it refuses
to replace an existing administrator and writes the role, one-time marker, and
audit event in one DynamoDB transaction.

Example for the dev stack (replace the target sub with the value configured in
CloudFormation):

```bash
AWS_PROFILE=foundly-bootstrap backend/.venv/bin/python \
  infra/bootstrap_platform_admin.py \
  --stack-name foundly-dev \
  --environment dev \
  --target-sub 'CONFIGURED_OPERATOR_COGNITO_SUB' \
  --approve \
  --region ap-south-1
```

`--recover` restores only the same configured initial user when its
server-managed profile was lost or downgraded and the bootstrap marker still
names that user. It will not replace a different administrator. If the
operator's Cognito account itself is inaccessible, restore that same account
through the approved Cognito recovery process using the trusted IAM role,
then run the recovery command:

```bash
AWS_PROFILE=foundly-bootstrap backend/.venv/bin/python \
  infra/bootstrap_platform_admin.py \
  --stack-name foundly-dev \
  --environment dev \
  --target-sub 'CONFIGURED_OPERATOR_COGNITO_SUB' \
  --approve \
  --recover \
  --region ap-south-1
```

Replacing a permanently lost Cognito identity is not an implicit recovery
operation; it requires a separately reviewed, audited operator procedure.

### Development Demo Organizations

The seed utility refuses any stack whose deployed `EnvironmentName` is not
`dev`, writes one verified demo organization with four physical venues, two
sample Lost & Found reports, and one pending review application, and never
invokes an email provider. The pending application's private PDF fixtures are
prominently marked `DEMO ONLY — NOT VALID`. Reset deletes only records and
objects carrying the fixed seed marker; it does not delete DynamoDB tables,
the S3 bucket, or other AWS resources.

Seed:

```bash
backend/.venv/bin/python backend/scripts/seed_demo_organizations.py \
  --stack-name foundly-dev \
  --environment dev \
  --action seed \
  --region ap-south-1
```

Reset only the demo data:

```bash
backend/.venv/bin/python backend/scripts/seed_demo_organizations.py \
  --stack-name foundly-dev \
  --environment dev \
  --action reset \
  --confirm-reset \
  --region ap-south-1
```

Both operations are scripts only; no seed, reset, bootstrap, or AWS operation
was run while making these changes.

### Organization and Document Operations

Approval creates an Organization and grants its representative the canonical
`ORGANIZATION_ADMIN` role with server-managed organization scope. It does not
create a physical Venue. The authorized organization admin creates and lists
multiple venues through `/api/v1/organizations/{organization_id}/venues`.
Public lost-and-found reporting continues to target active physical venues.

Organization document uploads start with a private `lifecycle=staged` object
tag and are removed after seven days if abandoned. Submission changes the tag
to `submitted` (seven-year retention); approval keeps that retention and
rejection changes it to 90 days. These retention periods require legal/privacy
approval before production.

## Deployed Dev Environment

Region: `ap-south-1`

CloudFormation stack: `foundly-dev`

API: `https://b6v5wkykd9.execute-api.ap-south-1.amazonaws.com`

Amplify: `https://main.d1h6x2ar0lufg9.amplifyapp.com`

Cognito User Pool: `ap-south-1_Ksurv3tPa`

Verified live:

- Cognito JWT authentication.
- DynamoDB report creation/listing/matching.
- Private S3 presign and direct upload.
- Found report, claim, custody, handover, and reuse rejection.
- Amplify public hosting and SPA routes.
- API CORS preflight.

The live stack is a dev sandbox, not production. The local frontend-origin
defaults, server-managed user authorization, Cognito app-client attribute
restrictions, DynamoDB report idempotency/pagination fixes, and match/audit
changes have not been deployed. The live Cognito app client still has
unrestricted `ReadAttributes`/`WriteAttributes` settings.

The available AWS CLI profile was `default` and resolved to the AWS root user.
Do not use it for a broad application deployment. Configure an IAM Identity
Center or other scoped deployment role, review the changeset, and provision
authorized administrator profiles before applying the server-managed role
model. Never share passwords, access keys, or MFA codes.

Claims and handover persistence and their atomic transitions exist in local
source but have not been deployed or verified against live DynamoDB. The
ClaimsTable index migration below must complete before deploying Lambda code
that queries those indexes. Other blockers include missing operational alarms
and retention/backup policy review, lack of authenticated end-to-end testing
after the latest code changes, and Bedrock remaining on deterministic fallback.

The local template uses raw URL parameter values for browser CORS. Its new
primary origin has not been applied to the live API or uploads bucket. The
previous S3 preflight verification does not prove that the new origin is live.

Bedrock remains blocked by AWS account verification and is using the
deterministic fallback in the deployed environment.

## CORS Correction (Not Executed)

Prepare and review the isolated CORS change set:

```bash
backend/.venv/bin/python infra/claims_gsi_migrate.py prepare-cors-correction
aws cloudformation describe-change-set --stack-name foundly-dev \
  --change-set-name '<CORS_CHANGE_SET_ARN>' --region ap-south-1 \
  --query 'Changes[].ResourceChange.{Action:Action,LogicalId:LogicalResourceId,Type:ResourceType,Replacement:Replacement,Details:Details}' \
  --output json
```

The helper starts with the latest `Original` template and also retrieves the
stack's `Processed` template. It supplies raw `WebOrigin` and
`AdditionalWebOrigin` values, adds the latter as a `String` parameter if absent,
and changes only the API `CorsConfiguration.AllowOrigins` and Lambda
`Environment.Variables.CORS_ORIGINS` in the submitted SAM template. The Lambda
value is comma-separated. The four raw origins are
`https://main.d1h6x2ar0lufg9.amplifyapp.com`,
`https://main.d231r4qzom1ynt.amplifyapp.com`,
`https://foundly-github.amplify.app`, and
`https://foundly.amplify.app`. All other parameters are passed with
`UsePreviousValue`.

The only permitted change-set structure is two non-replacing `Modify` entries:
`FoundlyApiFunction` (`AWS::Lambda::Function`), with `Properties.Environment`
details only, and `FoundlyHttpApi` (`AWS::ApiGatewayV2::Api`), with the expected
direct `Properties.Body` change and the dynamic `FoundlyApiFunction.Arn`
dependency. The helper also compares the deployed and proposed processed
templates. It verifies the Lambda's only changed property is
`CORS_ORIGINS`, and that the generated OpenAPI Body differs only in the CORS
`allowOrigins` list. This preserves and checks every other Lambda setting,
environment variable, API route, integration URI, authorizer, and JWT setting.
The candidate also sets both CORS parameter defaults to their raw URL values.
The source SAM API is checked at `CorsConfiguration.AllowOrigins`; in the
Processed API, the helper expects `Properties` to contain only `Body` and
checks the root-level `Body["x-amazon-apigateway-cors"]["allowOrigins"]`.
Lambda `CORS_ORIGINS` is checked by resolving its processed `Fn::Join` against
the exact proposed WebOrigin parameter values.
The API source uses a literal four-origin list: SAM's HttpApi transformer
misplaces an intrinsic `AllowOrigins` value in the generated OpenAPI extension,
omitting the required `allowOrigins` member.
All other resources and API CORS settings must be identical. Unexpected or
duplicate resource entries, details, or processed-template differences reject
the change set; unverified change sets are deleted where possible. The CORS
preparation command never executes a change set.

Review the change set with the `describe-change-set` command above. Approve and
execute it only as a separate, reviewed stack update. This changes Lambda
configuration but does not deploy new Lambda application code.

## ClaimsTable ARN Dependency Detachment (Not Executed)

Before any GSI update, prepare and separately review the dependency-detachment
change set:

```bash
backend/.venv/bin/python infra/claims_gsi_migrate.py prepare-dependency-detachment
aws cloudformation describe-change-set --stack-name foundly-dev \
  --change-set-name '<DETACHMENT_CHANGE_SET_ARN>' --region ap-south-1 \
  --query 'Changes[].ResourceChange.{Action:Action,LogicalId:LogicalResourceId,Type:ResourceType,Replacement:Replacement,Details:Details}' \
  --output json
```

The helper starts from the latest `Original` stack template and changes only
the ClaimsTable ARN and index ARN entries in `FoundlyApiFunction`'s IAM
`Policies`. It preserves the statement's actions and the ClaimsTable name,
using `AWS::Partition`, `AWS::Region`, `AWS::AccountId`, `ProjectName`, and
`EnvironmentName` in literal `Fn::Sub` ARN strings. The helper rejects changes
outside the role policy and verifies every change-set resource and its
`Details`. It reports the direct `FoundlyApiFunctionRole` policy update
separately from any expected `FoundlyApiFunction.Role` and
`FoundlyHttpApi.Body` dependency updates. It rejects Lambda Code or other
Environment changes, table changes, and all unrelated resources. Unverified
change sets are deleted where possible.

Do not approve the detachment update unless the reviewed details match the
reported dependency chain. After a separate approval and completion of that
stack update, wait for the stack to settle:

```bash
aws cloudformation wait stack-update-complete --stack-name foundly-dev \
  --region ap-south-1
```

The GSI helper then verifies that the IAM policy has deterministic ClaimsTable
ARNs. Its existing stage validation still requires the ClaimsTable to be the
only modified resource.

The permitted indirect `Details` are exact:

| Resource | Target | Evaluation | ChangeSource | CausingEntity |
| --- | --- | --- | --- | --- |
| `FoundlyApiFunction` | `Properties.Role`, recreation `Never` | `Dynamic` | `ResourceAttribute` | `FoundlyApiFunctionRole.Arn` |
| `FoundlyHttpApi` | `Properties.Body`, recreation `Never` | `Dynamic` | `ResourceAttribute` | `FoundlyApiFunction.Arn` |

Any other Lambda or API property detail, extra detail, resource, action, or
replacement is rejected and the unverified change set is cleaned up.

## ClaimsTable GSI Migration (Completed)

Per operator confirmation, the deployed `foundly-dev-claims` GSI2, GSI4, and
GSI5 are `ACTIVE`. The template declares exactly these three indexes. Do not
run the historical zero-index migration steps below.

The application queries only three indexes:

| Index | Access pattern |
| --- | --- |
| `GSI2` | Claims by claimant (`list_by_claimant`) |
| `GSI4` | Handover sessions by found report (`list_handover_sessions_for_report`) |
| `GSI5` | Claims by authorized organization (`list_for_venue`) |

These are separate key dimensions on different record types. A single GSI
cannot support all three with the current item layout: each item has only one
partition/sort-key pair per GSI. `GSI1` (claim ID) and `GSI3` (session ID) are
unnecessary because those operations use strongly consistent base-table keys.
The template therefore provisions only `GSI2`, `GSI4`, and `GSI5`.

After completing the dependency-detachment update, use
`claims_gsi_migrate.py` for each GSI stage. On every invocation it fetches the
latest **original submitted** stack template, verifies that the IAM policy no
longer references `ClaimsTable.Arn`, verifies the physical table and live
table schema/index state, checks stage prerequisites, changes only
`ClaimsTable.AttributeDefinitions` and
`ClaimsTable.GlobalSecondaryIndexes`, preserves every stack parameter with
`UsePreviousValue`, creates an `UPDATE` change set, and inspects its template
and resource changes. It returns an ARN only if `ClaimsTable` is the sole
modified resource, exactly one expected GSI was added, and replacement or
deletion is not proposed. Unsafe change sets are deleted. ClaimsTable
preparation commands do not execute change sets. The separate VenuesTable GSI
execution command requires an explicit approval flag.

Run all commands from the repository root. For each stage:

**Stage 1 — add GSI2**

```bash
backend/.venv/bin/python infra/claims_gsi_migrate.py prepare --stage claimant
aws cloudformation describe-change-set --stack-name foundly-dev \
  --change-set-name '<CLAIMANT_CHANGE_SET_ARN>' --region ap-south-1 \
  --query 'Changes[].ResourceChange.{Action:Action,LogicalId:LogicalResourceId,Type:ResourceType,Replacement:Replacement,Details:Details}' \
  --output json
```

After an operator separately approves and executes that change set:

```bash
aws cloudformation wait stack-update-complete --stack-name foundly-dev \
  --region ap-south-1
backend/.venv/bin/python infra/claims_gsi_migrate.py wait-active --stage claimant
```

**Stage 2 — add GSI4**

```bash
backend/.venv/bin/python infra/claims_gsi_migrate.py prepare --stage claimant-and-handover
aws cloudformation describe-change-set --stack-name foundly-dev \
  --change-set-name '<HANDOVER_CHANGE_SET_ARN>' --region ap-south-1 \
  --query 'Changes[].ResourceChange.{Action:Action,LogicalId:LogicalResourceId,Type:ResourceType,Replacement:Replacement,Details:Details}' \
  --output json
```

After separate approval and execution:

```bash
aws cloudformation wait stack-update-complete --stack-name foundly-dev \
  --region ap-south-1
backend/.venv/bin/python infra/claims_gsi_migrate.py wait-active --stage claimant-and-handover
```

**Stage 3 — add GSI5**

```bash
backend/.venv/bin/python infra/claims_gsi_migrate.py prepare --stage complete
aws cloudformation describe-change-set --stack-name foundly-dev \
  --change-set-name '<COMPLETE_CHANGE_SET_ARN>' --region ap-south-1 \
  --query 'Changes[].ResourceChange.{Action:Action,LogicalId:LogicalResourceId,Type:ResourceType,Replacement:Replacement,Details:Details}' \
  --output json
```

After separate approval and execution:

```bash
aws cloudformation wait stack-update-complete --stack-name foundly-dev \
  --region ap-south-1
backend/.venv/bin/python infra/claims_gsi_migrate.py wait-active --stage complete
```

Replace each ARN placeholder with the ARN printed by `prepare`. Never prepare
the next stage before the previous stage has completed and its `wait-active`
command succeeds.

The helper fetches `GetTemplate(TemplateStage="Original")` anew each time, so
the next stage must not be prepared until the previous change set has been
executed and its update completed. If the prior change set is still pending,
the next stage fails its prerequisite check. Run the new Lambda and remaining
infrastructure deployment only after all three indexes report `ACTIVE`.
Create and review the final application/template change set separately. Require
that it contains no GSI add/delete; also review all other table property
changes before execution. Keep the currently deployed Lambda artifact until
then.

After all three `wait-active` checks succeed, prepare the application and
remaining infrastructure update separately:

```bash
sam build --template-file infra/template.yaml
sam deploy --stack-name foundly-dev --region ap-south-1 \
  --template-file infra/template.yaml \
  --capabilities CAPABILITY_IAM CAPABILITY_NAMED_IAM \
  --parameter-overrides \
    EnvironmentName=dev \
    ProjectName=foundly \
    WebOrigin=https://main.d1h6x2ar0lufg9.amplifyapp.com \
    AdditionalWebOrigin=https://main.d231r4qzom1ynt.amplifyapp.com,https://foundly-github.amplify.app,https://foundly.amplify.app \
  --no-execute-changeset
aws cloudformation describe-change-set --stack-name foundly-dev \
  --change-set-name '<APPLICATION_CHANGE_SET_ARN>' --region ap-south-1 \
  --query 'Changes[].ResourceChange.{Action:Action,LogicalId:LogicalResourceId,Type:ResourceType,Replacement:Replacement,Details:Details}' \
  --output json
```

Only proceed through a separately approved deployment after confirming that
the application change set makes no GSI addition or deletion.

CloudFormation permits one GSI create/delete per table update and proceeds
without waiting for backfill. DynamoDB keeps the table available during
backfill, but the new index cannot be queried until `ACTIVE`. Adding these
indexes preserves table items; only items containing the corresponding key
attributes appear in each GSI. On a failed update, inspect CloudFormation and
`DescribeTable` state before retrying. Do not repair the table with an
out-of-band console/`UpdateTable` change, which would create drift.

References: [CloudFormation DynamoDB table updates](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-dynamodb-table.html)
and [DynamoDB online GSI operations](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GSI.OnlineOps.html).

## VenuesTable GSI1 and Final Application Update (Not Executed)

The local application template declares `VenuesTable.GSI1`; the deployed
Original template is the source of truth for the isolated migration. The
`prepare-venues-gsi` command adds only `GSI1PK`, `GSI1SK`, and the GSI1
definition to that Original template. It verifies the live table matches the
Original schema, submits all current parameters with `UsePreviousValue`, and
waits until `Status=CREATE_COMPLETE` or `FAILED`. Before returning an ARN, it
requires `ExecutionStatus=AVAILABLE`, the expected `venues-gsi1-` name,
`foundly-dev` stack identity and migration description, and exactly one
`Modify` for `VenuesTable`, `Replacement=False`, with Details limited to
`AttributeDefinitions` and `GlobalSecondaryIndexes`. The create request
explicitly uses `ChangeSetType=UPDATE`; the helper does not expect that field in
the `DescribeChangeSet` response. If validation fails, preparation deletes
only the unverified change set it created. Execution precondition failures
preserve the supplied, reviewed change set. Preparation does not execute the
change set.

Use an explicitly approved, least-privilege AWS profile, not the default/root
profile. Run from the repository root:

**Phase 1 — prepare and review the isolated GSI change set**

```bash
AWS_PROFILE='<approved-deploy-profile>' \
  backend/.venv/bin/python infra/claims_gsi_migrate.py prepare-venues-gsi \
  --stack-name foundly-dev --region ap-south-1 \
  --table-name foundly-dev-venues
AWS_PROFILE='<approved-deploy-profile>' aws cloudformation describe-change-set \
  --stack-name foundly-dev --change-set-name '<VENUES_GSI1_CHANGE_SET_ARN>' \
  --region ap-south-1 \
  --query '{ChangeSetName:ChangeSetName,ChangeSetId:ChangeSetId,StackName:StackName,StackId:StackId,Description:Description,Status:Status,ExecutionStatus:ExecutionStatus,StatusReason:StatusReason,Changes:Changes[].ResourceChange.{Action:Action,LogicalId:LogicalResourceId,Type:ResourceType,Replacement:Replacement,Scope:Scope,Details:Details}}' \
  --output json
```

Confirm the only entry is `VenuesTable`, `AWS::DynamoDB::Table`, `Modify`,
`Replacement=False`, with only the two expected GSI properties. Do not approve
an unexpected property, resource, deletion, or replacement.

**Phase 2 — execute only after explicit human approval; wait for GSI1 ACTIVE**

```bash
AWS_PROFILE='<approved-deploy-profile>' \
  backend/.venv/bin/python infra/claims_gsi_migrate.py execute-venues-gsi \
  --stack-name foundly-dev --region ap-south-1 \
  --table-name foundly-dev-venues \
  --change-set-arn '<VENUES_GSI1_CHANGE_SET_ARN>' \
  --approve-venues-gsi1
```

The command revalidates the change set and current table state, requires the
approval flag, executes only that GSI1-only change set, waits for the stack
update, and then polls `DescribeTable` until GSI1 is `ACTIVE`. Do not deploy
the new Lambda while the index is still backfilling.

If an operator executes the reviewed change set separately, the standalone
read-only waiter is also available:

```bash
AWS_PROFILE='<approved-deploy-profile>' \
  backend/.venv/bin/python infra/claims_gsi_migrate.py wait-active \
  --index-name GSI1 --table-name foundly-dev-venues \
  --region ap-south-1
```

Adding a GSI does not delete or rewrite base-table items. However, DynamoDB
only indexes items that contain the GSI key attributes. The new
`DynamoDbVenueRepository` writes `GSI1PK` and `GSI1SK`, but older venue items
may not have them. Before enabling the new list endpoint, verify whether
existing venue items have both attributes; if not, perform and review a
separate idempotent data backfill. The GSI-only helper intentionally does not
rewrite venue items.

**Phase 3 — build and create, but do not execute, the application change set**

```bash
sam build --template-file infra/template.yaml
AWS_PROFILE='<approved-deploy-profile>' sam deploy \
  --stack-name foundly-dev --region ap-south-1 \
  --template-file infra/template.yaml \
  --s3-bucket '<approved-sam-artifact-bucket>' \
  --capabilities CAPABILITY_IAM CAPABILITY_NAMED_IAM \
  --parameter-overrides \
    EnvironmentName=dev \
    ProjectName=foundly \
    WebOrigin=https://main.d1h6x2ar0lufg9.amplifyapp.com \
    AdditionalWebOrigin=https://main.d231r4qzom1ynt.amplifyapp.com,https://foundly-github.amplify.app,https://foundly.amplify.app \
  --no-execute-changeset
AWS_PROFILE='<approved-deploy-profile>' aws cloudformation describe-change-set \
  --stack-name foundly-dev --change-set-name '<APPLICATION_CHANGE_SET_ARN>' \
  --region ap-south-1 \
  --query 'Changes[].ResourceChange.{Action:Action,LogicalId:LogicalResourceId,Type:ResourceType,Replacement:Replacement,Scope:Scope,Details:Details}' \
  --output json
```

The final change set is not prepared by this offline task: it must be created
only after Phase 2 completes, using an approved AWS profile and the resulting
GSI1-active stack. Before any separate execution approval, require no
ClaimsTable or VenuesTable GSI additions/deletions, no resource replacement or
deletion, and review the complete set of Lambda, IAM, API, S3, Cognito, and
ReportsTable changes. In particular, verify `FoundlyApiFunction` contains the
new code and exact environment values; the role grants transactions only on
the required base tables and `Query` on the needed index ARNs; and the API's
JWT authorizer and routes are preserved apart from intended application
wiring.

### Deployment safety findings and remaining risks

- ReportsTable `expires_at` is written only on `IDEMPOTENCY#...` marker items,
  as numeric epoch seconds with a 24-hour expiry. Permanent report metadata
  has no `expires_at`. Handover expiration values are ISO strings stored in
  ClaimsTable, and presigned-upload expiry is returned in the API response;
  neither is subject to ReportsTable TTL. TTL deletion is asynchronous, so an
  expired idempotency marker can remain longer than 24 hours.
- The S3 upload client sends `Content-Type` on PUT; the bucket CORS rule keeps
  the confirmed wildcard `AllowedHeaders`, all four origins, PUT, ETag, and
  300-second max age. The live bucket CORS state was not queried.
- The local Cognito client keeps SRP and refresh-token flows, reads only
  `email`, `email_verified`, and `name`, and permits writes only to `email`
  and `name`. Application role and venue authorization are read from the
  backend profile, not client-writable Cognito attributes. The local template
  has no callback/logout URLs, OAuth scopes/flows, or external identity
  providers; live app-client settings were not queried and must be checked
  against the final change set.
- Newly registered users default to `MEMBER`. The approved organization
  application provisions its representative as `ORGANIZATION_ADMIN`, and the
  trusted bootstrap utility provisions the first `PLATFORM_ADMIN`. Additional
  staff roles and venue assignments still require a separately controlled
  provisioning process.
- Existing venue items may need the separate GSI-key backfill described
  above. Do not infer index coverage from GSI1 being `ACTIVE`.
- The verified-organization directory requires OrganizationsTable GSI1, and
  the notification and report APIs require the newly declared table/index
  access patterns. Confirm their existence, status, data coverage, and exact
  Lambda IAM resources in the reviewed application change set.
- Legacy reports without `organization_id` are readable but excluded from
  matching; backfill only from authoritative venue-to-organization mappings
  before promising complete historical matching.
- Claim completion writes the found/lost report states transactionally, while
  its audit records, notification delivery, and final match status updates
  occur afterward. Monitor and reconcile those secondary effects until they
  are moved into a transactional outbox.
- No live stack, deployed Processed template, AWS identity, change set, or
  authenticated production end-to-end behavior was verified in this task.
  The repository's earlier operational risks remain: configure and use a
  scoped deployment role, validate frontend Amplify environment values,
  review alarms/backup/retention, and test the complete authenticated flow
  after a separately approved deployment. Bedrock remains on the configured
  fallback unless account access is approved and verified.
