import re
import ssl

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import settings
from app.database import engine
from app.main import app
from app.services import emails

API = "/api/v1"
EMAIL = {"email": "riya@example.com"}
DETAILS = {"full_name": "Riya", "password": "correct horse battery"}
LOGIN = EMAIL | {"password": DETAILS["password"]}


def token_in(message) -> str:
    return re.search(r"#token=(\S+)", message[2]).group(1)


@pytest.fixture
def riya(client, outbox):
    """Riya has signed up and confirmed her email, but is not logged in."""
    client.post(f"{API}/auth/signup", json=EMAIL)
    client.post(f"{API}/auth/verify-email", json=DETAILS | {"token": token_in(outbox.pop())})


def test_signup_verify_login_logout(client, outbox):
    assert client.post(f"{API}/auth/signup", json=EMAIL).status_code == 202
    assert client.post(f"{API}/auth/login", json=LOGIN).status_code == 401  # not confirmed yet

    link = DETAILS | {"token": token_in(outbox[0])}
    assert client.post(f"{API}/auth/verify-email", json=link).status_code == 200
    assert client.post(f"{API}/auth/verify-email", json=link).status_code == 400  # works once

    response = client.post(f"{API}/auth/login", json=LOGIN)
    assert response.status_code == 200
    assert "password" not in response.text
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie

    assert client.get(f"{API}/me").json()["email"] == EMAIL["email"]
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
    again, new = {"email": "RIYA@example.com"}, {"email": "new@example.com"}
    assert (
        client.post(f"{API}/auth/signup", json=again).json()
        == client.post(f"{API}/auth/signup", json=new).json()
    )
    assert "already" in outbox[0][1]
    assert client.post(f"{API}/auth/login", json=LOGIN).status_code == 200


def test_only_the_inbox_owner_chooses_the_password(client, outbox):
    client.post(f"{API}/auth/signup", json=EMAIL)
    stranger = EMAIL | {"full_name": "Stranger", "password": "set by a stranger"}
    client.post(f"{API}/auth/signup", json=stranger)
    first, second = (token_in(message) for message in outbox)
    assert client.post(f"{API}/auth/verify-email", json=DETAILS | {"token": second}).is_success
    assert client.post(f"{API}/auth/login", json=LOGIN).json()["full_name"] == "Riya"
    guess = LOGIN | {"password": stranger["password"]}
    assert client.post(f"{API}/auth/login", json=guess).status_code == 401

    # The other link is still in the inbox, but it cannot change an account that is in use.
    late = DETAILS | {"token": first, "password": "another password"}
    assert client.post(f"{API}/auth/verify-email", json=late).status_code == 400
    assert client.post(f"{API}/auth/login", json=LOGIN).status_code == 200


def test_a_stranger_cannot_block_the_password_reset(new_client, riya, outbox):
    forgot = f"{API}/auth/forgot-password"
    stranger = TestClient(app, base_url="https://api.test", client=("203.0.113.9", 1))
    assert [stranger.post(forgot, json=EMAIL).status_code for _ in range(6)] == [202] * 5 + [429]
    assert new_client().post(forgot, json=EMAIL).status_code == 202
    assert len(outbox) == 6


def test_mail_server_must_prove_who_it_is(monkeypatch):
    checked = {}

    class PretendServer:
        def __init__(self, *_, **__): ...
        def __enter__(self):
            return self

        def __exit__(self, *_): ...
        def starttls(self, context=None):
            checked["name"] = context.check_hostname
            checked["certificate"] = context.verify_mode == ssl.CERT_REQUIRED

        def send_message(self, _): ...

    monkeypatch.setattr(settings, "smtp_tls", True)  # the laptop setup switches it off
    monkeypatch.setattr(emails.smtplib, "SMTP", PretendServer)
    emails.deliver("riya@example.com", "Hello", "Hello")
    assert checked == {"name": True, "certificate": True}


def test_reset_password_logs_out_everywhere(client, new_client, riya, outbox):
    laptop = new_client()
    laptop.post(f"{API}/auth/login", json=LOGIN)
    assert laptop.get(f"{API}/me").status_code == 200

    for _ in range(2):
        client.post(f"{API}/auth/forgot-password", json=EMAIL)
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
    known = client.post(f"{API}/auth/forgot-password", json=EMAIL)
    unknown = client.post(f"{API}/auth/forgot-password", json={"email": "nobody@example.com"})
    assert known.json() == unknown.json()
    assert len(outbox) == 1


def test_links_cannot_be_swapped_between_purposes(client, outbox):
    client.post(f"{API}/auth/signup", json=EMAIL)
    swapped = {"token": token_in(outbox[0]), "password": "a brand new password"}
    assert client.post(f"{API}/auth/reset-password", json=swapped).status_code == 400


def test_expired_links_and_sessions_are_refused(client, riya, outbox):
    client.post(f"{API}/auth/login", json=LOGIN)
    client.post(f"{API}/auth/forgot-password", json=EMAIL)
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


@pytest.mark.parametrize("change", [{"password": "short"}, {"full_name": "   "}])
def test_bad_signup_details_are_refused(client, outbox, change):
    assert client.post(f"{API}/auth/signup", json={"email": "not-an-email"}).status_code == 422
    client.post(f"{API}/auth/signup", json=EMAIL)
    link = DETAILS | {"token": token_in(outbox[0])}
    assert client.post(f"{API}/auth/verify-email", json=link | change).status_code == 422
    assert client.post(f"{API}/auth/verify-email", json=link).status_code == 200  # still works
