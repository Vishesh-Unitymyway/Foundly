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

Latest source commit on GitHub `main`:
`ec7df42d6e362085f3c982519fc3cf6ad07c4292`
(committed 2026-12-20 at 15:35:54 UTC).

**Frontend deployment:** Amplify Job #4 successfully built and deployed this
commit to `https://main.d1h6x2ar0lufg9.amplifyapp.com`.

**Backend deployment:** The live Lambda `foundly-dev-api` was last modified
at `2026-12-20T15:04:16Z`. The `foundly-dev` CloudFormation stack was last
updated at `2026-12-20T15:03:16Z`. These timestamps precede the latest Git
commit. The exact deployed Lambda artifact has not yet been matched against
the latest backend source commit, so backend source parity is **not verified**.

The repository contains DynamoDB-backed reporting, organization-scoped
matching, claims, custody, and handover workflows. Do not assume every latest
backend source change is active on the live API until its deployed artifact
has been verified.

The deployed environment is a development sandbox, not a production service.
Do not store real sensitive or time-critical lost-property information in it.

The API exposes:
- `/health`
- `/api/v1/organizations`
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

- Amplify frontend: `https://main.d1h6x2ar0lufg9.amplifyapp.com`
- API Gateway: `https://b6v5wkykd9.execute-api.ap-south-1.amazonaws.com`
- AWS region: `ap-south-1`
- CloudFormation stack: `foundly-dev`

These are development endpoints, not a production service commitment. Do not
store real sensitive or time-critical lost-property information in the current
deployment.
