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

    # Fernet key(s) for device credentials, comma-separated, newest first.
    credential_key: SecretStr | None = None

    # NetBox
    netbox_url: str | None = None
    netbox_token: SecretStr | None = None
    # true, false, or a path to a CA bundle for an enterprise-CA-signed NetBox.
    netbox_verify_tls: str = "true"
    netbox_sync_interval_minutes: int = 15
    # Which NetBox device statuses to import.
    netbox_statuses: list[str] = Field(default_factory=lambda: ["active", "staged", "planned"])
    # NetBox platform slug -> Switchyard platform, added to the built-in mapping.
    netbox_platform_map: dict[str, str] = Field(default_factory=dict)

    # Device access
    device_timeout_seconds: int = 60
    # TLS verification for API-driven devices (TNSR): true, false or a CA bundle path.
    device_verify_tls: str = "true"
    # How many devices a change works on at once.
    change_concurrency: int = 5

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])


@lru_cache
def get_settings() -> Settings:
    return Settings()
