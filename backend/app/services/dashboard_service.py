from datetime import datetime, timezone
import io
import sqlite3
from typing import Any

from openpyxl import Workbook

from ..sanitize import sanitize_financial_data
from .lifecycle_service import client_hold_days_between, diff_days

TURNAROUND_SPECS = [
    ("po_to_dispatch", "PO to dispatch", "stage_1_po_received_date", "stage_2_dispatched_date", "BPF's internal readiness"),
    ("transit", "Transit", "stage_2_dispatched_date", "stage_3_delivered_date", "Courier performance"),
    ("delivery_to_install", "Delivery to installation", "stage_3_delivered_date", "stage_5_installed_date", "Store and vendor readiness (main delay point)"),
    ("install_to_signoff", "Installation to sign-off", "stage_5_installed_date", "stage_6_report_signed_date", "Paperwork lag"),
    ("signoff_to_live", "Sign-off to live", "stage_6_report_signed_date", "stage_7_live_date", "Onboarding speed"),
    ("live_to_invoice", "Live to invoice", "stage_7_live_date", "stage_8_invoice_raised_date", "Billing lag (cash impact)"),
    ("invoice_to_submission", "Invoice to submission", "stage_8_invoice_raised_date", "stage_9_submitted_date", "Accounts lag"),
    ("submission_to_payment", "Submission to payment", "stage_9_submitted_date", "stage_11_payment_date", "Client payment cycle"),
    ("end_to_end", "End to end", "stage_1_po_received_date", "stage_9_submitted_date", "Full cycle per store"),
]

STAGE_LABELS = {
    1: "PO received",
    2: "Dispatched",
    3: "Delivered",
    4: "Installation assigned",
    5: "Installed",
    6: "Report signed",
    7: "Onboarded / live",
    8: "Invoice raised",
    9: "Invoice submitted",
    10: "Client approved",
    11: "Payment received",
}


def _compute_stats(values: list[int]) -> dict[str, Any]:
    if not values:
        return {"count": 0, "avg": None, "median": None, "worst": None}
    s = sorted(values)
    avg = round(sum(s) / len(s), 1)
    mid = len(s) // 2
    median = s[mid] if len(s) % 2 == 1 else round((s[mid - 1] + s[mid]) / 2, 1)
    if isinstance(avg, float) and avg.is_integer():
        avg = int(avg)
    if isinstance(median, float) and median.is_integer():
        median = int(median)
    return {"count": len(s), "avg": avg, "median": median, "worst": s[-1]}


def _query_filtered_po_stores(db: sqlite3.Connection, filters: dict[str, Any]) -> list[dict[str, Any]]:
    sql = """
      SELECT
        ps.*,
        p.po_no, p.client_id, p.brand, p.po_date, p.po_received_date, p.total_value, p.status AS po_status,
        c.name AS client_name,
        st.store_code, st.store_name, st.city, st.state, st.region,
        inst.vendor_id, v.name AS vendor_name
      FROM po_stores ps
      JOIN pos p ON p.id = ps.po_id
      JOIN clients c ON c.id = p.client_id
      JOIN stores st ON st.id = ps.store_id
      LEFT JOIN installations inst ON inst.po_store_id = ps.id AND inst.deleted_at IS NULL
      LEFT JOIN vendors v ON v.id = inst.vendor_id
      WHERE ps.deleted_at IS NULL AND p.deleted_at IS NULL AND st.deleted_at IS NULL
    """
    params: list[Any] = []
    if filters.get("clientId"):
        sql += " AND p.client_id = ?"
        params.append(int(filters["clientId"]))
    if filters.get("brand"):
        sql += " AND lower(p.brand) = lower(?)"
        params.append(str(filters["brand"]).strip())
    if filters.get("poId"):
        sql += " AND p.id = ?"
        params.append(int(filters["poId"]))
    if filters.get("stateRegion"):
        sr = str(filters["stateRegion"]).strip()
        sql += " AND (lower(st.state) = lower(?) OR lower(st.region) = lower(?))"
        params.extend([sr, sr])
    if filters.get("vendorId"):
        sql += " AND inst.vendor_id = ?"
        params.append(int(filters["vendorId"]))
    if filters.get("fromDate"):
        sql += " AND COALESCE(ps.stage_1_po_received_date, p.po_received_date) >= ?"
        params.append(str(filters["fromDate"]).strip())
    if filters.get("toDate"):
        sql += " AND COALESCE(ps.stage_1_po_received_date, p.po_received_date) <= ?"
        params.append(str(filters["toDate"]).strip())

    sql += " ORDER BY p.po_received_date DESC, ps.id ASC"
    return db.execute(sql, params).fetchall()


