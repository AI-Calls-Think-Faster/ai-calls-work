from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from http.cookies import SimpleCookie
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from httpx import Response
from psycopg import Connection

from conftest import FakeMailer, JWT_SECRET, ORIGIN
from src.core.config import Settings
from src.web.app import create_app
from src.web.lifespans import lifespan_app
from src.web.routers.auth import auth_router
from src.web.routers.health import health_router

AUTH = "/api/v1/auth"
ME = "/api/v1/users/me"
EMAIL = "viewer@example.com"
PASSWORD = "  CorrectHorse#321  "
NEW_PASSWORD = "AnotherPassword#412"
CSRF = {"Origin": ORIGIN, "X-CSRF-Guard": "1"}
COOKIE_NAME = "ivi_refresh"


def register(client: TestClient, email: str = EMAIL) -> Response:
    return client.post(AUTH + "/register", json={"email": email, "password": PASSWORD})


def login(client: TestClient, email: str = EMAIL, password: str = PASSWORD) -> Response:
    return client.post(AUTH + "/login", headers=CSRF, json={"email": email, "password": password})


def cookie(response: Response) -> str:
    return SimpleCookie(response.headers["set-cookie"])[COOKIE_NAME].value


def cookie_header(token: str) -> dict[str, str]:
    return {**CSRF, "Cookie": f"{COOKIE_NAME}={token}"}


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def issue_code(client: TestClient, mailer: FakeMailer, email: str = EMAIL) -> str:
    response = client.post(AUTH + "/forgot", json={"email": email})
    assert response.status_code == 202
    return mailer.sent[-1][1]


def verify(client: TestClient, code: str, email: str = EMAIL) -> Response:
    return client.post(AUTH + "/reset-code/verify", json={"email": email, "code": code})


def reset(client: TestClient, token: str) -> Response:
    return client.post(
        AUTH + "/reset-password", json={"reset_token": token, "new_password": NEW_PASSWORD},
    )


def test_registration_login_and_me(client: TestClient, database: Connection):
    created = register(client, "Viewer@EXAMPLE.COM")
    assert created.status_code == 201
    user = created.json()
    assert user["email"] == EMAIL
    assert set(user) == {"id", "email", "is_active", "created_at"}
    assert "set-cookie" not in created.headers
    assert register(client).status_code == 409
    assert database.execute("SELECT password_hash FROM users").fetchone()[0].startswith("$argon2id$")
    invalid = login(client, password=PASSWORD.strip())
    unknown = login(client, email="unknown@example.com")
    assert invalid.status_code == unknown.status_code == 401
    assert invalid.json() == unknown.json()
    success = login(client)
    assert success.status_code == 200
    assert set(success.json()) == {"access_token", "token_type", "expires_in"}
    access = success.json()["access_token"]
    assert client.get(ME, headers=bearer(access)).json() == user
    assert client.get(ME).status_code == 401
    assert client.get(ME, headers=bearer("invalid-token")).status_code == 401
    assert client.get(ME, headers={"Authorization": "Basic x"}).status_code == 401

    claims = jwt.decode(access, options={"verify_signature": False})
    expired = jwt.encode(
        {**claims, "exp": datetime.now(UTC) - timedelta(seconds=1)},
        JWT_SECRET, algorithm="HS256",
    )
    assert client.get(ME, headers=bearer(expired)).status_code == 401
    for claim, value in [("iss", "wrong"), ("aud", "wrong"), ("type", "refresh")]:
        invalid = jwt.encode({**claims, claim: value}, JWT_SECRET, algorithm="HS256")
        assert client.get(ME, headers=bearer(invalid)).status_code == 401
    invalid = jwt.encode(claims, JWT_SECRET, algorithm="HS512")
    assert client.get(ME, headers=bearer(invalid)).status_code == 401
    database.execute("UPDATE users SET is_active = false")
    assert client.get(ME, headers=bearer(access)).status_code == 401
    assert login(client).status_code == 401


