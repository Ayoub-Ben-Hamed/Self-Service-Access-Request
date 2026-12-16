import pytest

from app.config import ConfigError, MissingConfigError, Settings, load_settings

OKTA_VARS = ("OKTA_DOMAIN", "OKTA_API_TOKEN", "APPROVER_EMAIL", "DATABASE_URL")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in OKTA_VARS:
        monkeypatch.delenv(name, raising=False)


def make_settings() -> Settings:
    return Settings(_env_file=None)  # ignore any local .env


def test_data_layer_settings_work_without_okta_variables():
    settings = make_settings()
    assert settings.database_url.startswith("sqlite+aiosqlite:///")
    assert settings.okta_domain is None


def test_require_okta_names_the_missing_variables():
    with pytest.raises(MissingConfigError, match=r"OKTA_DOMAIN, OKTA_API_TOKEN\. Set them in"):
        make_settings().require_okta()


def test_partial_okta_config_fails_at_load_naming_the_missing_variable(monkeypatch):
    # Since module 6 this is caught when the settings load, not at the first Okta call.
    monkeypatch.setenv("OKTA_DOMAIN", "dev-1.okta.com")
    with pytest.raises(ConfigError, match="OKTA_API_TOKEN is missing"):
        load_settings(_env_file=None)


def test_empty_values_count_as_unset(monkeypatch):
    monkeypatch.setenv("OKTA_DOMAIN", "")
    monkeypatch.setenv("OKTA_API_TOKEN", "")
    with pytest.raises(MissingConfigError, match="OKTA_DOMAIN, OKTA_API_TOKEN"):
        make_settings().require_okta()


def test_token_never_appears_in_repr(monkeypatch):
    monkeypatch.setenv("OKTA_DOMAIN", "dev-1.okta.com")
    monkeypatch.setenv("OKTA_API_TOKEN", "super-secret-token-value")
    settings = make_settings()
    settings.require_okta()
    assert "super-secret-token-value" not in repr(settings)
    assert "super-secret-token-value" not in str(settings.model_dump())
