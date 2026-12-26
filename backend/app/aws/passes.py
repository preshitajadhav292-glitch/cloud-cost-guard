"""Signed passes that prove to a user's AWS account that a request comes from us.

A pass says who we are and carries the user's own code. We sign it with a private key, and AWS
checks it against the public key on our website. So we need no AWS account and no AWS keys.
"""

import base64
from datetime import UTC, datetime, timedelta
from functools import cache
from typing import Literal

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import load_der_private_key

from app.config import settings

Job = Literal["scan", "cleanup"]  # each has its own key, so the scanner can never clean up

AUDIENCE = "sts.amazonaws.com"
LIFETIME = timedelta(minutes=5)


def issuer(job: Job) -> str:
    return f"{settings.aws_issuer}/{job}"


def key_id(public_key: ec.EllipticCurvePublicKey) -> str:
    """A short name for a key, so AWS knows which public key to check a pass against."""
    return f"{public_key.public_numbers().x:064x}"[:16]


@cache
def _key(job: Job) -> ec.EllipticCurvePrivateKey:
    secret = {"scan": settings.scan_key, "cleanup": settings.cleanup_key}[job].get_secret_value()
    if secret:
        return load_der_private_key(base64.b64decode(secret), password=None)
    if settings.sample_data:
        return ec.generate_private_key(ec.SECP256R1())
    raise RuntimeError(f"The {job} key is missing. Make one with: python -m app.aws.new_keys")


def sign(job: Job, code: str) -> str:
    now = datetime.now(UTC)
    key = _key(job)
    return jwt.encode(
        {"iss": issuer(job), "aud": AUDIENCE, "sub": code, "iat": now, "exp": now + LIFETIME},
        key,
        algorithm="ES256",
        headers={"kid": key_id(key.public_key())},
    )