def test_refresh_rotates_and_replay_revokes_only_family(client: TestClient, database: Connection):
    assert register(client).status_code == 201
    original = cookie(login(client))
    other_family = cookie(login(client))
    response = client.post(AUTH + "/refresh", headers=cookie_header(original))
    assert response.status_code == 200
    rotated = cookie(response)
    assert original != rotated
    generations = database.execute(
        """
        SELECT generation, expires_at, rotated_at, token_hash
        FROM refresh_sessions
        WHERE family_id = (SELECT family_id FROM refresh_sessions WHERE token_hash = %s)
        ORDER BY generation
        """,
        (sha256(original.encode()).digest(),),
    ).fetchall()
    assert [row[0] for row in generations] == [0, 1]
    assert generations[0][1] == generations[1][1]
    assert generations[0][2] is not None
    assert generations[1][3] == sha256(rotated.encode()).digest()

    assert client.post(AUTH + "/refresh", headers=cookie_header(original)).status_code == 401
    assert client.post(AUTH + "/refresh", headers=cookie_header(rotated)).status_code == 401
    assert client.post(AUTH + "/refresh", headers=cookie_header(other_family)).status_code == 200


def test_concurrent_refresh_never_creates_two_descendants(client: TestClient, database: Connection):
    assert register(client).status_code == 201
    original = cookie(login(client))

    def refresh() -> Response:
        return client.post(AUTH + "/refresh", headers=cookie_header(original))

    with ThreadPoolExecutor(max_workers=2) as workers:
        futures = [workers.submit(refresh) for _ in range(2)]
        first, second = (future.result() for future in futures)
    assert sorted((first.status_code, second.status_code)) == [200, 401]
    assert database.execute(
        "SELECT generation, revoked_at IS NOT NULL FROM refresh_sessions ORDER BY generation",
    ).fetchall() == [(0, True), (1, True)]


def test_refresh_expiration_and_logout(client: TestClient, database: Connection):
    register(client)
    response = login(client)
    expired = cookie(response)
    database.execute("""
        UPDATE refresh_sessions
        SET created_at = now() - interval '2 seconds', expires_at = now() - interval '1 second'
    """)
    assert client.post(AUTH + "/refresh", headers=cookie_header(expired)).status_code == 401

    response = login(client)
    current = cookie(response)
    access = response.json()["access_token"]
    logout = client.post(AUTH + "/logout", headers=cookie_header(current))
    assert logout.status_code == 204 and logout.content == b""
    assert "Max-Age=0" in logout.headers["set-cookie"]
    assert "Path=/api/v1/auth" in logout.headers["set-cookie"]
    assert client.post(AUTH + "/refresh", headers=cookie_header(current)).status_code == 401
    assert client.get(ME, headers=bearer(access)).status_code == 200


def test_password_reset_revokes_credentials_and_consumes_grant(
    client: TestClient, database: Connection, mailer: FakeMailer,
):
    register(client)
    first = login(client)
    second = login(client)
    first_token, second_token = cookie(first), cookie(second)
    code = issue_code(client, mailer)
    assert len(code) == 6 and code.isascii() and code.isdigit()
    assert mailer.sent[-1] == (EMAIL, code, 600)

    wrong_code = f"{(int(code) + 1) % 1_000_000:06d}"
    assert verify(client, wrong_code).status_code == 400
    assert database.execute("SELECT attempts_used FROM password_reset_challenges").fetchone() == (1,)

    response = verify(client, code)
    assert response.status_code == 200
    token = response.json()["reset_token"]
    assert verify(client, code).status_code == 400
    assert database.execute("SELECT token_hash FROM password_reset_grants").fetchall() == [
        (sha256(token.encode()).digest(),),
    ]
    assert reset(client, token).status_code == 204
    assert reset(client, token).status_code == 400
    assert database.execute("SELECT token_version FROM users").fetchone() == (1,)
    assert client.get(ME, headers=bearer(first.json()["access_token"])).status_code == 401
    for refresh_token in (first_token, second_token):
        assert client.post(AUTH + "/refresh", headers=cookie_header(refresh_token)).status_code == 401
    assert login(client).status_code == 401
    assert login(client, password=NEW_PASSWORD).status_code == 200


