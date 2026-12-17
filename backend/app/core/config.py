from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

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
    # Application database (history, audit). Empty for now; use the owner role's credentials.
    database_url: SecretStr = Field(
        default=SecretStr("postgresql+psycopg://username:password@localhost:5432/querypilot")
    )
    secret_key: SecretStr = Field(default=SecretStr(""))

    frontend_url: str = "http://localhost:5173"

    # PostgreSQL server. The admin account only provisions roles and databases.
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_user: str = "querypilot_admin"
    postgres_password: SecretStr = Field(default=SecretStr(""))

    analytics_db_name: str = "shop_analytics"
    app_db_name: str = "querypilot"

    # Owner: owns both databases, runs migrations and loads data. Never used for generated SQL.
    analytics_owner_user: str = "querypilot_owner"
    analytics_owner_password: SecretStr = Field(default=SecretStr(""))

    # Reader: SELECT-only role used to run validated, generated SQL.
    analytics_reader_user: str = "querypilot_reader"
    analytics_reader_password: SecretStr = Field(default=SecretStr(""))
    analytics_statement_timeout_ms: int = 10_000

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
        return self._url(self.analytics_owner_user, self.analytics_owner_password, self.analytics_db_name)

    @property
    def analytics_reader_url(self) -> URL:
        return self._url(self.analytics_reader_user, self.analytics_reader_password, self.analytics_db_name)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
