from dataclasses import dataclass
from uuid import UUID

from src.web.repositories.demo_profiles import DemoProfileRepository


@dataclass(frozen=True)
class DemoProfile:
    user_id: UUID
    email: str


# Public stand fixtures. Only these reserved UUIDs may receive a demo token.
DEMO_PROFILES = {
    "profile-a": DemoProfile(UUID("6e116b7e-9665-431f-8458-878a88f227a1"), "ivi-demo-anna@example.org"),
    "profile-b": DemoProfile(UUID("38cdf734-db5a-41ef-8024-bf12dead26ce"), "ivi-demo-maxim@example.org"),
}


def seed_demo_profiles(profiles: DemoProfileRepository) -> None:
    for slug, profile in DEMO_PROFILES.items():
        profiles.create_if_missing(profile.user_id, profile.email, seed_history=slug == "profile-a")