def test_reset_resend_cooldown_expiration_and_attempts(
    client: TestClient, database: Connection, mailer: FakeMailer,
):
    register(client)
    known = client.post(AUTH + "/forgot", json={"email": EMAIL})
    unknown = client.post(AUTH + "/forgot", json={"email": "unknown@example.com"})
    cooldown = client.post(AUTH + "/forgot", json={"email": EMAIL})
    assert known.status_code == unknown.status_code == cooldown.status_code == 202
    assert known.json() == unknown.json() == cooldown.json()
    assert len(mailer.sent) == 1

    old_code = mailer.sent[-1][1]
    database.execute("""
        UPDATE password_reset_challenges
        SET created_at = now() - interval '100 seconds', expires_at = now() - interval '1 second'
    """)
    assert verify(client, old_code).status_code == 400
    code = issue_code(client, mailer)
    assert len(mailer.sent) == 2
    assert database.execute("""
        SELECT invalidated_at IS NOT NULL FROM password_reset_challenges ORDER BY created_at
    """).fetchall() == [(True,), (False,)]

    wrong_code = f"{(int(code) + 1) % 1_000_000:06d}"
    for _ in range(5):
        assert verify(client, wrong_code).status_code == 400
    assert verify(client, code).status_code == 400
    assert database.execute(
        "SELECT attempts_used FROM password_reset_challenges WHERE invalidated_at IS NULL",
    ).fetchone() == (5,)


def test_concurrent_verify_and_reset_are_single_use(
    client: TestClient, database: Connection, mailer: FakeMailer,
):
    register(client)
    code = issue_code(client, mailer)
    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(lambda _: verify(client, code), range(2)))
        assert sorted(result.status_code for result in results) == [200, 400]
        token = next(result.json()["reset_token"] for result in results if result.status_code == 200)
        results = list(workers.map(lambda _: reset(client, token), range(2)))
    assert sorted(result.status_code for result in results) == [204, 400]
    assert database.execute("SELECT count(*) FROM password_reset_grants").fetchone() == (1,)


def test_expired_reset_grant(client: TestClient, database: Connection, mailer: FakeMailer):
    register(client)
    code = issue_code(client, mailer)
    token = verify(client, code).json()["reset_token"]
    database.execute("""
        UPDATE password_reset_grants
        SET created_at = now() - interval '2 seconds', expires_at = now() - interval '1 second'
    """)
    assert reset(client, token).status_code == 400


@pytest.mark.parametrize("endpoint", ["login", "refresh", "logout"])
def test_cookie_endpoints_require_origin_and_csrf(client: TestClient, endpoint: str):
    url = AUTH + "/" + endpoint
    assert client.post(url).status_code == 403
    assert client.post(url, headers={"Origin": ORIGIN}).status_code == 403
    assert client.post(url, headers={**CSRF, "Origin": "https://foreign.example"}).status_code == 403


