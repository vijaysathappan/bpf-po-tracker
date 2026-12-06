import json
from datetime import datetime, timezone
import sqlite3
from fastapi import APIRouter, Body, Depends, Query
from fastapi.responses import JSONResponse

from ..db import db_transaction, get_db
from ..deps import get_current_user, require_roles
from ..errors import ApiError
from ..sanitize import sanitize_financial_data
from ..services.audit import log_activity
from ..services.po_extractor import normalize_date_string

router = APIRouter(prefix="/api/dispatch", tags=["dispatch"])


@router.get("/overview")
def route_overview(user: dict = Depends(get_current_user)):
    db = get_db()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    unmatched_count = (
        db.execute("SELECT COUNT(*) AS count FROM invoices WHERE deleted_at IS NULL AND match_status != 'matched'").fetchone()["count"]
        if user["role"] in {"admin", "accounts", "management"}
        else 0
    )
    return {
        "counts": {
            "stores": db.execute("SELECT COUNT(*) AS count FROM stores WHERE deleted_at IS NULL").fetchone()["count"],
            "shipments": db.execute("SELECT COUNT(*) AS count FROM shipments WHERE deleted_at IS NULL").fetchone()["count"],
            "delivered": db.execute("SELECT COUNT(*) AS count FROM shipments WHERE deleted_at IS NULL AND courier_status = 'delivered'").fetchone()["count"],
            "inTransit": db.execute("SELECT COUNT(*) AS count FROM shipments WHERE deleted_at IS NULL AND courier_status IN ('dispatched','in_transit')").fetchone()["count"],
            "faultyOrRto": db.execute("SELECT COUNT(*) AS count FROM shipments WHERE deleted_at IS NULL AND courier_status = 'rto_faulty'").fetchone()["count"],
            "vendors": db.execute("SELECT COUNT(*) AS count FROM vendors WHERE deleted_at IS NULL AND is_active = 1").fetchone()["count"],
            "clients": db.execute("SELECT COUNT(*) AS count FROM clients WHERE deleted_at IS NULL").fetchone()["count"],
            "pos": db.execute("SELECT COUNT(*) AS count FROM pos WHERE deleted_at IS NULL").fetchone()["count"],
            "onHoldStores": db.execute("SELECT COUNT(*) AS count FROM po_stores WHERE deleted_at IS NULL AND is_on_hold = 1").fetchone()["count"],
            "overdueHolds": db.execute(
                "SELECT COUNT(*) AS count FROM holds WHERE deleted_at IS NULL AND actual_end_date IS NULL AND expected_end_date < ?",
                (today,),
            ).fetchone()["count"],
            "readyToInvoice": db.execute(
                "SELECT COUNT(*) AS count FROM po_stores WHERE deleted_at IS NULL AND is_invoiced = 0 AND stage_6_report_signed_date IS NOT NULL AND stage_7_live_date IS NOT NULL"
            ).fetchone()["count"],
            "unmatchedInvoices": unmatched_count,
            "liveStores": db.execute("SELECT COUNT(*) AS count FROM po_stores WHERE deleted_at IS NULL AND current_stage >= 7").fetchone()["count"],
            "invoicedStores": db.execute("SELECT COUNT(*) AS count FROM po_stores WHERE deleted_at IS NULL AND is_invoiced = 1").fetchone()["count"],
        },
        "rolePolicy": {"role": user["role"], "canSeeFinancials": user["canSeeFinancials"]},
    }


@router.get("/shipments")
def route_list_shipments(
    q: str = Query(default=""),
    status: str = Query(default=""),
    _user: dict = Depends(get_current_user),
):
    db = get_db()
    sql = """
      SELECT
        sh.id, sh.docket_no, sh.courier_partner, sh.store_id,
        sh.dispatch_date, sh.delivery_date, sh.courier_status, sh.received_by,
        sh.edge_serial, sh.router_serial, sh.sim_iccid, sh.is_replacement, sh.notes,
        st.store_code, st.store_name, st.brand, st.city, st.state, st.region
      FROM shipments sh
      JOIN stores st ON st.id = sh.store_id
      WHERE sh.deleted_at IS NULL AND st.deleted_at IS NULL
    """
    params: list = []
    if status.strip():
        sql += " AND sh.courier_status = ?"
        params.append(status.strip())
    if q.strip():
        pat = f"%{q.strip().lower()}%"
        sql += """
          AND (
            lower(sh.docket_no) LIKE ? OR lower(sh.edge_serial) LIKE ? OR
            lower(sh.router_serial) LIKE ? OR lower(st.store_code) LIKE ? OR
            lower(st.store_name) LIKE ? OR lower(st.city) LIKE ?
          )
        """
        params.extend([pat, pat, pat, pat, pat, pat])
    sql += " ORDER BY sh.dispatch_date DESC, sh.id DESC"
    return {"shipments": db.execute(sql, params).fetchall()}


