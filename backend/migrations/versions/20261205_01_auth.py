"""Create users, refresh sessions, and password recovery tables."""

from alembic import op

revision = "20261205_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE users (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            email text NOT NULL UNIQUE,
            password_hash text NOT NULL,
            is_active boolean NOT NULL DEFAULT true,
            token_version integer NOT NULL DEFAULT 0,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT users_token_version_nonnegative CHECK (token_version >= 0),
            CONSTRAINT users_email_nonblank CHECK (length(email) > 0 AND email = btrim(email))
        )
    """)
    op.execute("""
        CREATE TABLE refresh_sessions (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            family_id uuid NOT NULL,
            generation integer NOT NULL DEFAULT 0,
            token_hash bytea NOT NULL UNIQUE,
            created_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL,
            rotated_at timestamptz,
            revoked_at timestamptz,
            CONSTRAINT refresh_family_generation_uk UNIQUE (user_id, family_id, generation),
            CONSTRAINT refresh_session_lifetime CHECK (generation >= 0 AND expires_at > created_at),
            CONSTRAINT refresh_session_hash_size CHECK (octet_length(token_hash) = 32),
            CONSTRAINT refresh_session_event_order CHECK (
                (rotated_at IS NULL OR rotated_at >= created_at)
                AND (revoked_at IS NULL OR revoked_at >= created_at)
            )
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX refresh_active_family_idx ON refresh_sessions (user_id, family_id)
        WHERE rotated_at IS NULL AND revoked_at IS NULL
    """)
    op.execute("CREATE INDEX refresh_sessions_expiry_idx ON refresh_sessions (expires_at)")

    op.execute("""
        CREATE TABLE password_reset_challenges (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            code_mac bytea NOT NULL,
            attempts_used smallint NOT NULL DEFAULT 0,
            max_attempts smallint NOT NULL DEFAULT 5,
            created_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL,
            verified_at timestamptz,
            invalidated_at timestamptz,
            CONSTRAINT reset_challenge_attempts CHECK (
                max_attempts > 0 AND attempts_used BETWEEN 0 AND max_attempts
            ),
            CONSTRAINT reset_challenge_mac_size CHECK (octet_length(code_mac) = 32),
            CONSTRAINT reset_challenge_event_order CHECK (
                expires_at > created_at
                AND (verified_at IS NULL OR verified_at >= created_at)
                AND (invalidated_at IS NULL OR invalidated_at >= created_at)
            )
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX reset_active_challenge_idx ON password_reset_challenges (user_id)
        WHERE verified_at IS NULL AND invalidated_at IS NULL
    """)
    op.execute("""
        CREATE INDEX reset_challenges_recent_idx ON password_reset_challenges (user_id, created_at)
    """)
    op.execute("""
        CREATE TABLE password_reset_grants (
            challenge_id uuid PRIMARY KEY REFERENCES password_reset_challenges(id) ON DELETE CASCADE,
            token_hash bytea NOT NULL UNIQUE,
            created_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL,
            consumed_at timestamptz,
            invalidated_at timestamptz,
            CONSTRAINT reset_grant_hash_size CHECK (octet_length(token_hash) = 32),
            CONSTRAINT reset_grant_event_order CHECK (
                expires_at > created_at
                AND (consumed_at IS NULL OR consumed_at >= created_at)
                AND (invalidated_at IS NULL OR invalidated_at >= created_at)
            )
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE password_reset_grants")
    op.execute("DROP TABLE password_reset_challenges")
    op.execute("DROP TABLE refresh_sessions")
    op.execute("DROP TABLE users")
