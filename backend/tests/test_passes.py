import json

import jwt
import pytest

from app.aws import passes
from app.aws.new_keys import make_key
from app.config import settings


def check_like_aws(signed: str, folder) -> dict:
    """What AWS does with a pass: read our public files, pick the key by name, check everything."""
    about = json.loads((folder / "about.json").read_text())
    keys = jwt.PyJWKSet.from_dict(json.loads((folder / "keys.json").read_text()))
    key = keys[jwt.get_unverified_header(signed)["kid"]]
    return jwt.decode(
        signed, key, algorithms=["ES256"], issuer=about["issuer"], audience=passes.AUDIENCE
    )


@pytest.fixture
def folders(tmp_path, monkeypatch):
    """New keys for both jobs, in use by the app."""
    for job in ("scan", "cleanup"):
        secret = make_key(passes.issuer(job), tmp_path / job)
        monkeypatch.setattr(settings, f"{job}_key", type(settings.scan_key)(secret))
    passes._key.cache_clear()
    yield tmp_path
    passes._key.cache_clear()


def test_a_pass_fits_the_published_key(folders):
    found = check_like_aws(passes.sign("scan", "ccg-1"), folders / "scan")
    assert found["sub"] == "ccg-1"
    assert 0 < found["exp"] - found["iat"] <= 300


def test_scanner_key_cannot_sign_for_cleanup(folders):
    signed = passes.sign("scan", "ccg-1")
    with pytest.raises((KeyError, jwt.InvalidTokenError)):
        check_like_aws(signed, folders / "cleanup")


def test_no_private_key_is_published(folders):
    for file in folders.rglob("*.json"):
        assert '"d"' not in file.read_text()


def test_existing_keys_are_never_replaced(folders):
    with pytest.raises(FileExistsError):
        make_key(passes.issuer("scan"), folders / "scan")


def test_live_setup_without_a_key_stops(monkeypatch):
    monkeypatch.setattr(settings, "scan_key", type(settings.scan_key)(""))
    passes._key.cache_clear()
    with pytest.raises(RuntimeError):
        passes.sign("scan", "ccg-1")
    passes._key.cache_clear()
