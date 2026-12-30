"""store embeddings of chunks"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Nothing wrote to this table before, so there are no rows without an embedding.
    op.add_column(
        "chunks", sa.Column("embedding", postgresql.ARRAY(sa.Float()), nullable=False), schema="app"
    )


def downgrade() -> None:
    op.drop_column("chunks", "embedding", schema="app")
