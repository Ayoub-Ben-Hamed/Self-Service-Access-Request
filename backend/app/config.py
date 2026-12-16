"""Application configuration, read only from environment variables (and an optional .env).

Everything is validated when the settings load, so a bad value stops the app at startup
with a message naming the variable (D-050). Okta itself is optional: without OKTA_DOMAIN
and OKTA_API_TOKEN the app starts, and provisioning fails with a clear reason, unless
OKTA_SIMULATED=true asks for the in-memory demo gateway (D-049). Code that must talk to the
real org calls `Settings.require_okta()`.

Error messages never contain input values (`hide_input_in_errors`), so a malformed token
cannot end up in a traceback.
"""

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal, Self, cast

from pydantic import (
    EmailStr,
    Field,
    SecretStr,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.identifiers import OktaKind, normalize_domain, okta_id_problem

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
DEFAULT_DATABASE_URL = f"sqlite+aiosqlite:///{(BACKEND_DIR / 'access_workflow.db').as_posix()}"


def _env_file() -> Path | None:
    """The dotenv file to read: ENV_FILE if set (empty means none), else the repo's .env.
    The smoke test and CI use ENV_FILE= so a developer's real Okta settings never apply."""
    chosen = os.environ.get("ENV_FILE")
    if chosen is None:
        return REPO_ROOT / ".env"
    return Path(chosen) if chosen else None


class ConfigError(RuntimeError):
    """The configuration is invalid or incomplete. The message names the variables."""


class MissingConfigError(ConfigError):
    """Raised when a feature needs environment variables that are not set."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_env_file(),
        env_file_encoding="utf-8",
        env_ignore_empty=True,  # "OKTA_DOMAIN=" in .env counts as unset
        extra="ignore",
        hide_input_in_errors=True,  # never echo a value (it could be the token)
    )

    app_env: Literal["dev", "test", "production"] = "dev"
    database_url: str = DEFAULT_DATABASE_URL

    okta_domain: str | None = None
    okta_api_token: SecretStr | None = None  # SecretStr keeps the value out of repr and logs
    # Demo only: provision against an in-memory fake instead of an org (D-049).
    okta_simulated: bool = False
    approver_email: EmailStr | None = None

    okta_max_attempts: int = Field(default=3, ge=1, le=10)
    okta_max_backoff_seconds: float = Field(default=30.0, ge=0, le=300)

    # Where notifications are written (one JSON line each). Real email is out of scope.
    outbox_path: Path = BACKEND_DIR / "outbox.jsonl"

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["json", "text"] = "json"

    # Writes (POST) allowed per client per minute, in memory, per process. 0 turns it off.
    rate_limit_writes_per_minute: int = Field(default=30, ge=0, le=10_000)

    okta_test_user_id: str | None = None
    okta_test_app_id: str | None = None
    okta_test_group_id: str | None = None

    # --- Field checks ---------------------------------------------------------------------

    @field_validator("okta_domain")
    @classmethod
    def _domain(cls, value: str | None) -> str | None:
        return normalize_domain(value) if value is not None else None

    @field_validator("okta_api_token")
    @classmethod
    def _token(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        raw = value.get_secret_value().strip()
        if raw.upper().startswith("SSWS"):
            raise ValueError("set the token only, without the 'SSWS ' prefix")
        if any(c.isspace() for c in raw) or not raw.isprintable():
            raise ValueError("the token contains spaces or control characters")
        return SecretStr(raw)

    @field_validator("okta_test_user_id", "okta_test_app_id", "okta_test_group_id")
    @classmethod
    def _okta_test_ids(cls, value: str | None, info: ValidationInfo) -> str | None:
        if value is None:
            return None
        kind = cast(
            OktaKind, (info.field_name or "").removeprefix("okta_test_").removesuffix("_id")
        )
        problem = okta_id_problem(kind, value.strip())
        if problem:
            raise ValueError(problem)
        return value.strip()

    @model_validator(mode="after")
    def _okta_mode(self) -> Self:
        if bool(self.okta_domain) != bool(self.okta_api_token):
            missing = "OKTA_API_TOKEN" if self.okta_domain else "OKTA_DOMAIN"
            raise ValueError(
                f"OKTA_DOMAIN and OKTA_API_TOKEN go together; {missing} is missing. "
                "Set both for a real org, or neither."
            )
        if self.okta_simulated and self.okta_configured:
            raise ValueError(
                "OKTA_SIMULATED=true cannot be combined with OKTA_DOMAIN/OKTA_API_TOKEN; pick one"
            )
        if self.okta_simulated and self.app_env == "production":
            raise ValueError("OKTA_SIMULATED=true is not allowed when APP_ENV=production")
        return self

    # --- Derived values ---------------------------------------------------------------------

    @property
    def okta_configured(self) -> bool:
        return self.okta_domain is not None and self.okta_api_token is not None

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

    def summary(self) -> str:
        """One log line describing the configuration. Presence only, never secret values."""
        okta = (
            f"real ({self.okta_domain}, token set)"
            if self.okta_configured
            else "simulated"
            if self.okta_simulated
            else "not configured"
        )
        return (
            f"app_env={self.app_env} okta={okta} "
            f"approver_email={'set' if self.approver_email else 'unset'} "
            f"rate_limit={self.rate_limit_writes_per_minute}/min "
            f"log={self.log_format}/{self.log_level}"
        )


def load_settings(**overrides: object) -> Settings:
    """Build settings, turning a validation failure into one readable ConfigError."""
    try:
        return Settings(**overrides)  # type: ignore[arg-type]
    except ValidationError as exc:
        problems = []
        for error in exc.errors():
            field = ".".join(str(p) for p in error["loc"]).upper() or "configuration"
            message = error["msg"].removeprefix("Value error, ")
            problems.append(f"  - {field}: {message}")
        raise ConfigError(
            "Invalid configuration (environment variables or .env):\n" + "\n".join(problems)
        ) from None


@lru_cache
def get_settings() -> Settings:
    return load_settings()