def test_cookies_cors_docs_and_safe_validation(client: TestClient):
    csrf = client.options(
        AUTH + "/login",
        headers={
            "Origin": ORIGIN, "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-csrf-guard,authorization",
        },
    )
    assert csrf.status_code == 200
    assert csrf.headers["Access-Control-Allow-Origin"] == ORIGIN
    assert csrf.headers["Access-Control-Allow-Credentials"] == "true"
    assert client.options(
        AUTH + "/login",
        headers={"Origin": "https://foreign.example", "Access-Control-Request-Method": "POST"},
    ).status_code == 400

    assert register(client).status_code == 201
    response = login(client)
    refresh_cookie = SimpleCookie(response.headers["set-cookie"])[COOKIE_NAME]
    assert refresh_cookie["httponly"] and refresh_cookie["secure"]
    assert refresh_cookie["samesite"] == "lax"
    assert refresh_cookie["path"] == AUTH
    assert int(refresh_cookie["max-age"]) == 604800
    assert response.headers["Cache-Control"] == "no-store"

    secret = "sent-secret"
    invalid = client.post(AUTH + "/register", json={"email": EMAIL, "password": secret})
    assert invalid.status_code == 422 and secret not in invalid.text
    assert client.get("/api/v1/health").json() == {"healthy": True}
    assert client.get("/docs").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    assert {path.removeprefix(AUTH) for path in paths if path.startswith(AUTH + "/")} == {
        "/register", "/login", "/refresh", "/logout", "/forgot", "/reset-code/verify", "/reset-password",
    }
    assert {parameter["name"] for parameter in paths[AUTH + "/login"]["post"]["parameters"]} == {
        "X-CSRF-Guard",
    }


def test_account_and_ip_rate_limits(client: TestClient, settings: Settings):
    for _ in range(settings.auth.forgot_account_limit):
        assert client.post(AUTH + "/forgot", json={"email": EMAIL}).status_code == 202
    response = client.post(AUTH + "/forgot", json={"email": EMAIL})
    assert response.status_code == 429 and int(response.headers["Retry-After"]) > 0
    for index in range(settings.auth.forgot_ip_limit - settings.auth.forgot_account_limit):
        response = client.post(AUTH + "/forgot", json={"email": f"viewer{index}@example.com"})
        assert response.status_code == 202
    assert client.post(AUTH + "/forgot", json={"email": "another@example.com"}).status_code == 429


def test_missing_smtp_does_not_break_registration_or_login(settings: Settings, database: Connection):
    app = create_app(settings, (auth_router,), lifespan=lifespan_app)
    with TestClient(app, base_url="https://testserver") as client:
        assert client.post(AUTH + "/forgot", json={"email": EMAIL}).status_code == 503
        assert register(client).status_code == 201
        assert login(client).status_code == 200


def test_missing_database_does_not_break_health(settings: Settings):
    unavailable = settings.model_copy(update={
        "postgres": settings.postgres.model_copy(update={"port": 1, "connect_timeout_s": 1}),
    })
    app = create_app(unavailable, (auth_router, health_router), lifespan=lifespan_app)
    with TestClient(app) as client:
        response = register(client)
        assert client.get("/api/v1/health").json() == {"healthy": True}
    assert response.status_code == 503
    assert "127.0.0.1" not in response.text


def test_reset_invalidates_other_grants_and_challenges(
    client: TestClient, database: Connection, mailer: FakeMailer,
):
    register(client)
    first_code = issue_code(client, mailer)
    first_grant = verify(client, first_code).json()["reset_token"]

    def move_challenge_past_cooldown() -> None:
        database.execute("""
            UPDATE password_reset_challenges
            SET created_at = created_at - interval '100 seconds'
        """)

    move_challenge_past_cooldown()
    second_code = issue_code(client, mailer)
    second_grant = verify(client, second_code).json()["reset_token"]
    move_challenge_past_cooldown()
    current_code = issue_code(client, mailer)

    assert reset(client, first_grant).status_code == 204
    assert reset(client, second_grant).status_code == 400
    assert verify(client, current_code).status_code == 400
    assert database.execute("""
        SELECT count(*) FROM password_reset_challenges WHERE invalidated_at IS NOT NULL
    """).fetchone() == (1,)


def test_logout_with_rotated_cookie_revokes_its_successor(client: TestClient):
    register(client)
    original = cookie(login(client))
    other_family = cookie(login(client))
    rotated = cookie(client.post(AUTH + "/refresh", headers=cookie_header(original)))

    assert client.post(AUTH + "/logout", headers=cookie_header(original)).status_code == 204
    assert client.post(AUTH + "/refresh", headers=cookie_header(rotated)).status_code == 401
    assert client.post(AUTH + "/refresh", headers=cookie_header(other_family)).status_code == 200
