from __future__ import annotations

import os
import secrets
from typing import Optional

from fastapi import Cookie, HTTPException, Request, Response, status
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.models import UserInfo

SESSION_COOKIE_NAME = "giftcue_session"
SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 7  # 7 days

_EPHEMERAL_FALLBACK_SECRET = secrets.token_urlsafe(32)


def get_google_client_id() -> str:
    return os.getenv("GOOGLE_CLIENT_ID", "").strip()


def is_dev_bypass_enabled() -> bool:
    return os.getenv("DEV_BYPASS_AUTH", "false").strip().lower() == "true"


def get_allowed_emails() -> set[str]:
    raw = os.getenv("ALLOWED_EMAILS", "").strip()
    if not raw:
        return set()
    return {e.strip().lower() for e in raw.split(",") if e.strip()}


def _get_serializer() -> URLSafeTimedSerializer:
    secret = os.getenv("SESSION_SECRET", "").strip() or _EPHEMERAL_FALLBACK_SECRET
    return URLSafeTimedSerializer(secret_key=secret, salt="giftcue-auth-v1")


def verify_google_credential(credential: str) -> UserInfo:
    client_id = get_google_client_id()
    if not client_id:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="GOOGLE_CLIENT_ID is not configured on the server.",
        )
    try:
        payload = google_id_token.verify_oauth2_token(
            credential,
            google_requests.Request(),
            client_id,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid Google sign-in token: {exc}",
        ) from exc

    email = (payload.get("email") or "").strip().lower()
    if not email or not payload.get("email_verified", False):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google account email is not verified.",
        )

    allowed = get_allowed_emails()
    if allowed and email not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This Gmail account is not on the allowed demo list.",
        )

    return UserInfo(
        email=email,
        name=payload.get("name") or email.split("@")[0],
        picture=payload.get("picture"),
        isDevBypass=False,
    )


def set_session_cookie(response: Response, user: UserInfo, request: Request) -> None:
    serializer = _get_serializer()
    token = serializer.dumps(user.model_dump())
    is_https = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").lower() == "https"
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=is_https,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")


def decode_session_cookie(cookie_val: Optional[str]) -> Optional[UserInfo]:
    if not cookie_val:
        return None
    serializer = _get_serializer()
    try:
        data = serializer.loads(cookie_val, max_age=SESSION_MAX_AGE_SECONDS)
        return UserInfo(**data)
    except (BadSignature, SignatureExpired, Exception):
        return None


def get_current_user(
    giftcue_session: Optional[str] = Cookie(default=None),
) -> UserInfo:
    user = decode_session_cookie(giftcue_session)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Please sign in with Google to continue.",
        )
    return user
