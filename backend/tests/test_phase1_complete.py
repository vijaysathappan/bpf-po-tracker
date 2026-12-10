import io
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pypdf import PdfReader
import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings
from app.db import close_db, open_database
from app.main import create_app


def make_pdf_bytes(lines: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(800, 900))
    c.setFont("Helvetica", 10)
    y = 850
    for ln in lines:
        c.drawString(30, y, ln)
        y -= 26
    c.save()
    return buf.getvalue()


def make_16_store_landmark_pdf(po_no: str) -> bytes:
    lines = [
        "LANDMARK GROUP - MAX INDIA PURCHASE ORDER",
        f"PO No: {po_no}",
        "PO Date: 2026-11-01",
        "Brand: Max",
        "Advance: 50%",
        "ITEM: Footfall Counter Edge Kit | Qty: 16 | Rate: 100000 | Taxable: 1600000",
        "1 | 1234 | Max - Banjara Hills Mall | Hyderabad | Telangana | 100000 | 50000",
        "2 | 5678 | Max - Jubilee Road | Hyderabad | Telangana | 100000 | 50000",
        "3 | 5690 | Max - GSM Mall Miyapur | Hyderabad | Telangana | 100000 | 50000",
    ]
    for i in range(4, 17):
        lines.append(f"{i} | {5900 + i} | Max - Store {i} | Hyderabad | Telangana | 100000 | 50000")
    return make_pdf_bytes(lines)


@pytest.fixture()
def ctx():
    tmp_uploads = tempfile.mkdtemp(prefix="bpf-py-up-")
    tmp_backups = tempfile.mkdtemp(prefix="bpf-py-bk-")
    settings.upload_dir = tmp_uploads
    settings.backup_dir = tmp_backups
    settings.smtp_user = ""
    settings.smtp_app_password = ""
    settings.gmail_client_id = ""
    settings.gmail_client_secret = ""
    settings.gmail_refresh_token = ""
    settings.gmail_sender_address = ""
    settings.email_provider = "smtp"
    settings.smtp_host = "smtp.gmail.com"
    settings.smtp_port = 587
    settings.smtp_security = "auto"
    settings.expose_dev_otp = True

    db = open_database(":memory:")
    app = create_app(db, seed=True, enable_scheduler=False)
    client = TestClient(app)
    yield {"client": client, "db": db, "uploads": tmp_uploads, "backups": tmp_backups}
    close_db()
    shutil.rmtree(tmp_uploads, ignore_errors=True)
    shutil.rmtree(tmp_backups, ignore_errors=True)


def login_as(client: TestClient, email: str) -> dict:
    r1 = client.post("/api/auth/request-otp", json={"email": email})
    assert r1.status_code == 200
    otp = r1.json()["devOtpPreview"]
    r2 = client.post("/api/auth/verify-otp", json={"email": email, "otp": otp})
    assert r2.status_code == 200
    return r2.json()


