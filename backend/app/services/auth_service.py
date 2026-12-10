import base64
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, parseaddr
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import smtplib
import sqlite3
import ssl
from typing import Any

import httpx

from ..config import settings
from ..errors import ApiError
from ..sanitize import can_role_see_financials
from .audit import log_activity


def _signing_key() -> bytes:
    secret = settings.auth_secret.strip()
    if not secret:
        secret = f"bpf-po-tracker:{os.getenv('VERCEL_PROJECT_ID', '')}:{settings.claude_read_api_key}"
    return hashlib.sha256(secret.encode("utf-8")).digest()


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_decode(text: str) -> bytes:
    pad = "=" * ((4 - len(text) % 4) % 4)
    return base64.urlsafe_b64decode(text + pad)


def _sign_payload(kind: str, payload: dict[str, Any]) -> str:
    body = _b64u_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signing_input = f"{kind}.{body}"
    sig = hmac.new(_signing_key(), signing_input.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{signing_input}.{sig}"


def _verify_signed_payload(kind: str, token: str | None) -> dict[str, Any] | None:
    if not token or not isinstance(token, str):
        return None
    parts = token.strip().split(".")
    if len(parts) != 3 or parts[0] != kind:
        return None
    signing_input = f"{parts[0]}.{parts[1]}"
    expected_sig = hmac.new(_signing_key(), signing_input.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(parts[2], expected_sig):
        return None
    try:
        payload = json.loads(_b64u_decode(parts[1]).decode("utf-8"))
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or exp < datetime.now(timezone.utc).timestamp():
        return None
    return payload


def _has_gmail_oauth() -> bool:
    return bool(
        settings.gmail_client_id.strip()
        and settings.gmail_client_secret.strip()
        and settings.gmail_refresh_token.strip()
    )


def _has_smtp_password() -> bool:
    return bool(settings.smtp_user.strip() and settings.smtp_app_password.strip())


def _resolve_email_delivery_mode() -> str:
    provider = settings.email_provider.strip().lower()
    if provider == "console":
        return "disabled"
    if provider == "gmail_api":
        return "gmail_api" if _has_gmail_oauth() else "unconfigured"
    if provider in {"gmail", "gmail_oauth", "gmail_oauth2"}:
        if _has_gmail_oauth():
            return "gmail_api"
        if _has_smtp_password():
            return "smtp_password"
        return "unconfigured"
    if _has_smtp_password():
        return "smtp_password"
    if _has_gmail_oauth():
        return "smtp_xoauth2" if settings.smtp_user.strip() else "gmail_api"
    return "unconfigured"


def get_email_delivery_status() -> dict[str, Any]:
    mode = _resolve_email_delivery_mode()
    return {
        "provider": settings.email_provider,
        "mode": mode,
        "configured": mode not in {"disabled", "unconfigured"},
        "smtpHost": settings.smtp_host.strip(),
        "smtpPort": settings.smtp_port,
        "smtpSecurity": settings.smtp_security.strip().lower() or "auto",
        "hasSmtpUser": bool(settings.smtp_user.strip()),
        "hasSmtpPassword": bool(settings.smtp_app_password.strip()),
        "hasGmailOAuth": _has_gmail_oauth(),
        "hasSenderOverride": bool(settings.gmail_sender_address.strip()),
    }


def _normalize_smtp_password(smtp_host: str, raw_pass: str) -> str:
    cleaned = raw_pass.strip()
    if smtp_host.strip().lower() == "smtp.gmail.com":
        compact = re.sub(r"[\s-]+", "", cleaned)
        if len(compact) == 16 and compact.isalnum():
            return compact
    return cleaned


def _resolve_sender_header(raw_sender: str, fallback_email: str) -> str:
    display_name, addr = parseaddr(raw_sender or "")
    clean_addr = addr.strip()
    if not clean_addr or "@" not in clean_addr:
        clean_addr = fallback_email.strip()
    if not clean_addr:
        return ""
    clean_name = display_name.strip() or "BPF Application"
    return formataddr((clean_name, clean_addr))


def _build_otp_message(sender_header: str, recipient_email: str, full_name: str, otp_code: str) -> EmailMessage:
    safe_name = html.escape(full_name or "User")
    msg = EmailMessage()
    msg["Subject"] = f"Bipolar Factory Login Code: {otp_code}"
    if sender_header:
        msg["From"] = sender_header
    msg["To"] = recipient_email
    msg.set_content(
        f"Hi {full_name},\n\n"
        f"Your 6-digit verification code for Bipolar Factory Order-to-Cash Cloud is: {otp_code}\n"
        f"This code expires in {settings.otp_ttl_minutes} minutes.\n\n"
        "If you did not request this login, please contact your administrator."
    )
    msg.add_alternative(
        f"""
        <div style="font-family:-apple-system,BlinkMacSystemFont,'SF Pro Text',Arial,sans-serif;padding:20px;color:#07202e;">
          <h2 style="margin:0 0 12px;color:#0284c7;">Bipolar Factory Verification Code</h2>
          <p>Hi {safe_name},</p>
          <p>Use the one-time passcode below to sign in to your workspace:</p>
          <div style="font-size:28px;font-weight:800;letter-spacing:6px;padding:14px 20px;background:#e0f2fe;border-radius:10px;display:inline-block;color:#0369a1;">
            {otp_code}
          </div>
          <p style="font-size:12px;color:#5b7888;margin-top:16px;">Expires in {settings.otp_ttl_minutes} minutes.</p>
        </div>
        """,
        subtype="html",
    )
    return msg


def _refresh_gmail_access_token() -> str:
    resp = httpx.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": settings.gmail_client_id.strip(),
            "client_secret": settings.gmail_client_secret.strip(),
            "refresh_token": settings.gmail_refresh_token.strip(),
            "grant_type": "refresh_token",
        },
        timeout=15.0,
    )
    is_json = "application/json" in resp.headers.get("content-type", "").lower()
    data = resp.json() if is_json else {}
    if resp.status_code >= 400 or not data.get("access_token"):
        err_code = data.get("error") or f"HTTP {resp.status_code}"
        err_desc = data.get("error_description") or resp.text[:200]
        raise RuntimeError(f"Gmail OAuth2 token refresh failed ({err_code}): {err_desc}")
    return str(data["access_token"])


