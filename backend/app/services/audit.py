from datetime import datetime, timezone
import json
import sqlite3
from typing import Any

ALLOWED_SOFT_DELETE_TABLES = {
    "users", "clients", "stores", "shipments", "vendors",
    "pos", "po_stores", "holds", "documents", "email_templates",
}


def log_activity(
    db: sqlite3.Connection,
    *,
    actor_user_id: int | None = None,
    actor_email: str = "system@bipolarfactory.com",
    actor_role: str = "system",
    entity_type: str,
    entity_id: Any,
    action: str,
    field_name: str = "",
    old_value: Any = "",
    new_value: Any = "",
    metadata: dict[str, Any] | None = None,
) -> None:
    db.execute(
        """
        INSERT INTO activity_logs (
          actor_user_id, actor_email, actor_role, entity_type, entity_id,
          action, field_name, old_value, new_value, metadata_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            actor_user_id,
            actor_email,
            actor_role,
            entity_type,
            str(entity_id),
            action,
            field_name,
            "" if old_value is None else str(old_value),
            "" if new_value is None else str(new_value),
            json.dumps(metadata or {}),
        ),
    )


def soft_delete_row(
    db: sqlite3.Connection,
    *,
    table: str,
    row_id: int,
    actor: dict[str, Any] | None,
    entity_type: str | None = None,
) -> bool:
    if table not in ALLOWED_SOFT_DELETE_TABLES:
        raise ValueError(f"Unsupported soft-delete table: {table}")

    cur = db.execute(
        f"UPDATE {table} SET deleted_at = datetime('now') WHERE id = ? AND deleted_at IS NULL",
        (row_id,),
    )
    if cur.rowcount > 0:
        log_activity(
            db,
            actor_user_id=actor.get("id") if actor else None,
            actor_email=actor.get("email", "system@bipolarfactory.com") if actor else "system@bipolarfactory.com",
            actor_role=actor.get("role", "system") if actor else "system",
            entity_type=entity_type or table,
            entity_id=row_id,
            action="soft_deleted",
            field_name="deleted_at",
            old_value="null",
            new_value=datetime.now(timezone.utc).isoformat(),
        )
    return cur.rowcount > 0
