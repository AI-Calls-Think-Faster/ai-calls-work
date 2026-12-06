from alembic import command


def test_catalog_hnsw_roundtrip(database, alembic_config):
    predicate_sql = """
        SELECT pg_get_expr(indpred, indrelid) FROM pg_index
        WHERE indexrelid = 'content_embeddings_cosine'::regclass
    """
    assert "kind = 'catalog'" in database.execute(predicate_sql).fetchone()[0]
    try:
        command.downgrade(alembic_config, "20261206_04")
        assert database.execute(predicate_sql).fetchone() == (None,)
    finally:
        command.upgrade(alembic_config, "head")
    assert "kind = 'catalog'" in database.execute(predicate_sql).fetchone()[0]
