import base64
import email
import io
import json
import urllib.error
import urllib.parse
from datetime import timedelta

import pytest
from sqlalchemy import update

from app.config import settings
from app.database import new_session
from app.models import EmailHour
from app.services import emails, gmail
from app.services.email_limit import book_email

API = "/api/v1"


@pytest.fixture
def google(monkeypatch):
    """Pretends to be Google, and remembers what it was asked."""
    asked = []

    def answer(request, timeout):
        asked.append(request)
        if request.full_url == gmail.TOKEN_URL:
            return io.BytesIO(b'{"access_token": "for-one-hour", "expires_in": 3600}')
        return io.BytesIO(b'{"id": "1"}')

    monkeypatch.setattr(gmail.urllib.request, "urlopen", answer)
    monkeypatch.setattr(settings, "gmail_client_id", "our-app")
    monkeypatch.setitem(gmail._access, "until", 0.0)
    return asked


def test_email_goes_out_through_gmail(google):
    emails.deliver("riya@example.com", "₹759 wasted", "Hello Riya")
    emails.deliver("arjun@example.com", "Second", "Hello Arjun")

    token, first, second = google  # one access token is enough for both
    assert urllib.parse.parse_qs(token.data.decode())["grant_type"] == ["refresh_token"]
    assert first.get_header("Authorization") == "Bearer for-one-hour"
    raw = base64.urlsafe_b64decode(json.loads(first.data)["raw"])
    message = email.message_from_bytes(raw, policy=email.policy.default)
    assert (message["To"], message["Subject"]) == ("riya@example.com", "₹759 wasted")
    assert message.get_content().strip() == "Hello Riya"
    assert second.full_url == gmail.SEND_URL


def test_refusal_from_google_does_not_break_the_page(google, monkeypatch):
    def refuse(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 400, "invalid_grant", {}, None)

    monkeypatch.setattr(gmail.urllib.request, "urlopen", refuse)
    emails.send_email("riya@example.com", "Hello", "Text")  # logged, not raised


def test_limit_counts_the_last_24_hours():
    def hours_pass(db, hours):
        db.execute(update(EmailHour).values(hour=EmailHour.hour - timedelta(hours=hours)))
        db.commit()

    with new_session() as db:
        assert [book_email(db, 2) for _ in range(3)] == [True, True, False]
        assert book_email(db, 3)  # account emails have a higher limit than alerts
        hours_pass(db, 23)
        assert not book_email(db, 3)  # also when it is already the next day
        hours_pass(db, 2)
        assert book_email(db, 1)


def test_full_day_answers_the_same_for_every_address(client, log_in, outbox, monkeypatch):
    log_in("riya@example.com")
    with new_session() as db:
        while book_email(db, 5):
            pass
    monkeypatch.setattr("app.api.auth.ACCOUNTS", 5)
    for address in ("riya@example.com", "nobody@example.com"):
        for page in ("signup", "forgot-password"):
            response = client.post(f"{API}/auth/{page}", json={"email": address})
            assert response.status_code == 429 and "tomorrow" in response.json()["detail"]
    assert outbox == []
