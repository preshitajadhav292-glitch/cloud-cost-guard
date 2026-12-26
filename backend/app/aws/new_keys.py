"""Makes the keys that sign our passes. Run it once, before going live:

    python -m app.aws.new_keys https://OUR-SITE.netlify.app/aws ../frontend/public/aws

It writes the public halves into the website, where AWS reads them, and prints the private halves.
"""

import base64
import json
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from jwt.algorithms import ECAlgorithm

from app.aws.passes import key_id


def make_key(address: str, folder: Path) -> str:
    """Write the two public files that AWS reads, and return the private key."""
    key = ec.generate_private_key(ec.SECP256R1())
    public = ECAlgorithm.to_jwk(key.public_key(), as_dict=True)
    public |= {"kid": key_id(key.public_key()), "use": "sig", "alg": "ES256"}
    about = {
        "issuer": address,
        "jwks_uri": f"{address}/keys.json",
        "response_types_supported": ["id_token"],
        "subject_types_supported": ["public"],
        "id_token_signing_alg_values_supported": ["ES256"],
        "claims_supported": ["iss", "sub", "aud", "iat", "exp"],
    }
    folder.mkdir(parents=True)  # stops here if keys exist, because new ones would break every role
    (folder / "about.json").write_text(json.dumps(about, indent=2) + "\n")
    (folder / "keys.json").write_text(json.dumps({"keys": [public]}, indent=2) + "\n")
    secret = key.private_bytes(Encoding.DER, PrivateFormat.PKCS8, NoEncryption())
    return base64.b64encode(secret).decode()


if __name__ == "__main__":
    address, folder = sys.argv[1].rstrip("/"), Path(sys.argv[2])
    print("# Secret. Put these in the .env file on the server, and nowhere else.")
    for job in ("scan", "cleanup"):
        print(f"{job.upper()}_KEY={make_key(f'{address}/{job}', folder / job)}")
