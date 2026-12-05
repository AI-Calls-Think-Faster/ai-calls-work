"""Store title-level filters and retain the scope of imported passages."""
from alembic import op

revision = "20261206_03"
down_revision = "20261205_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE title_features (
            catalog_table text NOT NULL, catalog_id integer NOT NULL,
            duration_minutes integer CHECK (duration_minutes > 0),
            season_count integer CHECK (season_count > 0), episode_count integer CHECK (episode_count > 0),
            based_on_true_events boolean, bingeable_tag boolean, short_episodes_tag boolean,
            complexity text, original_title text, actors text[] NOT NULL DEFAULT '{}',
            PRIMARY KEY (catalog_table, catalog_id),
            FOREIGN KEY (catalog_table, catalog_id) REFERENCES catalog_item ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE TABLE episode_duration (
            catalog_table text NOT NULL, catalog_id integer NOT NULL,
            season_number integer NOT NULL, episode_number integer NOT NULL,
            duration_minutes integer NOT NULL CHECK (duration_minutes > 0),
            tvmaze_episode_id integer NOT NULL, evidence text NOT NULL, source_url text NOT NULL,
            checked_at date NOT NULL, extracted_by text NOT NULL,
            PRIMARY KEY (catalog_table, catalog_id, season_number, episode_number),
            FOREIGN KEY (catalog_table, catalog_id) REFERENCES catalog_item ON DELETE CASCADE
        )
    """)
    op.execute("""ALTER TABLE content_fragments ADD COLUMN scope text, ADD COLUMN season_number integer,
               ADD COLUMN episode_number integer, ADD COLUMN checked_at date""")


def downgrade() -> None:
    op.execute("""ALTER TABLE content_fragments DROP COLUMN checked_at, DROP COLUMN episode_number,
               DROP COLUMN season_number, DROP COLUMN scope""")
    op.execute("DROP TABLE episode_duration")
    op.execute("DROP TABLE title_features")
