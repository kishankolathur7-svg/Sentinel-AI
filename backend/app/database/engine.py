from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import make_url


def make_engine(database_url: str) -> Engine:
    """Prepare the connection pool. It connects only when the first query runs."""
    # Supabase shows addresses that start with "postgresql://". Always use the psycopg driver.
    url = make_url(database_url).set(drivername="postgresql+psycopg")
    return create_engine(
        url,
        pool_pre_ping=True,  # replaces connections that the server closed while they were idle
        hide_parameters=True,  # keeps users' text out of error logs
        connect_args={
            "connect_timeout": 5,
            # Supabase's transaction pooler does not support prepared statements.
            "prepare_threshold": None,
        },
    )
