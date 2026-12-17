from logging.config import fileConfig

from alembic import context
from app.database.base import AppBase
from app.database.connection import get_app_engine
from app.models import app as _app_models  # noqa: F401  (registers the tables)

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = AppBase.metadata


def run_migrations_offline() -> None:
    """Emit SQL without connecting (the URL is rendered without its password)."""
    context.configure(
        url=get_app_engine().url.render_as_string(hide_password=True),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # The engine (owner role, querypilot database) comes from the settings, never from the ini file.
    with get_app_engine().connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
