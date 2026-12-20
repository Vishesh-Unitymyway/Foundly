from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "FOUNDLY"
    environment: str = "local"
    mock_auth_enabled: bool = False
    cors_origins: str = "http://localhost:5173"
    aws_region: str = "us-east-1"
    local_upload_limit_bytes: int = 10 * 1024 * 1024
    cognito_user_pool_id: str = ""
    cognito_app_client_id: str = ""
    reports_table_name: str = ""
    users_table_name: str = ""
    venues_table_name: str = ""
    organizations_table_name: str = ""
    organization_applications_table_name: str = ""
    email_outbox_table_name: str = ""
    matches_table_name: str = ""
    notifications_table_name: str = ""
    claims_table_name: str = ""
    audit_events_table_name: str = ""
    uploads_bucket_name: str = ""
    ses_from_email: str = ""
    platform_admin_verification_email: str = ""
    frontend_base_url: str = ""
    data_backend: str = "local"
    ai_provider: str = "fallback"
    bedrock_region: str = ""
    bedrock_model_id: str = ""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