def _send_via_gmail_api(msg: EmailMessage) -> bool:
    access_token = _refresh_gmail_access_token()
    raw_b64 = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
    resp = httpx.post(
        "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
        headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
        json={"raw": raw_b64},
        timeout=15.0,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"Gmail API send failed (HTTP {resp.status_code}): {resp.text[:240]}")
    return True


def _send_via_smtp_transport(msg: EmailMessage, auth_fn) -> None:
    host = settings.smtp_host.strip() or "smtp.gmail.com"
    port = settings.smtp_port
    security = settings.smtp_security.strip().lower() or "auto"
    tls_context = ssl.create_default_context()
    use_ssl = security == "ssl" or (security == "auto" and port == 465)

    if use_ssl:
        with smtplib.SMTP_SSL(host, port, timeout=15, context=tls_context) as server:
            auth_fn(server)
            server.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=15) as server:
            server.ehlo()
            if security != "none":
                server.starttls(context=tls_context)
                server.ehlo()
            auth_fn(server)
            server.send_message(msg)


def _send_otp_via_smtp(recipient_email: str, full_name: str, otp_code: str) -> bool:
    mode = _resolve_email_delivery_mode()
    if mode in {"disabled", "unconfigured"}:
        return False

    smtp_host = settings.smtp_host.strip() or "smtp.gmail.com"
    smtp_user = settings.smtp_user.strip()
    sender_header = _resolve_sender_header(settings.gmail_sender_address, smtp_user)
    msg = _build_otp_message(sender_header, recipient_email, full_name, otp_code)

    if mode == "gmail_api":
        return _send_via_gmail_api(msg)

    if mode == "smtp_xoauth2":
        access_token = _refresh_gmail_access_token()

        def _xoauth2_auth(server: smtplib.SMTP) -> None:
            auth_bytes = f"user={smtp_user}\x01auth=Bearer {access_token}\x01\x01".encode("utf-8")
            code, resp = server.docmd("AUTH", "XOAUTH2 " + base64.b64encode(auth_bytes).decode("ascii"))
            if code != 235:
                if code == 334:
                    server.docmd("")
                raise smtplib.SMTPAuthenticationError(code, resp)

        _send_via_smtp_transport(msg, _xoauth2_auth)
        return True

    smtp_pass = _normalize_smtp_password(smtp_host, settings.smtp_app_password)
    if not smtp_user or not smtp_pass:
        return False
    _send_via_smtp_transport(msg, lambda server: server.login(smtp_user, smtp_pass))
    return True


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalize_email(email: str | None) -> str:
    return str(email or "").strip().lower()


