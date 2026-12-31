"""turn on vector search"""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # pgvector: already part of the database image in docker-compose.yml, and of Supabase.
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")


def downgrade() -> None:
    # Stays on: this database may have had it before, or use it for something else.
    pass
