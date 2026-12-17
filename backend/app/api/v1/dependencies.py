from fastapi import Header, Request

from app.api.v1.container import get_user_repository
from app.core.config import get_settings
from app.core.exceptions import AuthenticationRequiredError
from app.domain.entities.user import User
from app.domain.enums import ApplicationRole


def get_current_demo_user(
    x_demo_user_id: str | None = Header(default=None),
    x_demo_user_email: str | None = Header(default=None),
    x_demo_user_role: str | None = Header(default=None),
) -> User:
    settings = get_settings()
    if not settings.mock_auth_enabled or settings.environment == "production":
        raise AuthenticationRequiredError

    if not x_demo_user_id or not x_demo_user_email:
        raise AuthenticationRequiredError

    return User(
        user_id=x_demo_user_id,
        email=x_demo_user_email,
        display_name="Demo Member",
        application_role=(
            ApplicationRole.VENUE_ADMIN
            if x_demo_user_role == "VENUE_ADMIN"
            else ApplicationRole.MEMBER
        ),
        authorised_venue_ids=frozenset({"campus-main"}),
    )


def get_current_user(
    request: Request,
    x_demo_user_id: str | None = Header(default=None),
    x_demo_user_email: str | None = Header(default=None),
    x_demo_user_role: str | None = Header(default=None),
) -> User:
    settings = get_settings()
    if settings.environment == "local" and settings.mock_auth_enabled:
        return get_current_demo_user(
            x_demo_user_id,
            x_demo_user_email,
            x_demo_user_role,
        )

    claims = (
        request.scope.get("aws.event", {})
        .get("requestContext", {})
        .get("authorizer", {})
        .get("jwt", {})
        .get("claims", {})
    )
    if not claims:
        raise AuthenticationRequiredError

    user_id = claims.get("sub")
    email = claims.get("email")

    if not user_id or not email:
        raise AuthenticationRequiredError

    display_name = claims.get("name", email)
    if settings.environment == "local":
        return User(
            user_id=user_id,
            email=email,
            display_name=display_name,
            application_role=ApplicationRole.MEMBER,
            authorised_venue_ids=frozenset({"campus-main"}),
        )

    if settings.data_backend != "dynamodb":
        raise RuntimeError("Non-local environments must use DynamoDB authorization")
    return get_user_repository().get_or_create(user_id, email, display_name)
