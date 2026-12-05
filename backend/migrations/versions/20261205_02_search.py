"""Adopt the existing catalog and add watch history and enrichment storage."""
from alembic import op

revision = "20261205_02"
down_revision = "20261205_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS catalog_item (
            content_type text NOT NULL CHECK (content_type IN ('movie', 'compilation')),
            id integer NOT NULL, title text NOT NULL DEFAULT '', synopsis text NOT NULL DEFAULT '',
            years integer[] NOT NULL DEFAULT '{}', genres text[] NOT NULL DEFAULT '{}',
            categories text[] NOT NULL DEFAULT '{}', age_restriction integer,
            origin_country text[], ivi_rating double precision, poster text,
            PRIMARY KEY (content_type, id)
        )
    """)
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM pg_attribute WHERE attrelid = 'catalog_item'::regclass
                       AND attname = 'origin_country' AND atttypid = 'text'::regtype) THEN
                ALTER TABLE catalog_item ALTER origin_country TYPE text[]
                    USING CASE WHEN origin_country IS NULL OR origin_country IN ('', 'Unknown')
                               THEN '{}'::text[] ELSE ARRAY[origin_country] END;
            END IF;
        END $$
    """)
    op.execute("UPDATE catalog_item SET origin_country = '{}' WHERE origin_country IS NULL")
    op.execute("ALTER TABLE catalog_item ALTER origin_country SET DEFAULT '{}', ALTER origin_country SET NOT NULL")
    op.execute("""
        CREATE TABLE IF NOT EXISTS catalog_import (
            id serial PRIMARY KEY, source_name text NOT NULL, source_sha256 text NOT NULL,
            movies integer NOT NULL, compilations integer NOT NULL,
            imported_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE watch_history (
            profile_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            catalog_table text NOT NULL, catalog_id integer NOT NULL,
            added_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (profile_id, catalog_table, catalog_id),
            FOREIGN KEY (catalog_table, catalog_id) REFERENCES catalog_item ON DELETE CASCADE
        )
    """)
    op.execute("CREATE INDEX watch_history_page ON watch_history (profile_id, added_at DESC, catalog_table DESC, catalog_id DESC)")
    op.execute("""
        CREATE TABLE content_raw (
            catalog_table text NOT NULL, catalog_id integer NOT NULL, source text NOT NULL,
            payload jsonb NOT NULL, source_url text, updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (catalog_table, catalog_id, source),
            FOREIGN KEY (catalog_table, catalog_id) REFERENCES catalog_item ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE TABLE content_external_ids (
            catalog_table text NOT NULL, catalog_id integer NOT NULL, source text NOT NULL,
            external_id text NOT NULL, url text, confidence real CHECK (confidence BETWEEN 0 AND 1),
            PRIMARY KEY (catalog_table, catalog_id, source, external_id),
            FOREIGN KEY (catalog_table, catalog_id) REFERENCES catalog_item ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE TABLE content_persons (
            catalog_table text NOT NULL, catalog_id integer NOT NULL, name text NOT NULL, role text NOT NULL,
            PRIMARY KEY (catalog_table, catalog_id, name, role),
            FOREIGN KEY (catalog_table, catalog_id) REFERENCES catalog_item ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE TABLE content_evidence (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(), catalog_table text NOT NULL, catalog_id integer NOT NULL,
            feature text NOT NULL, fact text NOT NULL, quote text NOT NULL, url text NOT NULL,
            checked_at date, extracted_by text,
            UNIQUE (catalog_table, catalog_id, id),
            FOREIGN KEY (catalog_table, catalog_id) REFERENCES catalog_item ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE TABLE content_fragments (
            catalog_table text NOT NULL, catalog_id integer NOT NULL, kind text NOT NULL, part_key text NOT NULL,
            body text NOT NULL, source_url text,
            PRIMARY KEY (catalog_table, catalog_id, kind, part_key),
            FOREIGN KEY (catalog_table, catalog_id) REFERENCES catalog_item ON DELETE CASCADE
        )
    """)
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("""
        CREATE TABLE content_embeddings (
            catalog_table text NOT NULL, catalog_id integer NOT NULL, model_key text NOT NULL,
            kind text NOT NULL, part_key text NOT NULL, text_hash text NOT NULL,
            evidence_id uuid, embedding vector(1024) NOT NULL,
            PRIMARY KEY (catalog_table, catalog_id, model_key, kind, part_key),
            FOREIGN KEY (catalog_table, catalog_id, kind, part_key) REFERENCES content_fragments ON DELETE CASCADE,
            FOREIGN KEY (catalog_table, catalog_id, evidence_id) REFERENCES content_evidence(catalog_table, catalog_id, id)
                ON DELETE SET NULL (evidence_id)
        )
    """)
    op.execute("CREATE INDEX content_embeddings_cosine ON content_embeddings USING hnsw (embedding vector_cosine_ops)")


def downgrade() -> None:
    for table in ("content_embeddings", "content_fragments", "content_evidence", "content_persons",
                  "content_external_ids", "content_raw", "watch_history"):
        op.execute(f"DROP TABLE {table}")
    # The catalog and import log may predate Alembic. Keep the data in the legacy format.
    op.execute("""
        ALTER TABLE catalog_item ALTER origin_country DROP DEFAULT, ALTER origin_country DROP NOT NULL,
        ALTER origin_country TYPE text USING NULLIF(array_to_string(origin_country, ', '), '')
    """)
