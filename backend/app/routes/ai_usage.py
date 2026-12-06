from fastapi import APIRouter, Depends, Query, Response

from ..db import get_db
from ..deps import require_roles
from ..services.mistral_ocr_service import export_ai_usage_csv, get_ai_usage_metrics

router = APIRouter(prefix="/api/ai", tags=["ai"])


@router.get("/usage")
def route_ai_usage(
    limit: int = Query(default=100, ge=1, le=500),
    actorEmail: str = Query(default=""),
    q: str = Query(default=""),
    _user: dict = Depends(require_roles("admin")),
):
    return get_ai_usage_metrics(get_db(), limit=limit, actor_email=actorEmail, q=q)


@router.get("/usage/export.csv")
def route_export_ai_usage_csv(_user: dict = Depends(require_roles("admin"))):
    csv_data = export_ai_usage_csv(get_db())
    return Response(
        content=csv_data,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="bpf-ai-token-audit.csv"'},
    )
