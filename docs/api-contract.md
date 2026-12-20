# FOUNDLY API Contract

All protected endpoints use verified Cognito JWT context in production. Local
development uses a clearly gated demo session header.

## Structured Errors

```json
{
  "error": {
    "code": "ERROR_CODE",
    "message": "Human-readable description",
    "request_id": "uuid"
  }
}
```

## Reports

- `GET /api/v1/organizations?search=<prefix>&limit=50` — list approved
  organizations and their active physical venues for report selection.
- `GET /api/v1/venues?search=<prefix>&limit=20&next_token=<opaque>` — list
  public-safe active physical venues.
- `POST /api/v1/reports` — create a LOST or FOUND report.
  Requires `organization_id`, `venue_id`, `item_name`, category, and a public
  description. The venue must be active and belong to the verified
  organization; ordinary users do not need organization membership.
- `GET /api/v1/reports/mine?limit=20&offset=0` — list owned reports.
- `GET /api/v1/reports/{report_id}` — fetch an authorized report.
- `GET /api/v1/reports/{report_id}/matches` — list matches and the authorized
  counterpart's public report details.
- `GET /api/v1/reports/matches/mine` — list relevant matches for the current
  user's reports for the notification menu.
- `POST /api/v1/reports/{report_id}/cancel` — cancel an owned report.

Public report DTOs never include private attributes.
Notification matches are possible candidates with a score of at least 45%;
they are suggestions, not proof of ownership.
- `GET /api/v1/notifications` and `POST /api/v1/notifications/{id}/read` —
  list and mark the authenticated user's in-app notifications.

## User profile

- `GET /api/v1/users/me` — return the server-managed role and authorised venues for the signed-in user.

## Organization applications

- `POST /api/v1/organization-applications/documents/presign` — create a private,
  applicant-scoped S3 upload URL. Accepts PDF, JPEG, or PNG files up to 10 MB.
- `POST /api/v1/organization-applications` — submit organization details and
  uploaded document keys. The signed-in Cognito email must be verified and must
  match the official email in the request.
- `GET /api/v1/organization-applications/{application_id}` — fetch the
  authenticated applicant's own application status.
- `POST /api/v1/organization-applications/{application_id}/resend-verification`
  — rotate and resend the single-use email-verification token.
- `POST /api/v1/organization-applications/{application_id}/verify-email` —
  consume the expiring verification token. This endpoint is public so the
  recipient can follow the emailed link.
- `GET /api/v1/platform-admin/organization-applications` — list pending
  applications; requires the server-managed `PLATFORM_ADMIN` role.
- `GET /api/v1/platform-admin/organization-applications/{application_id}` —
  view an application for review.
- `POST /api/v1/platform-admin/organization-applications/{application_id}/documents/{document_id}/preview`
  — issue a private document preview URL valid for at most five minutes.
- `POST /api/v1/platform-admin/organization-applications/{application_id}/approve`
  — atomically verify the organization, assign the canonical
  `ORGANIZATION_ADMIN` role/scope, and audit the decision. Venue creation is a
  separate operation.
- `POST /api/v1/platform-admin/organization-applications/{application_id}/reject`
  — reject with a mandatory explanation and audit the decision.

Pending applications are stored separately and never appear in public venue
discovery. SES delivery outcomes are returned explicitly; failed notification
delivery does not roll back a verified email or completed review decision.

## Claims

- `POST /api/v1/found-reports/{report_id}/claims` — submit evidence and answers.
- `GET /api/v1/claims/mine` — list the current user's claims.
- `GET /api/v1/claims/{claim_id}` — fetch an owned claim.

## Admin

- `GET /api/v1/admin/reports` — list reports for the authenticated administrator's assigned organizations. The organization scope comes from the server-managed user profile; private ownership details remain restricted to claim review.
- `GET /api/v1/admin/matches` — list active same-organization candidate
  matches whose reports are in the administrator's authorized venue scope.
- `GET /api/v1/admin/claims` — list claims in assigned venues.
- `POST /api/v1/admin/claims/{claim_id}/review` — review a claim.
- `POST /api/v1/admin/found-reports/{report_id}/confirm-custody`
- `POST /api/v1/admin/found-reports/{report_id}/handover-sessions`
- `POST /api/v1/admin/handover-sessions/{session_id}/complete`
- `GET /api/v1/admin/audit/{entity_id}`

Admin actions require the backend role and venue scope, not frontend request data.