@router.post("/shipments")
def route_create_shipment(
    payload: dict = Body(default_factory=dict),
    user: dict = Depends(require_roles("admin", "operations")),
):
    db = get_db()
    docket_no = payload.get("docketNo")
    courier_partner = payload.get("courierPartner")
    store_id = payload.get("storeId")
    dispatch_date = payload.get("dispatchDate")
    edge_serial = payload.get("edgeSerial")
    router_serial = payload.get("routerSerial")
    sim_iccid = payload.get("simIccid")
    if not all([docket_no, courier_partner, store_id, dispatch_date, edge_serial, router_serial, sim_iccid]):
        raise ApiError("Docket no, courier partner, store, dispatch date, and all kit serials are required.", status_code=400)

    store = db.execute("SELECT id, store_code FROM stores WHERE id = ? AND deleted_at IS NULL", (int(store_id),)).fetchone()
    if not store:
        raise ApiError("Target store not found.", status_code=404)

    courier_status = payload.get("courierStatus") or "dispatched"
    if courier_status not in {"dispatched", "in_transit", "delivered", "rto_faulty"}:
        raise ApiError("Invalid courier status.", status_code=400)

    is_replacement = bool(payload.get("isReplacement", False))
    try:
        cur = db.execute(
            """
            INSERT INTO shipments (
              docket_no, courier_partner, store_id, dispatch_date, delivery_date,
              courier_status, received_by, edge_serial, router_serial, sim_iccid, is_replacement, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(docket_no).strip(),
                str(courier_partner).strip(),
                int(store_id),
                str(dispatch_date).strip(),
                str(payload["deliveryDate"]).strip() if payload.get("deliveryDate") else None,
                courier_status,
                str(payload.get("receivedBy") or "").strip(),
                str(edge_serial).strip(),
                str(router_serial).strip(),
                str(sim_iccid).strip(),
                1 if is_replacement else 0,
                str(payload.get("notes") or "").strip(),
            ),
        )
    except sqlite3.IntegrityError:
        raise ApiError("Docket number already exists.", status_code=409)

    new_id = int(cur.lastrowid)
    log_activity(
        db,
        actor_user_id=user["id"],
        actor_email=user["email"],
        actor_role=user["role"],
        entity_type="shipment",
        entity_id=new_id,
        action="shipment_created",
        new_value=f"{docket_no} ({store['store_code']})",
        metadata={"isReplacement": is_replacement, "edgeSerial": edge_serial},
    )
    created = db.execute(
        """
        SELECT sh.*, st.store_code, st.store_name, st.brand, st.city, st.state, st.region
        FROM shipments sh JOIN stores st ON st.id = sh.store_id WHERE sh.id = ?
        """,
        (new_id,),
    ).fetchone()
    return JSONResponse(status_code=201, content={"shipment": created})


@router.patch("/shipments/{shipment_id}")
def route_update_shipment(
    shipment_id: int,
    payload: dict = Body(default_factory=dict),
    user: dict = Depends(require_roles("admin", "operations")),
):
    db = get_db()
    existing = db.execute("SELECT * FROM shipments WHERE id = ? AND deleted_at IS NULL", (shipment_id,)).fetchone()
    if not existing:
        raise ApiError("Shipment not found.", status_code=404)

    next_status = str(payload.get("courierStatus") or existing["courier_status"]).strip()
    if next_status not in {"dispatched", "in_transit", "delivered", "rto_faulty"}:
        raise ApiError("Invalid courier status.", status_code=400)

    next_delivery = existing["delivery_date"]
    if "deliveryDate" in payload:
        next_delivery = normalize_date_string(payload.get("deliveryDate")) or None
    elif next_status == "delivered" and not next_delivery:
        next_delivery = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    if next_delivery and existing["dispatch_date"] and next_delivery < existing["dispatch_date"]:
        raise ApiError("Delivery date cannot be earlier than dispatch date.", status_code=400)

    next_received_by = str(payload["receivedBy"]).strip() if "receivedBy" in payload else (existing["received_by"] or "")
    next_notes = str(payload["notes"]).strip() if "notes" in payload else (existing["notes"] or "")

    with db_transaction(db):
        db.execute(
            """
            UPDATE shipments
            SET courier_status = ?, delivery_date = ?, received_by = ?, notes = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (next_status, next_delivery, next_received_by, next_notes, shipment_id),
        )
        if next_status == "delivered" and next_delivery:
            db.execute(
                """
                UPDATE po_stores
                SET current_stage = MAX(current_stage, 3),
                    stage_3_delivered_date = COALESCE(stage_3_delivered_date, ?),
                    updated_at = datetime('now')
                WHERE id IN (
                    SELECT po_store_id FROM shipment_links
                    WHERE shipment_id = ? AND link_type = 'primary' AND deleted_at IS NULL
                )
                """,
                (next_delivery, shipment_id),
            )
        log_activity(
            db,
            actor_user_id=user["id"],
            actor_email=user["email"],
            actor_role=user["role"],
            entity_type="shipment",
            entity_id=shipment_id,
            action="shipment_status_updated",
            field_name="courier_status",
            old_value=existing["courier_status"],
            new_value=f"{next_status}{f' ({next_delivery})' if next_delivery else ''}",
        )

    updated = db.execute(
        """
        SELECT sh.*, st.store_code, st.store_name, st.brand, st.city, st.state, st.region
        FROM shipments sh JOIN stores st ON st.id = sh.store_id WHERE sh.id = ?
        """,
        (shipment_id,),
    ).fetchone()
    return {"shipment": updated}


