from typing import Any, Callable
from fastapi import Depends, Header, Request

from .config import settings
from .db import get_db
from .errors import ApiError
from .services.auth_service import authenticate_token


def extract_bearer_token(authorization: str | None) -> str | None:
    if authorization and authorization.startswith("Bearer "):
        return authorization[7:].strip()
    return None


def get_current_user(request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
    token = extract_bearer_token(authorization)
    user = authenticate_token(get_db(), token)
    if not user:
        raise ApiError("Authentication required. Please log in with email OTP.", status_code=401)
    request.state.auth_token = token
    return user


def require_roles(*allowed_roles: str) -> Callable[..., dict[str, Any]]:
    def dependency(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        if user["role"] not in allowed_roles:
            raise ApiError(
                f"Access denied for role '{user['role']}'. Required: {', '.join(allowed_roles)}.",
                status_code=403,
            )
        return user

    return dependency


def get_claude_read_role(
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> str:
    if x_api_key and x_api_key == settings.claude_read_api_key:
        return "accounts"
    token = extract_bearer_token(authorization)
    user = authenticate_token(get_db(), token)
    if not user:
        raise ApiError("Read-only API key (X-API-Key) or Bearer token required.", status_code=401)
    return user["role"]
