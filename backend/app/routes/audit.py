import json
from fastapi import APIRouter, Depends, Query

from ..db import get_db
from ..deps import require_roles

router = APIRouter(prefix="/api/audit-logs", tags=["audit"])


@router.get("")
def route_audit_logs(
    entityType: str = Query(default=""),
    q: str = Query(default=""),
    limit: int = Query(default=100, ge=1, le=500),
    _user: dict = Depends(require_roles("admin", "accounts", "management")),
):
    db = get_db()
    sql = """
      SELECT id, actor_user_id, actor_email, actor_role, entity_type, entity_id,
             action, field_name, old_value, new_value, metadata_json, created_at
      FROM activity_logs
      WHERE 1=1
    """
    params: list = []
    if entityType.strip():
        sql += " AND entity_type = ?"
        params.append(entityType.strip())
    if q.strip():
        pat = f"%{q.strip().lower()}%"
        sql += " AND (lower(actor_email) LIKE ? OR lower(action) LIKE ? OR lower(entity_id) LIKE ? OR lower(new_value) LIKE ?)"
        params.extend([pat, pat, pat, pat])
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(limit)

    rows = db.execute(sql, params).fetchall()
    return {"logs": [{**r, "metadata": json.loads(r["metadata_json"] or "{}")} for r in rows]}
