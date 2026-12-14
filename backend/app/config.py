"""Application configuration, read only from environment variables (and an optional .env).

The data layer and the tests run without any Okta variable. Code that talks to Okta calls
`Settings.require_okta()`, which fails with a message naming the missing variables.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import EmailStr, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
DEFAULT_DATABASE_URL = f"sqlite+aiosqlite:///{(BACKEND_DIR / 'access_workflow.db').as_posix()}"


class MissingConfigError(RuntimeError):
    """Raised when a feature needs environment variables that are not set."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,  # "OKTA_DOMAIN=" in .env counts as unset
        extra="ignore",
    )

    app_env: Literal["dev", "test", "production"] = "dev"
    database_url: str = DEFAULT_DATABASE_URL

    okta_domain: str | None = None
    okta_api_token: SecretStr | None = None  # SecretStr keeps the value out of repr and logs
    approver_email: EmailStr | None = None

    okta_max_attempts: int = 3
    okta_max_backoff_seconds: float = 30.0

    # Where notifications are written (one JSON line each). Real email is out of scope.
    outbox_path: Path = BACKEND_DIR / "outbox.jsonl"

    okta_test_user_id: str | None = None
    okta_test_app_id: str | None = None
    okta_test_group_id: str | None = None

    @property
    def demo_identity_enabled(self) -> bool:
        """The X-Demo-User-Id header is trusted only outside production (D-009)."""
        return self.app_env in ("dev", "test")

    def require_okta(self) -> None:
        """Fail with a clear message if the Okta connection variables are missing."""
        missing = [
            name
            for name, value in (
                ("OKTA_DOMAIN", self.okta_domain),
                ("OKTA_API_TOKEN", self.okta_api_token),
            )
            if value is None
        ]
        if missing:
            raise MissingConfigError(
                f"Missing required environment variables: {', '.join(missing)}. "
                "Set them in .env (see .env.example)."
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
