"""Application settings, read from environment variables prefixed SWITCHYARD_."""

from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SWITCHYARD_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://switchyard:switchyard@localhost:5432/switchyard"

    # Signing key for session tokens. Must be set in production.
    secret_key: SecretStr = SecretStr("change-me")
    token_ttl_minutes: int = 60

    # First admin, created on startup if no local admin exists.
    bootstrap_admin_username: str | None = None
    bootstrap_admin_password: SecretStr | None = None

    # LDAP / Active Directory
    ldap_enabled: bool = False
    ldap_uri: str = "ldaps://dc.example.com"
    ldap_bind_dn: str = ""
    ldap_bind_password: SecretStr = SecretStr("")
    ldap_user_base_dn: str = ""
    ldap_user_filter: str = "(&(objectClass=user)(sAMAccountName={username}))"
    ldap_group_viewer: str = ""
    ldap_group_operator: str = ""
    ldap_group_admin: str = ""
    ldap_timeout_seconds: int = 5

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])


@lru_cache
def get_settings() -> Settings:
    return Settings()
