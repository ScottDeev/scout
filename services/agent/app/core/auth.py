"""Who is calling (TECH_SPEC §11.1).

- AUTH_MODE=clerk (production): the frontend sends Clerk's session token (a JWT signed with RS256). We check
  its signature against Clerk's published public keys (JWKS, cached), its issuer, its expiry and not-before
  times (with a little clock leeway), and its `azp` claim: the origin it was issued to must be our frontend,
  so a token minted for another site is useless here. The user id is `sub`.
- AUTH_MODE=dev accepts `Authorization: Bearer dev:<user id>`, for local work and tests. The service refuses
  to start with it in production (check_auth_config).
"""
import asyncio
import re
import time
from typing import Any

import httpx
import jwt
from fastapi import Header, HTTPException, status

from app.core.config import Settings, get_settings

DEV_TOKEN = re.compile(r"^dev:([A-Za-z0-9_\-]{1,64})$")
LEEWAY_SECONDS = 30
JWKS_TTL_SECONDS = 3600
JWKS_MIN_REFRESH_SECONDS = 60       # an unknown key id may mean Clerk rotated keys: refetch, but not on every call


def check_auth_config(settings: Settings) -> None:
    if settings.auth_mode == "dev" and settings.environment == "production":
        raise RuntimeError("AUTH_MODE=dev is not allowed in production")
    if settings.auth_mode == "clerk" and not settings.clerk_issuer:
        raise RuntimeError("AUTH_MODE=clerk needs CLERK_ISSUER")


class Jwks:
    """Clerk's public signing keys, fetched once and cached."""

    def __init__(self, url: str):
        self.url = url
        self._keys: dict[str, Any] = {}
        self._fetched = 0.0
        self._lock = asyncio.Lock()

    async def key(self, kid: str) -> Any:
        if kid not in self._keys or time.monotonic() - self._fetched > JWKS_TTL_SECONDS:
            await self._refresh(force=kid not in self._keys)
        if kid not in self._keys:
            raise unauthorized("invalid token")
        return self._keys[kid]

    async def _refresh(self, force: bool) -> None:
        async with self._lock:
            if force and time.monotonic() - self._fetched < JWKS_MIN_REFRESH_SECONDS and self._keys:
                return
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.get(self.url)
                response.raise_for_status()
            self._keys = {k["kid"]: jwt.PyJWK(k).key for k in response.json()["keys"] if "kid" in k}
            self._fetched = time.monotonic()


_jwks: dict[str, Jwks] = {}


def jwks_for(issuer: str) -> Jwks:
    url = issuer.rstrip("/") + "/.well-known/jwks.json"
    return _jwks.setdefault(url, Jwks(url))


async def verify_clerk_token(token: str, settings: Settings) -> str:
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError:
        raise unauthorized("invalid token") from None
    if header.get("alg") != "RS256" or "kid" not in header:     # never let the token pick a weaker algorithm
        raise unauthorized("invalid token")
    key = await jwks_for(settings.clerk_issuer).key(header["kid"])
    try:
        claims = jwt.decode(token, key, algorithms=["RS256"], issuer=settings.clerk_issuer.rstrip("/"),
                            leeway=LEEWAY_SECONDS, options={"require": ["exp", "iat", "sub", "iss"]})
    except jwt.ExpiredSignatureError:
        raise unauthorized("token expired") from None
    except jwt.PyJWTError:
        raise unauthorized("invalid token") from None
    azp = claims.get("azp")
    if azp is not None and azp not in settings.clerk_authorized_parties:
        raise unauthorized("invalid token")
    return claims["sub"]


def unauthorized(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"})


async def current_user(authorization: str | None = Header(default=None)) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise unauthorized("sign in first")
    token = authorization.removeprefix("Bearer ").strip()
    settings = get_settings()
    if settings.auth_mode == "clerk":
        return await verify_clerk_token(token, settings)
    match = DEV_TOKEN.match(token)
    if match is None:
        raise unauthorized("invalid token")
    return match.group(1)
