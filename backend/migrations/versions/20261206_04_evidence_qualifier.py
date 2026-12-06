"""Preserve the performer associated with a character in enrichment evidence."""
import sqlalchemy as sa
from alembic import op

revision = "20261206_04"
down_revision = "20261205_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("content_evidence", sa.Column("qualifier", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("content_evidence", "qualifier")
