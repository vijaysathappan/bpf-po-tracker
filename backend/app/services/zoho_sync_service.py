from datetime import datetime, timezone
import io
from pathlib import Path
import re
import sqlite3
from typing import Any

import httpx
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from ..config import settings
from ..db import db_transaction
from ..errors import ApiError
from .audit import log_activity
from .po_extractor import normalize_date_string
from .po_service import recalculate_po_status

_zoho_token_cache: dict[str, Any] = {"access_token": None, "expires_at": 0.0}

_last_sync_meta: dict[str, Any] = {
    "lastSyncedAt": None,
    "mode": "sandbox",
    "processed": 0,
    "matched": 0,
    "unmatched": 0,
    "conflicts": 0,
    "lastError": None,
}
_sandbox_queue: list[dict[str, Any]] = []


def _is_live_zoho() -> bool:
    return bool(settings.zoho_client_id and settings.zoho_client_secret and settings.zoho_refresh_token and settings.zoho_org_id)


def get_sync_status() -> dict[str, Any]:
    return {
        **_last_sync_meta,
        "mode": "zoho_oauth_readonly" if _is_live_zoho() else "sandbox",
        "intervalMinutes": round(settings.zoho_sync_interval_seconds / 60),
        "pendingSandboxCount": len(_sandbox_queue),
    }


def enqueue_sandbox_zoho_invoice(inv: dict[str, Any]) -> None:
    _sandbox_queue.append(inv)


def parse_store_codes(raw: Any) -> list[str]:
    if isinstance(raw, list):
        items = [str(s or "").strip() for s in raw]
    else:
        items = [s.strip() for s in re.split(r"[,;\s]+", str(raw or ""))]
    seen: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.append(item)
    return seen