def auth_headers(session: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {session['token']}"}


def test_iter1_schema_otp_rbac_dispatch_audit(ctx):
    c: TestClient = ctx["client"]
    db: sqlite3.Connection = ctx["db"]

    # 18 tables + FastAPI health check
    tables = {r["name"] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    for req in {
        "users", "otp_codes", "sessions", "clients", "stores", "shipments",
        "vendors", "pos", "po_line_items", "po_stores", "shipment_links",
        "installations", "holds", "documents", "invoices", "invoice_stores",
        "email_templates", "activity_logs",
    }:
        assert req in tables

    health = c.get("/api/health")
    assert health.status_code == 200
    assert health.json()["backend"] == "python-fastapi"

    # OTP domain lock + replay + logout revocation
    assert c.post("/api/auth/request-otp", json={"email": "intruder@example.com"}).status_code == 403
    assert c.post("/api/auth/request-otp", json={"email": "nobody@gmail.com"}).status_code == 404
    assert c.post("/api/auth/request-otp", json={"email": "nobody@bipolarfactory.com"}).status_code == 404

    otp1 = c.post("/api/auth/request-otp", json={"email": "vimal@bipolarfactory.com"}).json()["devOtpPreview"]
    otp2 = c.post("/api/auth/request-otp", json={"email": "vimal@bipolarfactory.com"}).json()["devOtpPreview"]
    assert c.post("/api/auth/verify-otp", json={"email": "vimal@bipolarfactory.com", "otp": otp1}).status_code == 401
    v_res = c.post("/api/auth/verify-otp", json={"email": "vimal@bipolarfactory.com", "otp": otp2})
    assert v_res.status_code == 200
    assert c.post("/api/auth/verify-otp", json={"email": "vimal@bipolarfactory.com", "otp": otp2}).status_code == 401

    tok = v_res.json()["token"]
    assert c.post("/api/auth/logout", headers={"Authorization": f"Bearer {tok}"}).status_code == 200
    assert c.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 401

    # Financial masking & RBAC
    admin = login_as(c, "vimal@bipolarfactory.com")
    gmail_admin = login_as(c, "vjsathappan@gmail.com")
    assert gmail_admin["user"]["role"] == "admin"
    assert gmail_admin["user"]["canSeeFinancials"] is True
    ops = login_as(c, "dispatch@bipolarfactory.com")
    support = login_as(c, "support@bipolarfactory.com")
    accounts = login_as(c, "accounts@bipolarfactory.com")

    assert ops["user"]["canSeeFinancials"] is False
    assert support["user"]["canSeeFinancials"] is False
    assert accounts["user"]["canSeeFinancials"] is True

    assert c.get("/api/dispatch/vendors", headers=auth_headers(ops)).json()["vendors"][0]["standard_rate"] is None
    assert c.get("/api/dispatch/vendors", headers=auth_headers(accounts)).json()["vendors"][0]["standard_rate"] > 0

    # Shipment create + duplicate docket
    store_id = c.get("/api/dispatch/stores", headers=auth_headers(ops)).json()["stores"][0]["id"]
    ship_payload = {
        "docketNo": "DTDC-PY-901",
        "courierPartner": "DTDC",
        "storeId": store_id,
        "dispatchDate": "2026-12-05",
        "edgeSerial": "JTS-PY-1",
        "routerSerial": "RTR-PY-1",
        "simIccid": "8991PY1",
    }
    assert c.post("/api/dispatch/shipments", json=ship_payload, headers=auth_headers(support)).status_code == 403
    assert c.post("/api/dispatch/shipments", json=ship_payload, headers=auth_headers(ops)).status_code == 201
    assert c.post("/api/dispatch/shipments", json=ship_payload, headers=auth_headers(ops)).status_code == 409

    # Admin user management + soft delete + audit
    assert c.get("/api/users", headers=auth_headers(ops)).status_code == 403
    new_u = c.post("/api/users", json={"email": "pyops@bipolarfactory.com", "fullName": "Py Ops", "role": "operations"}, headers=auth_headers(admin))
    assert new_u.status_code == 201
    gmail_u = c.post("/api/users", json={"email": "gmailops@gmail.com", "fullName": "Gmail Ops", "role": "operations"}, headers=auth_headers(admin))
    assert gmail_u.status_code == 201
    gmail_login = login_as(c, "gmailops@gmail.com")
    assert gmail_login["user"]["email"] == "gmailops@gmail.com"
    assert c.post("/api/users", json={"email": "bad@example.com", "fullName": "Bad Domain", "role": "operations"}, headers=auth_headers(admin)).status_code == 400
    uid = new_u.json()["user"]["id"]
    assert c.patch(f"/api/users/{uid}", json={"role": "accounts"}, headers=auth_headers(admin)).json()["user"]["role"] == "accounts"
    assert c.delete(f"/api/users/{admin['user']['id']}", headers=auth_headers(admin)).status_code == 400
    assert c.delete(f"/api/users/{uid}", headers=auth_headers(admin)).status_code == 200
    assert c.post("/api/auth/request-otp", json={"email": "pyops@bipolarfactory.com"}).status_code == 404
    actions = [l["action"] for l in c.get("/api/audit-logs?entityType=user", headers=auth_headers(admin)).json()["logs"]]
    assert {"user_created", "role_changed", "soft_deleted"}.issubset(set(actions))


def test_iter2_16_store_pdf_and_csv_migration(ctx):
    c: TestClient = ctx["client"]
    ops = login_as(c, "dispatch@bipolarfactory.com")
    accounts = login_as(c, "accounts@bipolarfactory.com")
    admin = login_as(c, "vimal@bipolarfactory.com")

    pdf_bytes = make_16_store_landmark_pdf("100001")
    parse_res = c.post(
        "/api/pos/parse-pdf",
        headers=auth_headers(ops),
        files={"file": ("landmark-100001.pdf", pdf_bytes, "application/pdf")},
    )
    assert parse_res.status_code == 200
    pj = parse_res.json()
    assert pj["extracted"]["poNo"] == "100001"
    assert len(pj["extracted"]["stores"]) == 16
    assert pj["extracted"]["totalValue"] == 1600000

    created = c.post(
        "/api/pos",
        headers=auth_headers(ops),
        json={**pj["extracted"], "sourceType": "pdf", "tempPdfToken": pj["tempPdfToken"], "originalPdfName": pj["originalPdfName"]},
    )
    assert created.status_code == 201
    assert created.json()["po"]["total_value"] is None  # Masked for Ops
    assert created.json()["po"]["total_stores"] == 16
    assert created.json()["documents"][0]["doc_type"] == "po_pdf"

    acct_po = c.get(f"/api/pos/{created.json()['po']['id']}", headers=auth_headers(accounts)).json()
    assert acct_po["po"]["total_value"] == 1600000

    # Same store on second PO allowed; duplicate PO rejected
    second_po = c.post(
        "/api/pos",
        headers=auth_headers(admin),
        json={"poNo": "100002", "brand": "Max", "totalValue": 50000, "stores": [{"storeCode": "1234", "storeName": "Max Banjara", "city": "Hyderabad", "state": "Telangana", "storeValue": 50000}]},
    )
    assert second_po.status_code == 201
    assert c.post("/api/pos", headers=auth_headers(admin), json={"poNo": "100002", "brand": "Max", "stores": [{"storeCode": "5678", "storeName": "Max Jubilee", "city": "Hyderabad", "state": "Telangana"}]}).status_code == 409

    # CSV migration + invoiced PO delete guard
    csv_text = "\n".join([
        "po_no,client_name,brand,po_date,po_received_date,advance_pct,store_code,store_name,city,state,store_value,advance_allocated,current_stage,stage_1_date,stage_3_date,stage_8_date,docket_no",
        "100077,Landmark Group - India,Max,2026-11-10,2026-11-11,50,1234,Max - Banjara Hills Mall,Hyderabad,Telangana,100000,50000,3,2026-11-11,2026-11-21,,DTDC-TG-900101",
        "100077,Landmark Group - India,Max,2026-11-10,2026-11-11,50,5678,Max - Jubilee Road,Hyderabad,Telangana,100000,50000,8,2026-11-11,2026-11-20,2026-11-29,DTDC-TG-900102",
    ])
    mig = c.post("/api/pos/import-csv", headers=auth_headers(ops), json={"csvText": csv_text, "migrationMode": True})
    assert mig.status_code == 201
    mig_po_id = mig.json()["pos"][0]["id"]
    assert c.delete(f"/api/pos/{mig_po_id}", headers=auth_headers(admin)).status_code == 409


def test_iter3_stages_2_to_7_holds_replacement_password_redaction(ctx):
    c: TestClient = ctx["client"]
    db: sqlite3.Connection = ctx["db"]
    ops = login_as(c, "dispatch@bipolarfactory.com")
    support = login_as(c, "support@bipolarfactory.com")
    accounts = login_as(c, "accounts@bipolarfactory.com")

    po_res = c.post(
        "/api/pos",
        headers=auth_headers(ops),
        json={
            "poNo": "100201",
            "brand": "Max",
            "poDate": "2026-11-15",
            "poReceivedDate": "2026-11-16",
            "totalValue": 100000,
            "stores": [{"storeCode": "1234", "storeName": "Max - Banjara Hills Mall", "city": "Hyderabad", "state": "Telangana", "storeValue": 100000}],
        },
    ).json()
    ps_id = po_res["stores"][0]["id"]

    ship_id = c.get("/api/dispatch/shipments?q=DTDC-TG-900101", headers=auth_headers(ops)).json()["shipments"][0]["id"]
    vendor_id = c.get("/api/dispatch/vendors", headers=auth_headers(ops)).json()["vendors"][0]["id"]

    assert c.post(f"/api/po-stores/{ps_id}/link-shipment", json={"shipmentId": ship_id}, headers=auth_headers(support)).status_code == 403
    linked = c.post(f"/api/po-stores/{ps_id}/link-shipment", json={"shipmentId": ship_id, "linkType": "primary"}, headers=auth_headers(ops))
    assert linked.status_code == 200
    assert linked.json()["poStore"]["current_stage"] == 3

    # Hold 3 days (client_store)
    h_res = c.post(
        f"/api/po-stores/{ps_id}/holds",
        headers=auth_headers(ops),
        json={"reason": "store not ready (fit-out / civil work)", "ownerSide": "client_store", "startDate": "2026-11-22", "expectedEndDate": "2026-11-26"},
    ).json()
    c.post(f"/api/po-stores/{ps_id}/holds/{h_res['holds'][0]['id']}/resolve", headers=auth_headers(ops), json={"actualEndDate": "2026-11-25"})

    assert c.post(f"/api/po-stores/{ps_id}/assign-installation", headers=auth_headers(ops), json={"installerType": "third_party_vendor"}).status_code == 400
    assigned = c.post(
        f"/api/po-stores/{ps_id}/assign-installation",
        headers=auth_headers(ops),
        json={"installerType": "third_party_vendor", "vendorId": vendor_id, "plannedDate": "2026-11-26", "assignedDate": "2026-11-25", "vendorCost": 3500},
    )
    assert assigned.status_code == 200
    assert assigned.json()["installation"]["vendor_cost"] is None

    # Stages 5, 6, 7 by Support + password redaction
    assert c.post(f"/api/po-stores/{ps_id}/install", headers=auth_headers(ops), data={"installDate": "2026-11-27"}).status_code == 403
    c.post(f"/api/po-stores/{ps_id}/install", headers=auth_headers(support), data={"installDate": "2026-11-27", "remarks": "Clean"}, files=[("photos", ("site.jpg", b"jpgbytes", "image/jpeg"))])
    c.post(
        f"/api/po-stores/{ps_id}/sign-report",
        headers=auth_headers(support),
        data={"signOffDate": "2026-11-28", "storeManagerName": "Anil Verma"},
        files={"report": ("signed.pdf", make_pdf_bytes(["Signed 1234"]), "application/pdf")},
    )
    eml_bytes = b"Subject: Welcome!\nPassword: SuperSecretPassword!99\n"
    live_res = c.post(
        f"/api/po-stores/{ps_id}/live",
        headers=auth_headers(support),
        data={"liveDate": "2026-11-29", "gmailMessageLink": "https://mail.google.com/mail/u/0/#inbox/msg123"},
        files={"welcomeEml": ("Welcome.eml", eml_bytes, "message/rfc822")},
    )
    assert live_res.status_code == 200
    doc_row = db.execute("SELECT storage_path FROM documents WHERE po_store_id = ? AND doc_type = 'welcome_eml'", (ps_id,)).fetchone()
    saved_txt = Path(doc_row["storage_path"]).read_text(encoding="utf-8")
    assert "SuperSecretPassword!99" not in saved_txt
    assert "REDACTED_PASSWORD_LINE" in saved_txt

    deliv_to_inst = next(m for m in live_res.json()["turnaround"] if m["key"] == "delivery_to_install")
    assert deliv_to_inst["totalDays"] == 6
    assert deliv_to_inst["netDaysExclClientHolds"] == 3
    assert c.get(f"/api/po-stores/{ps_id}/timeline", headers=auth_headers(accounts)).json()["installation"]["vendor_cost"] == 3500

    # Faulty replacement preserves all stage dates!
    rep_ship_id = c.get("/api/dispatch/shipments?q=DTDC-KA-771299", headers=auth_headers(ops)).json()["shipments"][0]["id"]
    rep = c.post(
        f"/api/po-stores/{ps_id}/link-shipment",
        headers=auth_headers(ops),
        json={"shipmentId": rep_ship_id, "linkType": "replacement", "markOriginalFaulty": True},
    )
    assert rep.status_code == 200
    assert rep.json()["poStore"]["current_stage"] == 7
    assert rep.json()["poStore"]["stage_7_live_date"] == "2026-11-29"
    assert len(rep.json()["shipments"]) == 2
    assert rep.json()["shipments"][0]["courier_status"] == "rto_faulty"


def test_iter4_iter5_iter6_full_section10_acceptance(ctx):
    c: TestClient = ctx["client"]
    admin = login_as(c, "vimal@bipolarfactory.com")
    ops = login_as(c, "dispatch@bipolarfactory.com")
    support = login_as(c, "support@bipolarfactory.com")
    accounts = login_as(c, "accounts@bipolarfactory.com")

    # 1. Import 16-store Landmark PO PDF (100999)
    pdf_16 = make_16_store_landmark_pdf("100999")
    parsed = c.post("/api/pos/parse-pdf", headers=auth_headers(ops), files={"file": ("PO-100999.pdf", pdf_16, "application/pdf")}).json()
    po_res = c.post(
        "/api/pos",
        headers=auth_headers(ops),
        json={**parsed["extracted"], "poReceivedDate": "2026-11-01", "sourceType": "pdf", "tempPdfToken": parsed["tempPdfToken"], "originalPdfName": parsed["originalPdfName"]},
    ).json()
    po_id = po_res["po"]["id"]
    stores = po_res["stores"]

    def track(code: str, s2: str, s3: str, s5: str, s6: str, s7: str, hold: tuple[str, str] | None = None):
        ps = next(s for s in stores if s["store_code"] == code)
        sh = c.post(
            "/api/dispatch/shipments",
            headers=auth_headers(ops),
            json={"docketNo": f"DTDC-PY-{code}", "courierPartner": "DTDC", "storeId": ps["store_id"], "dispatchDate": s2, "deliveryDate": s3, "courierStatus": "delivered", "edgeSerial": f"JTS-{code}", "routerSerial": f"RTR-{code}", "simIccid": f"8991{code}"},
        ).json()["shipment"]
        c.post(f"/api/po-stores/{ps['id']}/link-shipment", headers=auth_headers(ops), json={"shipmentId": sh["id"], "linkType": "primary"})
        if hold:
            hr = c.post(f"/api/po-stores/{ps['id']}/holds", headers=auth_headers(ops), json={"reason": "store not ready (fit-out / civil work)", "ownerSide": "client_store", "startDate": hold[0], "expectedEndDate": hold[1]}).json()
            c.post(f"/api/po-stores/{ps['id']}/holds/{hr['holds'][0]['id']}/resolve", headers=auth_headers(ops), json={"actualEndDate": hold[1]})
        c.post(f"/api/po-stores/{ps['id']}/install", headers=auth_headers(support), data={"installDate": s5})
        c.post(f"/api/po-stores/{ps['id']}/sign-report", headers=auth_headers(support), data={"signOffDate": s6, "storeManagerName": f"Mgr {code}"}, files={"report": (f"r-{code}.pdf", make_pdf_bytes([f"Report {code}"]), "application/pdf")})
        c.post(f"/api/po-stores/{ps['id']}/live", headers=auth_headers(support), data={"liveDate": s7, "gmailMessageLink": f"https://mail.google.com/{code}"}, files={"welcomeEml": (f"w-{code}.eml", b"Password: LeakBlocked99\n", "message/rfc822")})
        return ps

    track("1234", "2026-11-03", "2026-11-05", "2026-11-11", "2026-11-12", "2026-11-13", hold=("2026-11-06", "2026-11-09"))
    track("5678", "2026-11-04", "2026-11-07", "2026-11-09", "2026-11-11", "2026-11-13")
    track("5690", "2026-11-05", "2026-11-09", "2026-11-13", "2026-11-16", "2026-11-19")

    # Claude API lists 3 live un-invoiced stores
    claude_live = c.get("/api/claude/live-uninvoiced", headers={"X-API-Key": settings.claude_read_api_key}).json()
    assert [s["store_code"] for s in claude_live["liveUninvoicedStores"]] == ["1234", "5678", "5690"]

    # Zoho Part 1 (2 stores) & Part 2 (1 store)
    c.post("/api/invoices/sandbox-push", headers=auth_headers(accounts), json={"zohoInvoiceId": "Z-PY-P1", "invoiceNo": "MAX-OT-TS-101", "invoiceDate": "2026-11-15", "referenceNumber": "100999", "rawStoreCodes": "1234, 5678", "taxableValue": 200000, "gstAmount": 36000, "totalAmount": 236000, "lessAdvance": 100000, "balanceAmount": 136000, "status": "paid"})
    # Double-billing attempt blocked
    dbl = c.post("/api/invoices/sandbox-push", headers=auth_headers(accounts), json={"zohoInvoiceId": "Z-PY-DBL", "invoiceNo": "MAX-OT-TS-999", "invoiceDate": "2026-11-16", "referenceNumber": "100999", "rawStoreCodes": "1234", "totalAmount": 118000})
    assert dbl.json()["sync"]["conflicts"] == 1

    c.post("/api/invoices/sandbox-push", headers=auth_headers(accounts), json={"zohoInvoiceId": "Z-PY-P2", "invoiceNo": "MAX-OT-TS-102", "invoiceDate": "2026-11-21", "referenceNumber": "100999", "rawStoreCodes": "5690", "taxableValue": 100000, "gstAmount": 18000, "totalAmount": 118000, "lessAdvance": 50000, "balanceAmount": 68000})

    matched = c.get("/api/invoices?matchStatus=matched", headers=auth_headers(accounts)).json()["invoices"]
    inv1 = next(i for i in matched if i["invoice_no"] == "MAX-OT-TS-101")
    inv2 = next(i for i in matched if i["invoice_no"] == "MAX-OT-TS-102")
    assert inv1["part_no"] == 1 and inv2["part_no"] == 2

    # Stage 9 submissions + Landmark Max 16-store table + Merged PDF + .eml
    c.post(f"/api/invoices/{inv1['id']}/submit", headers=auth_headers(accounts), json={"submissionDate": "2026-11-16"})
    c.post(f"/api/invoices/{inv2['id']}/submit", headers=auth_headers(accounts), json={"submissionDate": "2026-11-24"})

    draft2 = c.get(f"/api/invoices/{inv2['id']}/submission-draft", headers=auth_headers(accounts)).json()["draft"]
    assert draft2["subject"].endswith("100999/MAX-OT-TS-102 - Part 2")
    assert len(draft2["tableRows"]) == 16
    assert next(r for r in draft2["tableRows"] if r["storeCode"] == "1234")["remarks"] == "Already mailed the details"
    assert next(r for r in draft2["tableRows"] if r["storeCode"] == "5690")["remarks"] == "Submitted for current billing"
    assert next(r for r in draft2["tableRows"] if r["storeCode"] == "5904")["remarks"] == "Pending - Yet to be live"

    merged_pdf_res = c.get(f"/api/invoices/{inv1['id']}/merged-pdf", headers=auth_headers(accounts))
    assert merged_pdf_res.status_code == 200
    assert len(PdfReader(io.BytesIO(merged_pdf_res.content)).pages) == 4  # Invoice + PO + 2 reports

    eml_res = c.get(f"/api/invoices/{inv1['id']}/email-draft.eml", headers=auth_headers(accounts))
    assert eml_res.status_code == 200
    assert b"MAX-OT-TS-101-merged.pdf" in eml_res.content
    assert b"LeakBlocked99" not in eml_res.content

    # Dashboard Views 1, 2, 3 + Hand-Calculated Turnaround Metrics
    dash = c.get(f"/api/dashboard?poId={po_id}&referenceDate=2026-11-25", headers=auth_headers(accounts)).json()
    assert next(s for s in dash["pipeline"]["stages"] if s["stage"] == 1)["total"] == 13
    assert next(s for s in dash["pipeline"]["stages"] if s["stage"] == 9)["total"] == 3
    assert dash["poSummary"][0]["value_billed"] == 300000
    assert dash["poSummary"][0]["value_remaining"] == 1300000
    assert dash["poSummary"][0]["oldest_open_store"]["daysOpen"] == 24

    m_deliv = next(m for m in dash["turnaround"] if m["key"] == "delivery_to_install")
    assert m_deliv["total"] == {"count": 3, "avg": 4, "median": 4, "worst": 6}
    assert m_deliv["exclClientHolds"] == {"count": 3, "avg": 3, "median": 3, "worst": 4}

    m_e2e = next(m for m in dash["turnaround"] if m["key"] == "end_to_end")
    assert m_e2e["total"] == {"count": 3, "avg": 17.7, "median": 15, "worst": 23}
    assert m_e2e["exclClientHolds"] == {"count": 3, "avg": 16.7, "median": 15, "worst": 23}

    # Excel export + RBAC masking
    xlsx_ops = c.get(f"/api/dashboard/export.xlsx?poId={po_id}", headers=auth_headers(ops))
    wb = load_workbook(io.BytesIO(xlsx_ops.content))
    assert wb.sheetnames == ["Turnaround Metrics", "PO Summary", "PO-Stores Detail", "Action Lists"]
    po_sheet_rows = list(wb["PO Summary"].iter_rows(values_only=True))
    assert po_sheet_rows[1][8] == "Masked"  # Value Billed masked for Ops

    # Off-device restorable SQLite backup (Admin only)
    assert c.post("/api/dashboard/backup", headers=auth_headers(accounts)).status_code == 403
    bk = c.post("/api/dashboard/backup", headers=auth_headers(admin)).json()["backup"]
    restored = sqlite3.connect(bk["dbBackupPath"])
    assert restored.execute("SELECT po_no FROM pos WHERE po_no = '100999'").fetchone()[0] == "100999"
    restored.close()


def test_vercel_serverless_entrypoint_import():
    import importlib
    import os

    prev_vercel = os.environ.get("VERCEL")
    prev_db = os.environ.get("DB_PATH")
    tmp_db = Path(tempfile.mkdtemp(prefix="bpf-vercel-tmp-")) / "tracker.sqlite"
    try:
        os.environ["VERCEL"] = "1"
        os.environ["DB_PATH"] = str(tmp_db)
        root_dir = BACKEND_DIR.parent
        if str(root_dir) not in sys.path:
            sys.path.insert(0, str(root_dir))
        import app.config as cfg
        importlib.reload(cfg)
        assert cfg.IS_VERCEL is True

        import api.index as vercel_entry
        importlib.reload(vercel_entry)
        vc = TestClient(vercel_entry.app)
        res = vc.get("/api/health")
        assert res.status_code == 200
        assert res.json()["backend"] == "python-fastapi"
    finally:
        close_db()
        if prev_vercel is None:
            os.environ.pop("VERCEL", None)
        else:
            os.environ["VERCEL"] = prev_vercel
        if prev_db is None:
            os.environ.pop("DB_PATH", None)
        else:
            os.environ["DB_PATH"] = prev_db
        import app.config as cfg_reset
        importlib.reload(cfg_reset)
        shutil.rmtree(tmp_db.parent, ignore_errors=True)


def test_realworld_accuracy_stage10_11_overlapping_holds_prorata_dates_security(ctx):
    from app.services.po_extractor import normalize_date_string
    c: TestClient = ctx["client"]
    admin = login_as(c, "vimal@bipolarfactory.com")
    ops = login_as(c, "dispatch@bipolarfactory.com")
    support = login_as(c, "support@bipolarfactory.com")
    accounts = login_as(c, "accounts@bipolarfactory.com")

    # 1. Diverse Indian date parsing + invalid PDF guard
    assert normalize_date_string("15-Nov-2026") == "2026-11-15"
    assert normalize_date_string("16.11.2026") == "2026-11-16"
    assert normalize_date_string("Nov 18, 2026") == "2026-11-18"
    bad_pdf = c.post(
        "/api/pos/parse-pdf",
        headers=auth_headers(ops),
        files={"file": ("not-a-pdf.pdf", b"plain text masquerading", "application/pdf")},
    )
    assert bad_pdf.status_code == 400

    # 2. OTP brute-force lockout after 5 wrong attempts
    c.post("/api/auth/request-otp", json={"email": "dispatch@bipolarfactory.com"})
    for _ in range(4):
        assert c.post("/api/auth/verify-otp", json={"email": "dispatch@bipolarfactory.com", "otp": "000000"}).status_code == 401
    assert c.post("/api/auth/verify-otp", json={"email": "dispatch@bipolarfactory.com", "otp": "000000"}).status_code == 429

    # 3. Multi-row CSV same store (multiple line items) + Stage 11 migration + Shipment PATCH sync
    csv_multi_line = "\n".join([
        "po_no,client_name,brand,po_date,po_received_date,advance_pct,store_code,store_name,city,state,store_value,advance_allocated,item_name,qty,unit_rate",
        "100888,Landmark Group - India,Max,15-Nov-2026,16.11.2026,50,1234,Max - Banjara Hills Mall,Hyderabad,Telangana,150000,75000,Edge Compute Kit,1,120000",
        "100888,Landmark Group - India,Max,15-Nov-2026,16.11.2026,50,1234,Max - Banjara Hills Mall,Hyderabad,Telangana,0,0,Mounting Pole,1,30000",
        "100888,Landmark Group - India,Max,15-Nov-2026,16.11.2026,50,5678,Max - Jubilee Road,Hyderabad,Telangana,50000,25000,Edge Compute Kit,1,50000",
    ])
    imp = c.post("/api/pos/import-csv", headers=auth_headers(ops), json={"csvText": csv_multi_line})
    assert imp.status_code == 201
    po_id = imp.json()["pos"][0]["id"]
    po_detail = c.get(f"/api/pos/{po_id}", headers=auth_headers(accounts)).json()
    assert len(po_detail["lineItems"]) == 3
    assert len(po_detail["stores"]) == 2
    s1 = next(s for s in po_detail["stores"] if s["store_code"] == "1234")
    s2 = next(s for s in po_detail["stores"] if s["store_code"] == "5678")

    # Link in-transit shipment then PATCH shipment -> delivered automatically updates PO-store to Stage 3
    sh_in_transit = c.get("/api/dispatch/shipments?q=DTDC-TG-900103", headers=auth_headers(ops)).json()["shipments"][0]
    c.post(f"/api/po-stores/{s1['id']}/link-shipment", headers=auth_headers(ops), json={"shipmentId": sh_in_transit["id"], "linkType": "primary"})
    assert c.patch(
        f"/api/dispatch/shipments/{sh_in_transit['id']}",
        headers=auth_headers(ops),
        json={"courierStatus": "delivered", "deliveryDate": "2026-11-24", "receivedBy": "Desk"},
    ).status_code == 200
    t1 = c.get(f"/api/po-stores/{s1['id']}/timeline", headers=auth_headers(ops)).json()
    assert t1["poStore"]["current_stage"] == 3
    assert t1["poStore"]["stage_3_delivered_date"] == "2026-11-24"

    # Overlapping client holds on s1: [Nov 25..Nov 28] + [Nov 27..Nov 30] = union 5 days (Nov 25..Nov 30)
    bad_hold = c.post(
        f"/api/po-stores/{s1['id']}/holds",
        headers=auth_headers(ops),
        json={"reason": "client hold", "ownerSide": "client_store", "startDate": "2026-11-28", "expectedEndDate": "2026-11-25"},
    )
    assert bad_hold.status_code == 400
    h1 = c.post(
        f"/api/po-stores/{s1['id']}/holds",
        headers=auth_headers(ops),
        json={"reason": "client hold", "ownerSide": "client_store", "startDate": "2026-11-25", "expectedEndDate": "2026-11-29"},
    ).json()["holds"][0]["id"]
    c.post(f"/api/po-stores/{s1['id']}/holds/{h1}/resolve", headers=auth_headers(ops), json={"actualEndDate": "2026-11-28"})
    h2 = c.post(
        f"/api/po-stores/{s1['id']}/holds",
        headers=auth_headers(ops),
        json={"reason": "client hold", "ownerSide": "client_store", "startDate": "2026-11-27", "expectedEndDate": "2026-11-30"},
    ).json()["holds"][0]["id"]
    c.post(f"/api/po-stores/{s1['id']}/holds/{h2}/resolve", headers=auth_headers(ops), json={"actualEndDate": "2026-11-30"})

    # Finish s1 & s2 to Stage 7
    sh2 = c.get("/api/dispatch/shipments?q=DTDC-TG-900102", headers=auth_headers(ops)).json()["shipments"][0]
    c.post(f"/api/po-stores/{s2['id']}/link-shipment", headers=auth_headers(ops), json={"shipmentId": sh2["id"], "linkType": "primary"})
    for ps_obj, deliv_ref in [(s1, "2026-12-01"), (s2, "2026-11-22")]:
        c.post(f"/api/po-stores/{ps_obj['id']}/install", headers=auth_headers(support), data={"installDate": deliv_ref})
        c.post(
            f"/api/po-stores/{ps_obj['id']}/sign-report",
            headers=auth_headers(support),
            data={"signOffDate": deliv_ref, "storeManagerName": "Mgr"},
            files={"report": ("rep.pdf", make_pdf_bytes(["Signed"]), "application/pdf")},
        )
        c.post(
            f"/api/po-stores/{ps_obj['id']}/live",
            headers=auth_headers(support),
            data={"liveDate": deliv_ref, "gmailMessageLink": "https://mail.google.com/ok"},
        )

    t1_after = c.get(f"/api/po-stores/{s1['id']}/timeline", headers=auth_headers(ops)).json()
    deliv_metric = next(m for m in t1_after["turnaround"] if m["key"] == "delivery_to_install")
    assert deliv_metric["totalDays"] == 7  # Nov 24 -> Dec 01
    assert deliv_metric["netDaysExclClientHolds"] == 2  # 7 - 5 union hold days (not 7 - 6 = 1!)

    # Pro-rata invoice allocation across 150k & 50k stores + Stage 10 Approve & Stage 11 Pay -> PO closed
    c.post(
        "/api/invoices/sandbox-push",
        headers=auth_headers(accounts),
        json={
            "zohoInvoiceId": "Z-PRORATA-1",
            "invoiceNo": "MAX-PRO-101",
            "invoiceDate": "2026-12-02",
            "referenceNumber": "100888",
            "rawStoreCodes": "1234, 5678",
            "taxableValue": 200000,
            "gstAmount": 36000,
            "totalAmount": 236000,
            "lessAdvance": 100000,
            "balanceAmount": 136000,
        },
    )
    inv = next(i for i in c.get("/api/invoices?matchStatus=matched", headers=auth_headers(accounts)).json()["invoices"] if i["invoice_no"] == "MAX-PRO-101")
    c.post(f"/api/invoices/{inv['id']}/submit", headers=auth_headers(accounts), json={"submissionDate": "2026-12-03"})
    draft = c.get(f"/api/invoices/{inv['id']}/submission-draft", headers=auth_headers(accounts)).json()["draft"]
    row_1234 = next(r for r in draft["tableRows"] if r["storeCode"] == "1234")
    row_5678 = next(r for r in draft["tableRows"] if r["storeCode"] == "5678")
    assert row_1234["invValueWithoutGst"] == "1,50,000.00"
    assert row_5678["invValueWithoutGst"] == "50,000.00"

    assert c.post(f"/api/invoices/{inv['id']}/approve", headers=auth_headers(accounts), json={"approvedDate": "2026-12-04", "approvalNotes": "OK"}).status_code == 200
    assert c.post(f"/api/invoices/{inv['id']}/payment", headers=auth_headers(accounts), json={"paymentDate": "2026-12-06", "paymentAmount": 136000, "paymentRef": "UTR9988"}).status_code == 200

    po_after_pay = c.get(f"/api/pos/{po_id}", headers=auth_headers(accounts)).json()["po"]
    assert po_after_pay["status"] == "closed"
    dash_after = c.get(f"/api/dashboard?poId={po_id}", headers=auth_headers(admin)).json()
    sub_to_pay = next(m for m in dash_after["turnaround"] if m["key"] == "submission_to_payment")
    assert sub_to_pay["total"]["count"] == 2
    assert sub_to_pay["total"]["avg"] == 3


def test_mistral_ocr_guardrails_and_admin_ai_token_usage(ctx, monkeypatch):
    import json
    import httpx
    from app.services import mistral_ocr_service

    c: TestClient = ctx["client"]
    admin = login_as(c, "vimal@bipolarfactory.com")
    ops = login_as(c, "dispatch@bipolarfactory.com")

    # Mock Mistral /v1/ocr and /v1/chat/completions HTTP transport
    class FakeResp:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload)

        def json(self):
            return self._payload

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url: str, headers=None, json=None):
            if url.endswith("/v1/ocr"):
                return FakeResp(
                    200,
                    {
                        "model": "mistral-ocr-latest",
                        "pages": [
                            {"index": 0, "markdown": "# PO LM-2026-501\n| Store | Value |\n| 1234 | 150000 |"},
                            {"index": 1, "markdown": "| 5678 | 50000 |"},
                        ],
                        "usage_info": {"pages_processed": 2, "doc_size_bytes": 4096},
                    },
                )
            return FakeResp(
                200,
                {
                    "model": "mistral-small-latest",
                    "choices": [
                        {
                            "message": {
                                "content": __import__("json").dumps(
                                    {
                                        "poNo": "LM-2026-501",
                                        "poDate": "15-Nov-2026",
                                        "poReceivedDate": "16-Nov-2026",
                                        "clientName": "Landmark Group - India",
                                        "brand": "Max",
                                        "advancePct": 50,
                                        "advanceAmount": 0,
                                        "totalValue": 210000,  # Intentional mismatch vs store sum 200000 to verify guardrail warning
                                        "lineItems": [
                                            {"itemName": "Edge AI Kit", "qty": 2, "unitRate": 100000, "taxableValue": 200000, "gstPct": 18}
                                        ],
                                        "stores": [
                                            {
                                                "storeCode": "1234",
                                                "storeName": "Max - Banjara Hills",
                                                "brand": "Max",
                                                "city": "Hyderabad",
                                                "state": "Telangana",
                                                "region": "",
                                                "address": "Road 12",
                                                "managerName": "Anil",
                                                "managerEmail": "",
                                                "managerPhone": "",
                                                "storeValue": 150000,
                                                "advanceAllocated": 0,
                                            },
                                            {
                                                "storeCode": "5678",
                                                "storeName": "Max - Jubilee Road",
                                                "brand": "Max",
                                                "city": "Hyderabad",
                                                "state": "Telangana",
                                                "region": "",
                                                "address": "",
                                                "managerName": "",
                                                "managerEmail": "",
                                                "managerPhone": "",
                                                "storeValue": 50000,
                                                "advanceAllocated": 0,
                                            },
                                        ],
                                        "extractionNotes": ["Split table across page 1 and page 2."],
                                    }
                                )
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 1240, "completion_tokens": 360, "total_tokens": 1600},
                },
            )

    prev_key = settings.mistral_api_key
    settings.mistral_api_key = "test-mistral-key"
    monkeypatch.setattr(mistral_ocr_service.httpx, "Client", FakeClient)
    try:
        pdf_bytes = make_pdf_bytes(["Scanned Purchase Order Placeholder"])
        parse_res = c.post(
            "/api/pos/parse-pdf",
            headers=auth_headers(ops),
            files={"file": ("landmark-scanned.pdf", pdf_bytes, "application/pdf")},
        )
        assert parse_res.status_code == 200
        pj = parse_res.json()
        ex = pj["extracted"]
        assert ex["extractor"] == "mistral_ocr_agent"
        assert ex["poNo"] == "LM-2026-501"
        assert ex["poDate"] == "2026-11-15"
        assert ex["stores"][0]["region"] == "TG"
        assert ex["stores"][0]["advanceAllocated"] == 75000  # Computed from 50% advancePct guardrail
        assert ex["aiUsage"]["pagesProcessed"] == 2
        assert ex["aiUsage"]["totalTokens"] == 1600
        assert any("reconciliation check" in w.lower() for w in ex["warnings"])

        # Create PO so ai_usage_logs links po_id -> PO #
        created = c.post(
            "/api/pos",
            headers=auth_headers(ops),
            json={**ex, "sourceType": "pdf", "tempPdfToken": pj["tempPdfToken"], "originalPdfName": pj["originalPdfName"]},
        )
        assert created.status_code == 201

        # RBAC: Ops cannot view AI token telemetry; Admin can
        assert c.get("/api/ai/usage", headers=auth_headers(ops)).status_code == 403
        usage_res = c.get("/api/ai/usage", headers=auth_headers(admin))
        assert usage_res.status_code == 200
        uj = usage_res.json()
        assert uj["summary"]["totalPagesProcessed"] >= 2
        assert uj["summary"]["totalPromptTokens"] == 1240
        assert uj["summary"]["totalCompletionTokens"] == 360
        assert uj["summary"]["totalTokens"] == 1600
        assert uj["recentLogs"][0]["po_no"] == "LM-2026-501"
    finally:
        settings.mistral_api_key = prev_key


def test_easybuy_erp_po_extraction_manual_and_user_token_burst(ctx, monkeypatch):
    import json
    from app.services import mistral_ocr_service

    c: TestClient = ctx["client"]
    admin = login_as(c, "vimal@bipolarfactory.com")
    ops = login_as(c, "dispatch@bipolarfactory.com")
    accounts = login_as(c, "accounts@bipolarfactory.com")

    # 1. Test exact EasyBuy / Lifestyle PO 150088 layout through built-in ERP parser (no API key required)
    easybuy_lines = [
        "LIFESTYLE INTERNATIONAL PVT LTD (EASYBUY RETAIL DIVISION)",
        "PURCHASE ORDER",
        "PO No.: 150088",
        "Order No : 150088",
        "Order Type : OPEX",
        "Purchase Group and Dec. : 707 : NT-VM",
        "Amend Order No : 00",
        "Payment Terms : 45days net",
        "Order Date : 23.11.2026",
        "Delivery Date : 31.12.2026",
        "Last Amend Date : 30.11.2026",
        "Buyer Name :C PREETHI",
        "Subject : EB-Bipolar Factory Private Limited - EB-PI-001-CIS-287360",
        "Delivery Location",
        "8129 - Corporate common services ISD",
        "Landmark Group,77 Town Centre, Building No.3, West Wing Off Old Airport Road, Yamlur BANGALORE - 560037",
        "GSTIN : 29AAACL2937J2Z9",
        "Contact Name/Number: 8123499445",
        "10 94037000 2000621 INTERNAL AUDIT FEES EA INTERNAL AUDIT FEES 5.00 4,400 22000.00 0.00 0.00 18.00 0.00 0.00 3960.00 3960.00 25960.00",
        "TAX BREAKUP 0 0 18 22000.00 0.00 0.00 3960.00 3960.00 25960.00",
        "Grand Total (Overall PO Value) 25960.00",
        "Budget Classification (M) : Existing Store",
        "Indented by / Email ID(M) : Mahesh.b@landmarkgroup",
        "Ticket number number(M) : 287360",
        "Supplier Quote : EB-PI-001",
    ]
    eb_pdf = make_pdf_bytes(easybuy_lines)
    prev_key = settings.mistral_api_key
    settings.mistral_api_key = ""
    res_eb = c.post(
        "/api/pos/parse-pdf",
        headers=auth_headers(ops),
        files={"file": ("EasyBuy-150088.pdf", eb_pdf, "application/pdf")},
    )
    assert res_eb.status_code == 200
    eb_json = res_eb.json()
    ex = eb_json["extracted"]
    assert ex["poNo"] == "150088"
    assert ex["brand"] == "EasyBuy"
    assert ex["orderType"] == "OPEX"
    assert ex["paymentTerms"] == "45days net"
    assert ex["poDate"] == "2026-11-23"
    assert ex["deliveryDate"] == "2026-12-31"
    assert ex["buyerName"] == "C PREETHI"
    assert ex["ticketNo"] == "287360"
    assert ex["quoteRef"] == "EB-PI-001"
    assert ex["deliveryGstin"] == "29AAACL2937J2Z9"
    assert ex["taxableValue"] == 22000.0
    assert ex["totalGstValue"] == 3960.0
    assert ex["grandTotalValue"] == 25960.0
    assert len(ex["lineItems"]) == 1
    assert ex["lineItems"][0]["hsnCode"] == "94037000"
    assert ex["lineItems"][0]["itemCode"] == "2000621"
    assert ex["lineItems"][0]["qty"] == 4400.0
    assert ex["lineItems"][0]["unitRate"] == 5.0
    assert ex["lineItems"][0]["igstPct"] == 18.0
    assert len(ex["stores"]) == 1
    assert ex["stores"][0]["storeCode"] == "8129"
    assert ex["stores"][0]["region"] == "KA"
    assert ex["stores"][0]["state"] == "Karnataka"

    # Persist EasyBuy PO and inspect via Accounts (sees financials) & Ops (masked)
    created_eb = c.post(
        "/api/pos",
        headers=auth_headers(ops),
        json={**ex, "sourceType": "pdf", "tempPdfToken": eb_json["tempPdfToken"], "originalPdfName": eb_json["originalPdfName"]},
    )
    assert created_eb.status_code == 201
    eb_id = created_eb.json()["po"]["id"]
    acct_eb = c.get(f"/api/pos/{eb_id}", headers=auth_headers(accounts)).json()
    assert acct_eb["po"]["order_type"] == "OPEX"
    assert acct_eb["po"]["payment_terms"] == "45days net"
    assert acct_eb["po"]["grand_total_value"] == 25960.0
    assert acct_eb["lineItems"][0]["hsn_code"] == "94037000"
    assert acct_eb["stores"][0]["gstin"] == "29AAACL2937J2Z9"
    ops_eb = c.get(f"/api/pos/{eb_id}", headers=auth_headers(ops)).json()
    assert ops_eb["po"]["grand_total_value"] is None
    assert ops_eb["lineItems"][0]["total_gst"] is None

    # 2. Manual ERP PO creation with line item HSN / UOM / GST fields
    manual_res = c.post(
        "/api/pos",
        headers=auth_headers(admin),
        json={
            "poNo": "EB-MAN-202",
            "brand": "EasyBuy",
            "orderType": "CAPEX",
            "paymentTerms": "30days net",
            "buyerName": "Rohan D",
            "ticketNo": "TKT-901",
            "sourceType": "manual",
            "lineItems": [
                {"itemNo": "10", "hsnCode": "85258900", "itemCode": "CAM-01", "itemName": "Store Edge Cam", "uom": "EA", "qty": 2, "unitRate": 15000, "gstPct": 18}
            ],
            "stores": [
                {"storeCode": "8129", "storeName": "Corporate common services ISD", "city": "Bangalore", "state": "Karnataka", "gstin": "29AAACL2937J2Z9", "storeValue": 30000}
            ],
        },
    )
    assert manual_res.status_code == 201
    assert manual_res.json()["po"]["grand_total_value"] == 35400.0

    # 3. Verify per-user token bursts across two users + CSV export + Activity Ledger ai_ocr audit
    class FakeResp:
        def __init__(self, payload: dict):
            self.status_code = 200
            self._payload = payload
            self.text = json.dumps(payload)

        def json(self):
            return self._payload

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url: str, headers=None, json=None):
            if url.endswith("/v1/ocr"):
                return FakeResp({"model": "mistral-ocr-latest", "pages": [{"index": 0, "markdown": "Order No: 150099"}], "usage_info": {"pages_processed": 5, "doc_size_bytes": 9000}})
            return FakeResp({
                "model": "mistral-small-latest",
                "choices": [{"message": {"content": __import__("json").dumps({
                    "poNo": "150099", "poDate": "2026-11-23", "poReceivedDate": "2026-11-24",
                    "deliveryDate": "2026-12-31", "lastAmendDate": "", "amendNo": "00",
                    "orderType": "OPEX", "purchaseGroup": "707", "paymentTerms": "45days net",
                    "buyerName": "C PREETHI", "clientName": "Landmark Group - India", "brand": "EasyBuy",
                    "subject": "EB Audit", "ticketNo": "287361", "indentedBy": "Mahesh.b@landmarkgroup",
                    "budgetClassification": "Existing Store", "quoteRef": "EB-PI-002", "deliveryGstin": "29AAACL2937J2Z9",
                    "advancePct": 0, "advanceAmount": 0, "taxableValue": 22000, "totalGstValue": 3960, "grandTotalValue": 25960, "totalValue": 22000,
                    "lineItems": [{"itemNo": "10", "hsnCode": "94037000", "itemCode": "2000621", "itemName": "INTERNAL AUDIT FEES", "uom": "EA", "detailedText": "", "qty": 4400, "unitRate": 5, "taxableValue": 22000, "gstPct": 18, "cgstPct": 0, "sgstPct": 0, "igstPct": 18, "totalGst": 3960, "totalValue": 25960}],
                    "stores": [{"storeCode": "8129", "storeName": "Corporate ISD", "brand": "EasyBuy", "city": "Bangalore", "state": "Karnataka", "region": "KA", "address": "", "gstin": "29AAACL2937J2Z9", "managerName": "", "managerEmail": "", "managerPhone": "", "storeValue": 22000, "advanceAllocated": 0}],
                    "extractionNotes": [],
                })}}],
                "usage": {"prompt_tokens": 3100, "completion_tokens": 900, "total_tokens": 4000},
            })

    settings.mistral_api_key = "test-mistral-key"
    monkeypatch.setattr(mistral_ocr_service.httpx, "Client", FakeClient)
    try:
        c.post("/api/pos/parse-pdf", headers=auth_headers(admin), files={"file": ("burst-admin.pdf", eb_pdf, "application/pdf")})
        usage = c.get("/api/ai/usage", headers=auth_headers(admin)).json()
        admin_row = next(u for u in usage["byUser"] if u["actorEmail"] == "vimal@bipolarfactory.com")
        ops_row = next(u for u in usage["byUser"] if u["actorEmail"] == "dispatch@bipolarfactory.com")
        assert admin_row["totalTokens"] == 4000
        assert admin_row["maxBurstTokens"] == 4000
        assert ops_row["calls"] >= 1
        assert usage["recentLogs"][0]["extractedFields"]["poNo"] == "150099"
        assert "ai-token-audit.csv" in c.get("/api/ai/usage/export.csv", headers=auth_headers(admin)).headers.get("content-disposition", "")
        ai_audit = c.get("/api/audit-logs?entityType=ai_ocr", headers=auth_headers(admin)).json()["logs"]
        assert any(l["actor_email"] == "vimal@bipolarfactory.com" and "4000 tok" in l["new_value"] for l in ai_audit)
    finally:
        settings.mistral_api_key = prev_key

    # 4. Crystal Reports value-before-label PDF layout regression test (matches exact pypdf extraction of New_PO_150088)
    from backend.app.services.po_extractor import parse_landmark_po_text
    crystal_res = parse_landmark_po_text(
        "\n".join([
            "150088PO No.: Nov 30, 2026Printed  Date:",
            "LIFESTYLE INTERNATIONAL PVT LTD (EASYBUY RETAIL DIVISION)",
            "150088Order No         :",
            "OPEXOrder Type        :",
            "707Purchase Group and Dec.    : NT-VM :",
            "23.11.2026Order Date           : Supplier Code : 200445",
            "00Amend Order No                  :",
            "45days netPayment Terms             :",
            "30.11.2026Last Amend Date  :",
            "C PREETHIBuyer Name          :",
            "31.12.2026Delivery Date        :",
            "EB-Bipolar Factory Private Limited - EB-PI-001-CIS-287360 Subject        :",
            "8129 - Corporate common services ISD",
            "Landmark Group,77 Town Centre, Building No.3, West Wing Off Old Airport Road, Yamlur  BANGALORE - 560037",
            "Delivery                 :",
            "29AAACL2937J2Z9GSTIN                  :",
            "08041796565Contact Number    :",
            "10 94037000 2000621 INTERNAL AUDIT FEES EA INTERNAL AUDIT FEES 5.00 4,400 22000.00 0.00 0.00 18.00 0.00 0.00 3960.00 3960.00 25960.00",
            "TAX BREAKUP 0 0 18 22000.00 0.00 0.00 3960.00 3960.00 25960.00",
            "25960.00 Grand Total (Overall PO Value)",
            "Existing StoreBudget Classification (M)       :",
            "Mahesh.b@landmarkgroupIndented by / Email ID(M)      :",
            "287360Ticket number number(M)      :",
            "EB-PI-001Supplier Quote                       :",
        ])
    )
    assert crystal_res["poNo"] == "150088"
    assert crystal_res["poDate"] == "2026-11-23"
    assert crystal_res["orderType"] == "OPEX"
    assert crystal_res["paymentTerms"] == "45days net"
    assert crystal_res["deliveryGstin"] == "29AAACL2937J2Z9"
    assert crystal_res["subject"] == "EB-Bipolar Factory Private Limited - EB-PI-001-CIS-287360"
    assert crystal_res["budgetClassification"] == "Existing Store"
    assert crystal_res["stores"][0]["state"] == "Karnataka"
    assert crystal_res["stores"][0]["region"] == "KA"


def test_real_otp_mode_and_stateless_serverless_tokens(ctx, monkeypatch):
    import smtplib
    from app.services import auth_service

    c: TestClient = ctx["client"]
    db: sqlite3.Connection = ctx["db"]

    prev_expose = settings.expose_dev_otp
    prev_user = settings.smtp_user
    prev_pass = settings.smtp_app_password
    prev_provider = settings.email_provider
    try:
        settings.expose_dev_otp = False
        settings.email_provider = "smtp"
        settings.smtp_user = ""
        settings.smtp_app_password = ""

        # Missing SMTP credentials in real-OTP mode returns 503 instead of silently succeeding
        no_smtp = c.post("/api/auth/request-otp", json={"email": "vjsathappan@gmail.com"})
        assert no_smtp.status_code == 503

        # SMTP authentication error returns clear 502 error
        settings.smtp_user = "vijaysathappanaiprojects@gmail.com"
        settings.smtp_app_password = "wrong-password"
        monkeypatch.setattr(
            auth_service,
            "_send_otp_via_smtp",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(smtplib.SMTPAuthenticationError(535, b"Bad credentials")),
        )
        bad_smtp = c.post("/api/auth/request-otp", json={"email": "vjsathappan@gmail.com"})
        assert bad_smtp.status_code == 502
        assert "App Password" in bad_smtp.json()["error"]

        # Real OTP delivery omits devOtpPreview and supports stateless cross-container verification
        sent_codes: list[str] = []

        def fake_send(_recipient: str, _name: str, code: str) -> bool:
            sent_codes.append(code)
            return True

        monkeypatch.setattr(auth_service, "_send_otp_via_smtp", fake_send)
        ok_req = c.post("/api/auth/request-otp", json={"email": "vjsathappan@gmail.com"})
        assert ok_req.status_code == 200
        body = ok_req.json()
        assert body["emailDispatched"] is True
        assert "devOtpPreview" not in body
        assert body["otpToken"].startswith("otp1.")
        assert len(sent_codes) == 1

        # Simulate serverless instance switch where local SQLite otp_codes & sessions tables are empty
        db.execute("DELETE FROM otp_codes")
        ver = c.post(
            "/api/auth/verify-otp",
            json={"email": "vjsathappan@gmail.com", "otp": sent_codes[0], "otpToken": body["otpToken"]},
        )
        assert ver.status_code == 200
        session_token = ver.json()["token"]
        assert session_token.startswith("ses1.")

        # Replay of same otpToken is blocked
        replay = c.post(
            "/api/auth/verify-otp",
            json={"email": "vjsathappan@gmail.com", "otp": sent_codes[0], "otpToken": body["otpToken"]},
        )
        assert replay.status_code == 401

        # Clear sessions table to simulate another Vercel container: signed session token still authenticates
        db.execute("DELETE FROM sessions")
        me = c.get("/api/auth/me", headers={"Authorization": f"Bearer {session_token}"})
        assert me.status_code == 200
        assert me.json()["user"]["email"] == "vjsathappan@gmail.com"
        assert me.json()["user"]["role"] == "admin"
    finally:
        settings.expose_dev_otp = prev_expose
        settings.smtp_user = prev_user
        settings.smtp_app_password = prev_pass
        settings.email_provider = prev_provider


def test_gmail_smtp_transport_normalization_and_oauth2_modes(ctx, monkeypatch):
    import smtplib
    from app.services import auth_service

    c: TestClient = ctx["client"]

    # 1. Health endpoint exposes safe email delivery metadata without secrets
    health = c.get("/api/health").json()
    assert health["emailDelivery"]["configured"] is False
    assert health["emailDelivery"]["mode"] == "unconfigured"
    assert "smtp_app_password" not in str(health).lower()

    # 2. App Password spaces and hyphens are normalized for smtp.gmail.com
    assert auth_service._normalize_smtp_password("smtp.gmail.com", "abcd efgh ijkl mnop") == "abcdefghijklmnop"
    assert auth_service._normalize_smtp_password("smtp.gmail.com", "abcd-efgh-ijkl-mnop") == "abcdefghijklmnop"
    assert auth_service._resolve_sender_header("", "ops@gmail.com") == "BPF Application <ops@gmail.com>"
    assert auth_service._resolve_sender_header("Custom <custom@bipolarfactory.com>", "ops@gmail.com") == "Custom <custom@bipolarfactory.com>"

    # 3. Port 465 with SMTP_SECURITY=auto uses SMTP_SSL; port 587 uses STARTTLS
    calls: list[dict] = []

    class FakeSmtp:
        def __init__(self, host, port, timeout=None, context=None):
            calls.append({"kind": "ssl" if context is not None else "starttls", "host": host, "port": port})

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def ehlo(self):
            pass

        def starttls(self, context=None):
            calls[-1]["starttls_called"] = context is not None

        def login(self, user, password):
            calls[-1]["login"] = (user, password)

        def docmd(self, cmd, arg=""):
            calls[-1]["docmd"] = (cmd, arg)
            return (235, b"2.7.0 Accepted")

        def send_message(self, msg):
            calls[-1]["from"] = msg["From"]
            calls[-1]["to"] = msg["To"]

    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSmtp)
    monkeypatch.setattr(smtplib, "SMTP", FakeSmtp)

    settings.email_provider = "smtp"
    settings.smtp_host = "smtp.gmail.com"
    settings.smtp_port = 465
    settings.smtp_security = "auto"
    settings.smtp_user = "sender@gmail.com"
    settings.smtp_app_password = "abcd efgh ijkl mnop"
    assert auth_service._send_otp_via_smtp("vjsathappan@gmail.com", "Vijay", "123456") is True
    assert calls[-1]["kind"] == "ssl"
    assert calls[-1]["login"] == ("sender@gmail.com", "abcdefghijklmnop")

    settings.smtp_port = 587
    assert auth_service._send_otp_via_smtp("vjsathappan@gmail.com", "Vijay", "123456") is True
    assert calls[-1]["kind"] == "starttls"
    assert calls[-1]["starttls_called"] is True

    # 4. Gmail OAuth2 XOAUTH2 (when SMTP_USER + GMAIL_* set without SMTP_APP_PASSWORD)
    settings.smtp_app_password = ""
    settings.gmail_client_id = "cid"
    settings.gmail_client_secret = "csec"
    settings.gmail_refresh_token = "rtok"
    monkeypatch.setattr(auth_service, "_refresh_gmail_access_token", lambda: "ya29.fake-token")
    assert auth_service._resolve_email_delivery_mode() == "smtp_xoauth2"
    assert auth_service._send_otp_via_smtp("vjsathappan@gmail.com", "Vijay", "654321") is True
    assert calls[-1]["docmd"][0] == "AUTH"
    assert calls[-1]["docmd"][1].startswith("XOAUTH2 ")

    # 5. Gmail REST API mode (EMAIL_PROVIDER=gmail_api)
    api_sent: list[dict] = []
    settings.email_provider = "gmail_api"
    settings.smtp_user = ""
    monkeypatch.setattr(
        auth_service,
        "_send_via_gmail_api",
        lambda msg: api_sent.append({"to": msg["To"], "subject": msg["Subject"]}) or True,
    )
    assert auth_service._resolve_email_delivery_mode() == "gmail_api"
    assert auth_service._send_otp_via_smtp("vjsathappan@gmail.com", "Vijay", "999111") is True
    assert api_sent == [{"to": "vjsathappan@gmail.com", "subject": "Bipolar Factory Login Code: 999111"}]






