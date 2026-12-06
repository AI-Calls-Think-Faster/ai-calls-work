"""Keep the cosine HNSW index only for catalog vectors. F2 reads chunks into numpy."""
from alembic import op

revision = "20261206_05"
down_revision = "20261206_04"
branch_labels = None
depends_on = None

_INDEX = "CREATE INDEX content_embeddings_cosine ON content_embeddings USING hnsw (embedding vector_cosine_ops)"


def upgrade() -> None:
    op.drop_index("content_embeddings_cosine", table_name="content_embeddings")
    op.execute(_INDEX + " WHERE kind = 'catalog'")


def downgrade() -> None:
    op.drop_index("content_embeddings_cosine", table_name="content_embeddings")
    op.execute(_INDEX)