def format_allowed_domains() -> str:
    return " or ".join(settings.allowed_email_domains)


def validate_bpf_email(email: str) -> bool:
    clean = normalize_email(email)
    if not clean or " " in clean or clean.count("@") != 1:
        return False
    local, _, domain_part = clean.partition("@")
    if not local:
        return False
    return f"@{domain_part}" in settings.allowed_email_domains


def request_otp(db: sqlite3.Connection, raw_email: str | None) -> dict[str, Any]:
    email = normalize_email(raw_email)
    if not validate_bpf_email(email):
        raise ApiError(f"Only {format_allowed_domains()} email accounts are permitted.", status_code=403)

    user = db.execute(
        "SELECT id, email, full_name, role, is_active FROM users WHERE lower(email) = ? AND deleted_at IS NULL",
        (email,),
    ).fetchone()
    if not user:
        raise ApiError("No registered account found for this email. Contact an Admin.", status_code=404)
    if not user["is_active"]:
        raise ApiError("This user account is deactivated.", status_code=403)

    delivery_mode = _resolve_email_delivery_mode()
    delivery_configured = delivery_mode not in {"disabled", "unconfigured"}
    if not settings.expose_dev_otp and not delivery_configured:
        raise ApiError(
            "Email OTP delivery is not configured. Set SMTP_USER/SMTP_USERNAME and a 16-character Gmail App Password "
            "(SMTP_APP_PASSWORD/SMTP_PASSWORD), or configure Gmail OAuth2 (GMAIL_CLIENT_ID, GMAIL_CLIENT_SECRET, GMAIL_REFRESH_TOKEN).",
            status_code=503,
        )

    otp_code = f"{secrets.randbelow(900000) + 100000:06d}"
    code_hash = _sha256(f"{email}:{otp_code}")
    expires_dt = datetime.now(timezone.utc) + timedelta(minutes=settings.otp_ttl_minutes)
    expires_at = expires_dt.isoformat()
    otp_nonce = secrets.token_hex(8)
    otp_token = _sign_payload(
        "otp1",
        {
            "email": email,
            "h": _sha256(f"{email}:{otp_code}:{otp_nonce}"),
            "n": otp_nonce,
            "exp": int(expires_dt.timestamp()),
        },
    )

    db.execute("UPDATE otp_codes SET used_at = datetime('now') WHERE lower(email) = ? AND used_at IS NULL", (email,))
    db.execute("INSERT INTO otp_codes (email, code_hash, expires_at) VALUES (?, ?, ?)", (email, code_hash, expires_at))

    log_activity(
        db,
        actor_user_id=user["id"],
        actor_email=user["email"],
        actor_role=user["role"],
        entity_type="auth",
        entity_id=user["id"],
        action="otp_requested",
        metadata={"expiresAt": expires_at, "deliveryMode": delivery_mode},
    )

    smtp_sent = False
    if delivery_configured:
        try:
            smtp_sent = _send_otp_via_smtp(user["email"], user["full_name"], otp_code)
        except smtplib.SMTPAuthenticationError as exc:
            smtp_detail = exc.smtp_error.decode("utf-8", errors="replace") if isinstance(exc.smtp_error, bytes) else str(exc.smtp_error or exc)
            log_activity(
                db,
                actor_user_id=user["id"],
                actor_email=user["email"],
                actor_role=user["role"],
                entity_type="auth",
                entity_id=user["id"],
                action="otp_email_failed",
                new_value=f"SMTP {exc.smtp_code}: {smtp_detail}"[:240],
            )
            if not settings.expose_dev_otp:
                raise ApiError(
                    f"Gmail/SMTP authentication failed ({exc.smtp_code}). Check SMTP_USER/SMTP_USERNAME and use a 16-character Gmail App Password in SMTP_APP_PASSWORD/SMTP_PASSWORD (or Gmail OAuth2). Detail: {smtp_detail[:160]}",
                    status_code=502,
                )
        except Exception as exc:
            log_activity(
                db,
                actor_user_id=user["id"],
                actor_email=user["email"],
                actor_role=user["role"],
                entity_type="auth",
                entity_id=user["id"],
                action="otp_email_failed",
                new_value=str(exc)[:240],
            )
            if not settings.expose_dev_otp:
                raise ApiError(f"Failed to send verification email ({delivery_mode}): {exc}", status_code=502)

    out: dict[str, Any] = {
        "email": user["email"],
        "expiresAt": expires_at,
        "emailDispatched": smtp_sent,
        "otpToken": otp_token,
    }
    if settings.expose_dev_otp:
        out["devOtpPreview"] = otp_code
    return out


