import json
import sqlite3

from .services.audit import log_activity


def _ensure_seeded_admins(db: sqlite3.Connection) -> None:
    db.execute(
        """
        INSERT INTO users (email, full_name, role, is_active)
        SELECT ?, ?, 'admin', 1
        WHERE NOT EXISTS (SELECT 1 FROM users WHERE lower(email) = lower(?))
        """,
        ("vjsathappan@gmail.com", "Vijay Sathappan", "vjsathappan@gmail.com"),
    )


def seed_database(db: sqlite3.Connection) -> None:
    row = db.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()
    if row and row["cnt"] > 0:
        _ensure_seeded_admins(db)
        return

    users = [
        ("vimal@bipolarfactory.com", "Vimal Kumar", "admin"),
        ("vjsathappan@gmail.com", "Vijay Sathappan", "admin"),
        ("dispatch@bipolarfactory.com", "Arjun Rao (Ops)", "operations"),
        ("support@bipolarfactory.com", "Meera Nair (Support)", "support"),
        ("accounts@bipolarfactory.com", "Priya Sharma (Accounts)", "accounts"),
        ("leadership@bipolarfactory.com", "Rohan Mehta (Mgmt)", "management"),
    ]
    db.executemany("INSERT INTO users (email, full_name, role, is_active) VALUES (?, ?, ?, 1)", users)

    cur = db.execute(
        """
        INSERT INTO clients (name, billing_entity, brands_json, gst_state_rules_json, stage_10_enabled, stage_11_enabled)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            "Landmark Group - India",
            "Lifestyle International Pvt Ltd",
            json.dumps(["Max", "Lifestyle", "Home Centre", "Babyshop", "EasyBuy"]),
            json.dumps({"default_gst_pct": 18, "state_wise_billing": True}),
            1,
            1,
        ),
    )
    landmark_id = cur.lastrowid

    db.execute(
        """
        INSERT INTO clients (name, billing_entity, brands_json, gst_state_rules_json, stage_10_enabled, stage_11_enabled)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            "Landmark Group - Indonesia",
            "PT Map Aktif Adiperkasa Tbk",
            json.dumps(["Max Indonesia", "Sports Station"]),
            json.dumps({"default_gst_pct": 11, "recurring_monthly": True}),
            1,
            1,
        ),
    )
    db.execute(
        """
        INSERT INTO clients (name, billing_entity, brands_json, gst_state_rules_json, stage_10_enabled, stage_11_enabled)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        ("Style Bazaar", "Style Baazar Retail Ltd", json.dumps(["Style Bazaar"]), json.dumps({"default_gst_pct": 18}), 0, 1),
    )

    vendors = [
        ("Apex Retail Tech Services", json.dumps(["Hyderabad", "Warangal", "Vijayawada"]), "Suresh Reddy", "+91-98480-11223", "suresh@apextech.example", 3500),
        ("SouthGrid Field Engineers", json.dumps(["Bengaluru", "Mysuru", "Chennai"]), "Karthik S", "+91-99001-44556", "karthik@southgrid.example", 4000),
        ("WestEdge Retail Infra", json.dumps(["Mumbai", "Pune", "Nagpur"]), "Nikhil Patil", "+91-98201-77889", "nikhil@westedge.example", 4200),
    ]
    db.executemany(
        "INSERT INTO vendors (name, cities_covered_json, contact_name, contact_phone, contact_email, standard_rate) VALUES (?, ?, ?, ?, ?, ?)",
        vendors,
    )

    stores = [
        ("1234", "Max - Banjara Hills Mall", "Max", landmark_id, "Hyderabad", "Telangana", "TG", "Road No. 12, Banjara Hills, Hyderabad", "Anil Verma", "mgr.1234@example.com", "+91-90001-10001"),
        ("5678", "Max - Jubilee Road", "Max", landmark_id, "Hyderabad", "Telangana", "TG", "Jubilee Hills Checkpost, Hyderabad", "Deepika Joshi", "mgr.5678@example.com", "+91-90001-10002"),
        ("5690", "Max - GSM Mall Miyapur", "Max", landmark_id, "Hyderabad", "Telangana", "TG", "Miyapur Main Road, Hyderabad", "Kiran Babu", "mgr.5690@example.com", "+91-90001-10003"),
        ("5712", "Max - Warangal Central", "Max", landmark_id, "Warangal", "Telangana", "TG", "Hunter Road, Warangal", "Ramesh Goud", "mgr.5712@example.com", "+91-90001-10004"),
        ("6101", "Lifestyle - Indiranagar", "Lifestyle", landmark_id, "Bengaluru", "Karnataka", "KA", "100 Feet Road, Indiranagar, Bengaluru", "Sneha Kulkarni", "mgr.6101@example.com", "+91-90001-10005"),
        ("6104", "Home Centre - Whitefield", "Home Centre", landmark_id, "Bengaluru", "Karnataka", "KA", "Phoenix Marketcity, Whitefield, Bengaluru", "Vikram Shetty", "mgr.6104@example.com", "+91-90001-10006"),
    ]
    store_ids: list[int] = []
    for s in stores:
        scur = db.execute(
            """
            INSERT INTO stores (store_code, store_name, brand, client_id, city, state, region, address, manager_name, manager_email, manager_phone)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            s,
        )
        store_ids.append(int(scur.lastrowid))

    shipments = [
        ("DTDC-TG-900101", "DTDC", store_ids[0], "2026-11-18", "2026-11-21", "delivered", "Security Desk - Raju", "JTS-2026-00411", "RTR-4G-8821", "8991000900112201", 0, "Standard Footfall kit"),
        ("DTDC-TG-900102", "DTDC", store_ids[1], "2026-11-18", "2026-11-20", "delivered", "Deepika Joshi", "JTS-2026-00412", "RTR-4G-8822", "8991000900112202", 0, "Standard Footfall kit"),
        ("DTDC-TG-900103", "DTDC", store_ids[2], "2026-11-22", None, "in_transit", "", "JTS-2026-00413", "RTR-4G-8823", "8991000900112203", 0, "Out for regional hub"),
        ("BLUEDART-TG-44210", "BlueDart", store_ids[3], "2026-11-24", None, "dispatched", "", "JTS-2026-00414", "RTR-4G-8824", "8991000900112204", 0, "Dispatched from BLR warehouse"),
        ("DTDC-KA-771201", "DTDC", store_ids[4], "2026-11-15", "2026-11-17", "rto_faulty", "Sneha Kulkarni", "JTS-2026-00390", "RTR-4G-8801", "8991000900112190", 0, "Original Jetson power rail DOA"),
        ("DTDC-KA-771299", "DTDC", store_ids[4], "2026-11-19", "2026-11-20", "delivered", "Sneha Kulkarni", "JTS-2026-00419", "RTR-4G-8801", "8991000900112190", 1, "Replacement Jetson unit"),
    ]
    db.executemany(
        """
        INSERT INTO shipments (docket_no, courier_partner, store_id, dispatch_date, delivery_date, courier_status, received_by, edge_serial, router_serial, sim_iccid, is_replacement, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        shipments,
    )

    db.execute(
        """
        INSERT INTO email_templates (
          client_id, template_name, sender_mailbox, subject_pattern,
          to_rules_json, cc_list_json, greeting_text, body_text,
          table_columns_json, current_invoice_remark, attachment_rules_json, is_active
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
        """,
        (
            landmark_id,
            "Landmark Group — Max India (Installation Invoice)",
            "accounts@bipolarfactory.com",
            "Invoice Submission : <{State}>/Bipolar_Factory/Footfall_Counter/<{PO No}>/<{Invoice No}>{Part Suffix}",
            json.dumps(
                {
                    "TG": ["telangana.projects@max-dummy.example"],
                    "KA": ["karnataka.projects@max-dummy.example"],
                    "MH": ["maharashtra.projects@max-dummy.example"],
                    "default": ["projects.owner@max-dummy.example"],
                }
            ),
            json.dumps(
                [
                    "max.billdesk@max-dummy.example",
                    "landmark.projects@landmark-dummy.example",
                    "management@bipolarfactory.com",
                    "accounts@bipolarfactory.com",
                ]
            ),
            "Hi {To first name},",
            "Please find the relevant details and invoice attached and approve them for payment. We kindly request that you do not close the PO.",
            json.dumps(
                [
                    "S.No", "PO#", "Franchise", "Advance Recd", "Store Code", "Live Status",
                    "Region", "Store Name", "City", "No of Stores", "Inv No", "Date",
                    "Inv Value without GST", "GST", "Tot Inv Value", "Less Advance", "Balance Inv Value", "Remarks",
                ]
            ),
            "Submitted for current billing",
            json.dumps(
                {
                    "merged_pdf_pattern": "{Invoice No}-merged.pdf",
                    "merged_pdf_order": ["invoice_pdf", "po_pdf", "signed_report"],
                    "include_welcome_eml": True,
                }
            ),
        ),
    )

    log_activity(
        db,
        actor_user_id=1,
        actor_email="system@bipolarfactory.com",
        actor_role="admin",
        entity_type="system",
        entity_id="seed",
        action="database_seeded",
        new_value="Initialized BPF Dispatch Core + Phase 1 Tracker baseline (FastAPI)",
    )
