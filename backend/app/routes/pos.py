from pathlib import Path
import uuid
from fastapi import APIRouter, Body, Depends, File, Query, Response, UploadFile
from fastapi.responses import JSONResponse

from ..config import settings
from ..db import get_db
from ..deps import get_current_user, require_roles
from ..errors import ApiError
from ..services.mistral_ocr_service import link_ai_usage_to_po
from ..services.po_extractor import build_po_payloads_from_csv, extract_po_from_pdf
from ..services.po_service import create_po_record, get_po_detail, list_pos, soft_delete_po

router = APIRouter(prefix="/api/pos", tags=["pos"])


def _tmp_dir() -> Path:
    d = Path(settings.upload_dir) / "tmp"
    d.mkdir(parents=True, exist_ok=True)
    return d


@router.get("/csv-template")
def route_csv_template(mode: str = Query(default="import"), _user: dict = Depends(get_current_user)):
    migration = mode == "migration"
    headers = (
        "po_no,client_name,brand,po_date,po_received_date,advance_pct,store_code,store_name,city,state,region,store_value,advance_allocated,current_stage,stage_1_date,stage_2_date,stage_3_date,stage_5_date,stage_7_date,docket_no"
        if migration
        else "po_no,client_name,brand,po_date,po_received_date,advance_pct,store_code,store_name,city,state,region,store_value,advance_allocated,item_name,qty,unit_rate"
    )
    sample = (
        "100045,Landmark Group - India,Max,2026-11-15,2026-11-16,50,1234,Max - Banjara Hills Mall,Hyderabad,Telangana,TG,100000,50000,3,2026-11-16,2026-11-18,2026-11-21,,,DTDC-TG-900101"
        if migration
        else "100046,Style Bazaar,Style Bazaar,2026-12-01,2026-12-02,40,SB-101,Style Bazaar - Siliguri,Siliguri,West Bengal,WB,85000,34000,Footfall Edge Kit,1,85000"
    )
    filename = f"bpf-po-{'migration' if migration else 'import'}-template.csv"
    return Response(
        content=f"{headers}\n{sample}\n",
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("")
def route_list_pos(
    q: str = Query(default=""),
    clientId: str = Query(default=""),
    status: str = Query(default=""),
    brand: str = Query(default=""),
    user: dict = Depends(get_current_user),
):
    return {"pos": list_pos(get_db(), q=q, client_id=clientId, status=status, brand=brand, user_role=user["role"])}


@router.get("/{po_id}")
def route_po_detail(po_id: int, user: dict = Depends(get_current_user)):
    detail = get_po_detail(get_db(), po_id, user["role"])
    if not detail:
        raise ApiError("Purchase Order not found.", status_code=404)
    return detail


@router.post("")
def route_create_po(payload: dict = Body(default_factory=dict), user: dict = Depends(require_roles("admin", "operations"))):
    body = dict(payload)
    temp_token = body.pop("tempPdfToken", None)
    original_pdf_name = body.pop("originalPdfName", None)
    source_type = body.pop("sourceType", "manual")
    is_migration = bool(body.pop("isMigration", False))

    uploaded_pdf = None
    safe_token = ""
    if temp_token:
        safe_token = Path(str(temp_token)).name
        candidate = _tmp_dir() / safe_token
        if candidate.exists():
            uploaded_pdf = {"tempPath": str(candidate), "originalName": original_pdf_name or "po.pdf"}

    db = get_db()
    created = create_po_record(
        db,
        body,
        user,
        source_type=source_type,
        uploaded_pdf=uploaded_pdf,
        is_migration=is_migration,
    )
    if safe_token and created and created.get("po", {}).get("id"):
        link_ai_usage_to_po(db, safe_token, created["po"]["id"])
    return JSONResponse(status_code=201, content=created)


@router.post("/parse-pdf")
async def route_parse_pdf(file: UploadFile = File(...), user: dict = Depends(require_roles("admin", "operations"))):
    if not file:
        raise ApiError("Please upload a PO PDF file.", status_code=400)
    content = await file.read()
    if not content:
        raise ApiError("Uploaded PDF file is empty.", status_code=400)
    if len(content) > 25 * 1024 * 1024:
        raise ApiError("Uploaded PDF exceeds the 25 MB limit.", status_code=400)
    if not content[:5].startswith(b"%PDF-"):
        raise ApiError("Invalid PDF file format (missing %PDF header).", status_code=400)

    token = f"pdf-{uuid.uuid4().hex}.pdf"
    dest = _tmp_dir() / token
    dest.write_bytes(content)
    try:
        extracted = extract_po_from_pdf(
            str(dest),
            db=get_db(),
            actor=user,
            document_name=file.filename or "po.pdf",
            temp_pdf_token=token,
        )
        return {"extracted": extracted, "tempPdfToken": token, "originalPdfName": file.filename}
    except ApiError:
        dest.unlink(missing_ok=True)
        raise
    except Exception as exc:
        dest.unlink(missing_ok=True)
        raise ApiError(f"Could not read PO PDF: {exc}", status_code=400)


@router.post("/import-csv")
def route_import_csv(payload: dict = Body(default_factory=dict), user: dict = Depends(require_roles("admin", "operations"))):
    csv_text = str(payload.get("csvText") or "")
    if not csv_text.strip():
        raise ApiError("CSV content is empty.", status_code=400)

    migration_mode = bool(payload.get("migrationMode", False))
    preview_only = bool(payload.get("previewOnly", False))
    default_client_id = int(payload["defaultClientId"]) if payload.get("defaultClientId") else None

    parsed = build_po_payloads_from_csv(csv_text, migration_mode=migration_mode, default_client_id=default_client_id)
    if preview_only:
        return {"preview": parsed["pos"], "errors": parsed["errors"], "headers": parsed["headers"]}

    if parsed["errors"]:
        raise ApiError("CSV validation failed.", status_code=400, details={"errors": parsed["errors"]})

    created_pos = []
    db = get_db()
    for po_payload in parsed["pos"]:
        detail = create_po_record(db, po_payload, user, source_type="csv", is_migration=migration_mode)
        created_pos.append(detail["po"])

    return JSONResponse(status_code=201, content={"importedCount": len(created_pos), "pos": created_pos})


@router.delete("/{po_id}")
def route_delete_po(po_id: int, user: dict = Depends(require_roles("admin"))):
    soft_delete_po(get_db(), po_id, user)
    return {"message": "Purchase Order soft-deleted."}
