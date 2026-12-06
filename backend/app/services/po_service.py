from datetime import datetime, timezone
import os
from pathlib import Path
import re
import shutil
import sqlite3
from typing import Any

from ..config import settings
from ..db import db_transaction
from ..errors import ApiError
from ..sanitize import sanitize_financial_data
from .audit import log_activity
from .po_extractor import infer_region_code, normalize_date_string


def recalculate_po_status(db: sqlite3.Connection, po_id: int) -> str:
    counts = db.execute(
        """
        SELECT
          COUNT(*) AS total,
          COALESCE(SUM(CASE WHEN is_invoiced = 1 THEN 1 ELSE 0 END), 0) AS invoiced,
          COALESCE(SUM(CASE WHEN stage_11_payment_date IS NOT NULL OR current_stage >= 11 THEN 1 ELSE 0 END), 0) AS paid
        FROM po_stores
        WHERE po_id = ? AND deleted_at IS NULL
        """,
        (po_id,),
    ).fetchone()

    next_status = "open"
    if counts["total"] > 0 and counts["paid"] == counts["total"]:
        next_status = "closed"
    elif counts["total"] > 0 and counts["invoiced"] == counts["total"]:
        next_status = "fully_billed"
    elif counts["invoiced"] > 0:
        next_status = "partially_billed"

    db.execute("UPDATE pos SET status = ?, updated_at = datetime('now') WHERE id = ?", (next_status, po_id))
    return next_status


