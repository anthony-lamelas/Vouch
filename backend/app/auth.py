"""Supabase Auth JWT verification for the recruiter persona."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated, Any

import jwt
from fastapi import Depends, HTTPException, Request, status
from jwt import PyJWKClient

from app.config import Settings, get_settings


@dataclass(frozen=True)
class CurrentUser:
    id: str
    email: str
    name: str


def _name_from_claims(claims: dict[str, Any], email: str, settings: Settings) -> str:
    """Display name: the demo team's configured name wins, then the auth profile, then the
    email ('milesjuddporter@…' would otherwise read 'Milesjuddporter')."""
    from app.services.ownership import demo_team, name_from_email

    configured = demo_team(settings).get(email)
    if configured:
        return configured
    meta = claims.get("user_metadata") or {}
    for key in ("full_name", "name"):
        value = meta.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return name_from_email(email)


def _split_csv(value: str) -> set[str]:
    return {item.strip().lower() for item in value.split(",") if item.strip()}


def is_allowed_email(email: str, settings: Settings) -> bool:
    """A valid Supabase session only proves who someone is; only the demo team and the
    configured ALLOWED_EMAILS / ALLOWED_EMAIL_DOMAINS may use the API."""
    from app.services.ownership import demo_team

    email = email.strip().lower()
    if not email or "@" not in email:
        return False
    if email in {e.lower() for e in demo_team(settings)}:
        return True
    if email in _split_csv(settings.allowed_emails):
        return True
    return email.rsplit("@", 1)[1] in _split_csv(settings.allowed_email_domains)


@lru_cache
def _jwks_client(url: str) -> PyJWKClient:
    return PyJWKClient(url, cache_keys=True, lifespan=3600)


def verify_token(token: str, settings: Settings) -> CurrentUser:
    errors: list[str] = []
    if settings.supabase_url:
        try:
            jwks_url = f"{settings.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
            signing_key = _jwks_client(jwks_url).get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token, signing_key.key, algorithms=["ES256", "RS256"], audience="authenticated"
            )
            email = str(claims.get("email", ""))
            return CurrentUser(
                id=str(claims["sub"]), email=email, name=_name_from_claims(claims, email, settings)
            )
        except jwt.PyJWTError as exc:
            errors.append(f"jwks: {exc}")
    if settings.supabase_jwt_secret:
        try:
            claims = jwt.decode(
                token, settings.supabase_jwt_secret, algorithms=["HS256"], audience="authenticated"
            )
            email = str(claims.get("email", ""))
            return CurrentUser(
                id=str(claims["sub"]), email=email, name=_name_from_claims(claims, email, settings)
            )
        except jwt.PyJWTError as exc:
            errors.append(f"hs256: {exc}")
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired session" if errors else "Auth is not configured",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> CurrentUser:
    if settings.auth_disabled:
        # Local/dev only: X-Demo-User picks which recruiter to act as.
        as_email = request.headers.get("X-Demo-User", "").strip()
        if as_email:
            from app.services.ownership import demo_team, name_from_email

            name = demo_team(settings).get(as_email) or name_from_email(as_email)
            return CurrentUser(id=f"local-{as_email}", email=as_email, name=name)
        return CurrentUser(id="local-dev", email="recruiter@vouch.local", name="Local Recruiter")
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = verify_token(header.removeprefix("Bearer ").strip(), settings)
    if not is_allowed_email(user.email, settings):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="This account is not allowed to use VOUCH"
        )
    return user
