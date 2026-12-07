import sqlite3
from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from ..db import get_db
from ..deps import require_roles
from ..errors import ApiError
from ..services.audit import log_activity, soft_delete_row
from ..services.auth_service import format_allowed_domains, normalize_email, validate_bpf_email

router = APIRouter(prefix="/api/users", tags=["users"])
VALID_ROLES = {"admin", "operations", "support", "accounts", "management"}


@router.get("")
def route_list_users(_user: dict = Depends(require_roles("admin"))):
    rows = get_db().execute(
        "SELECT id, email, full_name, role, is_active, created_at, updated_at FROM users WHERE deleted_at IS NULL ORDER BY id ASC"
    ).fetchall()
    return {"users": rows}


@router.post("")
def route_create_user(payload: dict = Body(default_factory=dict), user: dict = Depends(require_roles("admin"))):
    db = get_db()
    email = normalize_email(payload.get("email"))
    full_name = str(payload.get("fullName") or "").strip()
    role = str(payload.get("role") or "").strip()

    if not validate_bpf_email(email):
        raise ApiError(f"User email must belong to {format_allowed_domains()}.", status_code=400)
    if not full_name:
        raise ApiError("Full name is required.", status_code=400)
    if role not in VALID_ROLES:
        raise ApiError(f"Role must be one of: {', '.join(sorted(VALID_ROLES))}.", status_code=400)

    try:
        cur = db.execute("INSERT INTO users (email, full_name, role, is_active) VALUES (?, ?, ?, 1)", (email, full_name, role))
    except sqlite3.IntegrityError:
        raise ApiError("A user with this email already exists.", status_code=409)

    uid = int(cur.lastrowid)
    log_activity(
        db,
        actor_user_id=user["id"],
        actor_email=user["email"],
        actor_role=user["role"],
        entity_type="user",
        entity_id=uid,
        action="user_created",
        new_value=f"{email} ({role})",
    )
    created = db.execute("SELECT id, email, full_name, role, is_active, created_at FROM users WHERE id = ?", (uid,)).fetchone()
    return JSONResponse(status_code=201, content={"user": created})


@router.patch("/{user_id}")
def route_update_user(user_id: int, payload: dict = Body(default_factory=dict), user: dict = Depends(require_roles("admin"))):
    db = get_db()
    existing = db.execute("SELECT id, email, full_name, role, is_active FROM users WHERE id = ? AND deleted_at IS NULL", (user_id,)).fetchone()
    if not existing:
        raise ApiError("User not found.", status_code=404)

    next_role = str(payload["role"]).strip() if "role" in payload else existing["role"]
    next_active = (1 if payload["isActive"] else 0) if "isActive" in payload else existing["is_active"]
    next_name = str(payload["fullName"]).strip() if "fullName" in payload else existing["full_name"]

    if next_role not in VALID_ROLES:
        raise ApiError("Invalid role.", status_code=400)
    if not next_name:
        raise ApiError("Full name cannot be empty.", status_code=400)

    db.execute(
        "UPDATE users SET role = ?, is_active = ?, full_name = ?, updated_at = datetime('now') WHERE id = ?",
        (next_role, next_active, next_name, user_id),
    )

    if existing["role"] != next_role:
        log_activity(
            db,
            actor_user_id=user["id"],
            actor_email=user["email"],
            actor_role=user["role"],
            entity_type="user",
            entity_id=user_id,
            action="role_changed",
            field_name="role",
            old_value=existing["role"],
            new_value=next_role,
        )
    if existing["is_active"] != next_active:
        log_activity(
            db,
            actor_user_id=user["id"],
            actor_email=user["email"],
            actor_role=user["role"],
            entity_type="user",
            entity_id=user_id,
            action="status_changed",
            field_name="is_active",
            old_value=existing["is_active"],
            new_value=next_active,
        )

    updated = db.execute("SELECT id, email, full_name, role, is_active, updated_at FROM users WHERE id = ?", (user_id,)).fetchone()
    return {"user": updated}


@router.delete("/{user_id}")
def route_delete_user(user_id: int, user: dict = Depends(require_roles("admin"))):
    if user_id == user["id"]:
        raise ApiError("You cannot deactivate or delete your own active admin account.", status_code=400)
    deleted = soft_delete_row(get_db(), table="users", row_id=user_id, actor=user, entity_type="user")
    if not deleted:
        raise ApiError("User not found.", status_code=404)
    return {"message": "User soft-deleted and logged."}
