"""Asks Google, once, for permission to send email from our Gmail account.

Run it on your laptop with plain Python. Nothing needs to be installed:

    python3 backend/dev/gmail_login.py

It opens Google in your browser. Sign in with the app's own Gmail account, not your personal one.
It then prints three secrets for the server.
"""

import getpass
import hashlib
import json
import secrets
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from base64 import urlsafe_b64encode
from http.server import BaseHTTPRequestHandler, HTTPServer

SEND_ONLY = "https://www.googleapis.com/auth/gmail.send"  # it cannot read the inbox


def wait_for_google(server: HTTPServer, state: str) -> str:
    """Google sends the browser back to this small server, with a code in the address."""
    answer = {}

    class Answer(BaseHTTPRequestHandler):
        def do_GET(self):
            query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
            ours = query.get("state") == state
            if ours:
                answer.update(query)
            self.send_response(200 if ours else 404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            if ours:
                self.wfile.write(b"Done. You can close this tab and go back to the terminal.")

        def log_message(self, *_):
            pass  # the address holds the code, so it is never printed

    server.RequestHandlerClass = Answer
    while not answer:  # browsers also ask for an icon
        server.handle_request()
    if "code" not in answer:
        raise SystemExit(f"Google said no: {answer.get('error')}")
    return answer["code"]


def main() -> None:
    client_id = input("Client ID: ").strip()
    client_secret = getpass.getpass("Client secret (it stays hidden while you paste): ").strip()

    server = HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    back_here = f"http://127.0.0.1:{server.server_port}"
    state, proof = secrets.token_urlsafe(16), secrets.token_urlsafe(48)
    challenge = urlsafe_b64encode(hashlib.sha256(proof.encode()).digest()).decode().rstrip("=")
    question = {
        "client_id": client_id,
        "redirect_uri": back_here,
        "response_type": "code",
        "scope": SEND_ONLY,
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    address = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(question)
    print(f"\nOpening your browser. If nothing happens, open this address yourself:\n{address}\n")
    webbrowser.open(address)
    code = wait_for_google(server, state)

    form = {
        "client_id": client_id,
        "client_secret": client_secret,
        "code": code,
        "code_verifier": proof,
        "grant_type": "authorization_code",
        "redirect_uri": back_here,
    }
    body = urllib.parse.urlencode(form).encode()
    try:
        with urllib.request.urlopen("https://oauth2.googleapis.com/token", body) as response:
            answer = json.load(response)
    except urllib.error.HTTPError as error:
        raise SystemExit(f"Google refused: {error.read().decode()}") from None
    print("Secrets. Put them in the server's settings, and nowhere else:\n")
    print(f"GMAIL_CLIENT_ID={client_id}")
    print(f"GMAIL_CLIENT_SECRET={client_secret}")
    print(f"GMAIL_REFRESH_TOKEN={answer['refresh_token']}")


if __name__ == "__main__":
    main()
