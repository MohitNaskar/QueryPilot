from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Centralized application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR.parent / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "QueryPilot"
    app_env: str = "development"
    debug: bool = False

    google_api_key: SecretStr = Field(default=SecretStr(""))
    # Optional full URL for the application database. When empty, the owner role's credentials and
    # APP_DB_NAME are used (see app_database_url).
    database_url: SecretStr = Field(default=SecretStr(""))
    # Signs access tokens (JWT). Required for authentication; at least 32 characters.
    secret_key: SecretStr = Field(default=SecretStr(""))

    # Authentication
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    rate_limit_enabled: bool = True

    # First administrator, created by `python -m app.auth.seed`.
    seed_admin_name: str = ""
    seed_admin_email: str = ""
    seed_admin_password: SecretStr = Field(default=SecretStr(""))

    # Exact frontend origin: used for CORS and for the Origin check on state-changing requests.
    frontend_url: str = "http://localhost:5173"

    # PostgreSQL server. The admin account only provisions roles and databases.
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_user: str = "querypilot_admin"
    postgres_password: SecretStr = Field(default=SecretStr(""))

    # Optional full URLs for analytics connections. When set (production / Neon), they override
    # the host/port/user/password fields below. Use the direct (non-pooled) connection string.
    analytics_owner_database_url: SecretStr = Field(default=SecretStr(""))
    analytics_reader_database_url: SecretStr = Field(default=SecretStr(""))

    analytics_db_name: str = "shop_analytics"
    app_db_name: str = "querypilot"

    # Owner: owns both databases, runs migrations and loads data. Never used for generated SQL.
    analytics_owner_user: str = "querypilot_owner"
    analytics_owner_password: SecretStr = Field(default=SecretStr(""))

    # Reader: SELECT-only role used to run validated, generated SQL.
    analytics_reader_user: str = "querypilot_reader"
    analytics_reader_password: SecretStr = Field(default=SecretStr(""))
    analytics_statement_timeout_ms: int = 10_000
    # Hard deadline for a complete agent run (all LLM calls + SQL execution).  When exceeded, the
    # run is marked failed.  Set to 0 to disable.
    query_run_deadline_seconds: int = 300

    # Email / password reset
    resend_api_key: SecretStr = Field(default=SecretStr(""))
    email_from: str = "noreply@querypilot.app"
    password_reset_token_expire_minutes: int = 30

    def _url(self, user: str, password: SecretStr, database: str) -> URL:
        secret = password.get_secret_value()
        if not secret:
            raise RuntimeError(f"No password configured for database user {user!r}. Set it in .env.")
        return URL.create(
            "postgresql+psycopg",
            username=user,
            password=secret,
            host=self.postgres_host,
            port=self.postgres_port,
            database=database,
        )

    def admin_url(self, database: str = "postgres") -> URL:
        return self._url(self.postgres_user, self.postgres_password, database)

    @property
    def analytics_owner_url(self) -> URL:
        explicit = self.analytics_owner_database_url.get_secret_value()
        if explicit:
            return make_url(explicit)
        return self._url(self.analytics_owner_user, self.analytics_owner_password, self.analytics_db_name)

    @property
    def analytics_reader_url(self) -> URL:
        explicit = self.analytics_reader_database_url.get_secret_value()
        if explicit:
            return make_url(explicit)
        return self._url(self.analytics_reader_user, self.analytics_reader_password, self.analytics_db_name)

    @property
    def app_database_url(self) -> URL:
        """The querypilot (application) database, as the owner role unless DATABASE_URL is set."""
        explicit = self.database_url.get_secret_value()
        if explicit:
            return make_url(explicit)
        return self._url(self.analytics_owner_user, self.analytics_owner_password, self.app_db_name)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
