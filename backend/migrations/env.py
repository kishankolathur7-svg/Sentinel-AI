"""Alembic runs this file to apply migrations."""

from alembic import context
from sqlalchemy.schema import CreateSchema

from app.core.config import Settings
from app.database.engine import make_engine
from app.database.tables import SCHEMA, metadata


def only_our_schema(name, type_, parent_names):
    """Supabase has schemas of its own. Never look at them."""
    return type_ != "schema" or name == SCHEMA


# The tests pass their own address. Everything else uses DATABASE_URL.
database_url = context.config.attributes.get("database_url") or Settings().database_url
if not database_url:
    raise SystemExit("Set DATABASE_URL in .env first")

engine = make_engine(database_url)
with engine.connect() as connection:
    # Alembic keeps its own version table in our schema, so the schema must exist first.
    connection.execute(CreateSchema(SCHEMA, if_not_exists=True))
    connection.commit()
    context.configure(
        connection=connection,
        target_metadata=metadata,
        version_table_schema=SCHEMA,
        include_schemas=True,
        include_name=only_our_schema,
    )
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
