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

- `POST /api/v1/reports` — create a LOST or FOUND report.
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

## User profile

- `GET /api/v1/users/me` — return the server-managed role and authorised venues for the signed-in user.

## Claims

- `POST /api/v1/found-reports/{report_id}/claims` — submit evidence and answers.
- `GET /api/v1/claims/mine` — list the current user's claims.
- `GET /api/v1/claims/{claim_id}` — fetch an owned claim.

## Admin

- `GET /api/v1/admin/claims` — list claims in assigned venues.
- `POST /api/v1/admin/claims/{claim_id}/review` — review a claim.
- `POST /api/v1/admin/found-reports/{report_id}/confirm-custody`
- `POST /api/v1/admin/found-reports/{report_id}/handover-sessions`
- `POST /api/v1/admin/handover-sessions/{session_id}/complete`
- `GET /api/v1/admin/audit/{entity_id}`

Admin actions require the backend role and venue scope, not frontend request data.
