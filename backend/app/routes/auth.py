from fastapi import APIRouter, Body, Depends, Request

from ..db import get_db
from ..deps import get_current_user
from ..services.auth_service import request_otp, revoke_session, verify_otp

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/request-otp")
def route_request_otp(payload: dict = Body(default_factory=dict)):
    result = request_otp(get_db(), payload.get("email"))
    return {"message": f"OTP sent to {result['email']}.", **result}


@router.post("/verify-otp")
def route_verify_otp(payload: dict = Body(default_factory=dict)):
    return verify_otp(get_db(), payload.get("email"), payload.get("otp"), payload.get("otpToken"))


@router.get("/me")
def route_me(user: dict = Depends(get_current_user)):
    return {"user": user}


@router.post("/logout")
def route_logout(request: Request, user: dict = Depends(get_current_user)):
    revoke_session(get_db(), getattr(request.state, "auth_token", None), user)
    return {"message": "Logged out successfully."}