def get_filter_options(db: sqlite3.Connection) -> dict[str, Any]:
    clients = db.execute("SELECT id, name FROM clients WHERE deleted_at IS NULL ORDER BY id ASC").fetchall()
    brands = [r["brand"] for r in db.execute("SELECT DISTINCT brand FROM pos WHERE deleted_at IS NULL ORDER BY brand ASC").fetchall()]
    pos = db.execute("SELECT id, po_no, brand FROM pos WHERE deleted_at IS NULL ORDER BY id DESC").fetchall()
    regions = db.execute("SELECT DISTINCT region, state FROM stores WHERE deleted_at IS NULL ORDER BY state ASC").fetchall()
    vendors = db.execute("SELECT id, name FROM vendors WHERE deleted_at IS NULL ORDER BY name ASC").fetchall()
    return {"clients": clients, "brands": brands, "pos": pos, "regions": regions, "vendors": vendors}


def get_dashboard_data(
    db: sqlite3.Connection,
    filters: dict[str, Any] | None = None,
    user_role: str = "admin",
    *,
    reference_date: str | None = None,
) -> dict[str, Any]:
    today = reference_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    rows = _query_filtered_po_stores(db, filters or {})
    po_store_ids = [r["id"] for r in rows]

    holds_by_store: dict[int, list[dict[str, Any]]] = {}
    if po_store_ids:
        placeholders = ",".join("?" for _ in po_store_ids)
        hold_rows = db.execute(
            f"SELECT * FROM holds WHERE po_store_id IN ({placeholders}) AND deleted_at IS NULL",
            po_store_ids,
        ).fetchall()
        for h in hold_rows:
            holds_by_store.setdefault(h["po_store_id"], []).append(h)

    turnaround = []
    for key, label, from_col, to_col, insight in TURNAROUND_SPECS:
        tot_vals: list[int] = []
        net_vals: list[int] = []
        for r in rows:
            f_val = r.get(from_col)
            t_val = r.get(to_col)
            days = diff_days(f_val, t_val)
            if days is None:
                continue
            ch = client_hold_days_between(holds_by_store.get(r["id"], []), f_val, t_val)
            tot_vals.append(days)
            net_vals.append(max(0, days - ch))
        turnaround.append(
            {
                "key": key,
                "label": label,
                "insight": insight,
                "total": _compute_stats(tot_vals),
                "exclClientHolds": _compute_stats(net_vals),
            }
        )

    stage_counts = []
    for s in range(1, 12):
        in_stage = [r for r in rows if r["current_stage"] == s]
        stage_counts.append(
            {
                "stage": s,
                "label": STAGE_LABELS[s],
                "total": len(in_stage),
                "active": sum(1 for r in in_stage if r["is_on_hold"] == 0),
                "onHold": sum(1 for r in in_stage if r["is_on_hold"] == 1),
            }
        )

    reason_map: dict[str, int] = {}
    owner_map: dict[str, int] = {}
    on_hold_total = 0
    for r in rows:
        if r["is_on_hold"] != 1:
            continue
        on_hold_total += 1
        active_hold = next((h for h in holds_by_store.get(r["id"], []) if not h["actual_end_date"]), None)
        reason = active_hold["reason"] if active_hold else "unspecified"
        owner = active_hold["owner_side"] if active_hold else "BPF"
        reason_map[reason] = reason_map.get(reason, 0) + 1
        owner_map[owner] = owner_map.get(owner, 0) + 1

    on_hold_by_reason = [{"reason": k, "count": v} for k, v in reason_map.items()]
    on_hold_by_owner = [
        {"ownerSide": k, "bucket": "theirs" if k == "client_store" else "ours", "count": v}
        for k, v in owner_map.items()
    ]

    po_map: dict[int, dict[str, Any]] = {}
    for r in rows:
        pid = r["po_id"]
        if pid not in po_map:
            po_map[pid] = {
                "po_id": pid,
                "po_no": r["po_no"],
                "client_name": r["client_name"],
                "brand": r["brand"],
                "po_received_date": r["po_received_date"],
                "status": r["po_status"],
                "total_value": r["total_value"],
                "stores_total": 0,
                "stores_dispatched": 0,
                "stores_delivered": 0,
                "stores_installed": 0,
                "stores_live": 0,
                "stores_invoiced": 0,
                "stores_approved": 0,
                "stores_paid": 0,
                "value_billed": 0.0,
                "value_remaining": 0.0,
                "oldest_open_store": None,
            }
        agg = po_map[pid]
        agg["stores_total"] += 1
        if r["current_stage"] >= 2:
            agg["stores_dispatched"] += 1
        if r["current_stage"] >= 3:
            agg["stores_delivered"] += 1
        if r["current_stage"] >= 5:
            agg["stores_installed"] += 1
        if r["current_stage"] >= 7:
            agg["stores_live"] += 1
        if r["current_stage"] >= 10 or r.get("stage_10_approved_date"):
            agg["stores_approved"] += 1
        if r["current_stage"] >= 11 or r.get("stage_11_payment_date"):
            agg["stores_paid"] += 1
        if r["is_invoiced"] == 1:
            agg["stores_invoiced"] += 1
            agg["value_billed"] += float(r["store_value"] or 0)
        else:
            agg["value_remaining"] += float(r["store_value"] or 0)
            start_ref = r["stage_1_po_received_date"] or r["po_received_date"]
            days_open = diff_days(start_ref, today) or 0
            if not agg["oldest_open_store"] or days_open > agg["oldest_open_store"]["daysOpen"]:
                agg["oldest_open_store"] = {
                    "poStoreId": r["id"],
                    "storeCode": r["store_code"],
                    "storeName": r["store_name"],
                    "daysOpen": days_open,
                }

    def make_action_item(r: dict[str, Any], since_date: str) -> dict[str, Any]:
        return {
            "poStoreId": r["id"],
            "poId": r["po_id"],
            "poNo": r["po_no"],
            "clientName": r["client_name"],
            "brand": r["brand"],
            "storeCode": r["store_code"],
            "storeName": r["store_name"],
            "city": r["city"],
            "region": r["region"],
            "currentStage": r["current_stage"],
            "isOnHold": r["is_on_hold"] == 1,
            "sinceDate": since_date,
            "daysWaiting": diff_days(since_date, today) or 0,
            "store_value": r["store_value"],
        }

    delivered_not_installed = sorted(
        [make_action_item(r, r["stage_3_delivered_date"]) for r in rows if r["stage_3_delivered_date"] and not r["stage_5_installed_date"]],
        key=lambda x: x["daysWaiting"],
        reverse=True,
    )
    installed_no_report = sorted(
        [make_action_item(r, r["stage_5_installed_date"]) for r in rows if r["stage_5_installed_date"] and not r["stage_6_report_signed_date"]],
        key=lambda x: x["daysWaiting"],
        reverse=True,
    )
    live_not_invoiced = sorted(
        [make_action_item(r, r["stage_7_live_date"]) for r in rows if r["stage_7_live_date"] and r["is_invoiced"] == 0],
        key=lambda x: x["daysWaiting"],
        reverse=True,
    )
    invoiced_not_submitted = sorted(
        [make_action_item(r, r["stage_8_invoice_raised_date"]) for r in rows if r["stage_8_invoice_raised_date"] and not r["stage_9_submitted_date"]],
        key=lambda x: x["daysWaiting"],
        reverse=True,
    )
    submitted_not_approved = sorted(
        [make_action_item(r, r["stage_9_submitted_date"]) for r in rows if r["stage_9_submitted_date"] and not r.get("stage_10_approved_date") and not r.get("stage_11_payment_date")],
        key=lambda x: x["daysWaiting"],
        reverse=True,
    )
    approved_not_paid = sorted(
        [make_action_item(r, r["stage_10_approved_date"]) for r in rows if r.get("stage_10_approved_date") and not r.get("stage_11_payment_date")],
        key=lambda x: x["daysWaiting"],
        reverse=True,
    )
    overdue_holds = sorted(
        [
            {
                **make_action_item(r, h["expected_end_date"]),
                "holdId": h["id"],
                "holdReason": h["reason"],
                "ownerSide": h["owner_side"],
                "expectedEndDate": h["expected_end_date"],
            }
            for r in rows
            if r["is_on_hold"] == 1
            for h in holds_by_store.get(r["id"], [])
            if not h["actual_end_date"] and h["expected_end_date"] < today
        ],
        key=lambda x: x["daysWaiting"],
        reverse=True,
    )

    payload = {
        "referenceDate": today,
        "totalPoStores": len(rows),
        "turnaround": turnaround,
        "pipeline": {
            "stages": stage_counts,
            "onHoldTotal": on_hold_total,
            "onHoldByReason": on_hold_by_reason,
            "onHoldByOwner": on_hold_by_owner,
        },
        "poSummary": list(po_map.values()),
        "actionLists": {
            "deliveredNotInstalled": delivered_not_installed,
            "installedWithoutSignedReport": installed_no_report,
            "liveNotInvoiced": live_not_invoiced,
            "invoicedNotSubmitted": invoiced_not_submitted,
            "submittedNotApproved": submitted_not_approved,
            "approvedNotPaid": approved_not_paid,
            "overdueHolds": overdue_holds,
        },
        "rows": rows,
    }
    return sanitize_financial_data(payload, user_role)