MAX_OTP_ATTEMPTS = 5


def _ensure_utc(dt_str: str) -> datetime:
    dt = datetime.fromisoformat(dt_str)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def verify_otp(
    db: sqlite3.Connection,
    raw_email: str | None,
    raw_code: str | None,
    raw_otp_token: str | None = None,
) -> dict[str, Any]:
    email = normalize_email(raw_email)
    code = str(raw_code or "").strip()
    if not email or not code:
        raise ApiError("Email and 6-digit OTP code are required.", status_code=400)

    user = db.execute(
        "SELECT id, email, full_name, role, is_active FROM users WHERE lower(email) = ? AND deleted_at IS NULL",
        (email,),
    ).fetchone()
    if not user or not user["is_active"]:
        raise ApiError("Invalid or inactive user account.", status_code=401)

    latest_otp = db.execute(
        """
        SELECT id, code_hash, expires_at, attempts FROM otp_codes
        WHERE lower(email) = ? AND used_at IS NULL
        ORDER BY id DESC LIMIT 1
        """,
        (email,),
    ).fetchone()
    if latest_otp:
        if _ensure_utc(latest_otp["expires_at"]) < datetime.now(timezone.utc):
            db.execute("UPDATE otp_codes SET used_at = datetime('now') WHERE id = ?", (latest_otp["id"],))
            raise ApiError("OTP code has expired. Please request a new one.", status_code=401)

        if int(latest_otp.get("attempts") or 0) >= MAX_OTP_ATTEMPTS:
            db.execute("UPDATE otp_codes SET used_at = datetime('now') WHERE id = ?", (latest_otp["id"],))
            raise ApiError("Too many failed attempts. Please request a new OTP.", status_code=429)

        code_hash = _sha256(f"{email}:{code}")
        if latest_otp["code_hash"] != code_hash:
            next_attempts = int(latest_otp.get("attempts") or 0) + 1
            locked = next_attempts >= MAX_OTP_ATTEMPTS
            db.execute(
                "UPDATE otp_codes SET attempts = ?, used_at = CASE WHEN ? THEN datetime('now') ELSE NULL END WHERE id = ?",
                (next_attempts, 1 if locked else 0, latest_otp["id"]),
            )
            log_activity(
                db,
                actor_user_id=user["id"],
                actor_email=user["email"],
                actor_role=user["role"],
                entity_type="auth",
                entity_id=user["id"],
                action="otp_locked" if locked else "otp_failed",
                new_value=f"attempt {next_attempts}/{MAX_OTP_ATTEMPTS}",
            )
            if locked:
                raise ApiError("Too many incorrect attempts. OTP invalidated — please request a new code.", status_code=429)
            raise ApiError(f"Invalid OTP code ({MAX_OTP_ATTEMPTS - next_attempts} attempt(s) remaining).", status_code=401)

        db.execute("UPDATE otp_codes SET used_at = datetime('now') WHERE id = ?", (latest_otp["id"],))
    else:
        token_payload = _verify_signed_payload("otp1", raw_otp_token)
        if not token_payload or token_payload.get("email") != email:
            raise ApiError("No active OTP found. Please request a verification code.", status_code=401)
        expected_hash = str(token_payload.get("h") or "")
        nonce = str(token_payload.get("n") or "")
        already_used = db.execute(
            "SELECT id FROM otp_codes WHERE lower(email) = ? AND code_hash = ? AND used_at IS NOT NULL LIMIT 1",
            (email, expected_hash),
        ).fetchone()
        if already_used:
            raise ApiError("OTP code has already been used. Please request a new one.", status_code=401)
        if not hmac.compare_digest(_sha256(f"{email}:{code}:{nonce}"), expected_hash):
            raise ApiError("Invalid OTP code.", status_code=401)
        exp_iso = datetime.fromtimestamp(float(token_payload["exp"]), tz=timezone.utc).isoformat()
        db.execute(
            "INSERT INTO otp_codes (email, code_hash, expires_at, used_at) VALUES (?, ?, ?, datetime('now'))",
            (email, expected_hash, exp_iso),
        )

    session_expires_dt = datetime.now(timezone.utc) + timedelta(hours=settings.session_ttl_hours)
    session_expires_at = session_expires_dt.isoformat()
    raw_token = _sign_payload(
        "ses1",
        {
            "uid": user["id"],
            "email": user["email"],
            "jti": secrets.token_hex(12),
            "exp": int(session_expires_dt.timestamp()),
        },
    )
    token_hash = _sha256(raw_token)

    db.execute(
        "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
        (token_hash, user["id"], session_expires_at),
    )

    log_activity(
        db,
        actor_user_id=user["id"],
        actor_email=user["email"],
        actor_role=user["role"],
        entity_type="auth",
        entity_id=user["id"],
        action="login_otp_verified",
    )

    return {
        "token": raw_token,
        "expiresAt": session_expires_at,
        "user": {
            "id": user["id"],
            "email": user["email"],
            "fullName": user["full_name"],
            "role": user["role"],
            "canSeeFinancials": can_role_see_financials(user["role"]),
        },
    }