@router.get("/stores")
def route_list_stores(q: str = Query(default=""), _user: dict = Depends(get_current_user)):
    db = get_db()
    sql = """
      SELECT s.*, c.name AS client_name
      FROM stores s LEFT JOIN clients c ON c.id = s.client_id
      WHERE s.deleted_at IS NULL
    """
    params: list = []
    if q.strip():
        pat = f"%{q.strip().lower()}%"
        sql += " AND (lower(s.store_code) LIKE ? OR lower(s.store_name) LIKE ? OR lower(s.city) LIKE ? OR lower(s.state) LIKE ?)"
        params.extend([pat, pat, pat, pat])
    sql += " ORDER BY s.store_code ASC"
    return {"stores": db.execute(sql, params).fetchall()}


@router.get("/vendors")
def route_list_vendors(user: dict = Depends(get_current_user)):
    db = get_db()
    rows = db.execute(
        "SELECT id, name, cities_covered_json, contact_name, contact_phone, contact_email, standard_rate, is_active, created_at FROM vendors WHERE deleted_at IS NULL ORDER BY name ASC"
    ).fetchall()
    hydrated = [{**r, "cities_covered": json.loads(r["cities_covered_json"] or "[]")} for r in rows]
    return {"vendors": sanitize_financial_data(hydrated, user["role"])}


@router.post("/vendors")
def route_create_vendor(payload: dict = Body(default_factory=dict), user: dict = Depends(require_roles("admin"))):
    db = get_db()
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ApiError("Vendor name is required.", status_code=400)

    raw_cities = payload.get("citiesCovered", [])
    cities = raw_cities if isinstance(raw_cities, list) else [c.strip() for c in str(raw_cities).split(",") if c.strip()]

    cur = db.execute(
        "INSERT INTO vendors (name, cities_covered_json, contact_name, contact_phone, contact_email, standard_rate) VALUES (?, ?, ?, ?, ?, ?)",
        (
            name,
            json.dumps(cities),
            str(payload.get("contactName") or ""),
            str(payload.get("contactPhone") or ""),
            str(payload.get("contactEmail") or ""),
            float(payload.get("standardRate") or 0),
        ),
    )
    vid = int(cur.lastrowid)
    log_activity(
        db,
        actor_user_id=user["id"],
        actor_email=user["email"],
        actor_role=user["role"],
        entity_type="vendor",
        entity_id=vid,
        action="vendor_created",
        new_value=name,
    )
    vendor = db.execute("SELECT * FROM vendors WHERE id = ?", (vid,)).fetchone()
    return JSONResponse(status_code=201, content={"vendor": sanitize_financial_data({**vendor, "cities_covered": cities}, user["role"])})


