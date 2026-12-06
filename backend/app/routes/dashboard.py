from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Query, Response

from ..db import get_db
from ..deps import get_current_user, require_roles
from ..services.backup_service import run_off_device_backup
from ..services.dashboard_service import build_dashboard_excel_bytes, get_dashboard_data, get_filter_options

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


def _extract_filters(
    clientId: str,
    brand: str,
    poId: str,
    stateRegion: str,
    vendorId: str,
    fromDate: str,
    toDate: str,
) -> dict[str, str]:
    return {
        "clientId": clientId,
        "brand": brand,
        "poId": poId,
        "stateRegion": stateRegion,
        "vendorId": vendorId,
        "fromDate": fromDate,
        "toDate": toDate,
    }


@router.get("/filters")
def route_filters(_user: dict = Depends(get_current_user)):
    return get_filter_options(get_db())


@router.get("")
def route_dashboard(
    clientId: str = Query(default=""),
    brand: str = Query(default=""),
    poId: str = Query(default=""),
    stateRegion: str = Query(default=""),
    vendorId: str = Query(default=""),
    fromDate: str = Query(default=""),
    toDate: str = Query(default=""),
    referenceDate: str = Query(default=""),
    user: dict = Depends(get_current_user),
):
    filters = _extract_filters(clientId, brand, poId, stateRegion, vendorId, fromDate, toDate)
    data = get_dashboard_data(get_db(), filters, user["role"], reference_date=referenceDate or None)
    data.pop("rows", None)
    return data


@router.get("/export.xlsx")
def route_export_excel(
    clientId: str = Query(default=""),
    brand: str = Query(default=""),
    poId: str = Query(default=""),
    stateRegion: str = Query(default=""),
    vendorId: str = Query(default=""),
    fromDate: str = Query(default=""),
    toDate: str = Query(default=""),
    referenceDate: str = Query(default=""),
    user: dict = Depends(get_current_user),
):
    filters = _extract_filters(clientId, brand, poId, stateRegion, vendorId, fromDate, toDate)
    buf = build_dashboard_excel_bytes(get_db(), filters, user["role"], reference_date=referenceDate or None)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return Response(
        content=buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="bpf-po-tracker-{today}.xlsx"'},
    )


@router.post("/backup")
def route_backup(user: dict = Depends(require_roles("admin"))):
    return {"backup": run_off_device_backup(get_db(), user)}
