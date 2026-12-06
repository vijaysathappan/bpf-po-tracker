import base64
from datetime import datetime, timezone
import html
import io
import json
from pathlib import Path
import re
import sqlite3
from typing import Any

from PIL import Image
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from ..config import settings
from ..db import db_transaction
from ..errors import ApiError
from .audit import log_activity
from .po_extractor import normalize_date_string
from .po_service import recalculate_po_status


def _allocate_pro_rata(total: float, weights: list[float]) -> list[float]:
    n = len(weights)
    if n == 0:
        return []
    total_val = round(float(total or 0), 2)
    clean_w = [max(0.0, float(w or 0)) for w in weights]
    sum_w = sum(clean_w)
    if sum_w <= 0:
        clean_w = [1.0] * n
        sum_w = float(n)
    allocs: list[float] = []
    running = 0.0
    for idx, w in enumerate(clean_w):
        if idx == n - 1:
            allocs.append(round(total_val - running, 2))
        else:
            share = round(total_val * (w / sum_w), 2)
            allocs.append(share)
            running += share
    return allocs


def format_inr(num: Any) -> str:
    if num is None or num == "":
        return ""
    val = float(num)
    negative = val < 0
    val = abs(val)
    whole_str, dec_str = f"{val:.2f}".split(".")
    if len(whole_str) <= 3:
        grouped = whole_str
    else:
        last3 = whole_str[-3:]
        rest = whole_str[:-3]
        parts = []
        while len(rest) > 2:
            parts.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.insert(0, rest)
        grouped = ",".join(parts) + "," + last3
    return f"-{grouped}.{dec_str}" if negative else f"{grouped}.{dec_str}"


def format_dmy(iso_date: str | None) -> str:
    if not iso_date:
        return ""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", str(iso_date))
    if not m:
        return str(iso_date)
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"


def _extract_first_name(email_or_name: str | None) -> str:
    clean = str(email_or_name or "").strip()
    if not clean:
        return "Team"
    local = clean.split("@")[0]
    token = re.split(r"[._\-]", local)[0] or "Team"
    return token[0].upper() + token[1:]


def hydrate_template(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    return {
        **row,
        "to_rules": json.loads(row.get("to_rules_json") or "{}"),
        "cc_list": json.loads(row.get("cc_list_json") or "[]"),
        "table_columns": json.loads(row.get("table_columns_json") or "[]"),
        "attachment_rules": json.loads(row.get("attachment_rules_json") or "{}"),
    }


def list_templates(db: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = db.execute(
        """
        SELECT et.*, c.name AS client_name
        FROM email_templates et
        JOIN clients c ON c.id = et.client_id
        WHERE et.deleted_at IS NULL
        ORDER BY et.id ASC
        """
    ).fetchall()
    return [hydrate_template(r) for r in rows]


def create_template(db: sqlite3.Connection, payload: dict[str, Any], actor: dict[str, Any]) -> dict[str, Any]:
    client_id = int(payload.get("clientId") or 0)
    template_name = str(payload.get("templateName") or "").strip()
    sender_mailbox = str(payload.get("senderMailbox") or "accounts@bipolarfactory.com").strip()
    subject_pattern = str(payload.get("subjectPattern") or "").strip()
    if not client_id or not template_name or not subject_pattern:
        raise ApiError("clientId, templateName, and subjectPattern are required.", status_code=400)

    cur = db.execute(
        """
        INSERT INTO email_templates (
          client_id, template_name, sender_mailbox, subject_pattern,
          to_rules_json, cc_list_json, greeting_text, body_text,
          table_columns_json, current_invoice_remark, attachment_rules_json, is_active
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
        """,
        (
            client_id,
            template_name,
            sender_mailbox,
            subject_pattern,
            json.dumps(payload.get("toRules") or {"default": []}),
            json.dumps(payload.get("ccList") or []),
            str(payload.get("greetingText") or "Hi {To first name},"),
            str(payload.get("bodyText") or "Please find the relevant details and invoice attached."),
            json.dumps(payload.get("tableColumns") or []),
            str(payload.get("currentInvoiceRemark") or "Submitted for current billing"),
            json.dumps(
                payload.get("attachmentRules")
                or {
                    "merged_pdf_pattern": "{Invoice No}-merged.pdf",
                    "merged_pdf_order": ["invoice_pdf", "po_pdf", "signed_report"],
                    "include_welcome_eml": True,
                }
            ),
        ),
    )
    tpl_id = int(cur.lastrowid)
    log_activity(
        db,
        actor_user_id=actor["id"],
        actor_email=actor["email"],
        actor_role=actor["role"],
        entity_type="email_template",
        entity_id=tpl_id,
        action="template_created",
        new_value=template_name,
    )
    row = db.execute(
        "SELECT et.*, c.name AS client_name FROM email_templates et JOIN clients c ON c.id = et.client_id WHERE et.id = ?",
        (tpl_id,),
    ).fetchone()
    return hydrate_template(row)


def update_template(db: sqlite3.Connection, template_id: int, payload: dict[str, Any], actor: dict[str, Any]) -> dict[str, Any]:
    existing = db.execute("SELECT * FROM email_templates WHERE id = ? AND deleted_at IS NULL", (int(template_id),)).fetchone()
    if not existing:
        raise ApiError("Email template not found.", status_code=404)

    next_name = str(payload["templateName"]).strip() if "templateName" in payload else existing["template_name"]
    next_sender = str(payload["senderMailbox"]).strip() if "senderMailbox" in payload else existing["sender_mailbox"]
    next_subject = str(payload["subjectPattern"]).strip() if "subjectPattern" in payload else existing["subject_pattern"]
    next_to = json.dumps(payload["toRules"]) if "toRules" in payload else existing["to_rules_json"]
    next_cc = json.dumps(payload["ccList"]) if "ccList" in payload else existing["cc_list_json"]
    next_greet = str(payload["greetingText"]) if "greetingText" in payload else existing["greeting_text"]
    next_body = str(payload["bodyText"]) if "bodyText" in payload else existing["body_text"]
    next_cols = json.dumps(payload["tableColumns"]) if "tableColumns" in payload else existing["table_columns_json"]
    next_remark = str(payload["currentInvoiceRemark"]) if "currentInvoiceRemark" in payload else existing["current_invoice_remark"]
    next_att = json.dumps(payload["attachmentRules"]) if "attachmentRules" in payload else existing["attachment_rules_json"]
    next_active = (1 if payload["isActive"] else 0) if "isActive" in payload else existing["is_active"]

    db.execute(
        """
        UPDATE email_templates
        SET template_name = ?, sender_mailbox = ?, subject_pattern = ?,
            to_rules_json = ?, cc_list_json = ?, greeting_text = ?, body_text = ?,
            table_columns_json = ?, current_invoice_remark = ?, attachment_rules_json = ?,
            is_active = ?, updated_at = datetime('now')
        WHERE id = ?
        """,
        (next_name, next_sender, next_subject, next_to, next_cc, next_greet, next_body, next_cols, next_remark, next_att, next_active, existing["id"]),
    )
    log_activity(
        db,
        actor_user_id=actor["id"],
        actor_email=actor["email"],
        actor_role=actor["role"],
        entity_type="email_template",
        entity_id=existing["id"],
        action="template_updated",
        new_value=next_name,
    )
    row = db.execute(
        "SELECT et.*, c.name AS client_name FROM email_templates et JOIN clients c ON c.id = et.client_id WHERE et.id = ?",
        (existing["id"],),
    ).fetchone()
    return hydrate_template(row)


def _image_bytes_to_pdf_bytes(img_bytes: bytes) -> bytes:
    img = Image.open(io.BytesIO(img_bytes))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    page_w, page_h = A4
    scale = min((page_w - 80) / img.width, (page_h - 80) / img.height, 1.0)
    draw_w = img.width * scale
    draw_h = img.height * scale
    c.drawImage(ImageReader(io.BytesIO(img_bytes)), 40, page_h - 40 - draw_h, width=draw_w, height=draw_h)
    c.save()
    return buf.getvalue()


def _text_page_pdf_bytes(text: str) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont("Helvetica", 12)
    c.drawString(48, 760, text)
    c.save()
    return buf.getvalue()


def build_merged_invoice_pdf(db: sqlite3.Connection, invoice_id: int, actor: dict[str, Any] | None = None) -> dict[str, Any]:
    invoice = db.execute("SELECT * FROM invoices WHERE id = ? AND deleted_at IS NULL", (int(invoice_id),)).fetchone()
    if not invoice or not invoice["po_id"]:
        raise ApiError("Matched invoice not found.", status_code=404)

    po = db.execute("SELECT * FROM pos WHERE id = ? AND deleted_at IS NULL", (invoice["po_id"],)).fetchone()
    tpl_row = db.execute(
        "SELECT * FROM email_templates WHERE client_id = ? AND is_active = 1 AND deleted_at IS NULL ORDER BY id ASC LIMIT 1",
        (po["client_id"],),
    ).fetchone()
    template = hydrate_template(tpl_row)
    order = (template or {}).get("attachment_rules", {}).get("merged_pdf_order") or ["invoice_pdf", "po_pdf", "signed_report"]

    linked_store_ids = [
        r["po_store_id"]
        for r in db.execute("SELECT po_store_id FROM invoice_stores WHERE invoice_id = ?", (invoice["id"],)).fetchall()
    ]
    inv_docs = db.execute(
        "SELECT * FROM documents WHERE invoice_id = ? AND doc_type = 'invoice_pdf' AND deleted_at IS NULL ORDER BY id DESC LIMIT 1",
        (invoice["id"],),
    ).fetchall()
    po_docs = db.execute(
        "SELECT * FROM documents WHERE po_id = ? AND doc_type = 'po_pdf' AND deleted_at IS NULL ORDER BY id DESC LIMIT 1",
        (po["id"],),
    ).fetchall()

    rep_docs = []
    if linked_store_ids:
        placeholders = ",".join("?" for _ in linked_store_ids)
        rep_docs = db.execute(
            f"""
            SELECT * FROM documents
            WHERE po_store_id IN ({placeholders}) AND doc_type = 'signed_report' AND deleted_at IS NULL
            ORDER BY po_store_id ASC, id DESC
            """,
            linked_store_ids,
        ).fetchall()

    buckets = {"invoice_pdf": inv_docs, "po_pdf": po_docs, "signed_report": rep_docs}
    writer = PdfWriter()
    included_sources: list[dict[str, Any]] = []

    for kind in order:
        for doc_row in buckets.get(kind, []):
            sp = doc_row.get("storage_path") or ""
            if not sp or not Path(sp).exists():
                continue
            raw_bytes = Path(sp).read_bytes()
            mime = str(doc_row.get("mime_type") or "").lower()
            fname = str(doc_row.get("file_name") or "").lower()

            if "pdf" in mime or fname.endswith(".pdf"):
                try:
                    reader = PdfReader(io.BytesIO(raw_bytes))
                    for page in reader.pages:
                        writer.add_page(page)
                except Exception:
                    fallback = PdfReader(io.BytesIO(_text_page_pdf_bytes(f"Document Attachment: {doc_row['file_name']} ({kind})")))
                    for page in fallback.pages:
                        writer.add_page(page)
                included_sources.append({"docId": doc_row["id"], "docType": kind, "fileName": doc_row["file_name"]})
            elif any(x in mime for x in ("png", "jpg", "jpeg")) or fname.endswith((".png", ".jpg", ".jpeg")):
                img_pdf = PdfReader(io.BytesIO(_image_bytes_to_pdf_bytes(raw_bytes)))
                for page in img_pdf.pages:
                    writer.add_page(page)
                included_sources.append({"docId": doc_row["id"], "docType": kind, "fileName": doc_row["file_name"]})

    if len(writer.pages) == 0:
        fallback = PdfReader(io.BytesIO(_text_page_pdf_bytes(f"Merged Packet for Invoice {invoice['invoice_no']} (PO #{po['po_no']})")))
        for page in fallback.pages:
            writer.add_page(page)

    out_buf = io.BytesIO()
    writer.write(out_buf)
    merged_bytes = out_buf.getvalue()

    merged_dir = Path(settings.upload_dir) / "merged"
    merged_dir.mkdir(parents=True, exist_ok=True)
    pattern = (template or {}).get("attachment_rules", {}).get("merged_pdf_pattern") or "{Invoice No}-merged.pdf"
    file_name = re.sub(r"\{Invoice No\}", invoice["invoice_no"], pattern, flags=re.IGNORECASE)
    safe_inv = re.sub(r"[^a-zA-Z0-9_-]", "_", invoice["invoice_no"])
    dest_path = merged_dir / f"{safe_inv}-merged-{int(datetime.now(timezone.utc).timestamp() * 1000)}.pdf"
    dest_path.write_bytes(merged_bytes)

    db.execute("UPDATE documents SET deleted_at = datetime('now') WHERE invoice_id = ? AND doc_type = 'merged_pdf' AND deleted_at IS NULL", (invoice["id"],))
    doc_cur = db.execute(
        """
        INSERT INTO documents (po_id, invoice_id, doc_type, file_name, mime_type, storage_path, uploaded_by)
        VALUES (?, ?, 'merged_pdf', ?, 'application/pdf', ?, ?)
        """,
        (po["id"], invoice["id"], file_name, str(dest_path), actor["id"] if actor else None),
    )

    return {
        "documentId": int(doc_cur.lastrowid),
        "fileName": file_name,
        "storagePath": str(dest_path),
        "pageCount": len(writer.pages),
        "includedSources": included_sources,
        "pdfBuffer": merged_bytes,
    }


def build_submission_email_draft(db: sqlite3.Connection, invoice_id: int) -> dict[str, Any]:
    invoice = db.execute(
        """
        SELECT inv.*, p.po_no, p.client_id, p.brand, p.po_date, c.name AS client_name
        FROM invoices inv
        JOIN pos p ON p.id = inv.po_id
        JOIN clients c ON c.id = p.client_id
        WHERE inv.id = ? AND inv.deleted_at IS NULL
        """,
        (int(invoice_id),),
    ).fetchone()
    if not invoice:
        raise ApiError("Matched invoice not found.", status_code=404)

    tpl_row = db.execute(
        "SELECT * FROM email_templates WHERE client_id = ? AND is_active = 1 AND deleted_at IS NULL ORDER BY id ASC LIMIT 1",
        (invoice["client_id"],),
    ).fetchone()
    if not tpl_row:
        raise ApiError(f"No active email template configured for client '{invoice['client_name']}'.", status_code=404)
    template = hydrate_template(tpl_row)

    all_po_stores = db.execute(
        """
        SELECT ps.*, st.store_code, st.store_name, st.city, st.state, st.region
        FROM po_stores ps
        JOIN stores st ON st.id = ps.store_id
        WHERE ps.po_id = ? AND ps.deleted_at IS NULL
        ORDER BY ps.id ASC
        """,
        (invoice["po_id"],),
    ).fetchall()

    current_links = db.execute("SELECT po_store_id, store_allocated_amount FROM invoice_stores WHERE invoice_id = ?", (invoice["id"],)).fetchall()
    current_id_set = {l["po_store_id"] for l in current_links}

    other_rows = db.execute(
        """
        SELECT ist.po_store_id, inv.id AS invoice_id, inv.invoice_no, inv.invoice_date,
               inv.taxable_value, inv.gst_amount, inv.total_amount, inv.less_advance, inv.balance_amount,
               inv.submission_date, ist.store_allocated_amount
        FROM invoice_stores ist
        JOIN invoices inv ON inv.id = ist.invoice_id
        WHERE inv.po_id = ? AND inv.deleted_at IS NULL AND inv.match_status = 'matched'
        ORDER BY ist.id ASC
        """,
        (invoice["po_id"],),
    ).fetchall()
    inv_groups: dict[int, list[dict[str, Any]]] = {}
    for r in other_rows:
        inv_groups.setdefault(r["invoice_id"], []).append(r)

    ps_by_id = {ps["id"]: ps for ps in all_po_stores}
    store_alloc_map: dict[int, dict[str, Any]] = {}
    for inv_id, grp in inv_groups.items():
        sample = grp[0]
        val_weights = [
            float((ps_by_id.get(g["po_store_id"]) or {}).get("store_value") or g.get("store_allocated_amount") or 0)
            for g in grp
        ]
        adv_weights = [
            float((ps_by_id.get(g["po_store_id"]) or {}).get("advance_allocated") or 0)
            for g in grp
        ]
        if sum(adv_weights) <= 0:
            adv_weights = val_weights
        tax_shares = _allocate_pro_rata(float(sample["taxable_value"] or 0), val_weights)
        gst_shares = _allocate_pro_rata(float(sample["gst_amount"] or 0), val_weights)
        tot_shares = _allocate_pro_rata(float(sample["total_amount"] or 0), val_weights)
        adv_shares = _allocate_pro_rata(float(sample["less_advance"] or 0), adv_weights)
        bal_shares = _allocate_pro_rata(float(sample["balance_amount"] or 0), val_weights)
        for i, g in enumerate(grp):
            store_alloc_map[g["po_store_id"]] = {
                "invoice_id": inv_id,
                "invoice_no": sample["invoice_no"],
                "invoice_date": sample["invoice_date"],
                "taxable": tax_shares[i],
                "gst": gst_shares[i],
                "total": tot_shares[i],
                "less_adv": adv_shares[i],
                "balance": bal_shares[i],
            }

    current_stores = [s for s in all_po_stores if s["id"] in current_id_set]
    primary_state = (current_stores[0]["state"] if current_stores else (all_po_stores[0]["state"] if all_po_stores else "Telangana"))
    primary_region = (current_stores[0]["region"] if current_stores else (all_po_stores[0]["region"] if all_po_stores else "TG"))

    to_rules = template["to_rules"] or {}
    to_list = to_rules.get(primary_region) or to_rules.get(primary_state) or to_rules.get("default") or []
    cc_list = template["cc_list"] or []
    to_first_name = _extract_first_name(to_list[0] if to_list else "")

    is_partial = (invoice["part_no"] and invoice["part_no"] > 1) or len(current_stores) < len(all_po_stores)
    part_suffix = f" - Part {invoice['part_no']}" if (is_partial and invoice["part_no"]) else ""

    subject = template["subject_pattern"]
    subject = re.sub(r"<\{State\}>|\{State\}", primary_state, subject, flags=re.IGNORECASE)
    subject = re.sub(r"<\{PO No\}>|\{PO No\}", invoice["po_no"], subject, flags=re.IGNORECASE)
    subject = re.sub(r"<\{Invoice No\}>|\{Invoice No\}", invoice["invoice_no"], subject, flags=re.IGNORECASE)
    subject = re.sub(r"\{Part Suffix\}", part_suffix, subject, flags=re.IGNORECASE)

    greeting = re.sub(r"\{To first name\}", to_first_name, template["greeting_text"], flags=re.IGNORECASE)
    body = template["body_text"]

    totals = {"noOfStores": 0, "invWithoutGst": 0.0, "gst": 0.0, "totInvValue": 0.0, "lessAdvance": 0.0, "balanceInvValue": 0.0}

    table_rows = []
    for idx, ps in enumerate(all_po_stores, start=1):
        is_current = ps["id"] in current_id_set
        alloc = store_alloc_map.get(ps["id"])
        is_earlier = (not is_current) and bool(alloc)
        is_live = bool(ps["stage_7_live_date"]) or ps["current_stage"] >= 7

        row_inv_no = ""
        row_inv_date = ""
        row_taxable: Any = ""
        row_gst: Any = ""
        row_total: Any = ""
        row_less_adv: Any = ""
        row_balance: Any = ""
        row_no_stores: Any = ""

        if is_current and alloc:
            row_no_stores = 1
            row_inv_no = invoice["invoice_no"]
            row_inv_date = format_dmy(invoice["invoice_date"])
            row_taxable = alloc["taxable"]
            row_gst = alloc["gst"]
            row_total = alloc["total"]
            row_less_adv = alloc["less_adv"]
            row_balance = alloc["balance"]
            remarks = template["current_invoice_remark"] or "Submitted for current billing"
        elif is_earlier and alloc:
            row_no_stores = 1
            row_inv_no = alloc["invoice_no"]
            row_inv_date = format_dmy(alloc["invoice_date"])
            row_taxable = alloc["taxable"]
            row_gst = alloc["gst"]
            row_total = alloc["total"]
            row_less_adv = alloc["less_adv"]
            row_balance = alloc["balance"]
            remarks = "Already mailed the details"
        else:
            remarks = "Live - Yet to be invoiced" if is_live else "Pending - Yet to be live"

        if row_no_stores == 1:
            totals["noOfStores"] += 1
            totals["invWithoutGst"] += float(row_taxable or 0)
            totals["gst"] += float(row_gst or 0)
            totals["totInvValue"] += float(row_total or 0)
            totals["lessAdvance"] += float(row_less_adv or 0)
            totals["balanceInvValue"] += float(row_balance or 0)

        table_rows.append(
            {
                "sNo": idx,
                "poNo": invoice["po_no"],
                "franchise": "",
                "advanceRecd": format_inr(ps["advance_allocated"]) if ps["advance_allocated"] else "",
                "storeCode": ps["store_code"],
                "liveStatus": "Live" if is_live else "",
                "region": ps["region"],
                "storeName": ps["store_name"],
                "city": ps["city"],
                "noOfStores": row_no_stores,
                "invNo": row_inv_no,
                "date": row_inv_date,
                "invValueWithoutGst": format_inr(row_taxable) if row_taxable != "" else "",
                "gst": format_inr(row_gst) if row_gst != "" else "",
                "totInvValue": format_inr(row_total) if row_total != "" else "",
                "lessAdvance": format_inr(row_less_adv) if row_less_adv != "" else "",
                "balanceInvValue": format_inr(row_balance) if row_balance != "" else "",
                "remarks": remarks,
                "_isCurrentInvoice": is_current,
            }
        )

    totals_row = {
        "sNo": "",
        "poNo": "",
        "franchise": "",
        "advanceRecd": "",
        "storeCode": "",
        "liveStatus": "",
        "region": "",
        "storeName": "Total",
        "city": "",
        "noOfStores": totals["noOfStores"],
        "invNo": "",
        "date": "",
        "invValueWithoutGst": format_inr(totals["invWithoutGst"]),
        "gst": format_inr(totals["gst"]),
        "totInvValue": format_inr(totals["totInvValue"]),
        "lessAdvance": format_inr(totals["lessAdvance"]),
        "balanceInvValue": format_inr(totals["balanceInvValue"]),
        "remarks": "",
    }

    welcome_emls = []
    if current_links:
        ids = [l["po_store_id"] for l in current_links]
        placeholders = ",".join("?" for _ in ids)
        rows = db.execute(
            f"""
            SELECT d.id, d.po_store_id, d.file_name, d.storage_path, st.store_code, st.store_name, st.state
            FROM documents d
            JOIN po_stores ps ON ps.id = d.po_store_id
            JOIN stores st ON st.id = ps.store_id
            WHERE d.po_store_id IN ({placeholders}) AND d.doc_type = 'welcome_eml' AND d.deleted_at IS NULL
            ORDER BY d.id DESC
            """,
            ids,
        ).fetchall()
        for e in rows:
            welcome_emls.append(
                {**e, "expectedFileName": f"Welcome to OlyRetail Analytics! {e['store_code']} - {e['store_name']} - {e['state']}.eml"}
            )

    merged_doc = db.execute(
        "SELECT id, file_name FROM documents WHERE invoice_id = ? AND doc_type = 'merged_pdf' AND deleted_at IS NULL ORDER BY id DESC LIMIT 1",
        (invoice["id"],),
    ).fetchone()

    cols = [
        "S.No", "PO#", "Franchise", "Advance Recd", "Store Code", "Live Status", "Region",
        "Store Name", "City", "No of Stores", "Inv No", "Date", "Inv Value without GST",
        "GST", "Tot Inv Value", "Less Advance", "Balance Inv Value", "Remarks",
    ]
    html_rows = "".join(
        f"""
        <tr{' style="background:#e0f2fe;"' if r["_isCurrentInvoice"] else ""}>
          <td>{r["sNo"]}</td><td>{html.escape(str(r["poNo"]))}</td><td>{html.escape(str(r["franchise"]))}</td>
          <td style="text-align:right;">{html.escape(str(r["advanceRecd"]))}</td><td>{html.escape(str(r["storeCode"]))}</td>
          <td>{html.escape(str(r["liveStatus"]))}</td><td>{html.escape(str(r["region"]))}</td><td>{html.escape(str(r["storeName"]))}</td>
          <td>{html.escape(str(r["city"]))}</td><td style="text-align:center;">{html.escape(str(r["noOfStores"]))}</td>
          <td>{html.escape(str(r["invNo"]))}</td><td>{html.escape(str(r["date"]))}</td>
          <td style="text-align:right;">{html.escape(str(r["invValueWithoutGst"]))}</td>
          <td style="text-align:right;">{html.escape(str(r["gst"]))}</td>
          <td style="text-align:right;">{html.escape(str(r["totInvValue"]))}</td>
          <td style="text-align:right;">{html.escape(str(r["lessAdvance"]))}</td>
          <td style="text-align:right;">{html.escape(str(r["balanceInvValue"]))}</td>
          <td>{html.escape(str(r["remarks"]))}</td>
        </tr>
        """
        for r in table_rows
    )

    html_body = (
        "<div style=\"font-family:-apple-system,BlinkMacSystemFont,'SF Pro Text',Arial,sans-serif;font-size:13px;color:#0f172a;\">"
        f"<p>{html.escape(greeting)}</p>"
        f"<p>{html.escape(body)}</p>"
        '<table border="1" cellspacing="0" cellpadding="6" style="border-collapse:collapse;font-size:12px;border-color:#cbd5e1;">'
        '<thead style="background:#052233;color:#ffffff;">'
        f"<tr>{''.join(f'<th>{html.escape(c)}</th>' for c in cols)}</tr>"
        "</thead><tbody>"
        f"{html_rows}"
        '<tr style="font-weight:bold;background:#f1f5f9;">'
        f'<td colspan="7"></td><td>Total</td><td></td><td style="text-align:center;">{totals_row["noOfStores"]}</td>'
        '<td colspan="2"></td>'
        f'<td style="text-align:right;">{totals_row["invValueWithoutGst"]}</td>'
        f'<td style="text-align:right;">{totals_row["gst"]}</td>'
        f'<td style="text-align:right;">{totals_row["totInvValue"]}</td>'
        f'<td style="text-align:right;">{totals_row["lessAdvance"]}</td>'
        f'<td style="text-align:right;">{totals_row["balanceInvValue"]}</td><td></td>'
        "</tr></tbody></table></div>"
    )

    return {
        "invoiceId": invoice["id"],
        "invoiceNo": invoice["invoice_no"],
        "poNo": invoice["po_no"],
        "partNo": invoice["part_no"],
        "isPartial": is_partial,
        "templateId": template["id"],
        "templateName": template["template_name"],
        "from": template["sender_mailbox"],
        "to": to_list,
        "cc": cc_list,
        "subject": subject,
        "greeting": greeting,
        "body": body,
        "columns": cols,
        "tableRows": table_rows,
        "totalsRow": totals_row,
        "htmlBody": html_body,
        "attachments": {
            "mergedPdfFileName": merged_doc["file_name"] if merged_doc else f"{invoice['invoice_no']}-merged.pdf",
            "mergedPdfDocumentId": merged_doc["id"] if merged_doc else None,
            "welcomeEmls": welcome_emls,
        },
    }


def _wrap_b64(data: bytes) -> str:
    b64 = base64.b64encode(data).decode("ascii")
    return "\r\n".join(b64[i : i + 76] for i in range(0, len(b64), 76))


def build_downloadable_eml_package(db: sqlite3.Connection, invoice_id: int, actor: dict[str, Any] | None = None) -> dict[str, Any]:
    draft = build_submission_email_draft(db, invoice_id)
    merged = build_merged_invoice_pdf(db, invoice_id, actor)
    boundary = f"----=_BPF_Boundary_{int(datetime.now(timezone.utc).timestamp() * 1000)}"

    parts = [
        f"From: {draft['from']}",
        f"To: {', '.join(draft['to'])}",
        *(["Cc: " + ", ".join(draft["cc"])] if draft["cc"] else []),
        f"Subject: {draft['subject']}",
        "MIME-Version: 1.0",
        f'Content-Type: multipart/mixed; boundary="{boundary}"',
        "",
        f"--{boundary}",
        'Content-Type: text/html; charset="utf-8"',
        "Content-Transfer-Encoding: 8bit",
        "",
        draft["htmlBody"],
        "",
        f"--{boundary}",
        f'Content-Type: application/pdf; name="{merged["fileName"]}"',
        "Content-Transfer-Encoding: base64",
        f'Content-Disposition: attachment; filename="{merged["fileName"]}"',
        "",
        _wrap_b64(merged["pdfBuffer"]),
    ]

    for eml in draft["attachments"]["welcomeEmls"]:
        sp = eml.get("storage_path") or ""
        if not sp or not Path(sp).exists():
            continue
        raw_bytes = Path(sp).read_bytes()
        parts.extend(
            [
                "",
                f"--{boundary}",
                f'Content-Type: message/rfc822; name="{eml["expectedFileName"]}"',
                "Content-Transfer-Encoding: base64",
                f'Content-Disposition: attachment; filename="{eml["expectedFileName"]}"',
                "",
                _wrap_b64(raw_bytes),
            ]
        )

    parts.extend(["", f"--{boundary}--", ""])
    return {
        "fileName": f"{draft['invoiceNo']}-submission-draft.eml",
        "emlBuffer": "\r\n".join(parts).encode("utf-8"),
    }


def record_invoice_submission(db: sqlite3.Connection, invoice_id: int, payload: dict[str, Any], actor: dict[str, Any]) -> dict[str, Any]:
    invoice = db.execute("SELECT * FROM invoices WHERE id = ? AND deleted_at IS NULL", (int(invoice_id),)).fetchone()
    if not invoice:
        raise ApiError("Invoice not found.", status_code=404)
    if invoice["match_status"] != "matched":
        raise ApiError("Only matched invoices can be marked submitted.", status_code=400)

    date_str = normalize_date_string(payload.get("submissionDate")) or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    clean_recipients = str(payload.get("recipients") or "").strip()
    clean_link = str(payload.get("gmailThreadLink") or "").strip()

    with db_transaction(db):
        db.execute(
            "UPDATE invoices SET submission_date = ?, submission_recipients = ?, gmail_thread_link = ?, synced_at = datetime('now') WHERE id = ?",
            (date_str, clean_recipients, clean_link, invoice["id"]),
        )
        db.execute(
            """
            UPDATE po_stores
            SET stage_9_submitted_date = ?, current_stage = MAX(current_stage, 9), updated_at = datetime('now')
            WHERE id IN (SELECT po_store_id FROM invoice_stores WHERE invoice_id = ?)
            """,
            (date_str, invoice["id"]),
        )
        log_activity(
            db,
            actor_user_id=actor["id"],
            actor_email=actor["email"],
            actor_role=actor["role"],
            entity_type="invoice",
            entity_id=invoice["id"],
            action="stage_9_invoice_submitted",
            field_name="submission_date",
            old_value=invoice["submission_date"] or "",
            new_value=f"{date_str}{f' ({clean_link})' if clean_link else ''}",
            metadata={"recipients": clean_recipients},
        )

    return db.execute("SELECT * FROM invoices WHERE id = ?", (invoice["id"],)).fetchone()


def record_invoice_approval(db: sqlite3.Connection, invoice_id: int, payload: dict[str, Any], actor: dict[str, Any]) -> dict[str, Any]:
    invoice = db.execute("SELECT * FROM invoices WHERE id = ? AND deleted_at IS NULL", (int(invoice_id),)).fetchone()
    if not invoice:
        raise ApiError("Invoice not found.", status_code=404)
    if invoice["match_status"] != "matched":
        raise ApiError("Only matched invoices can record client approval.", status_code=400)

    date_str = normalize_date_string(payload.get("approvedDate")) or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    sub_date = invoice.get("submission_date")
    if sub_date and date_str < sub_date:
        raise ApiError("Client approval date cannot be earlier than submission date.", status_code=400)
    notes = str(payload.get("approvalNotes") or "").strip()

    with db_transaction(db):
        db.execute(
            """
            UPDATE invoices
            SET approved_date = ?, approval_notes = ?, synced_at = datetime('now')
            WHERE id = ?
            """,
            (date_str, notes, invoice["id"]),
        )
        db.execute(
            """
            UPDATE po_stores
            SET stage_10_approved_date = ?, current_stage = MAX(current_stage, 10), updated_at = datetime('now')
            WHERE id IN (SELECT po_store_id FROM invoice_stores WHERE invoice_id = ?)
            """,
            (date_str, invoice["id"]),
        )
        log_activity(
            db,
            actor_user_id=actor["id"],
            actor_email=actor["email"],
            actor_role=actor["role"],
            entity_type="invoice",
            entity_id=invoice["id"],
            action="stage_10_client_approved",
            field_name="approved_date",
            old_value=invoice.get("approved_date") or "",
            new_value=date_str,
            metadata={"approvalNotes": notes},
        )

    return db.execute("SELECT * FROM invoices WHERE id = ?", (invoice["id"],)).fetchone()


def record_invoice_payment(db: sqlite3.Connection, invoice_id: int, payload: dict[str, Any], actor: dict[str, Any]) -> dict[str, Any]:
    invoice = db.execute("SELECT * FROM invoices WHERE id = ? AND deleted_at IS NULL", (int(invoice_id),)).fetchone()
    if not invoice:
        raise ApiError("Invoice not found.", status_code=404)
    if invoice["match_status"] != "matched":
        raise ApiError("Only matched invoices can record payment.", status_code=400)

    date_str = normalize_date_string(payload.get("paymentDate")) or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if invoice["invoice_date"] and date_str < invoice["invoice_date"]:
        raise ApiError("Payment date cannot be earlier than invoice date.", status_code=400)

    raw_amt = payload.get("paymentAmount")
    amount = float(raw_amt) if raw_amt not in (None, "") else float(invoice["balance_amount"] or invoice["total_amount"] or 0)
    if amount <= 0:
        raise ApiError("Payment amount must be greater than zero.", status_code=400)

    payment_ref = str(payload.get("paymentRef") or "").strip()
    prev_paid = float(invoice.get("payment_amount") or 0)
    new_paid_total = round(prev_paid + amount, 2)
    balance_target = float(invoice.get("balance_amount") or invoice.get("total_amount") or 0)
    is_fully_settled = balance_target <= 0 or new_paid_total + 1.0 >= balance_target

    with db_transaction(db):
        db.execute(
            """
            UPDATE invoices
            SET payment_date = ?, payment_amount = ?, payment_ref = ?, synced_at = datetime('now')
            WHERE id = ?
            """,
            (
                date_str,
                new_paid_total,
                payment_ref or (invoice.get("payment_ref") or ""),
                invoice["id"],
            ),
        )
        if is_fully_settled:
            db.execute(
                """
                UPDATE po_stores
                SET stage_11_payment_date = ?,
                    stage_10_approved_date = COALESCE(stage_10_approved_date, ?),
                    current_stage = MAX(current_stage, 11),
                    updated_at = datetime('now')
                WHERE id IN (SELECT po_store_id FROM invoice_stores WHERE invoice_id = ?)
                """,
                (date_str, invoice.get("approved_date") or date_str, invoice["id"]),
            )
            if invoice.get("po_id"):
                recalculate_po_status(db, int(invoice["po_id"]))

        log_activity(
            db,
            actor_user_id=actor["id"],
            actor_email=actor["email"],
            actor_role=actor["role"],
            entity_type="invoice",
            entity_id=invoice["id"],
            action="stage_11_payment_received" if is_fully_settled else "partial_payment_received",
            field_name="payment_amount",
            old_value=str(prev_paid),
            new_value=f"{new_paid_total} on {date_str}{f' ({payment_ref})' if payment_ref else ''}",
            metadata={"paymentAmount": amount, "totalPaid": new_paid_total, "fullySettled": is_fully_settled},
        )

    return db.execute("SELECT * FROM invoices WHERE id = ?", (invoice["id"],)).fetchone()
