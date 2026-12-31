"""Exercise the real mock_uss scope decorator and its incoming interaction log."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path


def _exercise(directory: Path) -> None:
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    from monitoring.mock_uss.app import webapp
    from monitoring.mock_uss.logging import query_type
    from monitoring.monitorlib.auth_validation import requires_scope_decorator
    from monitoring.monitorlib.fetch import QueryType

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = key.public_key().public_bytes(
        Encoding.PEM, PublicFormat.SubjectPublicKeyInfo
    )
    authorize = requires_scope_decorator(public.decode(), "receiver")

    @webapp.get("/uss/flights")
    @query_type(QueryType.F3411v22aUSSSearchFlights)
    @authorize("rid.display_provider")
    def search():
        return {"flights": []}

    @webapp.get("/uss/flights/flight/details")
    @query_type(QueryType.F3411v22aUSSGetFlightDetails)
    @authorize("rid.display_provider")
    def details():
        return {"details": {"id": "flight"}}

    with webapp.test_client() as client:
        for path in ("/uss/flights", "/uss/flights/flight/details"):
            for overrides, status, expected in (
                ({}, 200, True),
                ({"aud": "other"}, 401, False),
                ({"exp": 1}, 401, False),
                ({"scope": "rid.service_provider"}, 403, False),
                ({"exp": None}, 200, False),
                ({"iss": None}, 200, False),
            ):
                claims = {
                    "iss": "authority",
                    "sub": "observer",
                    "scope": "rid.display_provider",
                    "aud": "receiver",
                    "exp": int(time.time()) + 120,
                    **overrides,
                }
                token = jwt.encode(
                    {k: v for k, v in claims.items() if v is not None},
                    key,
                    algorithm="RS256",
                )
                before = set(directory.glob("*.json"))
                response = client.get(
                    path, headers={"Authorization": "Bearer " + token}
                )
                assert response.status_code == status
                [record] = set(directory.glob("*.json")) - before
                data = record.read_text()
                assert token not in data
                item = json.loads(data)
                assert "Authorization" not in item["query"]["request"]["headers"]
                identity = (
                    {"issuer": "authority", "subject": "observer"} if expected else None
                )
                assert item.get("authenticated_rid_client") == identity


# This test is AI-generated and has not been closely inspected by a human.
def test_rid_receiver_identity_and_redaction(tmp_path: Path):
    # mock_uss registers routes, hooks and gevent patches at import time.
    # Isolate that state from the rest of the test suite.
    subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), str(tmp_path)],
        env={
            **os.environ,
            "MOCK_USS_SERVICES": "interaction_logging",
            "MOCK_USS_INTERACTIONS_LOG_DIR": str(tmp_path),
            "PYTHONPATH": str(Path(__file__).resolve().parents[3]),
        },
        check=True,
    )


if __name__ == "__main__":
    _exercise(Path(sys.argv[1]))
