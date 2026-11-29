"""
Alembic env.py — EduMotion AI
Uses synchronous psycopg2 URL for migrations (not asyncpg).
"""
import os
from logging.config import fileConfig
from sqlalchemy import engine_from_config, pool
from alembic import context
from dotenv import load_dotenv

from pathlib import Path
_root_env = Path(__file__).resolve().parent.parent.parent / ".env"
load_dotenv(_root_env)
load_dotenv()

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Build sync URL from env vars
user = os.getenv("POSTGRES_USER", "edumotion")
password = os.getenv("POSTGRES_PASSWORD", "edumotion_pass")
host = os.getenv("POSTGRES_HOST", "db")
port = os.getenv("POSTGRES_PORT", "5432")
db = os.getenv("POSTGRES_DB", "edumotion")
sync_url = f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}"
config.set_main_option("sqlalchemy.url", sync_url)

# Import models so Alembic can detect schema
from app.database import Base  # noqa
import app.models  # noqa – registers all models

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url, target_metadata=target_metadata,
        literal_binds=True, dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
