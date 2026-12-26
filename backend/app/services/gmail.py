"""Sends an email with Gmail's web API.

Google gave us a long-lived refresh token that can only send. We trade it for an access token,
which works for an hour, and send with that.
"""

import base64
import json
import time
import urllib.parse
import urllib.request
from email.message import EmailMessage

from app.config import settings

TOKEN_URL = "https://oauth2.googleapis.com/token"
SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"

_access = {"token": "", "until": 0.0}


def _post(url: str, body: bytes, headers: dict[str, str]) -> dict:
    # A refusal raises HTTPError, which is an OSError like every other connection problem.
    request = urllib.request.Request(url, data=body, headers=headers)
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)


def _access_token() -> str:
    if time.monotonic() >= _access["until"]:
        form = {
            "grant_type": "refresh_token",
            "client_id": settings.gmail_client_id,
            "client_secret": settings.gmail_client_secret.get_secret_value(),
            "refresh_token": settings.gmail_refresh_token.get_secret_value(),
        }
        answer = _post(TOKEN_URL, urllib.parse.urlencode(form).encode(), {})
        _access["token"] = answer["access_token"]
        _access["until"] = time.monotonic() + answer["expires_in"] - 60
    return _access["token"]


def send(message: EmailMessage) -> None:
    body = json.dumps({"raw": base64.urlsafe_b64encode(message.as_bytes()).decode()}).encode()
    headers = {"Authorization": f"Bearer {_access_token()}", "Content-Type": "application/json"}
    _post(SEND_URL, body, headers)