def authenticate_token(db: sqlite3.Connection, raw_token: str | None) -> dict[str, Any] | None:
    if not raw_token:
        return None
    token_hash = _sha256(raw_token)
    row = db.execute(
        """
        SELECT s.id AS session_id, s.expires_at, s.revoked_at, u.id, u.email, u.full_name, u.role, u.is_active, u.deleted_at
        FROM sessions s
        JOIN users u ON u.id = s.user_id
        WHERE s.token_hash = ?
        LIMIT 1
        """,
        (token_hash,),
    ).fetchone()
    if row:
        if row["revoked_at"] is not None or row["deleted_at"] is not None or not row["is_active"]:
            return None
        if _ensure_utc(row["expires_at"]) < datetime.now(timezone.utc):
            return None
        return {
            "sessionId": row["session_id"],
            "id": row["id"],
            "email": row["email"],
            "fullName": row["full_name"],
            "role": row["role"],
            "canSeeFinancials": can_role_see_financials(row["role"]),
        }

    signed = _verify_signed_payload("ses1", raw_token)
    if not signed:
        return None
    user_email = normalize_email(signed.get("email"))
    if not user_email:
        return None
    user = db.execute(
        "SELECT id, email, full_name, role, is_active FROM users WHERE lower(email) = ? AND deleted_at IS NULL AND is_active = 1 LIMIT 1",
        (user_email,),
    ).fetchone()
    if not user:
        return None
    return {
        "sessionId": None,
        "id": user["id"],
        "email": user["email"],
        "fullName": user["full_name"],
        "role": user["role"],
        "canSeeFinancials": can_role_see_financials(user["role"]),
    }


def revoke_session(db: sqlite3.Connection, raw_token: str | None, user: dict[str, Any] | None) -> None:
    if not raw_token:
        return
    token_hash = _sha256(raw_token)
    db.execute("UPDATE sessions SET revoked_at = datetime('now') WHERE token_hash = ?", (token_hash,))
    if user:
        log_activity(
            db,
            actor_user_id=user["id"],
            actor_email=user["email"],
            actor_role=user["role"],
            entity_type="auth",
            entity_id=user["id"],
            action="logout",
        )
