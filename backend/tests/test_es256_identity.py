"""Tokens from an identity provider that signs with ES256 (e.g. Supabase Auth) verify only against the pinned public key."""
import time

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from google.auth import crypt, jwt

from main import app


def pem(key):
    return key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


def mint(signer, issuer="fixture-issuer", audience="fixture-audience", sites="*", role="admin", extra=None, header=None):
    now = int(time.time())
    payload = dict(iss=issuer, aud=audience, sub="es-user", exp=now + 600, iat=now,
                   app_metadata={"tenant_id": "es-tenant", "regen_role": role, "regen_sites": sites})
    payload.update(extra or {})
    return jwt.encode(signer, payload, header=header).decode()


@pytest.fixture
def pinned_ec(signing_key, tmp_path, monkeypatch):
    key = ec.generate_private_key(ec.SECP256R1())
    path = tmp_path / "ec-public.pem"
    path.write_bytes(pem(key))
    monkeypatch.setenv("REGEN_AUTH_CERT_FILE", str(path))
    return key


def call(token):
    return TestClient(app).get("/v1/sites", headers={"Authorization": "Bearer " + token}).status_code


def test_es256_token_signed_by_the_pinned_key_is_accepted(pinned_ec):
    assert call(mint(crypt.ES256Signer.from_string(pinned_ec.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()), "kid-1"), header={"kid": "kid-1"})) == 200


def test_es256_token_from_any_other_key_is_refused(pinned_ec):
    other = ec.generate_private_key(ec.SECP256R1())
    signer = crypt.ES256Signer.from_string(other.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    assert call(mint(signer)) == 401


def test_claims_are_still_verified_for_es256(pinned_ec):
    signer = crypt.ES256Signer.from_string(pinned_ec.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    assert call(mint(signer, issuer="https://someone-else.example")) == 401
    assert call(mint(signer, audience="not-us")) == 401
    assert call(mint(signer, extra={"exp": int(time.time()) - 5})) == 401
    assert call(mint(signer, sites=[])) == 403
    assert call(mint(signer, role="owner")) == 403


def test_an_rs256_token_cannot_be_checked_against_an_ec_key_and_hs256_is_refused(pinned_ec, signing_key):
    assert call(mint(crypt.RSASigner(signing_key))) == 401
    assert call(jwt.encode(crypt.RSASigner(signing_key), {"sub": "x"}).decode().replace("RS256", "HS256")) == 401
    # The unsigned "none" algorithm is never acceptable.
    import base64, json
    seg = lambda o: base64.urlsafe_b64encode(json.dumps(o).encode()).rstrip(b"=").decode()
    assert call(seg({"alg": "none", "typ": "JWT"}) + "." + seg({"iss": "fixture-issuer", "aud": "fixture-audience"}) + ".") == 401