def _append_sheet(wb: Workbook, title: str, headers: list[str], rows: list[list[Any]]) -> None:
    ws = wb.create_sheet(title=title)
    ws.append(headers)
    for r in rows:
        ws.append(r)


def build_dashboard_excel_bytes(
    db: sqlite3.Connection,
    filters: dict[str, Any] | None = None,
    user_role: str = "admin",
    *,
    reference_date: str | None = None,
) -> bytes:
    data = get_dashboard_data(db, filters, user_role, reference_date=reference_date)
    wb = Workbook()
    wb.remove(wb.active)

    _append_sheet(
        wb,
        "Turnaround Metrics",
        [
            "Metric", "What It Shows", "Completed Stores (n)",
            "Total Avg (days)", "Total Median (days)", "Total Worst (days)",
            "Excl. Client Holds Avg (days)", "Excl. Client Holds Median (days)", "Excl. Client Holds Worst (days)",
        ],
        [
            [
                t["label"], t["insight"], t["total"]["count"],
                t["total"]["avg"] if t["total"]["avg"] is not None else "",
                t["total"]["median"] if t["total"]["median"] is not None else "",
                t["total"]["worst"] if t["total"]["worst"] is not None else "",
                t["exclClientHolds"]["avg"] if t["exclClientHolds"]["avg"] is not None else "",
                t["exclClientHolds"]["median"] if t["exclClientHolds"]["median"] is not None else "",
                t["exclClientHolds"]["worst"] if t["exclClientHolds"]["worst"] is not None else "",
            ]
            for t in data["turnaround"]
        ],
    )

    _append_sheet(
        wb,
        "PO Summary",
        ["PO #", "Client", "Brand", "PO Received Date", "Status", "Stores Total", "Stores Live", "Stores Invoiced", "Value Billed", "Value Remaining", "Oldest Open Store"],
        [
            [
                p["po_no"], p["client_name"], p["brand"], p["po_received_date"], p["status"],
                p["stores_total"], p["stores_live"], p["stores_invoiced"],
                "Masked" if p["value_billed"] is None else p["value_billed"],
                "Masked" if p["value_remaining"] is None else p["value_remaining"],
                f"{p['oldest_open_store']['storeCode']} ({p['oldest_open_store']['daysOpen']}d)" if p["oldest_open_store"] else "All Billed",
            ]
            for p in data["poSummary"]
        ],
    )

    _append_sheet(
        wb,
        "PO-Stores Detail",
        [
            "PO #", "Client", "Brand", "Store Code", "Store Name", "City", "State", "Region",
            "Current Stage", "On Hold", "Invoiced", "Store Value",
            "Stage 1 PO Rcvd", "Stage 2 Dispatched", "Stage 3 Delivered", "Stage 4 Assigned",
            "Stage 5 Installed", "Stage 6 Signed", "Stage 7 Live", "Stage 8 Invoiced", "Stage 9 Submitted",
            "Stage 10 Approved", "Stage 11 Paid",
        ],
        [
            [
                r["po_no"], r["client_name"], r["brand"], r["store_code"], r["store_name"],
                r["city"], r["state"], r["region"],
                f"{r['current_stage']} - {STAGE_LABELS.get(r['current_stage'], '')}",
                "Yes" if r["is_on_hold"] else "No",
                "Yes" if r["is_invoiced"] else "No",
                "Masked" if r["store_value"] is None else r["store_value"],
                r["stage_1_po_received_date"] or "",
                r["stage_2_dispatched_date"] or "",
                r["stage_3_delivered_date"] or "",
                r["stage_4_assigned_date"] or "",
                r["stage_5_installed_date"] or "",
                r["stage_6_report_signed_date"] or "",
                r["stage_7_live_date"] or "",
                r["stage_8_invoice_raised_date"] or "",
                r["stage_9_submitted_date"] or "",
                r.get("stage_10_approved_date") or "",
                r.get("stage_11_payment_date") or "",
            ]
            for r in data["rows"]
        ],
    )

    action_rows = [
        *([("Delivered - Not Installed", a) for a in data["actionLists"]["deliveredNotInstalled"]]),
        *([("Installed - No Signed Report", a) for a in data["actionLists"]["installedWithoutSignedReport"]]),
        *([("Live - Not Invoiced", a) for a in data["actionLists"]["liveNotInvoiced"]]),
        *([("Invoiced - Not Submitted", a) for a in data["actionLists"]["invoicedNotSubmitted"]]),
        *([("Submitted - Awaiting Approval", a) for a in data["actionLists"]["submittedNotApproved"]]),
        *([("Approved - Awaiting Payment", a) for a in data["actionLists"]["approvedNotPaid"]]),
        *([("Overdue Hold", a) for a in data["actionLists"]["overdueHolds"]]),
    ]
    _append_sheet(
        wb,
        "Action Lists",
        ["Queue", "PO #", "Store Code", "Store Name", "City", "Region", "Since Date", "Days Waiting", "On Hold"],
        [
            [q, a["poNo"], a["storeCode"], a["storeName"], a["city"], a["region"], a["sinceDate"], a["daysWaiting"], "Yes" if a["isOnHold"] else "No"]
            for q, a in action_rows
        ],
    )

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
