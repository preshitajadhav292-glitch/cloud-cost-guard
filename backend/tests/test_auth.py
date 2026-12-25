import re

import pytest
from sqlalchemy import text

from app.config import settings
from app.database import engine

API = "/api/v1"
RIYA = {"full_name": "Riya", "email": "riya@example.com", "password": "correct horse battery"}
LOGIN = {"email": RIYA["email"], "password": RIYA["password"]}


def token_in(message) -> str:
    return re.search(r"#token=(\S+)", message[2]).group(1)


@pytest.fixture
def riya(client, outbox):
    """Riya has signed up and confirmed her email, but is not logged in."""
    client.post(f"{API}/auth/signup", json=RIYA)
    client.post(f"{API}/auth/verify-email", json={"token": token_in(outbox.pop())})
    return RIYA


def test_signup_verify_login_logout(client, outbox):
    assert client.post(f"{API}/auth/signup", json=RIYA).status_code == 202
    assert client.post(f"{API}/auth/login", json=LOGIN).status_code == 403  # not confirmed yet

    link = {"token": token_in(outbox[0])}
    assert client.post(f"{API}/auth/verify-email", json=link).status_code == 200
    assert client.post(f"{API}/auth/verify-email", json=link).status_code == 400  # works once

    response = client.post(f"{API}/auth/login", json=LOGIN)
    assert response.status_code == 200
    assert "password" not in response.text
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie

    assert client.get(f"{API}/me").json()["email"] == RIYA["email"]
    stolen_cookie = client.cookies["session"]
    assert client.post(f"{API}/auth/logout").status_code == 204
    client.cookies.set("session", stolen_cookie)
    assert client.get(f"{API}/me").status_code == 401  # the old cookie is dead, not just forgotten


def test_wrong_password_and_unknown_email_look_the_same(client, riya):
    wrong = client.post(f"{API}/auth/login", json=LOGIN | {"password": "not the password"})
    unknown = client.post(f"{API}/auth/login", json=LOGIN | {"email": "nobody@example.com"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_signup_does_not_reveal_or_change_an_existing_account(client, riya, outbox):
    again = RIYA | {"email": "RIYA@example.com", "password": "a different password"}
    new = RIYA | {"email": "new@example.com"}
    assert (
        client.post(f"{API}/auth/signup", json=again).json()
        == client.post(f"{API}/auth/signup", json=new).json()
    )
    assert "already" in outbox[0][1]
    assert client.post(f"{API}/auth/login", json=LOGIN).status_code == 200


def test_unconfirmed_signup_can_be_taken_over_by_the_inbox_owner(client, outbox):
    client.post(f"{API}/auth/signup", json=RIYA | {"password": "set by a stranger"})
    client.post(f"{API}/auth/signup", json=RIYA)
    old, new = (token_in(message) for message in outbox)
    assert client.post(f"{API}/auth/verify-email", json={"token": old}).status_code == 400
    assert client.post(f"{API}/auth/verify-email", json={"token": new}).status_code == 200
    assert client.post(f"{API}/auth/login", json=LOGIN).status_code == 200


def test_reset_password_logs_out_everywhere(client, new_client, riya, outbox):
    laptop = new_client()
    laptop.post(f"{API}/auth/login", json=LOGIN)
    assert laptop.get(f"{API}/me").status_code == 200

    for _ in range(2):
        client.post(f"{API}/auth/forgot-password", json={"email": RIYA["email"]})
    first, second = (token_in(message) for message in outbox)
    new = {"token": first, "password": "a brand new password"}
    assert client.post(f"{API}/auth/reset-password", json=new).status_code == 200
    assert client.post(f"{API}/auth/reset-password", json=new).status_code == 400
    other_link = new | {"token": second}
    assert client.post(f"{API}/auth/reset-password", json=other_link).status_code == 400

    assert laptop.get(f"{API}/me").status_code == 401
    assert client.post(f"{API}/auth/login", json=LOGIN).status_code == 401
    good = LOGIN | {"password": new["password"]}
    assert client.post(f"{API}/auth/login", json=good).status_code == 200


def test_forgot_password_does_not_reveal_accounts(client, riya, outbox):
    known = client.post(f"{API}/auth/forgot-password", json={"email": RIYA["email"]})
    unknown = client.post(f"{API}/auth/forgot-password", json={"email": "nobody@example.com"})
    assert known.json() == unknown.json()
    assert len(outbox) == 1


def test_links_cannot_be_swapped_between_purposes(client, outbox):
    client.post(f"{API}/auth/signup", json=RIYA)
    swapped = {"token": token_in(outbox[0]), "password": "a brand new password"}
    assert client.post(f"{API}/auth/reset-password", json=swapped).status_code == 400


def test_expired_links_and_sessions_are_refused(client, riya, outbox):
    client.post(f"{API}/auth/login", json=LOGIN)
    client.post(f"{API}/auth/forgot-password", json={"email": RIYA["email"]})
    with engine.begin() as connection:
        connection.execute(text("UPDATE sessions SET expires_at = now()"))
        connection.execute(text("UPDATE email_tokens SET expires_at = now()"))
    assert client.get(f"{API}/me").status_code == 401
    late = {"token": token_in(outbox[0]), "password": "a brand new password"}
    assert client.post(f"{API}/auth/reset-password", json=late).status_code == 400


def test_sixth_login_attempt_is_blocked(client, riya):
    wrong = LOGIN | {"password": "guess"}
    codes = [client.post(f"{API}/auth/login", json=wrong).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]


def test_nothing_secret_is_stored_as_plain_text(client, riya):
    client.post(f"{API}/auth/login", json=LOGIN)
    with engine.connect() as connection:
        password_hash = connection.scalar(text("SELECT password_hash FROM users"))
        token_hash = connection.scalar(text("SELECT token_hash FROM sessions"))
    assert password_hash.startswith("$argon2id$")
    assert client.cookies["session"].encode() not in bytes(token_hash)


def test_another_website_cannot_use_the_login(client, riya):
    client.post(f"{API}/auth/login", json=LOGIN)
    other = client.post(f"{API}/auth/logout", headers={"Origin": "https://evil.example"})
    ours = client.post(f"{API}/auth/logout", headers={"Origin": settings.frontend_origin})
    assert (other.status_code, ours.status_code) == (403, 204)


@pytest.mark.parametrize(
    "change", [{"password": "short"}, {"email": "not-an-email"}, {"full_name": "   "}]
)
def test_bad_signup_details_are_refused(client, change):
    assert client.post(f"{API}/auth/signup", json=RIYA | change).status_code == 422
