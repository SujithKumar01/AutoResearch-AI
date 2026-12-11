import os

import pytest
from pydantic import ValidationError

from autoresearch_core.settings import Settings

BASE = {
    "database_url": "postgresql+psycopg://u:p@localhost:5433/db",
    "redis_url": "redis://localhost:6380/0",
    "s3_access_key_id": "k",
    "s3_secret_access_key": "s",
    "secret_key": "r" * 48,
}


@pytest.fixture(autouse=True)
def _no_ar_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings here come only from the arguments: drop AR_* variables (conftest.py sets some when there is no .env)."""
    for key in [k for k in os.environ if k.startswith("AR_")]:
        monkeypatch.delenv(key)


def make(**overrides: object) -> Settings:
    return Settings(_env_file=None, **{**BASE, **overrides})  # type: ignore[arg-type]


def test_defaults_are_development() -> None:
    s = make()
    assert s.env == "development"
    assert s.cors_origins == ["http://localhost:3100"]


def test_secret_key_must_be_long() -> None:
    with pytest.raises(ValidationError, match="at least 32 characters"):
        make(secret_key="short")


def test_required_values_are_enforced() -> None:
    with pytest.raises(ValidationError) as err:
        Settings(_env_file=None, secret_key="r" * 40)  # type: ignore[call-arg]
    missing = {e["loc"][0] for e in err.value.errors()}
    assert {"database_url", "redis_url", "s3_access_key_id", "s3_secret_access_key"} <= missing


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"secret_key": "change-me-" + "x" * 40}, "placeholder"),
        ({"cors_origins": ["*"]}, "must not contain"),
        ({"cors_origins": ["http://app.example.org"]}, "https"),
        ({"log_level": "DEBUG"}, "DEBUG"),
    ],
)
def test_production_refuses_insecure_values(overrides: dict[str, object], message: str) -> None:
    good = {"env": "production", "api_docs_enabled": False, "cors_origins": ["https://app.example.org"]}
    make(**good)  # a secure production config is accepted
    with pytest.raises(ValidationError, match=message):
        make(**{**good, **overrides})


def test_production_requires_docs_disabled() -> None:
    with pytest.raises(ValidationError, match="API_DOCS_ENABLED"):
        make(env="production", cors_origins=["https://app.example.org"])


def test_secrets_are_not_printed() -> None:
    s = make()
    assert "r" * 48 not in repr(s)
    assert "u:p@" not in repr(s)


def test_alembic_url_prefers_owner_role() -> None:
    assert make().alembic_url.endswith("/db")
    assert "owner" in make(migration_database_url="postgresql+psycopg://owner:x@h/db").alembic_url
