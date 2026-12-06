import csv
from datetime import datetime, timezone
import io
from fastapi import APIRouter, Depends, Query, Response

from ..db import get_db
from ..deps import get_claude_read_role
from ..sanitize import sanitize_financial_data
from ..services.lifecycle_service import list_po_stores
from ..services.po_service import list_pos
from ..services.zoho_sync_service import list_ready_to_invoice_stores

router = APIRouter(prefix="/api/claude", tags=["claude"])


@router.get("/po-status")
def route_claude_po_status(
    q: str = Query(default=""),
    status: str = Query(default=""),
    stage: str = Query(default=""),
    read_role: str = Depends(get_claude_read_role),
):
    db = get_db()
    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "pos": list_pos(db, q=q, status=status, user_role=read_role),
        "poStores": list_po_stores(db, q=q, stage=stage, user_role=read_role),
    }


@router.get("/live-uninvoiced")
def route_claude_live_uninvoiced(read_role: str = Depends(get_claude_read_role)):
    stores = sanitize_financial_data(list_ready_to_invoice_stores(get_db()), read_role)
    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "count": len(stores),
        "liveUninvoicedStores": stores,
    }


@router.get("/po-status.csv")
def route_claude_po_status_csv(
    q: str = Query(default=""),
    stage: str = Query(default=""),
    read_role: str = Depends(get_claude_read_role),
):
    rows = list_po_stores(get_db(), q=q, stage=stage, user_role=read_role)
    headers = [
        "po_no", "client_name", "brand", "po_status", "store_code", "store_name",
        "city", "state", "region", "current_stage", "is_on_hold", "is_invoiced",
        "stage_1_po_received_date", "stage_2_dispatched_date", "stage_3_delivered_date",
        "stage_5_installed_date", "stage_6_report_signed_date", "stage_7_live_date",
        "stage_8_invoice_raised_date", "store_value", "advance_allocated",
    ]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for r in rows:
        writer.writerow(["" if r.get(h) is None else r.get(h) for h in headers])

    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="bpf-po-store-status.csv"'},
    )
