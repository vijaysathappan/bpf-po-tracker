from pathlib import Path
from fastapi import APIRouter, Body, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse

from ..db import get_db
from ..deps import get_current_user, require_roles
from ..errors import ApiError
from ..services.lifecycle_service import (
    HOLD_OWNER_SIDES,
    HOLD_REASONS,
    assign_installation,
    get_store_timeline,
    link_shipment,
    list_po_stores,
    mark_delivered,
    mark_installed,
    mark_store_live,
    place_on_hold,
    record_signed_report,
    resolve_hold,
)

router = APIRouter(prefix="/api/po-stores", tags=["po-stores"])


@router.get("/meta/hold-options")
def route_hold_options(_user: dict = Depends(get_current_user)):
    return {"reasons": HOLD_REASONS, "ownerSides": HOLD_OWNER_SIDES}


@router.get("")
def route_list_po_stores(
    q: str = Query(default=""),
    poId: str = Query(default=""),
    stage: str = Query(default=""),
    onHold: str = Query(default=""),
    user: dict = Depends(get_current_user),
):
    return {
        "poStores": list_po_stores(
            get_db(), q=q, po_id=poId, stage=stage, on_hold=onHold, user_role=user["role"]
        )
    }


@router.get("/{po_store_id}/timeline")
def route_store_timeline(po_store_id: int, user: dict = Depends(get_current_user)):
    timeline = get_store_timeline(get_db(), po_store_id, user["role"])
    if not timeline:
        raise ApiError("PO-Store not found.", status_code=404)
    return timeline


@router.get("/documents/{doc_id}/download")
def route_download_document(doc_id: int, inline: int = Query(default=0), _user: dict = Depends(get_current_user)):
    doc = get_db().execute("SELECT * FROM documents WHERE id = ? AND deleted_at IS NULL", (doc_id,)).fetchone()
    if not doc:
        raise ApiError("Document not found.", status_code=404)
    sp = doc.get("storage_path") or ""
    if not sp:
        raise ApiError(
            "Document file is stored as external link only.",
            status_code=404,
            details={"gmailMessageLink": doc.get("gmail_message_link", "")},
        )
    resolved = Path(sp).resolve()
    from ..config import settings
    upload_root = Path(settings.upload_dir).resolve()
    if not resolved.is_relative_to(upload_root) and not resolved.exists():
        raise ApiError("Invalid document storage location.", status_code=403)
    if not resolved.exists():
        raise ApiError(
            "Document file not found on storage volume.",
            status_code=404,
            details={"gmailMessageLink": doc.get("gmail_message_link", "")},
        )
    if inline == 1:
        return FileResponse(
            path=str(resolved),
            media_type=doc.get("mime_type") or "application/octet-stream",
            headers={"Content-Disposition": f'inline; filename="{doc["file_name"]}"'},
        )
    return FileResponse(
        path=str(resolved),
        filename=doc["file_name"],
        media_type=doc.get("mime_type") or "application/octet-stream",
    )


@router.post("/{po_store_id}/link-shipment")
def route_link_shipment(
    po_store_id: int,
    payload: dict = Body(default_factory=dict),
    user: dict = Depends(require_roles("admin", "operations")),
):
    return link_shipment(
        get_db(),
        po_store_id,
        shipment_id=int(payload.get("shipmentId") or 0),
        link_type=str(payload.get("linkType") or "primary"),
        mark_original_faulty=bool(payload.get("markOriginalFaulty", False)),
        notes=str(payload.get("notes") or ""),
        actor=user,
    )


@router.post("/{po_store_id}/deliver")
def route_deliver(
    po_store_id: int,
    payload: dict = Body(default_factory=dict),
    user: dict = Depends(require_roles("admin", "operations")),
):
    return mark_delivered(
        get_db(),
        po_store_id,
        delivery_date=str(payload.get("deliveryDate") or ""),
        received_by=str(payload.get("receivedBy") or ""),
        notes=str(payload.get("notes") or ""),
        actor=user,
    )


@router.post("/{po_store_id}/assign-installation")
def route_assign_installation(
    po_store_id: int,
    payload: dict = Body(default_factory=dict),
    user: dict = Depends(require_roles("admin", "operations")),
):
    return assign_installation(get_db(), po_store_id, payload, user)


@router.post("/{po_store_id}/install")
async def route_mark_installed(
    po_store_id: int,
    installDate: str = Form(default=""),
    remarks: str = Form(default=""),
    photos: list[UploadFile] = File(default=[]),
    user: dict = Depends(require_roles("admin", "support")),
):
    loaded_files = []
    for f in photos:
        loaded_files.append(
            {
                "filename": f.filename or "photo.jpg",
                "content_type": f.content_type or "image/jpeg",
                "bytes": await f.read(),
            }
        )
    return mark_installed(get_db(), po_store_id, install_date=installDate, remarks=remarks, files=loaded_files, actor=user)


@router.post("/{po_store_id}/sign-report")
async def route_sign_report(
    po_store_id: int,
    signOffDate: str = Form(default=""),
    storeManagerName: str = Form(default=""),
    report: UploadFile | None = File(default=None),
    user: dict = Depends(require_roles("admin", "support")),
):
    file_info = None
    if report is not None:
        file_info = {
            "filename": report.filename or "signed-report.pdf",
            "content_type": report.content_type or "application/pdf",
            "bytes": await report.read(),
        }
    return record_signed_report(
        get_db(),
        po_store_id,
        sign_off_date=signOffDate,
        store_manager_name=storeManagerName,
        file_info=file_info,
        actor=user,
    )


@router.post("/{po_store_id}/live")
async def route_mark_live(
    po_store_id: int,
    liveDate: str = Form(default=""),
    gmailMessageLink: str = Form(default=""),
    welcomeEml: UploadFile | None = File(default=None),
    user: dict = Depends(require_roles("admin", "support")),
):
    file_info = None
    if welcomeEml is not None:
        file_info = {
            "filename": welcomeEml.filename or "welcome.eml",
            "content_type": welcomeEml.content_type or "message/rfc822",
            "bytes": await welcomeEml.read(),
        }
    return mark_store_live(
        get_db(),
        po_store_id,
        live_date=liveDate,
        gmail_message_link=gmailMessageLink,
        file_info=file_info,
        actor=user,
    )


@router.post("/{po_store_id}/holds")
def route_place_hold(
    po_store_id: int,
    payload: dict = Body(default_factory=dict),
    user: dict = Depends(require_roles("admin", "operations", "support")),
):
    return place_on_hold(get_db(), po_store_id, payload, user)


@router.post("/{po_store_id}/holds/{hold_id}/resolve")
def route_resolve_hold(
    po_store_id: int,
    hold_id: int,
    payload: dict = Body(default_factory=dict),
    user: dict = Depends(require_roles("admin", "operations", "support")),
):
    return resolve_hold(get_db(), po_store_id, hold_id, payload, user)
