from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

_hasher = PasswordHasher()  # argon2id

# Checked when the email is unknown, so that login takes the same time either way
# and does not reveal who has an account.
_UNKNOWN_USER_HASH = _hasher.hash("no user has this password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def password_matches(password: str, stored_hash: str | None) -> bool:
    try:
        _hasher.verify(stored_hash or _UNKNOWN_USER_HASH, password)
    except VerifyMismatchError:
        return False
    return stored_hash is not None