@router.patch("/vendors/{vendor_id}")
def route_update_vendor(vendor_id: int, payload: dict = Body(default_factory=dict), user: dict = Depends(require_roles("admin"))):
    db = get_db()
    existing = db.execute("SELECT * FROM vendors WHERE id = ? AND deleted_at IS NULL", (vendor_id,)).fetchone()
    if not existing:
        raise ApiError("Vendor not found.", status_code=404)

    next_name = str(payload["name"]).strip() if "name" in payload else existing["name"]
    if not next_name:
        raise ApiError("Vendor name cannot be empty.", status_code=400)

    if "citiesCovered" in payload:
        raw_cities = payload["citiesCovered"]
        cities = raw_cities if isinstance(raw_cities, list) else [c.strip() for c in str(raw_cities).split(",") if c.strip()]
    else:
        cities = json.loads(existing["cities_covered_json"] or "[]")

    next_rate = float(payload["standardRate"]) if "standardRate" in payload else float(existing["standard_rate"])
    next_active = (1 if payload["isActive"] else 0) if "isActive" in payload else int(existing["is_active"])
    db.execute(
        """
        UPDATE vendors
        SET name = ?, cities_covered_json = ?, contact_name = ?, contact_phone = ?, contact_email = ?,
            standard_rate = ?, is_active = ?, updated_at = datetime('now')
        WHERE id = ?
        """,
        (
            next_name,
            json.dumps(cities),
            str(payload.get("contactName", existing["contact_name"])),
            str(payload.get("contactPhone", existing["contact_phone"])),
            str(payload.get("contactEmail", existing["contact_email"])),
            next_rate,
            next_active,
            vendor_id,
        ),
    )
    log_activity(
        db,
        actor_user_id=user["id"],
        actor_email=user["email"],
        actor_role=user["role"],
        entity_type="vendor",
        entity_id=vendor_id,
        action="vendor_updated",
        new_value=f"{next_name} (active={next_active})",
    )
    updated = db.execute("SELECT * FROM vendors WHERE id = ?", (vendor_id,)).fetchone()
    return {"vendor": sanitize_financial_data({**updated, "cities_covered": cities}, user["role"])}


@router.post("/clients")
def route_create_client(payload: dict = Body(default_factory=dict), user: dict = Depends(require_roles("admin"))):
    db = get_db()
    name = str(payload.get("name") or "").strip()
    billing_entity = str(payload.get("billingEntity") or "").strip()
    if not name or not billing_entity:
        raise ApiError("Client name and billing entity are required.", status_code=400)

    raw_brands = payload.get("brands", [])
    brands = raw_brands if isinstance(raw_brands, list) else [b.strip() for b in str(raw_brands).split(",") if b.strip()]
    gst_pct = float(payload.get("defaultGstPct") or 18)

    cur = db.execute(
        """
        INSERT INTO clients (name, billing_entity, brands_json, gst_state_rules_json, stage_10_enabled, stage_11_enabled)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            name,
            billing_entity,
            json.dumps(brands),
            json.dumps({"default_gst_pct": gst_pct, "state_wise_billing": bool(payload.get("stateWiseBilling", True))}),
            1 if payload.get("stage10Enabled", True) else 0,
            1 if payload.get("stage11Enabled", True) else 0,
        ),
    )
    cid = int(cur.lastrowid)
    log_activity(
        db,
        actor_user_id=user["id"],
        actor_email=user["email"],
        actor_role=user["role"],
        entity_type="client",
        entity_id=cid,
        action="client_created",
        new_value=name,
    )
    row = db.execute("SELECT * FROM clients WHERE id = ?", (cid,)).fetchone()
    return JSONResponse(
        status_code=201,
        content={"client": {**row, "brands": brands, "gst_state_rules": json.loads(row["gst_state_rules_json"] or "{}")}},
    )


@router.get("/clients")
def route_list_clients(_user: dict = Depends(get_current_user)):
    db = get_db()
    clients = [
        {**c, "brands": json.loads(c["brands_json"] or "[]"), "gst_state_rules": json.loads(c["gst_state_rules_json"] or "{}")}
        for c in db.execute("SELECT * FROM clients WHERE deleted_at IS NULL ORDER BY id ASC").fetchall()
    ]
    templates = [
        {
            **t,
            "to_rules": json.loads(t["to_rules_json"] or "{}"),
            "cc_list": json.loads(t["cc_list_json"] or "[]"),
            "table_columns": json.loads(t["table_columns_json"] or "[]"),
            "attachment_rules": json.loads(t["attachment_rules_json"] or "{}"),
        }
        for t in db.execute(
            "SELECT et.*, c.name AS client_name FROM email_templates et JOIN clients c ON c.id = et.client_id WHERE et.deleted_at IS NULL ORDER BY et.id ASC"
        ).fetchall()
    ]
    return {"clients": clients, "templates": templates}
