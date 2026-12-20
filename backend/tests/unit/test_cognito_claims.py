from fastapi import Request

from app.api.v1.dependencies import get_current_user
from app.core.config import get_settings
from app.domain.entities.user import User
from app.domain.enums import ApplicationRole


def test_authorisation_comes_from_the_server_profile_not_jwt_attributes(monkeypatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("MOCK_AUTH_ENABLED", "false")
    monkeypatch.setenv("DATA_BACKEND", "dynamodb")
    monkeypatch.setenv("USERS_TABLE_NAME", "users")
    get_settings.cache_clear()

    class UserRepository:
        def get_or_create(self, user_id: str, email: str, display_name: str) -> User:
            return User(
                user_id=user_id,
                email=email,
                display_name=display_name,
                application_role=ApplicationRole.MEMBER,
                authorised_venue_ids=frozenset({"campus-main"}),
            )

    monkeypatch.setattr(
        "app.api.v1.dependencies.get_user_repository",
        lambda: UserRepository(),
    )
    scope = {
        "type": "http",
        "aws.event": {
            "requestContext": {
                "authorizer": {
                    "jwt": {
                        "claims": {
                            "sub": "cognito-user-1",
                            "email": "member@example.com",
                            "email_verified": "true",
                            "name": "Campus Member",
                            "custom:application_role": "MEMBER",
                            "custom:authorised_venue_ids": "campus-main,campus-west",
                        }
                    }
                }
            }
        },
    }
    request = Request(scope)
    user = get_current_user(request)

    assert user.user_id == "cognito-user-1"
    assert user.application_role == ApplicationRole.MEMBER
    assert user.authorised_venue_ids == frozenset({"campus-main"})
    assert user.email_verified

    scope["aws.event"]["requestContext"]["authorizer"]["jwt"]["claims"]["email_verified"] = "false"
    unverified = get_current_user(Request(scope))
    assert not unverified.email_verified
