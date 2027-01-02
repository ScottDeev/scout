"""Clerk session tokens (TECH_SPEC §11.1), checked against a fake Clerk: keys we generate, a JWKS served by
respx. No network, no Clerk account."""
import base64
import hashlib
import hmac
import json
import time

import httpx
import jwt
import pytest
import respx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException

from app.core import auth
from app.core.config import Settings

ISSUER = "https://scout-test.clerk.accounts.dev"
JWKS_URL = f"{ISSUER}/.well-known/jwks.json"
FRONTEND = "http://localhost:3000"
SETTINGS = Settings(auth_mode="clerk", clerk_issuer=ISSUER, clerk_authorized_parties=[FRONTEND])


def new_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def jwk(private, kid):
    return {**jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key(), as_dict=True), "kid": kid, "use": "sig"}


def token(private, kid="k1", **claims):
    now = int(time.time())
    body = {"sub": "user_abc", "iss": ISSUER, "iat": now, "nbf": now, "exp": now + 60, "azp": FRONTEND, **claims}
    return jwt.encode(body, private, algorithm="RS256", headers={"kid": kid})


@pytest.fixture(autouse=True)
def fresh_cache():
    auth._jwks.clear()
    yield
    auth._jwks.clear()


KEY = new_key()


@pytest.fixture
def clerk():
    with respx.mock(assert_all_called=False) as mock:
        route = mock.get(JWKS_URL).mock(return_value=httpx.Response(200, json={"keys": [jwk(KEY, "k1")]}))
        yield route


async def verify(tok):
    return await auth.verify_clerk_token(tok, SETTINGS)


async def rejected(tok) -> str:
    with pytest.raises(HTTPException) as caught:
        await verify(tok)
    assert caught.value.status_code == 401
    return caught.value.detail


async def test_a_valid_token_gives_the_user_id(clerk):
    assert await verify(token(KEY)) == "user_abc"
    assert await verify(token(KEY)) == "user_abc"
    assert clerk.call_count == 1                                    # the keys are cached


async def test_an_expired_token_is_rejected(clerk):
    past = int(time.time()) - 600
    assert await rejected(token(KEY, iat=past, nbf=past, exp=past + 60)) == "token expired"


@pytest.mark.parametrize("claims", [{"iss": "https://evil.example"}, {"azp": "https://evil.example"}])
async def test_tokens_for_someone_else_are_rejected(clerk, claims):
    await rejected(token(KEY, **claims))


async def test_a_token_without_a_user_is_rejected(clerk):
    now = int(time.time())
    await rejected(jwt.encode({"iss": ISSUER, "iat": now, "exp": now + 60, "azp": FRONTEND}, KEY,
                              algorithm="RS256", headers={"kid": "k1"}))


async def test_a_token_signed_by_another_key_is_rejected(clerk):
    await rejected(token(new_key(), kid="k1"))                     # right key id, wrong signature


def forge(alg: str, secret: bytes | None) -> str:
    """A hand-built token: PyJWT itself refuses to sign HS256 with an RSA public key."""
    def b64(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()
    now = int(time.time())
    head = b64(json.dumps({"alg": alg, "kid": "k1", "typ": "JWT"}).encode())
    body = b64(json.dumps({"sub": "admin", "iss": ISSUER, "iat": now, "exp": now + 60, "azp": FRONTEND}).encode())
    signature = b64(hmac.new(secret, f"{head}.{body}".encode(), hashlib.sha256).digest()) if secret else ""
    return f"{head}.{body}.{signature}"


async def test_the_token_cannot_choose_a_weaker_algorithm(clerk):
    public_pem = KEY.public_key().public_bytes(serialization.Encoding.PEM,
                                               serialization.PublicFormat.SubjectPublicKeyInfo)
    await rejected(forge("HS256", public_pem))      # the classic "public key as HMAC secret" attack
    await rejected(forge("none", None))


async def test_rotated_keys_are_fetched_but_not_on_every_request(clerk):
    rotated = new_key()
    await verify(token(KEY))                                        # first fetch
    clerk.mock(return_value=httpx.Response(200, json={"keys": [jwk(KEY, "k1"), jwk(rotated, "k2")]}))
    await rejected(token(rotated, kid="k2"))                        # just fetched: don't hammer Clerk
    assert clerk.call_count == 1
    auth.jwks_for(ISSUER)._fetched -= auth.JWKS_MIN_REFRESH_SECONDS + 1
    assert await verify(token(rotated, kid="k2")) == "user_abc"     # a minute later: refetch finds the new key
    assert clerk.call_count == 2


def test_clerk_mode_needs_an_issuer():
    with pytest.raises(RuntimeError, match="CLERK_ISSUER"):
        auth.check_auth_config(Settings(auth_mode="clerk", clerk_issuer=None))
