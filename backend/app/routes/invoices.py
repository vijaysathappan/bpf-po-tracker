from fastapi import APIRouter, Body, Depends, Query, Response
from fastapi.responses import JSONResponse

from ..db import get_db
from ..deps import require_roles
from ..errors import ApiError
from ..services.email_template_service import (
    build_downloadable_eml_package,
    build_merged_invoice_pdf,
    build_submission_email_draft,
    record_invoice_approval,
    record_invoice_payment,
    record_invoice_submission,
)
from ..services.zoho_sync_service import (
    enqueue_sandbox_zoho_invoice,
    get_invoice_detail,
    get_sync_status,
    list_invoices,
    list_ready_to_invoice_stores,
    manually_link_invoice,
    run_zoho_sync,
)

router = APIRouter(prefix="/api/invoices", tags=["invoices"])


@router.get("/sync-status")
def route_sync_status(_user: dict = Depends(require_roles("admin", "accounts", "management"))):
    return {"sync": get_sync_status()}


@router.get("/ready-to-bill")
def route_ready_to_bill(_user: dict = Depends(require_roles("admin", "accounts", "management"))):
    return {"readyStores": list_ready_to_invoice_stores(get_db())}


@router.get("")
def route_list_invoices(
    matchStatus: str = Query(default=""),
    _user: dict = Depends(require_roles("admin", "accounts", "management")),
):
    return {"invoices": list_invoices(get_db(), match_status=matchStatus.strip())}


@router.get("/{invoice_id}")
def route_invoice_detail(invoice_id: int, _user: dict = Depends(require_roles("admin", "accounts", "management"))):
    inv = get_invoice_detail(get_db(), invoice_id)
    if not inv:
        raise ApiError("Invoice not found.", status_code=404)
    return {"invoice": inv}


@router.post("/sync")
def route_trigger_sync(user: dict = Depends(require_roles("admin", "accounts"))):
    return {"sync": run_zoho_sync(get_db(), user)}


@router.post("/sandbox-push")
def route_sandbox_push(
    payload: dict = Body(default_factory=dict),
    user: dict = Depends(require_roles("admin", "accounts")),
):
    enqueue_sandbox_zoho_invoice(payload)
    return JSONResponse(status_code=201, content={"sync": run_zoho_sync(get_db(), user)})


@router.post("/{invoice_id}/link")
def route_manual_link(
    invoice_id: int,
    payload: dict = Body(default_factory=dict),
    user: dict = Depends(require_roles("admin", "accounts")),
):
    updated = manually_link_invoice(
        get_db(),
        invoice_id,
        po_id=int(payload.get("poId") or 0),
        po_store_ids=payload.get("poStoreIds") or [],
        override_reason=str(payload.get("overrideReason") or ""),
        actor=user,
    )
    return {"invoice": updated}


@router.get("/{invoice_id}/submission-draft")
def route_submission_draft(invoice_id: int, _user: dict = Depends(require_roles("admin", "accounts", "management"))):
    return {"draft": build_submission_email_draft(get_db(), invoice_id)}


@router.get("/{invoice_id}/merged-pdf")
def route_merged_pdf(invoice_id: int, user: dict = Depends(require_roles("admin", "accounts", "management"))):
    merged = build_merged_invoice_pdf(get_db(), invoice_id, user)
    return Response(
        content=merged["pdfBuffer"],
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{merged["fileName"]}"'},
    )


@router.get("/{invoice_id}/email-draft.eml")
def route_email_draft_eml(invoice_id: int, user: dict = Depends(require_roles("admin", "accounts"))):
    pkg = build_downloadable_eml_package(get_db(), invoice_id, user)
    return Response(
        content=pkg["emlBuffer"],
        media_type="message/rfc822",
        headers={"Content-Disposition": f'attachment; filename="{pkg["fileName"]}"'},
    )


@router.post("/{invoice_id}/submit")
def route_submit_invoice(
    invoice_id: int,
    payload: dict = Body(default_factory=dict),
    user: dict = Depends(require_roles("admin", "accounts")),
):
    return {"invoice": record_invoice_submission(get_db(), invoice_id, payload, user)}


@router.post("/{invoice_id}/approve")
def route_approve_invoice(
    invoice_id: int,
    payload: dict = Body(default_factory=dict),
    user: dict = Depends(require_roles("admin", "accounts")),
):
    return {"invoice": record_invoice_approval(get_db(), invoice_id, payload, user)}


@router.post("/{invoice_id}/payment")
def route_payment_invoice(
    invoice_id: int,
    payload: dict = Body(default_factory=dict),
    user: dict = Depends(require_roles("admin", "accounts")),
):
    return {"invoice": record_invoice_payment(get_db(), invoice_id, payload, user)}