def generate_sandbox_invoice_pdf(inv: dict[str, Any]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont("Helvetica", 12)
    lines = [
        "TAX INVOICE (Zoho Books Read-Only Sync)",
        f"Invoice No: {inv['invoiceNo']}",
        f"Invoice Date: {inv['invoiceDate']}",
        f"Reference (PO No): {inv.get('referenceNumber') or '-'}",
        f"Store Code(s): {inv.get('rawStoreCodes') or '-'}",
        f"Taxable Value: INR {float(inv.get('taxableValue') or 0):.2f}",
        f"Discount: INR {float(inv.get('discount') or 0):.2f}",
        f"GST: INR {float(inv.get('gstAmount') or 0):.2f}",
        f"Total Invoice Value: INR {float(inv.get('totalAmount') or 0):.2f}",
        f"Less Advance: INR {float(inv.get('lessAdvance') or 0):.2f}",
        f"Balance Payable: INR {float(inv.get('balanceAmount') or 0):.2f}",
    ]
    y = 780
    for line in lines:
        c.drawString(48, y, line)
        y -= 26
    c.save()
    return buf.getvalue()


def _save_invoice_pdf(
    db: sqlite3.Connection,
    *,
    po_id: int | None,
    invoice_id: int,
    invoice_no: str,
    pdf_bytes: bytes | None,
    actor: dict[str, Any] | None,
) -> int | None:
    if not pdf_bytes:
        return None
    existing = db.execute(
        "SELECT id FROM documents WHERE invoice_id = ? AND doc_type = 'invoice_pdf' AND deleted_at IS NULL",
        (invoice_id,),
    ).fetchone()
    if existing:
        return existing["id"]

    inv_dir = Path(settings.upload_dir) / "invoices"
    inv_dir.mkdir(parents=True, exist_ok=True)
    safe_base = re.sub(r"[^a-zA-Z0-9_-]", "_", invoice_no)
    safe_name = f"{safe_base}.pdf"
    dest_path = inv_dir / f"{safe_base}-{int(datetime.now(timezone.utc).timestamp() * 1000)}.pdf"
    dest_path.write_bytes(pdf_bytes)

    cur = db.execute(
        """
        INSERT INTO documents (po_id, invoice_id, doc_type, file_name, mime_type, storage_path, uploaded_by)
        VALUES (?, ?, 'invoice_pdf', ?, 'application/pdf', ?, ?)
        """,
        (po_id, invoice_id, safe_name, str(dest_path), actor["id"] if actor else None),
    )
    return int(cur.lastrowid)


def _has_report_and_welcome(db: sqlite3.Connection, ps: dict[str, Any]) -> tuple[bool, bool]:
    has_report = bool(ps["stage_6_report_signed_date"]) or bool(
        db.execute("SELECT id FROM documents WHERE po_store_id = ? AND doc_type = 'signed_report' AND deleted_at IS NULL", (ps["id"],)).fetchone()
    )
    has_welcome = bool(ps["stage_7_live_date"]) or bool(
        db.execute("SELECT id FROM documents WHERE po_store_id = ? AND doc_type = 'welcome_eml' AND deleted_at IS NULL", (ps["id"],)).fetchone()
    )
    return has_report, has_welcome


def _get_next_part_number(db: sqlite3.Connection, po_id: int) -> int:
    row = db.execute(
        "SELECT COALESCE(MAX(part_no), 0) AS max_part FROM invoices WHERE po_id = ? AND match_status = 'matched' AND deleted_at IS NULL",
        (po_id,),
    ).fetchone()
    return int(row["max_part"]) + 1


def process_zoho_invoice(
    db: sqlite3.Connection,
    raw_inv: dict[str, Any],
    actor: dict[str, Any] | None = None,
    *,
    pdf_bytes: bytes | None = None,
) -> dict[str, Any]:
    zoho_invoice_id = str(raw_inv.get("zohoInvoiceId") or raw_inv.get("invoice_id") or "").strip()
    invoice_no = str(raw_inv.get("invoiceNo") or raw_inv.get("invoice_number") or "").strip()
    if not zoho_invoice_id or not invoice_no:
        raise ApiError("zohoInvoiceId and invoiceNo are required.", status_code=400)

    invoice_date = normalize_date_string(raw_inv.get("invoiceDate") or raw_inv.get("date")) or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    reference_number = str(raw_inv.get("referenceNumber") or raw_inv.get("reference_number") or "").strip()
    store_codes = parse_store_codes(raw_inv.get("rawStoreCodes") if raw_inv.get("rawStoreCodes") is not None else (raw_inv.get("storeCodes") or raw_inv.get("cf_store_codes")))
    raw_store_codes = ", ".join(store_codes)

    taxable_value = float(raw_inv.get("taxableValue") if raw_inv.get("taxableValue") is not None else (raw_inv.get("sub_total") or 0))
    discount = float(raw_inv.get("discount") or 0)
    gst_amount = float(raw_inv.get("gstAmount") if raw_inv.get("gstAmount") is not None else (raw_inv.get("tax_total") or 0))
    total_amount = float(raw_inv.get("totalAmount") if raw_inv.get("totalAmount") is not None else (raw_inv.get("total") or (taxable_value - discount + gst_amount)))
    less_advance = float(raw_inv.get("lessAdvance") or 0)
    balance_amount = float(raw_inv.get("balanceAmount") if raw_inv.get("balanceAmount") is not None else (total_amount - less_advance))

    resolved_pdf = pdf_bytes or generate_sandbox_invoice_pdf(
        {
            "invoiceNo": invoice_no,
            "invoiceDate": invoice_date,
            "referenceNumber": reference_number,
            "rawStoreCodes": raw_store_codes,
            "taxableValue": taxable_value,
            "discount": discount,
            "gstAmount": gst_amount,
            "totalAmount": total_amount,
            "lessAdvance": less_advance,
            "balanceAmount": balance_amount,
        }
    )

    existing_inv = db.execute("SELECT * FROM invoices WHERE zoho_invoice_id = ? AND deleted_at IS NULL", (zoho_invoice_id,)).fetchone()
    if existing_inv and existing_inv["match_status"] == "matched":
        db.execute(
            """
            UPDATE invoices
            SET taxable_value = ?, discount = ?, gst_amount = ?, total_amount = ?,
                less_advance = ?, balance_amount = ?, synced_at = datetime('now')
            WHERE id = ?
            """,
            (taxable_value, discount, gst_amount, total_amount, less_advance, balance_amount, existing_inv["id"]),
        )
        return {"status": "already_matched", "invoiceId": existing_inv["id"]}

    match_status = "unmatched"
    conflict_reason = ""
    matched_po = None
    matched_po_stores: list[dict[str, Any]] = []

    if not reference_number:
        conflict_reason = "Missing Reference number (PO no.) on Zoho invoice."
    else:
        matched_po = db.execute("SELECT * FROM pos WHERE lower(po_no) = lower(?) AND deleted_at IS NULL", (reference_number,)).fetchone()
        if not matched_po:
            conflict_reason = f"PO '{reference_number}' not found in tracker."
        elif not store_codes:
            conflict_reason = "Store Code(s) custom field is empty on Zoho invoice."
        else:
            po_stores = db.execute(
                """
                SELECT ps.*, st.store_code
                FROM po_stores ps
                JOIN stores st ON st.id = ps.store_id
                WHERE ps.po_id = ? AND ps.deleted_at IS NULL
                """,
                (matched_po["id"],),
            ).fetchall()
            by_code = {ps["store_code"].lower(): ps for ps in po_stores}
            missing_codes = [c for c in store_codes if c.lower() not in by_code]
            if missing_codes:
                match_status = "unmatched"
                conflict_reason = f"Store code(s) not found on PO '{matched_po['po_no']}': {', '.join(missing_codes)}."
            else:
                matched_po_stores = [by_code[c.lower()] for c in store_codes]
                already_invoiced = [ps for ps in matched_po_stores if ps["is_invoiced"] == 1]
                if already_invoiced:
                    match_status = "conflict"
                    conflict_reason = f"Double-billing blocked: store(s) {', '.join(s['store_code'] for s in already_invoiced)} already invoiced."
                else:
                    missing_gates: list[str] = []
                    for ps in matched_po_stores:
                        has_rep, has_wel = _has_report_and_welcome(db, ps)
                        if not has_rep or not has_wel:
                            parts = []
                            if not has_rep:
                                parts.append("signed report")
                            if not has_wel:
                                parts.append("welcome mail")
                            missing_gates.append(f"{ps['store_code']} (missing {' & '.join(parts)})")
                    if missing_gates:
                        match_status = "conflict"
                        conflict_reason = f"Blocked pending Stage 6/7: {'; '.join(missing_gates)}. Admin override required."
                    else:
                        match_status = "matched"

    with db_transaction(db):
        part_no = _get_next_part_number(db, matched_po["id"]) if (match_status == "matched" and matched_po) else None
        if existing_inv:
            invoice_id = existing_inv["id"]
            db.execute(
                """
                UPDATE invoices
                SET invoice_no = ?, po_id = ?, part_no = ?, invoice_date = ?,
                    taxable_value = ?, discount = ?, gst_amount = ?, total_amount = ?,
                    less_advance = ?, balance_amount = ?, reference_number = ?, raw_store_codes = ?,
                    match_status = ?, conflict_reason = ?, synced_at = datetime('now')
                WHERE id = ?
                """,
                (
                    invoice_no, matched_po["id"] if matched_po else None, part_no, invoice_date,
                    taxable_value, discount, gst_amount, total_amount,
                    less_advance, balance_amount, reference_number, raw_store_codes,
                    match_status, conflict_reason, invoice_id,
                ),
            )
        else:
            cur = db.execute(
                """
                INSERT INTO invoices (
                  zoho_invoice_id, invoice_no, po_id, part_no, invoice_date,
                  taxable_value, discount, gst_amount, total_amount, less_advance, balance_amount,
                  reference_number, raw_store_codes, match_status, conflict_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    zoho_invoice_id, invoice_no, matched_po["id"] if matched_po else None, part_no, invoice_date,
                    taxable_value, discount, gst_amount, total_amount, less_advance, balance_amount,
                    reference_number, raw_store_codes, match_status, conflict_reason,
                ),
            )
            invoice_id = int(cur.lastrowid)

        _save_invoice_pdf(
            db,
            po_id=matched_po["id"] if matched_po else None,
            invoice_id=invoice_id,
            invoice_no=invoice_no,
            pdf_bytes=resolved_pdf,
            actor=actor,
        )

        if match_status == "matched" and matched_po:
            per_store_amt = round(total_amount / len(matched_po_stores), 2) if matched_po_stores else 0.0
            for ps in matched_po_stores:
                db.execute(
                    "INSERT INTO invoice_stores (invoice_id, po_store_id, store_allocated_amount) VALUES (?, ?, ?)",
                    (invoice_id, ps["id"], ps["store_value"] or per_store_amt),
                )
                db.execute(
                    """
                    UPDATE po_stores
                    SET is_invoiced = 1,
                        stage_8_invoice_raised_date = ?,
                        current_stage = MAX(current_stage, 8),
                        updated_at = datetime('now')
                    WHERE id = ?
                    """,
                    (invoice_date, ps["id"]),
                )
            po_status = recalculate_po_status(db, matched_po["id"])
            log_activity(
                db,
                actor_user_id=actor["id"] if actor else None,
                actor_email=actor["email"] if actor else "zoho-sync@bipolarfactory.com",
                actor_role=actor["role"] if actor else "system",
                entity_type="invoice",
                entity_id=invoice_id,
                action="invoice_matched",
                new_value=f"{invoice_no} -> PO {matched_po['po_no']} Part {part_no} ({', '.join(s['store_code'] for s in matched_po_stores)}) [{po_status}]",
            )
        else:
            log_activity(
                db,
                actor_user_id=actor["id"] if actor else None,
                actor_email=actor["email"] if actor else "zoho-sync@bipolarfactory.com",
                actor_role=actor["role"] if actor else "system",
                entity_type="invoice",
                entity_id=invoice_id,
                action="invoice_conflict" if match_status == "conflict" else "invoice_unmatched",
                new_value=f"{invoice_no}: {conflict_reason}",
            )

    return {"status": match_status, "invoiceId": invoice_id, "partNo": part_no, "conflictReason": conflict_reason}


def manually_link_invoice(
    db: sqlite3.Connection,
    invoice_id: int,
    *,
    po_id: int,
    po_store_ids: list[int],
    override_reason: str = "",
    actor: dict[str, Any],
) -> dict[str, Any]:
    inv = db.execute("SELECT * FROM invoices WHERE id = ? AND deleted_at IS NULL", (int(invoice_id),)).fetchone()
    if not inv:
        raise ApiError("Invoice not found.", status_code=404)
    if inv["match_status"] == "matched":
        raise ApiError("This invoice is already matched.", status_code=409)

    po = db.execute("SELECT * FROM pos WHERE id = ? AND deleted_at IS NULL", (int(po_id),)).fetchone()
    if not po:
        raise ApiError("Target Purchase Order not found.", status_code=404)

    unique_ids = list(dict.fromkeys(int(x) for x in (po_store_ids or []) if x))
    if not unique_ids:
        raise ApiError("Select at least one PO-store to link.", status_code=400)

    placeholders = ",".join("?" for _ in unique_ids)
    stores = db.execute(
        f"""
        SELECT ps.*, st.store_code
        FROM po_stores ps
        JOIN stores st ON st.id = ps.store_id
        WHERE ps.po_id = ? AND ps.id IN ({placeholders}) AND ps.deleted_at IS NULL
        """,
        [po["id"], *unique_ids],
    ).fetchall()
    if len(stores) != len(unique_ids):
        raise ApiError("One or more selected stores do not belong to the chosen PO.", status_code=400)

    already_invoiced = [s for s in stores if s["is_invoiced"] == 1]
    if already_invoiced:
        raise ApiError(
            f"Double-billing prevented: store(s) {', '.join(s['store_code'] for s in already_invoiced)} are already invoiced.",
            status_code=409,
        )

    missing_gate_stores = []
    for s in stores:
        has_rep, has_wel = _has_report_and_welcome(db, s)
        if not has_rep or not has_wel:
            missing_gate_stores.append(s)

    clean_override = str(override_reason or "").strip()
    if missing_gate_stores:
        if actor["role"] != "admin":
            raise ApiError(
                f"Store(s) {', '.join(s['store_code'] for s in missing_gate_stores)} lack a signed report or welcome mail. Only an Admin can override with a reason.",
                status_code=403,
            )
        if not clean_override:
            raise ApiError("Admin override reason is mandatory when invoicing a store missing a signed report or welcome mail.", status_code=400)

    with db_transaction(db):
        part_no = _get_next_part_number(db, po["id"])
        store_codes_str = ", ".join(s["store_code"] for s in stores)

        db.execute(
            """
            UPDATE invoices
            SET po_id = ?, part_no = ?, reference_number = ?, raw_store_codes = ?,
                match_status = 'matched', conflict_reason = '', synced_at = datetime('now')
            WHERE id = ?
            """,
            (po["id"], part_no, po["po_no"], store_codes_str, inv["id"]),
        )
        db.execute("UPDATE documents SET po_id = ? WHERE invoice_id = ? AND deleted_at IS NULL", (po["id"], inv["id"]))

        missing_id_set = {m["id"] for m in missing_gate_stores}
        per_store_amt = round(inv["total_amount"] / len(stores), 2)
        for s in stores:
            db.execute(
                "INSERT INTO invoice_stores (invoice_id, po_store_id, store_allocated_amount) VALUES (?, ?, ?)",
                (inv["id"], s["id"], s["store_value"] or per_store_amt),
            )
            db.execute(
                """
                UPDATE po_stores
                SET is_invoiced = 1,
                    stage_8_invoice_raised_date = ?,
                    current_stage = MAX(current_stage, 8),
                    admin_override_reason = COALESCE(NULLIF(?, ''), admin_override_reason),
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (inv["invoice_date"], clean_override if s["id"] in missing_id_set else "", s["id"]),
            )

        po_status = recalculate_po_status(db, po["id"])
        if missing_gate_stores:
            log_activity(
                db,
                actor_user_id=actor["id"],
                actor_email=actor["email"],
                actor_role=actor["role"],
                entity_type="invoice",
                entity_id=inv["id"],
                action="admin_invoice_override",
                new_value=f"{inv['invoice_no']}: {clean_override}",
                metadata={"poId": po["id"], "stores": [m["store_code"] for m in missing_gate_stores]},
            )

        log_activity(
            db,
            actor_user_id=actor["id"],
            actor_email=actor["email"],
            actor_role=actor["role"],
            entity_type="invoice",
            entity_id=inv["id"],
            action="invoice_manually_linked",
            new_value=f"{inv['invoice_no']} -> PO {po['po_no']} Part {part_no} ({store_codes_str}) [{po_status}]",
        )

    return get_invoice_detail(db, inv["id"])


def _get_zoho_access_token(client: httpx.Client) -> str:
    now_ts = datetime.now(timezone.utc).timestamp()
    if _zoho_token_cache["access_token"] and now_ts < _zoho_token_cache["expires_at"] - 60:
        return str(_zoho_token_cache["access_token"])

    tok_res = client.post(
        f"{settings.zoho_accounts_domain}/oauth/v2/token",
        data={
            "refresh_token": settings.zoho_refresh_token,
            "client_id": settings.zoho_client_id,
            "client_secret": settings.zoho_client_secret,
            "grant_type": "refresh_token",
        },
    )
    tok_json = tok_res.json()
    if tok_res.status_code != 200 or not tok_json.get("access_token"):
        raise RuntimeError(f"Zoho OAuth refresh failed: {tok_json.get('error') or tok_res.status_code}")
    ttl = float(tok_json.get("expires_in") or 3600)
    _zoho_token_cache["access_token"] = tok_json["access_token"]
    _zoho_token_cache["expires_at"] = now_ts + ttl
    return str(tok_json["access_token"])


def _fetch_live_zoho_invoices() -> list[dict[str, Any]]:
    with httpx.Client(timeout=20.0) as client:
        access_token = _get_zoho_access_token(client)
        headers = {"Authorization": f"Zoho-oauthtoken {access_token}"}
        all_summaries: list[dict[str, Any]] = []
        page = 1
        while page <= 10:
            list_res = client.get(
                f"{settings.zoho_domain}/books/v3/invoices",
                params={"organization_id": settings.zoho_org_id, "per_page": 100, "page": page},
                headers=headers,
            )
            if list_res.status_code == 401:
                _zoho_token_cache["access_token"] = None
                access_token = _get_zoho_access_token(client)
                headers = {"Authorization": f"Zoho-oauthtoken {access_token}"}
                list_res = client.get(
                    f"{settings.zoho_domain}/books/v3/invoices",
                    params={"organization_id": settings.zoho_org_id, "per_page": 100, "page": page},
                    headers=headers,
                )
            list_json = list_res.json()
            if list_res.status_code != 200 or list_json.get("code") != 0:
                raise RuntimeError(f"Zoho Books invoice list failed: {list_json.get('message') or list_res.status_code}")

            page_invoices = list_json.get("invoices", [])
            all_summaries.extend(page_invoices)
            if not list_json.get("page_context", {}).get("has_more_page"):
                break
            page += 1

        results = []
        for summary in all_summaries:
            if str(summary.get("status") or "").lower() == "void":
                continue
            det_res = client.get(
                f"{settings.zoho_domain}/books/v3/invoices/{summary['invoice_id']}",
                params={"organization_id": settings.zoho_org_id},
                headers=headers,
            )
            inv = det_res.json().get("invoice", summary)
            cf = next(
                (f for f in inv.get("custom_fields", []) if "store code" in str(f.get("label") or f.get("api_name") or "").lower()),
                None,
            )
            pdf_bytes = None
            try:
                pdf_res = client.get(
                    f"{settings.zoho_domain}/books/v3/invoices/{summary['invoice_id']}",
                    params={"organization_id": settings.zoho_org_id, "accept": "pdf"},
                    headers=headers,
                )
                if pdf_res.status_code == 200:
                    pdf_bytes = pdf_res.content
            except Exception:
                pass

            results.append(
                {
                    "rawInv": {
                        "zohoInvoiceId": inv["invoice_id"],
                        "invoiceNo": inv["invoice_number"],
                        "invoiceDate": inv["date"],
                        "referenceNumber": inv.get("reference_number") or "",
                        "rawStoreCodes": cf.get("value") if cf else "",
                        "taxableValue": float(inv.get("sub_total") or 0),
                        "discount": float(inv.get("discount_total") or 0),
                        "gstAmount": float(inv.get("tax_total") or 0),
                        "totalAmount": float(inv.get("total") or 0),
                        "lessAdvance": float(inv.get("credits_applied") or 0),
                        "balanceAmount": float(inv.get("balance") or 0),
                    },
                    "pdfBytes": pdf_bytes,
                }
            )
        return results


def run_zoho_sync(
    db: sqlite3.Connection,
    actor: dict[str, Any] | None = None,
    *,
    sandbox_invoices: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    global _last_sync_meta
    live = _is_live_zoho()

    batch: list[dict[str, Any]] = []
    if sandbox_invoices is not None:
        batch = [{"rawInv": r, "pdfBytes": None} for r in sandbox_invoices]
    elif live:
        batch = _fetch_live_zoho_invoices()
    else:
        while _sandbox_queue:
            batch.append({"rawInv": _sandbox_queue.pop(0), "pdfBytes": None})

    matched = 0
    unmatched = 0
    conflicts = 0
    outcomes = []

    for item in batch:
        res = process_zoho_invoice(db, item["rawInv"], actor, pdf_bytes=item["pdfBytes"])
        outcomes.append(res)
        if res["status"] in {"matched", "already_matched"}:
            matched += 1
        elif res["status"] == "conflict":
            conflicts += 1
        else:
            unmatched += 1

    _last_sync_meta = {
        "lastSyncedAt": datetime.now(timezone.utc).isoformat(),
        "mode": "zoho_oauth_readonly" if live else "sandbox",
        "processed": len(batch),
        "matched": matched,
        "unmatched": unmatched,
        "conflicts": conflicts,
        "lastError": None,
    }
    return {**_last_sync_meta, "outcomes": outcomes}


def list_invoices(db: sqlite3.Connection, *, match_status: str = "") -> list[dict[str, Any]]:
    sql = """
      SELECT
        inv.*,
        p.po_no, p.brand,
        c.name AS client_name,
        (SELECT d.id FROM documents d WHERE d.invoice_id = inv.id AND d.doc_type = 'invoice_pdf' AND d.deleted_at IS NULL LIMIT 1) AS pdf_document_id
      FROM invoices inv
      LEFT JOIN pos p ON p.id = inv.po_id
      LEFT JOIN clients c ON c.id = p.client_id
      WHERE inv.deleted_at IS NULL
    """
    params: list[Any] = []
    if match_status:
        sql += " AND inv.match_status = ?"
        params.append(match_status)
    sql += " ORDER BY inv.invoice_date DESC, inv.id DESC"
    rows = db.execute(sql, params).fetchall()

    for r in rows:
        r["linked_stores"] = db.execute(
            """
            SELECT ist.invoice_id, ps.id AS po_store_id, st.store_code, st.store_name, st.city, st.region
            FROM invoice_stores ist
            JOIN po_stores ps ON ps.id = ist.po_store_id
            JOIN stores st ON st.id = ps.store_id
            WHERE ist.invoice_id = ?
            """,
            (r["id"],),
        ).fetchall()
    return rows


def get_invoice_detail(db: sqlite3.Connection, invoice_id: int) -> dict[str, Any] | None:
    row = db.execute(
        """
        SELECT inv.*, p.po_no, p.brand, c.name AS client_name
        FROM invoices inv
        LEFT JOIN pos p ON p.id = inv.po_id
        LEFT JOIN clients c ON c.id = p.client_id
        WHERE inv.id = ? AND inv.deleted_at IS NULL
        """,
        (int(invoice_id),),
    ).fetchone()
    if not row:
        return None
    row["linked_stores"] = db.execute(
        """
        SELECT ist.po_store_id, ist.store_allocated_amount, st.store_code, st.store_name, st.city, st.state, st.region
        FROM invoice_stores ist
        JOIN po_stores ps ON ps.id = ist.po_store_id
        JOIN stores st ON st.id = ps.store_id
        WHERE ist.invoice_id = ?
        """,
        (row["id"],),
    ).fetchall()
    return row


def list_ready_to_invoice_stores(db: sqlite3.Connection) -> list[dict[str, Any]]:
    return db.execute(
        """
        SELECT
          ps.id AS po_store_id, ps.po_id, ps.store_value, ps.advance_allocated,
          ps.stage_6_report_signed_date, ps.stage_7_live_date, ps.current_stage,
          p.po_no, p.brand, p.po_date,
          c.name AS client_name,
          st.store_code, st.store_name, st.city, st.state, st.region
        FROM po_stores ps
        JOIN pos p ON p.id = ps.po_id
        JOIN clients c ON c.id = p.client_id
        JOIN stores st ON st.id = ps.store_id
        WHERE ps.deleted_at IS NULL
          AND p.deleted_at IS NULL
          AND ps.is_invoiced = 0
          AND ps.stage_6_report_signed_date IS NOT NULL
          AND ps.stage_7_live_date IS NOT NULL
        ORDER BY p.po_no ASC, st.store_code ASC
        """
    ).fetchall()