def create_po_record(
    db: sqlite3.Connection,
    payload: dict[str, Any],
    actor: dict[str, Any] | None,
    *,
    source_type: str = "manual",
    uploaded_pdf: dict[str, str] | None = None,
    is_migration: bool = False,
) -> dict[str, Any]:
    po_no = str(payload.get("poNo") or "").strip()
    if not po_no:
        raise ApiError("PO Number is required.", status_code=400)

    dup_po = db.execute("SELECT id FROM pos WHERE lower(po_no) = lower(?) AND deleted_at IS NULL", (po_no,)).fetchone()
    if dup_po:
        raise ApiError(f"PO number '{po_no}' already exists.", status_code=409)

    client_id = int(payload["clientId"]) if payload.get("clientId") else None
    if not client_id and payload.get("clientName"):
        cl = db.execute(
            "SELECT id FROM clients WHERE lower(name) = lower(?) AND deleted_at IS NULL",
            (str(payload["clientName"]).strip(),),
        ).fetchone()
        if cl:
            client_id = cl["id"]
    if not client_id:
        first_client = db.execute("SELECT id FROM clients WHERE deleted_at IS NULL ORDER BY id ASC LIMIT 1").fetchone()
        client_id = first_client["id"] if first_client else None
    if not client_id:
        raise ApiError("Client is required.", status_code=400)

    stores_input = payload.get("stores") if isinstance(payload.get("stores"), list) else []
    if not stores_input:
        raise ApiError("At least one store row is required on a PO.", status_code=400)

    seen_codes: set[str] = set()
    for st in stores_input:
        code = str(st.get("storeCode") or "").strip()
        if not code or not st.get("storeName") or not st.get("city") or not st.get("state"):
            raise ApiError("Every store row must have storeCode, storeName, city, and state.", status_code=400)
        if code.lower() in seen_codes:
            raise ApiError(f"Duplicate store code '{code}' in PO '{po_no}'.", status_code=400)
        seen_codes.add(code.lower())

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    po_date = normalize_date_string(payload.get("poDate")) or today
    po_received_date = normalize_date_string(payload.get("poReceivedDate")) or po_date
    brand = str(payload.get("brand") or "Max").strip()
    advance_pct = float(payload.get("advancePct") or 0)
    line_items_input = payload.get("lineItems") if isinstance(payload.get("lineItems"), list) else []

    normalized_lines = []
    for idx, li in enumerate(line_items_input, start=1):
        qty = float(li.get("qty") or 1)
        unit_rate = float(li.get("unitRate") or 0)
        taxable = float(li.get("taxableValue") or qty * unit_rate)
        cgst_pct = float(li.get("cgstPct") or 0)
        sgst_pct = float(li.get("sgstPct") or 0)
        igst_pct = float(li.get("igstPct") or 0)
        raw_gst = li.get("gstPct")
        if raw_gst is not None and str(raw_gst).strip() != "":
            gst_pct = float(raw_gst)
        else:
            gst_pct = (cgst_pct + sgst_pct + igst_pct) or 18.0
        tot_gst = float(li.get("totalGst") or round((taxable * gst_pct) / 100.0, 2))
        tot_val = float(li.get("totalValue") or round(taxable + tot_gst, 2))
        normalized_lines.append({
            "item_no": str(li.get("itemNo") or idx * 10),
            "hsn_code": str(li.get("hsnCode") or "").strip(),
            "item_code": str(li.get("itemCode") or "").strip(),
            "item_name": str(li.get("itemName") or "Edge Kit").strip(),
            "uom": str(li.get("uom") or "EA").strip(),
            "detailed_text": str(li.get("detailedText") or "").strip(),
            "qty": qty,
            "unit_rate": unit_rate,
            "taxable": taxable,
            "gst_pct": gst_pct,
            "cgst_pct": cgst_pct,
            "sgst_pct": sgst_pct,
            "igst_pct": igst_pct,
            "tot_gst": tot_gst,
            "tot_val": tot_val,
        })

    sum_stores = sum(float(s.get("storeValue") or 0) for s in stores_input)
    sum_lines = sum(line["taxable"] for line in normalized_lines)
    sum_gst_lines = sum(line["tot_gst"] for line in normalized_lines)
    total_value = float(payload.get("totalValue") or sum_lines or sum_stores or 0)
    taxable_value = float(payload.get("taxableValue") or sum_lines or total_value or 0)
    total_gst_value = float(payload.get("totalGstValue") or sum_gst_lines or 0)
    grand_total_value = float(payload.get("grandTotalValue") or (taxable_value + total_gst_value if total_gst_value > 0 else total_value))
    sum_adv = sum(float(s.get("advanceAllocated") or 0) for s in stores_input)
    advance_amount = float(payload.get("advanceAmount") or sum_adv or round((total_value * advance_pct) / 100.0))

    order_type = str(payload.get("orderType") or "STANDARD").strip()
    payment_terms = str(payload.get("paymentTerms") or "").strip()
    delivery_date = normalize_date_string(payload.get("deliveryDate")) or None
    buyer_name = str(payload.get("buyerName") or "").strip()
    amend_no = str(payload.get("amendNo") or "").strip()
    last_amend_date = normalize_date_string(payload.get("lastAmendDate")) or None
    purchase_group = str(payload.get("purchaseGroup") or "").strip()
    subject = str(payload.get("subject") or "").strip()
    ticket_no = str(payload.get("ticketNo") or "").strip()
    indented_by = str(payload.get("indentedBy") or "").strip()
    budget_classification = str(payload.get("budgetClassification") or "").strip()
    quote_ref = str(payload.get("quoteRef") or "").strip()
    delivery_gstin = str(payload.get("deliveryGstin") or "").strip()

    with db_transaction(db):
        po_cur = db.execute(
            """
            INSERT INTO pos (
              po_no, client_id, brand, po_date, po_received_date, total_value, advance_pct, advance_amount,
              order_type, payment_terms, delivery_date, buyer_name, amend_no, last_amend_date,
              purchase_group, subject, ticket_no, indented_by, budget_classification, quote_ref,
              delivery_gstin, taxable_value, total_gst_value, grand_total_value,
              status, source_type, created_by
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?)
            """,
            (
                po_no,
                client_id,
                brand,
                po_date,
                po_received_date,
                total_value,
                advance_pct,
                advance_amount,
                order_type,
                payment_terms,
                delivery_date,
                buyer_name,
                amend_no,
                last_amend_date,
                purchase_group,
                subject,
                ticket_no,
                indented_by,
                budget_classification,
                quote_ref,
                delivery_gstin,
                taxable_value,
                total_gst_value,
                grand_total_value,
                source_type,
                actor["id"] if actor else None,
            ),
        )
        po_id = int(po_cur.lastrowid)

        if normalized_lines:
            for line in normalized_lines:
                db.execute(
                    """
                    INSERT INTO po_line_items (
                      po_id, item_no, hsn_code, item_code, item_name, uom, detailed_text,
                      qty, unit_rate, taxable_value, gst_pct, cgst_pct, sgst_pct, igst_pct, total_gst, total_value
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        po_id,
                        line["item_no"],
                        line["hsn_code"],
                        line["item_code"],
                        line["item_name"],
                        line["uom"],
                        line["detailed_text"],
                        line["qty"],
                        line["unit_rate"],
                        line["taxable"],
                        line["gst_pct"],
                        line["cgst_pct"],
                        line["sgst_pct"],
                        line["igst_pct"],
                        line["tot_gst"],
                        line["tot_val"],
                    ),
                )
        else:
            db.execute(
                "INSERT INTO po_line_items (po_id, item_name, qty, unit_rate, taxable_value, gst_pct, total_gst, total_value) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    po_id,
                    f"{brand} Edge Deployment Kit",
                    len(stores_input),
                    total_value / len(stores_input),
                    total_value,
                    18,
                    total_gst_value,
                    grand_total_value,
                ),
            )

        default_val = round(total_value / len(stores_input), 2) if total_value > 0 else 0.0
        default_adv = round(advance_amount / len(stores_input), 2) if advance_amount > 0 else 0.0

        for st in stores_input:
            code = str(st["storeCode"]).strip()
            gstin_val = str(st.get("gstin") or "").strip().upper()
            city_val = str(st.get("city") or "").strip()
            state_val = str(st.get("state") or "").strip()
            region = infer_region_code(state_val, st.get("region") or "")
            existing_store = db.execute(
                "SELECT id, gstin, state FROM stores WHERE lower(store_code) = lower(?) AND deleted_at IS NULL",
                (code,),
            ).fetchone()

            if existing_store:
                store_id = existing_store["id"]
                existing_gstin = str(existing_store["gstin"] or "").strip().upper()
                valid_gstin_pat = r"^\d{2}[A-Z]{5}\d{4}[A-Z][0-9A-Z]Z[0-9A-Z]$"
                existing_gstin_valid = bool(re.match(valid_gstin_pat, existing_gstin))
                incoming_gstin_valid = bool(re.match(valid_gstin_pat, gstin_val))
                should_sync_geo = bool(
                    incoming_gstin_valid and (not existing_gstin_valid or existing_gstin != gstin_val)
                )
                db.execute(
                    """
                    UPDATE stores
                    SET city = CASE WHEN city = '' OR ? = 1 THEN ? ELSE city END,
                        state = CASE WHEN state = '' OR ? = 1 THEN ? ELSE state END,
                        region = CASE WHEN region = '' OR ? = 1 THEN ? ELSE region END,
                        address = CASE WHEN address = '' THEN ? ELSE address END,
                        manager_name = CASE WHEN manager_name = '' THEN ? ELSE manager_name END,
                        manager_email = CASE WHEN manager_email = '' THEN ? ELSE manager_email END,
                        manager_phone = CASE WHEN manager_phone = '' THEN ? ELSE manager_phone END,
                        gstin = CASE WHEN gstin = '' OR ? = 1 THEN ? ELSE gstin END,
                        updated_at = datetime('now')
                    WHERE id = ?
                    """,
                    (
                        1 if (should_sync_geo and city_val) else 0,
                        city_val,
                        1 if (should_sync_geo and state_val) else 0,
                        state_val,
                        1 if (should_sync_geo and region) else 0,
                        region,
                        st.get("address") or "",
                        st.get("managerName") or "",
                        st.get("managerEmail") or "",
                        st.get("managerPhone") or "",
                        1 if should_sync_geo else 0,
                        gstin_val,
                        store_id,
                    ),
                )
            else:
                st_cur = db.execute(
                    """
                    INSERT INTO stores (store_code, store_name, brand, client_id, city, state, region, address, manager_name, manager_email, manager_phone, gstin)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        code,
                        str(st["storeName"]).strip(),
                        str(st.get("brand") or brand).strip(),
                        client_id,
                        str(st["city"]).strip(),
                        str(st["state"]).strip(),
                        region,
                        str(st.get("address") or "").strip(),
                        str(st.get("managerName") or "").strip(),
                        str(st.get("managerEmail") or "").strip(),
                        str(st.get("managerPhone") or "").strip(),
                        str(st.get("gstin") or "").strip(),
                    ),
                )
                store_id = int(st_cur.lastrowid)

            stage = min(max(int(st.get("currentStage") or 1), 1), 11)
            raw_sd = st.get("stageDates") or {}
            sd = {int(k): v for k, v in raw_sd.items()} if isinstance(raw_sd, dict) else {}
            s1 = normalize_date_string(sd.get(1)) or po_received_date
            is_invoiced = 1 if (st.get("isInvoiced") or stage >= 8) else 0

            ps_cur = db.execute(
                """
                INSERT INTO po_stores (
                  po_id, store_id, advance_allocated, store_value, current_stage,
                  stage_1_po_received_date, stage_2_dispatched_date, stage_3_delivered_date,
                  stage_4_assigned_date, stage_5_installed_date, stage_6_report_signed_date,
                  stage_7_live_date, stage_8_invoice_raised_date, stage_9_submitted_date,
                  stage_10_approved_date, stage_11_payment_date, is_invoiced
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    po_id,
                    store_id,
                    float(st.get("advanceAllocated") or default_adv),
                    float(st.get("storeValue") or default_val),
                    stage,
                    s1,
                    normalize_date_string(sd.get(2)) or None,
                    normalize_date_string(sd.get(3)) or None,
                    normalize_date_string(sd.get(4)) or None,
                    normalize_date_string(sd.get(5)) or None,
                    normalize_date_string(sd.get(6)) or None,
                    normalize_date_string(sd.get(7)) or None,
                    normalize_date_string(sd.get(8)) or None,
                    normalize_date_string(sd.get(9)) or None,
                    normalize_date_string(sd.get(10)) or None,
                    normalize_date_string(sd.get(11)) or None,
                    is_invoiced,
                ),
            )
            po_store_id = int(ps_cur.lastrowid)

            if st.get("docketNo"):
                ship = db.execute(
                    "SELECT id FROM shipments WHERE lower(docket_no) = lower(?) AND deleted_at IS NULL",
                    (str(st["docketNo"]).strip(),),
                ).fetchone()
                if ship:
                    db.execute(
                        """
                        INSERT INTO shipment_links (po_store_id, shipment_id, link_type, linked_by, notes)
                        VALUES (?, ?, 'primary', ?, 'Linked during open PO migration')
                        """,
                        (po_store_id, ship["id"], actor["id"] if actor else None),
                    )

        if uploaded_pdf and uploaded_pdf.get("tempPath") and os.path.exists(uploaded_pdf["tempPath"]):
            po_docs_dir = Path(settings.upload_dir) / "pos"
            po_docs_dir.mkdir(parents=True, exist_ok=True)
            safe_po = re.sub(r"[^a-zA-Z0-9_-]", "_", po_no)
            safe_name = f"{safe_po}-{int(datetime.now(timezone.utc).timestamp() * 1000)}.pdf"
            final_path = po_docs_dir / safe_name
            shutil.move(uploaded_pdf["tempPath"], final_path)

            db.execute(
                """
                INSERT INTO documents (po_id, doc_type, file_name, mime_type, storage_path, uploaded_by)
                VALUES (?, 'po_pdf', ?, 'application/pdf', ?, ?)
                """,
                (po_id, uploaded_pdf.get("originalName") or safe_name, str(final_path), actor["id"] if actor else None),
            )

        final_status = recalculate_po_status(db, po_id)

        action_name = (
            "open_po_migrated"
            if is_migration
            else "po_imported_pdf"
            if source_type == "pdf"
            else "po_imported_csv"
            if source_type == "csv"
            else "po_created"
        )
        log_activity(
            db,
            actor_user_id=actor["id"] if actor else None,
            actor_email=actor["email"] if actor else "system@bipolarfactory.com",
            actor_role=actor["role"] if actor else "system",
            entity_type="po",
            entity_id=po_id,
            action=action_name,
            new_value=f"{po_no} ({len(stores_input)} stores, status={final_status})",
            metadata={"poNo": po_no, "storeCount": len(stores_input), "sourceType": source_type},
        )

    return get_po_detail(db, po_id, actor["role"] if actor else "admin")


def list_pos(
    db: sqlite3.Connection,
    *,
    q: str = "",
    client_id: str = "",
    status: str = "",
    brand: str = "",
    user_role: str = "admin",
) -> list[dict[str, Any]]:
    sql = """
      SELECT
        p.id, p.po_no, p.client_id, p.brand, p.po_date, p.po_received_date,
        p.total_value, p.advance_pct, p.advance_amount, p.status, p.source_type, p.created_at,
        c.name AS client_name,
        COUNT(ps.id) AS total_stores,
        COALESCE(SUM(CASE WHEN ps.current_stage >= 2 THEN 1 ELSE 0 END), 0) AS dispatched_stores,
        COALESCE(SUM(CASE WHEN ps.current_stage >= 3 THEN 1 ELSE 0 END), 0) AS delivered_stores,
        COALESCE(SUM(CASE WHEN ps.current_stage >= 5 THEN 1 ELSE 0 END), 0) AS installed_stores,
        COALESCE(SUM(CASE WHEN ps.current_stage >= 7 THEN 1 ELSE 0 END), 0) AS live_stores,
        COALESCE(SUM(CASE WHEN ps.is_invoiced = 1 THEN 1 ELSE 0 END), 0) AS invoiced_stores,
        COALESCE(SUM(CASE WHEN ps.is_on_hold = 1 THEN 1 ELSE 0 END), 0) AS on_hold_stores,
        COALESCE(SUM(CASE WHEN ps.is_invoiced = 1 THEN ps.store_value ELSE 0 END), 0) AS value_billed,
        COALESCE(SUM(CASE WHEN ps.is_invoiced = 0 THEN ps.store_value ELSE 0 END), 0) AS value_remaining
      FROM pos p
      JOIN clients c ON c.id = p.client_id
      LEFT JOIN po_stores ps ON ps.po_id = p.id AND ps.deleted_at IS NULL
      WHERE p.deleted_at IS NULL
    """
    params: list[Any] = []
    if client_id:
        sql += " AND p.client_id = ?"
        params.append(int(client_id))
    if status:
        sql += " AND p.status = ?"
        params.append(status)
    if brand:
        sql += " AND lower(p.brand) = lower(?)"
        params.append(brand)
    if q:
        sql += " AND (lower(p.po_no) LIKE ? OR lower(p.brand) LIKE ? OR lower(c.name) LIKE ?)"
        pat = f"%{q.lower()}%"
        params.extend([pat, pat, pat])

    sql += " GROUP BY p.id ORDER BY p.po_received_date DESC, p.id DESC"
    rows = db.execute(sql, params).fetchall()
    return sanitize_financial_data(rows, user_role)


def get_po_detail(db: sqlite3.Connection, po_id: int, user_role: str) -> dict[str, Any] | None:
    po = db.execute(
        """
        SELECT p.*, c.name AS client_name, c.billing_entity
        FROM pos p
        JOIN clients c ON c.id = p.client_id
        WHERE p.id = ? AND p.deleted_at IS NULL
        """,
        (int(po_id),),
    ).fetchone()
    if not po:
        return None

    line_items = db.execute(
        """
        SELECT id, po_id, item_no, hsn_code, item_code, item_name, uom, detailed_text,
               qty, unit_rate, taxable_value, gst_pct, cgst_pct, sgst_pct, igst_pct, total_gst, total_value
        FROM po_line_items WHERE po_id = ? AND deleted_at IS NULL ORDER BY id ASC
        """,
        (po["id"],),
    ).fetchall()

    stores = db.execute(
        """
        SELECT
          ps.*,
          st.store_code, st.store_name, st.brand, st.city, st.state, st.region,
          st.address, st.manager_name, st.manager_phone, st.gstin
        FROM po_stores ps
        JOIN stores st ON st.id = ps.store_id
        WHERE ps.po_id = ? AND ps.deleted_at IS NULL
        ORDER BY st.store_code ASC
        """,
        (po["id"],),
    ).fetchall()

    documents = db.execute(
        "SELECT id, doc_type, file_name, mime_type, uploaded_at FROM documents WHERE po_id = ? AND deleted_at IS NULL ORDER BY id DESC",
        (po["id"],),
    ).fetchall()

    summary = {
        "total_stores": len(stores),
        "dispatched_stores": sum(1 for s in stores if s["current_stage"] >= 2),
        "delivered_stores": sum(1 for s in stores if s["current_stage"] >= 3),
        "installed_stores": sum(1 for s in stores if s["current_stage"] >= 5),
        "live_stores": sum(1 for s in stores if s["current_stage"] >= 7),
        "invoiced_stores": sum(1 for s in stores if s["is_invoiced"] == 1),
        "on_hold_stores": sum(1 for s in stores if s["is_on_hold"] == 1),
        "value_billed": sum(s["store_value"] for s in stores if s["is_invoiced"] == 1),
        "value_remaining": sum(s["store_value"] for s in stores if s["is_invoiced"] == 0),
    }

    return sanitize_financial_data({"po": {**po, **summary}, "lineItems": line_items, "stores": stores, "documents": documents}, user_role)


def soft_delete_po(db: sqlite3.Connection, po_id: int, actor: dict[str, Any]) -> None:
    po = db.execute("SELECT id, po_no FROM pos WHERE id = ? AND deleted_at IS NULL", (int(po_id),)).fetchone()
    if not po:
        raise ApiError("PO not found.", status_code=404)

    inv_cnt = db.execute(
        "SELECT COUNT(*) AS cnt FROM po_stores WHERE po_id = ? AND is_invoiced = 1 AND deleted_at IS NULL",
        (po["id"],),
    ).fetchone()["cnt"]
    if inv_cnt > 0:
        raise ApiError(f"Cannot delete PO '{po['po_no']}' because {inv_cnt} store(s) are already invoiced.", status_code=409)

    db.execute("BEGIN")
    try:
        db.execute("UPDATE po_stores SET deleted_at = datetime('now') WHERE po_id = ? AND deleted_at IS NULL", (po["id"],))
        db.execute("UPDATE pos SET deleted_at = datetime('now') WHERE id = ?", (po["id"],))
        log_activity(
            db,
            actor_user_id=actor["id"],
            actor_email=actor["email"],
            actor_role=actor["role"],
            entity_type="po",
            entity_id=po["id"],
            action="soft_deleted",
            field_name="deleted_at",
            old_value="null",
            new_value=po["po_no"],
        )
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise
