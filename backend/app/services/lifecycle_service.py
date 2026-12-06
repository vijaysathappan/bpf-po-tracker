from datetime import datetime, timezone
import os
from pathlib import Path
import re
import sqlite3
from typing import Any

from ..config import settings
from ..db import db_transaction
from ..errors import ApiError
from ..sanitize import sanitize_financial_data
from .audit import log_activity
from .po_extractor import normalize_date_string

HOLD_REASONS = [
    "store not ready (fit-out / civil work)",
    "power or network not ready",
    "store manager unavailable",
    "device faulty / replacement sent",
    "client hold",
    "awaiting PO amendment",
    "other",
]

HOLD_OWNER_SIDES = ["BPF", "client_store", "vendor", "courier"]


def _get_po_store_or_throw(db: sqlite3.Connection, po_store_id: int) -> dict[str, Any]:
    row = db.execute(
        """
        SELECT
          ps.*,
          p.po_no, p.client_id, p.brand, p.po_date,
          st.store_code, st.store_name, st.city, st.state, st.region, st.manager_name
        FROM po_stores ps
        JOIN pos p ON p.id = ps.po_id
        JOIN stores st ON st.id = ps.store_id
        WHERE ps.id = ? AND ps.deleted_at IS NULL AND p.deleted_at IS NULL
        """,
        (int(po_store_id),),
    ).fetchone()
    if not row:
        raise ApiError("PO-Store record not found.", status_code=404)
    return row


def redact_passwords_from_eml_bytes(raw_bytes: bytes) -> bytes:
    text = raw_bytes.decode("utf-8", errors="replace")
    redacted = re.sub(
        r"^([ \t]*(?:dashboard\s*)?(?:password|passcode|pwd)\s*[:=].*)$",
        "[REDACTED_PASSWORD_LINE — See Gmail thread]",
        text,
        flags=re.IGNORECASE | re.MULTILINE,
    )
    return redacted.encode("utf-8")


def diff_days(from_date: str | None, to_date: str | None) -> int | None:
    if not from_date or not to_date:
        return None
    try:
        a = datetime.strptime(from_date[:10], "%Y-%m-%d")
        b = datetime.strptime(to_date[:10], "%Y-%m-%d")
        return max(0, (b - a).days)
    except ValueError:
        return None


def client_hold_days_between(holds: list[dict[str, Any]], from_date: str | None, to_date: str | None) -> int:
    """Compute union of overlapping client-side hold days within [from_date, to_date]."""
    if not from_date or not to_date or not holds:
        return 0
    try:
        start_dt = datetime.strptime(from_date[:10], "%Y-%m-%d")
        end_dt = datetime.strptime(to_date[:10], "%Y-%m-%d")
    except ValueError:
        return 0
    if end_dt <= start_dt:
        return 0

    intervals: list[tuple[datetime, datetime]] = []
    for h in holds:
        if h["owner_side"] != "client_store":
            continue
        try:
            h_start = datetime.strptime(h["start_date"][:10], "%Y-%m-%d")
            h_end_str = h["actual_end_date"] or to_date
            h_end = datetime.strptime(h_end_str[:10], "%Y-%m-%d")
        except ValueError:
            continue
        lo = max(start_dt, h_start)
        hi = min(end_dt, h_end)
        if hi > lo:
            intervals.append((lo, hi))

    if not intervals:
        return 0

    intervals.sort(key=lambda iv: iv[0])
    merged: list[tuple[datetime, datetime]] = [intervals[0]]
    for cur_start, cur_end in intervals[1:]:
        prev_start, prev_end = merged[-1]
        if cur_start <= prev_end:
            merged[-1] = (prev_start, max(prev_end, cur_end))
        else:
            merged.append((cur_start, cur_end))

    return sum((hi - lo).days for lo, hi in merged)


def link_shipment(
    db: sqlite3.Connection,
    po_store_id: int,
    *,
    shipment_id: int,
    link_type: str = "primary",
    mark_original_faulty: bool = False,
    notes: str = "",
    actor: dict[str, Any],
) -> dict[str, Any]:
    ps = _get_po_store_or_throw(db, po_store_id)
    if link_type not in {"primary", "replacement"}:
        raise ApiError("linkType must be 'primary' or 'replacement'.", status_code=400)

    shipment = db.execute("SELECT * FROM shipments WHERE id = ? AND deleted_at IS NULL", (int(shipment_id),)).fetchone()
    if not shipment:
        raise ApiError("Dispatch shipment not found.", status_code=404)

    existing = db.execute(
        "SELECT id FROM shipment_links WHERE po_store_id = ? AND shipment_id = ? AND deleted_at IS NULL",
        (ps["id"], shipment["id"]),
    ).fetchone()
    if existing:
        raise ApiError(f"Shipment {shipment['docket_no']} is already linked to this PO-store.", status_code=409)

    db.execute("BEGIN")
    try:
        db.execute(
            "INSERT INTO shipment_links (po_store_id, shipment_id, link_type, linked_by, notes) VALUES (?, ?, ?, ?, ?)",
            (ps["id"], shipment["id"], link_type, actor["id"], str(notes or "").strip()),
        )

        if link_type == "primary":
            delivered = shipment["courier_status"] == "delivered" and shipment["delivery_date"]
            next_stage = max(ps["current_stage"], 3 if delivered else 2)
            s2_date = ps["stage_2_dispatched_date"] or shipment["dispatch_date"]
            s3_date = ps["stage_3_delivered_date"] or (shipment["delivery_date"] if shipment["courier_status"] == "delivered" else None)

            db.execute(
                """
                UPDATE po_stores
                SET current_stage = ?, stage_2_dispatched_date = ?, stage_3_delivered_date = ?, updated_at = datetime('now')
                WHERE id = ?
                """,
                (next_stage, s2_date, s3_date, ps["id"]),
            )
        elif mark_original_faulty:
            db.execute(
                """
                UPDATE shipments
                SET courier_status = 'rto_faulty', updated_at = datetime('now')
                WHERE id IN (
                  SELECT shipment_id FROM shipment_links
                  WHERE po_store_id = ? AND link_type = 'primary' AND deleted_at IS NULL
                )
                """,
                (ps["id"],),
            )

        log_activity(
            db,
            actor_user_id=actor["id"],
            actor_email=actor["email"],
            actor_role=actor["role"],
            entity_type="po_store",
            entity_id=ps["id"],
            action="replacement_shipment_linked" if link_type == "replacement" else "shipment_linked",
            new_value=f"{shipment['docket_no']} ({shipment['edge_serial']})",
            metadata={"poNo": ps["po_no"], "storeCode": ps["store_code"], "linkType": link_type, "datesPreserved": link_type == "replacement"},
        )
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise

    return get_store_timeline(db, ps["id"], actor["role"])


def mark_delivered(
    db: sqlite3.Connection,
    po_store_id: int,
    *,
    delivery_date: str,
    received_by: str = "",
    notes: str = "",
    actor: dict[str, Any],
) -> dict[str, Any]:
    ps = _get_po_store_or_throw(db, po_store_id)
    date_str = normalize_date_string(delivery_date)
    if not date_str:
        raise ApiError("Valid deliveryDate (YYYY-MM-DD) is required.", status_code=400)
    if ps.get("stage_2_dispatched_date") and date_str < ps["stage_2_dispatched_date"][:10]:
        raise ApiError(f"Delivery date ({date_str}) cannot be earlier than dispatch date ({ps['stage_2_dispatched_date'][:10]}).", status_code=400)

    with db_transaction(db):
        next_stage = max(ps["current_stage"], 3)
        db.execute(
            "UPDATE po_stores SET current_stage = ?, stage_3_delivered_date = ?, updated_at = datetime('now') WHERE id = ?",
            (next_stage, date_str, ps["id"]),
        )
        db.execute(
            """
            UPDATE shipments
            SET courier_status = 'delivered',
                delivery_date = COALESCE(delivery_date, ?),
                received_by = CASE WHEN received_by = '' THEN ? ELSE received_by END,
                updated_at = datetime('now')
            WHERE id IN (SELECT shipment_id FROM shipment_links WHERE po_store_id = ? AND deleted_at IS NULL)
              AND courier_status IN ('dispatched', 'in_transit')
            """,
            (date_str, str(received_by or "").strip(), ps["id"]),
        )
        log_activity(
            db,
            actor_user_id=actor["id"],
            actor_email=actor["email"],
            actor_role=actor["role"],
            entity_type="po_store",
            entity_id=ps["id"],
            action="stage_3_delivered",
            field_name="stage_3_delivered_date",
            old_value=ps["stage_3_delivered_date"] or "",
            new_value=date_str,
            metadata={"receivedBy": received_by, "notes": notes},
        )

    return get_store_timeline(db, ps["id"], actor["role"])


def assign_installation(
    db: sqlite3.Connection,
    po_store_id: int,
    payload: dict[str, Any],
    actor: dict[str, Any],
) -> dict[str, Any]:
    ps = _get_po_store_or_throw(db, po_store_id)
    installer_type = str(payload.get("installerType") or "").strip()
    if installer_type not in {"third_party_vendor", "store_manager_assisted", "bpf_engineer"}:
        raise ApiError("installerType must be 'third_party_vendor', 'store_manager_assisted', or 'bpf_engineer'.", status_code=400)

    vendor_id = int(payload["vendorId"]) if payload.get("vendorId") else None
    bpf_engineer_name = str(payload.get("bpfEngineerName") or "").strip()
    technician_name = str(payload.get("technicianName") or "").strip()
    technician_phone = str(payload.get("technicianPhone") or "").strip()
    planned_date = normalize_date_string(payload.get("plannedDate")) or None
    assigned_date = normalize_date_string(payload.get("assignedDate")) or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    vendor_cost = float(payload.get("vendorCost") or 0)
    remarks = str(payload.get("remarks") or "").strip()

    if installer_type == "third_party_vendor":
        if not vendor_id:
            raise ApiError("Vendor selection is mandatory for third-party vendor installation.", status_code=400)
        v_exists = db.execute("SELECT id FROM vendors WHERE id = ? AND deleted_at IS NULL", (vendor_id,)).fetchone()
        if not v_exists:
            raise ApiError("Selected vendor not found.", status_code=404)
    elif not bpf_engineer_name:
        raise ApiError("BPF engineer name is mandatory for store-manager assisted or on-site BPF installation.", status_code=400)

    db.execute("BEGIN")
    try:
        existing = db.execute("SELECT id FROM installations WHERE po_store_id = ?", (ps["id"],)).fetchone()
        if existing:
            db.execute(
                """
                UPDATE installations
                SET installer_type = ?, vendor_id = ?, technician_name = ?, technician_phone = ?,
                    bpf_engineer_name = ?, planned_date = ?, vendor_cost = ?, remarks = ?,
                    deleted_at = NULL, updated_at = datetime('now')
                WHERE po_store_id = ?
                """,
                (installer_type, vendor_id, technician_name, technician_phone, bpf_engineer_name, planned_date, vendor_cost, remarks, ps["id"]),
            )
        else:
            db.execute(
                """
                INSERT INTO installations (
                  po_store_id, installer_type, vendor_id, technician_name, technician_phone,
                  bpf_engineer_name, planned_date, vendor_cost, remarks
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (ps["id"], installer_type, vendor_id, technician_name, technician_phone, bpf_engineer_name, planned_date, vendor_cost, remarks),
            )

        next_stage = max(ps["current_stage"], 4)
        db.execute(
            """
            UPDATE po_stores
            SET current_stage = ?, stage_4_assigned_date = COALESCE(stage_4_assigned_date, ?), updated_at = datetime('now')
            WHERE id = ?
            """,
            (next_stage, assigned_date, ps["id"]),
        )
        log_activity(
            db,
            actor_user_id=actor["id"],
            actor_email=actor["email"],
            actor_role=actor["role"],
            entity_type="po_store",
            entity_id=ps["id"],
            action="stage_4_installation_assigned",
            new_value=f"{installer_type} ({assigned_date})",
            metadata={"vendorId": vendor_id, "bpfEngineerName": bpf_engineer_name, "plannedDate": planned_date},
        )
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise

    return get_store_timeline(db, ps["id"], actor["role"])


def _save_store_document(
    db: sqlite3.Connection,
    *,
    po_id: int,
    po_store_id: int,
    doc_type: str,
    file_name: str,
    mime_type: str,
    content_bytes: bytes,
    gmail_message_link: str = "",
    actor: dict[str, Any],
    strip_passwords: bool = False,
) -> int:
    store_dir = Path(settings.upload_dir) / "stores" / str(po_store_id)
    store_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(file_name or "").suffix or ".bin"
    base = re.sub(r"[^a-zA-Z0-9._-]", "_", Path(file_name or "file").stem)
    dest_path = store_dir / f"{doc_type}-{int(datetime.now(timezone.utc).timestamp() * 1000)}-{base}{ext}"

    final_bytes = redact_passwords_from_eml_bytes(content_bytes) if strip_passwords else content_bytes
    dest_path.write_bytes(final_bytes)

    cur = db.execute(
        """
        INSERT INTO documents (po_id, po_store_id, doc_type, file_name, mime_type, storage_path, gmail_message_link, uploaded_by)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (po_id, po_store_id, doc_type, file_name or dest_path.name, mime_type or "application/octet-stream", str(dest_path), gmail_message_link.strip(), actor["id"]),
    )
    return int(cur.lastrowid)


def mark_installed(
    db: sqlite3.Connection,
    po_store_id: int,
    *,
    install_date: str,
    remarks: str = "",
    files: list[dict[str, Any]],
    actor: dict[str, Any],
) -> dict[str, Any]:
    ps = _get_po_store_or_throw(db, po_store_id)
    date_str = normalize_date_string(install_date)
    if not date_str:
        raise ApiError("Valid installDate (YYYY-MM-DD) is required.", status_code=400)
    if ps.get("stage_3_delivered_date") and date_str < ps["stage_3_delivered_date"][:10]:
        raise ApiError(f"Install date ({date_str}) cannot be earlier than delivery date ({ps['stage_3_delivered_date'][:10]}).", status_code=400)

    with db_transaction(db):
        next_stage = max(ps["current_stage"], 5)
        db.execute(
            "UPDATE po_stores SET current_stage = ?, stage_5_installed_date = ?, updated_at = datetime('now') WHERE id = ?",
            (next_stage, date_str, ps["id"]),
        )
        clean_remarks = str(remarks or "").strip()
        db.execute(
            """
            UPDATE installations
            SET actual_date = ?,
                remarks = CASE WHEN ? != '' THEN ? ELSE remarks END,
                updated_at = datetime('now')
            WHERE po_store_id = ? AND deleted_at IS NULL
            """,
            (date_str, clean_remarks, clean_remarks, ps["id"]),
        )
        for f in files:
            _save_store_document(
                db,
                po_id=ps["po_id"],
                po_store_id=ps["id"],
                doc_type="install_photo",
                file_name=f["filename"],
                mime_type=f["content_type"],
                content_bytes=f["bytes"],
                actor=actor,
            )
        log_activity(
            db,
            actor_user_id=actor["id"],
            actor_email=actor["email"],
            actor_role=actor["role"],
            entity_type="po_store",
            entity_id=ps["id"],
            action="stage_5_installed",
            field_name="stage_5_installed_date",
            old_value=ps["stage_5_installed_date"] or "",
            new_value=date_str,
            metadata={"photosCount": len(files), "remarks": clean_remarks},
        )

    return get_store_timeline(db, ps["id"], actor["role"])


def record_signed_report(
    db: sqlite3.Connection,
    po_store_id: int,
    *,
    sign_off_date: str,
    store_manager_name: str = "",
    file_info: dict[str, Any] | None,
    actor: dict[str, Any],
) -> dict[str, Any]:
    ps = _get_po_store_or_throw(db, po_store_id)
    date_str = normalize_date_string(sign_off_date)
    if not date_str:
        raise ApiError("Valid signOffDate (YYYY-MM-DD) is required.", status_code=400)
    if ps.get("stage_5_installed_date") and date_str < ps["stage_5_installed_date"][:10]:
        raise ApiError(f"Sign-off date ({date_str}) cannot be earlier than installation date ({ps['stage_5_installed_date'][:10]}).", status_code=400)
    if not file_info:
        raise ApiError("Signed installation report file (PDF or photo) is required.", status_code=400)

    db.execute("BEGIN")
    try:
        doc_id = _save_store_document(
            db,
            po_id=ps["po_id"],
            po_store_id=ps["id"],
            doc_type="signed_report",
            file_name=file_info["filename"],
            mime_type=file_info["content_type"],
            content_bytes=file_info["bytes"],
            actor=actor,
        )
        if store_manager_name and store_manager_name.strip():
            db.execute("UPDATE stores SET manager_name = ?, updated_at = datetime('now') WHERE id = ?", (store_manager_name.strip(), ps["store_id"]))

        next_stage = max(ps["current_stage"], 6)
        db.execute(
            "UPDATE po_stores SET current_stage = ?, stage_6_report_signed_date = ?, updated_at = datetime('now') WHERE id = ?",
            (next_stage, date_str, ps["id"]),
        )
        log_activity(
            db,
            actor_user_id=actor["id"],
            actor_email=actor["email"],
            actor_role=actor["role"],
            entity_type="po_store",
            entity_id=ps["id"],
            action="stage_6_report_signed",
            field_name="stage_6_report_signed_date",
            old_value=ps["stage_6_report_signed_date"] or "",
            new_value=date_str,
            metadata={"documentId": doc_id, "storeManagerName": store_manager_name},
        )
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise

    return get_store_timeline(db, ps["id"], actor["role"])


def mark_store_live(
    db: sqlite3.Connection,
    po_store_id: int,
    *,
    live_date: str,
    gmail_message_link: str = "",
    file_info: dict[str, Any] | None,
    actor: dict[str, Any],
) -> dict[str, Any]:
    ps = _get_po_store_or_throw(db, po_store_id)
    date_str = normalize_date_string(live_date)
    if not date_str:
        raise ApiError("Valid liveDate (YYYY-MM-DD) is required.", status_code=400)
    if ps.get("stage_5_installed_date") and date_str < ps["stage_5_installed_date"][:10]:
        raise ApiError(f"Live date ({date_str}) cannot be earlier than installation date ({ps['stage_5_installed_date'][:10]}).", status_code=400)
    if not gmail_message_link and not file_info:
        raise ApiError("Provide either the Gmail message link or upload the welcome .eml file.", status_code=400)

    db.execute("BEGIN")
    try:
        doc_id = None
        if file_info:
            doc_id = _save_store_document(
                db,
                po_id=ps["po_id"],
                po_store_id=ps["id"],
                doc_type="welcome_eml",
                file_name=file_info["filename"],
                mime_type=file_info["content_type"],
                content_bytes=file_info["bytes"],
                gmail_message_link=gmail_message_link,
                actor=actor,
                strip_passwords=True,
            )
        elif gmail_message_link:
            cur = db.execute(
                """
                INSERT INTO documents (po_id, po_store_id, doc_type, file_name, mime_type, storage_path, gmail_message_link, uploaded_by)
                VALUES (?, ?, 'welcome_eml', ?, 'message/rfc822', '', ?, ?)
                """,
                (ps["po_id"], ps["id"], f"Welcome-Link-{ps['store_code']}.url", gmail_message_link.strip(), actor["id"]),
            )
            doc_id = int(cur.lastrowid)

        next_stage = max(ps["current_stage"], 7)
        db.execute(
            "UPDATE po_stores SET current_stage = ?, stage_7_live_date = ?, updated_at = datetime('now') WHERE id = ?",
            (next_stage, date_str, ps["id"]),
        )
        log_activity(
            db,
            actor_user_id=actor["id"],
            actor_email=actor["email"],
            actor_role=actor["role"],
            entity_type="po_store",
            entity_id=ps["id"],
            action="stage_7_live",
            field_name="stage_7_live_date",
            old_value=ps["stage_7_live_date"] or "",
            new_value=date_str,
            metadata={"documentId": doc_id, "gmailMessageLink": gmail_message_link},
        )
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise

    return get_store_timeline(db, ps["id"], actor["role"])


def place_on_hold(
    db: sqlite3.Connection,
    po_store_id: int,
    payload: dict[str, Any],
    actor: dict[str, Any],
) -> dict[str, Any]:
    ps = _get_po_store_or_throw(db, po_store_id)
    if ps["is_on_hold"] == 1:
        raise ApiError("This PO-store already has an active hold. Resolve it before adding another.", status_code=409)

    clean_reason = str(payload.get("reason") or "").strip()
    clean_owner = str(payload.get("ownerSide") or "").strip()
    clean_expected = normalize_date_string(payload.get("expectedEndDate"))
    clean_start = normalize_date_string(payload.get("startDate")) or datetime.now(timezone.utc).strftime("%Y-%m-%d")

    if not clean_reason:
        raise ApiError("Hold reason is required.", status_code=400)
    if clean_owner not in HOLD_OWNER_SIDES:
        raise ApiError(f"ownerSide must be one of: {', '.join(HOLD_OWNER_SIDES)}.", status_code=400)
    if not clean_expected:
        raise ApiError("expectedEndDate (YYYY-MM-DD) is required.", status_code=400)
    if clean_expected < clean_start:
        raise ApiError("Expected hold end date cannot be earlier than hold start date.", status_code=400)

    db.execute("BEGIN")
    try:
        cur = db.execute(
            """
            INSERT INTO holds (po_store_id, stage, reason, owner_side, start_date, expected_end_date, notes, created_by)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (ps["id"], ps["current_stage"], clean_reason, clean_owner, clean_start, clean_expected, str(payload.get("notes") or "").strip(), actor["id"]),
        )
        db.execute("UPDATE po_stores SET is_on_hold = 1, updated_at = datetime('now') WHERE id = ?", (ps["id"],))
        log_activity(
            db,
            actor_user_id=actor["id"],
            actor_email=actor["email"],
            actor_role=actor["role"],
            entity_type="po_store",
            entity_id=ps["id"],
            action="hold_placed",
            new_value=f"{clean_reason} [{clean_owner}] until {clean_expected}",
            metadata={"holdId": int(cur.lastrowid), "stage": ps["current_stage"], "ownerSide": clean_owner},
        )
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise

    return get_store_timeline(db, ps["id"], actor["role"])


def resolve_hold(
    db: sqlite3.Connection,
    po_store_id: int,
    hold_id: int,
    payload: dict[str, Any],
    actor: dict[str, Any],
) -> dict[str, Any]:
    ps = _get_po_store_or_throw(db, po_store_id)
    hold = db.execute(
        "SELECT * FROM holds WHERE id = ? AND po_store_id = ? AND actual_end_date IS NULL AND deleted_at IS NULL",
        (int(hold_id), ps["id"]),
    ).fetchone()
    if not hold:
        raise ApiError("Active hold record not found.", status_code=404)

    end_str = normalize_date_string(payload.get("actualEndDate")) or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if hold.get("start_date") and end_str < hold["start_date"][:10]:
        raise ApiError(f"Hold resolution date ({end_str}) cannot be earlier than hold start date ({hold['start_date'][:10]}).", status_code=400)
    notes = str(payload.get("notes") or "").strip()

    db.execute("BEGIN")
    try:
        db.execute(
            """
            UPDATE holds
            SET actual_end_date = ?,
                notes = CASE WHEN ? != '' THEN notes || ' | Resolved: ' || ? ELSE notes END
            WHERE id = ?
            """,
            (end_str, notes, notes, hold["id"]),
        )
        rem = db.execute(
            "SELECT COUNT(*) AS cnt FROM holds WHERE po_store_id = ? AND actual_end_date IS NULL AND deleted_at IS NULL",
            (ps["id"],),
        ).fetchone()["cnt"]
        db.execute("UPDATE po_stores SET is_on_hold = ?, updated_at = datetime('now') WHERE id = ?", (1 if rem > 0 else 0, ps["id"]))
        log_activity(
            db,
            actor_user_id=actor["id"],
            actor_email=actor["email"],
            actor_role=actor["role"],
            entity_type="po_store",
            entity_id=ps["id"],
            action="hold_resolved",
            field_name="actual_end_date",
            old_value="open",
            new_value=end_str,
            metadata={"holdId": hold["id"]},
        )
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise

    return get_store_timeline(db, ps["id"], actor["role"])


def list_po_stores(
    db: sqlite3.Connection,
    *,
    q: str = "",
    po_id: str = "",
    stage: str = "",
    on_hold: str = "",
    user_role: str = "admin",
) -> list[dict[str, Any]]:
    sql = """
      SELECT
        ps.*,
        p.po_no, p.brand, p.po_date, p.status AS po_status,
        c.name AS client_name,
        st.store_code, st.store_name, st.city, st.state, st.region, st.manager_name, st.manager_phone,
        (
          SELECT sh.docket_no FROM shipment_links sl
          JOIN shipments sh ON sh.id = sl.shipment_id
          WHERE sl.po_store_id = ps.id AND sl.deleted_at IS NULL
          ORDER BY sl.id DESC LIMIT 1
        ) AS latest_docket_no,
        (
          SELECT h.reason FROM holds h
          WHERE h.po_store_id = ps.id AND h.actual_end_date IS NULL AND h.deleted_at IS NULL
          ORDER BY h.id DESC LIMIT 1
        ) AS active_hold_reason,
        (
          SELECT h.owner_side FROM holds h
          WHERE h.po_store_id = ps.id AND h.actual_end_date IS NULL AND h.deleted_at IS NULL
          ORDER BY h.id DESC LIMIT 1
        ) AS active_hold_owner
      FROM po_stores ps
      JOIN pos p ON p.id = ps.po_id
      JOIN clients c ON c.id = p.client_id
      JOIN stores st ON st.id = ps.store_id
      WHERE ps.deleted_at IS NULL AND p.deleted_at IS NULL AND st.deleted_at IS NULL
    """
    params: list[Any] = []
    if po_id:
        sql += " AND ps.po_id = ?"
        params.append(int(po_id))
    if stage:
        sql += " AND ps.current_stage = ?"
        params.append(int(stage))
    if on_hold in {"1", "true"}:
        sql += " AND ps.is_on_hold = 1"
    if q:
        sql += " AND (lower(p.po_no) LIKE ? OR lower(st.store_code) LIKE ? OR lower(st.store_name) LIKE ? OR lower(st.city) LIKE ?)"
        pat = f"%{q.lower()}%"
        params.extend([pat, pat, pat, pat])

    sql += " ORDER BY ps.is_on_hold DESC, ps.current_stage ASC, ps.id DESC"
    rows = db.execute(sql, params).fetchall()
    return sanitize_financial_data(rows, user_role)


def get_store_timeline(db: sqlite3.Connection, po_store_id: int, user_role: str) -> dict[str, Any] | None:
    ps = db.execute(
        """
        SELECT
          ps.*,
          p.po_no, p.brand, p.po_date, p.po_received_date, p.status AS po_status,
          c.name AS client_name,
          st.store_code, st.store_name, st.city, st.state, st.region, st.address,
          st.manager_name, st.manager_email, st.manager_phone
        FROM po_stores ps
        JOIN pos p ON p.id = ps.po_id
        JOIN clients c ON c.id = p.client_id
        JOIN stores st ON st.id = ps.store_id
        WHERE ps.id = ? AND ps.deleted_at IS NULL AND p.deleted_at IS NULL
        """,
        (int(po_store_id),),
    ).fetchone()
    if not ps:
        return None

    shipments = db.execute(
        """
        SELECT
          sl.id AS link_id, sl.link_type, sl.linked_at, sl.notes AS link_notes,
          sh.id AS shipment_id, sh.docket_no, sh.courier_partner, sh.dispatch_date, sh.delivery_date,
          sh.courier_status, sh.received_by, sh.edge_serial, sh.router_serial, sh.sim_iccid, sh.is_replacement
        FROM shipment_links sl
        JOIN shipments sh ON sh.id = sl.shipment_id
        WHERE sl.po_store_id = ? AND sl.deleted_at IS NULL
        ORDER BY sl.id ASC
        """,
        (ps["id"],),
    ).fetchall()

    installation = db.execute(
        """
        SELECT i.*, v.name AS vendor_name, v.contact_name AS vendor_contact, v.contact_phone AS vendor_phone
        FROM installations i
        LEFT JOIN vendors v ON v.id = i.vendor_id
        WHERE i.po_store_id = ? AND i.deleted_at IS NULL
        """,
        (ps["id"],),
    ).fetchone()

    holds = db.execute("SELECT * FROM holds WHERE po_store_id = ? AND deleted_at IS NULL ORDER BY id DESC", (ps["id"],)).fetchall()

    documents = db.execute(
        """
        SELECT id, po_id, po_store_id, doc_type, file_name, mime_type, gmail_message_link, uploaded_at
        FROM documents
        WHERE (po_store_id = ? OR (po_id = ? AND doc_type = 'po_pdf')) AND deleted_at IS NULL
        ORDER BY id DESC
        """,
        (ps["id"], ps["po_id"]),
    ).fetchall()

    invoices = db.execute(
        """
        SELECT inv.*
        FROM invoice_stores ist
        JOIN invoices inv ON inv.id = ist.invoice_id
        WHERE ist.po_store_id = ? AND inv.deleted_at IS NULL
        ORDER BY inv.id ASC
        """,
        (ps["id"],),
    ).fetchall()

    activity_logs = db.execute(
        """
        SELECT id, actor_email, actor_role, action, field_name, old_value, new_value, created_at
        FROM activity_logs
        WHERE entity_type = 'po_store' AND entity_id = ?
        ORDER BY id DESC LIMIT 100
        """,
        (str(ps["id"]),),
    ).fetchall()

    metric_specs = [
        ("po_to_dispatch", "PO to Dispatch", ps["stage_1_po_received_date"], ps["stage_2_dispatched_date"]),
        ("transit", "Transit (Dispatch to Delivery)", ps["stage_2_dispatched_date"], ps["stage_3_delivered_date"]),
        ("delivery_to_install", "Delivery to Install", ps["stage_3_delivered_date"], ps["stage_5_installed_date"]),
        ("install_to_signoff", "Install to Sign-off", ps["stage_5_installed_date"], ps["stage_6_report_signed_date"]),
        ("signoff_to_live", "Sign-off to Live", ps["stage_6_report_signed_date"], ps["stage_7_live_date"]),
        ("live_to_invoice", "Live to Invoice", ps["stage_7_live_date"], ps["stage_8_invoice_raised_date"]),
        ("invoice_to_submission", "Invoice to Submission", ps["stage_8_invoice_raised_date"], ps["stage_9_submitted_date"]),
        ("submission_to_payment", "Submission to Payment", ps["stage_9_submitted_date"], ps["stage_11_payment_date"]),
        ("end_to_end", "End-to-End Cycle", ps["stage_1_po_received_date"], ps["stage_9_submitted_date"]),
    ]

    turnaround = []
    for key, label, f_date, t_date in metric_specs:
        tot = diff_days(f_date, t_date)
        ch = 0 if tot is None else client_hold_days_between(holds, f_date, t_date)
        turnaround.append(
            {
                "key": key,
                "label": label,
                "from": f_date,
                "to": t_date,
                "totalDays": tot,
                "netDaysExclClientHolds": None if tot is None else max(0, tot - ch),
            }
        )

    return sanitize_financial_data(
        {
            "poStore": ps,
            "shipments": shipments,
            "installation": installation,
            "holds": holds,
            "documents": documents,
            "invoices": invoices,
            "activityLogs": activity_logs,
            "turnaround": turnaround,
        },
        user_role,
    )
