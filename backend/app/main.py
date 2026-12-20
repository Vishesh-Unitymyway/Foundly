from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.routes import (
    admin,
    claims,
    health,
    notifications,
    organization_applications,
    reports,
    uploads,
    users,
    venues,
)
from app.core.config import get_settings
from app.core.exceptions import FoundlyError
from app.core.logging import configure_logging

configure_logging()
settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)


@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = str(uuid4())
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


@app.get("/health")
async def root_health() -> dict[str, str]:
    return {"status": "healthy", "environment": settings.environment}


@app.exception_handler(FoundlyError)
async def foundly_exception_handler(request: Request, exc: FoundlyError) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "local")
    status_code = getattr(exc, "status_code", 400)
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "request_id": request_id,
            }
        },
    )


app.include_router(health.router, prefix="/api/v1")
app.include_router(venues.router, prefix="/api/v1")
app.include_router(venues.organization_router, prefix="/api/v1")
app.include_router(uploads.router, prefix="/api/v1")
app.include_router(reports.router, prefix="/api/v1")
app.include_router(notifications.router, prefix="/api/v1")
app.include_router(users.router, prefix="/api/v1")
app.include_router(claims.router, prefix="/api/v1")
app.include_router(admin.router, prefix="/api/v1")
app.include_router(organization_applications.router, prefix="/api/v1")
app.include_router(organization_applications.admin_router, prefix="/api/v1")
