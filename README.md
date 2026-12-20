# FOUNDLY

FOUNDLY is an AI-assisted lost-and-found network for controlled venues.

## Phase 1 Local Setup

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Frontend: http://localhost:5173

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e ".[dev]"
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Backend health: http://localhost:8000/health

## Development Commands

```bash
cd frontend && npm run lint
cd frontend && npm run build
cd backend && ruff format --check .
cd backend && ruff check .
cd backend && pytest
```

## Environment

Copy `.env.example` to `.env` in the repository or configure matching
environment variables. Mock authentication is not part of Phase 1 and must
never be enabled outside local development.

## Current MVP Status

The source contains local and DynamoDB-backed implementations of reporting,
organization-scoped matching, claims, custody, and handover. The existing dev
stack is deployed, but the latest application changes are not. Treat the live
application as **not production-ready** until the reviewed migrations and
application update are completed.

The deployed dev stack is not automatically updated by local source changes.
The current local authorization, persistence, and validation fixes have not
been deployed. See [infra/README.md](./infra/README.md) for verified deployment
state and the remaining deployment prerequisites.

The local venue directory includes the existing `campus-main` fixture and a
fictional verified Parul demo organization. AWS organization discovery reads
approved organization and active venue records from DynamoDB; onboarding or the
development-only seed utility is required to populate them.

The API exposes:

- `/health`
- `/api/v1/organizations` (verified organization and venue discovery)
- `/api/v1/notifications`
- `/api/v1/reports`
- `/api/v1/reports/mine`
- `/api/v1/reports/{report_id}`
- `/api/v1/reports/{report_id}/matches`
- `/api/v1/admin/matches`
- `/api/v1/found-reports/{report_id}/claims`
- `/api/v1/claims/mine`
- `/api/v1/admin/claims`
- `/api/v1/admin/claims/{claim_id}/review`
- `/api/v1/admin/found-reports/{report_id}/confirm-custody`
- `/api/v1/admin/found-reports/{report_id}/handover-sessions`
- `/api/v1/admin/handover-sessions/{session_id}/complete`

## Live AWS Dev URLs

- Amplify frontend: `https://main.d231r4qzom1ynt.amplifyapp.com`
- API Gateway: `https://b6v5wkykd9.execute-api.ap-south-1.amazonaws.com`
- AWS region: `ap-south-1`
- CloudFormation stack: `foundly-dev`

These are development endpoints, not a production service commitment. Do not
store real sensitive or time-critical lost-property information in the current
deployment.
