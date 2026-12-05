from dataclasses import dataclass
from uuid import UUID

import psycopg


@dataclass(frozen=True)
class DemoProfile:
    user_id: UUID
    email: str


# Public stand fixtures. Only these reserved UUIDs may receive a demo token.
DEMO_PROFILES = {
    "profile-a": DemoProfile(UUID("6e116b7e-9665-431f-8458-878a88f227a1"), "ivi-demo-anna@example.org"),
    "profile-b": DemoProfile(UUID("38cdf734-db5a-41ef-8024-bf12dead26ce"), "ivi-demo-maxim@example.org"),
}


def seed_demo_profiles(connection: psycopg.Connection) -> None:
    for slug, profile in DEMO_PROFILES.items():
        inserted = connection.execute("""
            INSERT INTO users (id, email, password_hash) VALUES (%s, %s, 'disabled')
            ON CONFLICT (id) DO NOTHING RETURNING id
        """, (profile.user_id, profile.email)).fetchone()
        if inserted and slug == "profile-a":
            connection.execute("""
                INSERT INTO watch_history (profile_id, catalog_table, catalog_id)
                SELECT %s, content_type, id FROM catalog_item WHERE content_type = 'movie'
                AND ((title = 'Брат' AND 1997 = ANY(years)) OR (title = '1+1' AND 2011 = ANY(years)))
            """, (profile.user_id,))
