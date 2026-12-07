"""Application settings, read from environment variables (prefix ``AR_``) and an optional ``.env`` file.

Settings are validated at startup: a missing or invalid value stops the process with a clear error.
Production refuses insecure values (short or placeholder secrets, wildcard CORS, API docs enabled).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["development", "test", "staging", "production"]

_PLACEHOLDER_MARKERS = ("change-me", "changeme", "example", "secret", "password")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AR_", env_file=".env", extra="ignore", frozen=True)

    env: Environment = "development"
    service_name: str = "autoresearch"
    version: str = "0.1.0"
    git_sha: str = "unknown"  # baked into images at build time

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_json: bool = True

    # PostgreSQL. The app role has DML rights only; migrations use the owner role.
    database_url: SecretStr = Field(description="postgresql+psycopg://app_user:...@host:port/autoresearch")
    migration_database_url: SecretStr | None = Field(default=None, description="Owner role, used by Alembic only")
    db_pool_size: int = Field(default=5, ge=1, le=50)

    redis_url: SecretStr = Field(description="redis://:password@host:port/0")

    # S3-compatible object storage (SeaweedFS locally, AWS S3 in the cloud)
    s3_endpoint_url: str | None = None  # None = AWS default endpoint
    s3_region: str = "us-east-1"
    s3_access_key_id: SecretStr
    s3_secret_access_key: SecretStr
    s3_bucket: str = "autoresearch"

    secret_key: SecretStr = Field(description="Signs tokens. At least 32 random characters.")

    cors_origins: list[str] = ["http://localhost:3100"]
    api_docs_enabled: bool = True
    metrics_allow_public: bool = False  # /metrics only answers private-network clients unless enabled

    # Auth
    access_token_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_days: int = Field(default=14, ge=1, le=90)
    cookie_secure: bool | None = None  # None = secure everywhere except development on http://localhost
    login_lockout_threshold: int = Field(default=5, ge=1)  # failures before the account is locked for a while

    # Rate limits (fixed windows in Redis)
    rate_login_per_minute: int = 10
    rate_register_per_minute: int = 10
    rate_upload_per_hour: int = 30

    # Upload limits (docs/API_DOCUMENTATION.md §3.5)
    upload_max_bytes: int = 200 * 1024 * 1024
    upload_max_rows: int = 2_000_000
    upload_max_columns: int = 500

    mlflow_tracking_uri: str | None = None
    otel_exporter_otlp_endpoint: str | None = None

    @field_validator("secret_key")
    @classmethod
    def _secret_long_enough(cls, v: SecretStr) -> SecretStr:
        if len(v.get_secret_value()) < 32:
            raise ValueError("must be at least 32 characters")
        return v

    @model_validator(mode="after")
    def _production_guards(self) -> Settings:
        if self.env != "production":
            return self
        problems = []
        secret = self.secret_key.get_secret_value().lower()
        if any(m in secret for m in _PLACEHOLDER_MARKERS):
            problems.append("AR_SECRET_KEY looks like a placeholder")
        if "*" in self.cors_origins:
            problems.append("AR_CORS_ORIGINS must not contain '*'")
        if any(o.startswith("http://") for o in self.cors_origins):
            problems.append("AR_CORS_ORIGINS must use https in production")
        if self.api_docs_enabled:
            problems.append("AR_API_DOCS_ENABLED must be false in production")
        if self.log_level == "DEBUG":
            problems.append("AR_LOG_LEVEL=DEBUG is not allowed in production")
        if problems:
            raise ValueError("Insecure production settings: " + "; ".join(problems))
        return self

    @property
    def secure_cookies(self) -> bool:
        return self.cookie_secure if self.cookie_secure is not None else self.env != "development"

    @property
    def alembic_url(self) -> str:
        url = self.migration_database_url or self.database_url
        return url.get_secret_value()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # values come from the environment
