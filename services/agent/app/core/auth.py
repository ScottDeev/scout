"""Who is calling (TECH_SPEC §11.1). Step 3.4 has the dev mode only; Clerk JWT checks arrive in step 3.5.

AUTH_MODE=dev accepts `Authorization: Bearer dev:<user id>`. The service refuses to start with it in
production (check_auth_config), so a forgotten setting can't open every account to anyone.
"""
import re

from fastapi import Header, HTTPException, status

from app.core.config import Settings, get_settings

DEV_TOKEN = re.compile(r"^dev:([A-Za-z0-9_\-]{1,64})$")


def check_auth_config(settings: Settings) -> None:
    if settings.auth_mode == "dev" and settings.environment == "production":
        raise RuntimeError("AUTH_MODE=dev is not allowed in production")
    if settings.auth_mode == "clerk":
        raise RuntimeError("AUTH_MODE=clerk arrives in step 3.5")


def unauthorized(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"})


async def current_user(authorization: str | None = Header(default=None)) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise unauthorized("sign in first")
    token = authorization.removeprefix("Bearer ").strip()
    if get_settings().auth_mode == "dev":
        match = DEV_TOKEN.match(token)
        if match is None:
            raise unauthorized("invalid token")
        return match.group(1)
    raise unauthorized("invalid token")
