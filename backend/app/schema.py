import sqlite3


def initialize_schema(db: sqlite3.Connection) -> None:
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          email TEXT NOT NULL UNIQUE,
          full_name TEXT NOT NULL,
          role TEXT NOT NULL CHECK (role IN ('admin', 'operations', 'support', 'accounts', 'management')),
          is_active INTEGER NOT NULL DEFAULT 1,
          created_at TEXT NOT NULL DEFAULT (datetime('now')),
          updated_at TEXT NOT NULL DEFAULT (datetime('now')),
          deleted_at TEXT
        );

        CREATE TABLE IF NOT EXISTS otp_codes (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          email TEXT NOT NULL,
          code_hash TEXT NOT NULL,
          expires_at TEXT NOT NULL,
          attempts INTEGER NOT NULL DEFAULT 0,
          used_at TEXT,
          created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS sessions (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          token_hash TEXT NOT NULL UNIQUE,
          user_id INTEGER NOT NULL REFERENCES users(id),
          expires_at TEXT NOT NULL,
          created_at TEXT NOT NULL DEFAULT (datetime('now')),
          revoked_at TEXT
        );

        CREATE TABLE IF NOT EXISTS clients (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          name TEXT NOT NULL,
          billing_entity TEXT NOT NULL,
          brands_json TEXT NOT NULL DEFAULT '[]',
          gst_state_rules_json TEXT NOT NULL DEFAULT '{}',
          stage_10_enabled INTEGER NOT NULL DEFAULT 0,
          stage_11_enabled INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL DEFAULT (datetime('now')),
          updated_at TEXT NOT NULL DEFAULT (datetime('now')),
          deleted_at TEXT
        );

        CREATE TABLE IF NOT EXISTS stores (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          store_code TEXT NOT NULL UNIQUE,
          store_name TEXT NOT NULL,
          brand TEXT NOT NULL,
          client_id INTEGER REFERENCES clients(id),
          city TEXT NOT NULL,
          state TEXT NOT NULL,
          region TEXT NOT NULL,
          address TEXT NOT NULL DEFAULT '',
          manager_name TEXT NOT NULL DEFAULT '',
          manager_email TEXT NOT NULL DEFAULT '',
          manager_phone TEXT NOT NULL DEFAULT '',
          gstin TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL DEFAULT (datetime('now')),
          updated_at TEXT NOT NULL DEFAULT (datetime('now')),
          deleted_at TEXT
        );

        CREATE TABLE IF NOT EXISTS shipments (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          docket_no TEXT NOT NULL UNIQUE,
          courier_partner TEXT NOT NULL,
          store_id INTEGER NOT NULL REFERENCES stores(id),
          dispatch_date TEXT NOT NULL,
          delivery_date TEXT,
          courier_status TEXT NOT NULL CHECK (courier_status IN ('dispatched', 'in_transit', 'delivered', 'rto_faulty')),
          received_by TEXT DEFAULT '',
          edge_serial TEXT NOT NULL,
          router_serial TEXT NOT NULL,
          sim_iccid TEXT NOT NULL,
          is_replacement INTEGER NOT NULL DEFAULT 0,
          notes TEXT DEFAULT '',
          created_at TEXT NOT NULL DEFAULT (datetime('now')),
          updated_at TEXT NOT NULL DEFAULT (datetime('now')),
          deleted_at TEXT
        );

        CREATE TABLE IF NOT EXISTS vendors (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          name TEXT NOT NULL,
          cities_covered_json TEXT NOT NULL DEFAULT '[]',
          contact_name TEXT NOT NULL DEFAULT '',
          contact_phone TEXT NOT NULL DEFAULT '',
          contact_email TEXT NOT NULL DEFAULT '',
          standard_rate REAL NOT NULL DEFAULT 0,
          is_active INTEGER NOT NULL DEFAULT 1,
          created_at TEXT NOT NULL DEFAULT (datetime('now')),
          updated_at TEXT NOT NULL DEFAULT (datetime('now')),
          deleted_at TEXT
        );

        CREATE TABLE IF NOT EXISTS pos (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          po_no TEXT NOT NULL UNIQUE,
          client_id INTEGER NOT NULL REFERENCES clients(id),
          brand TEXT NOT NULL,
          po_date TEXT NOT NULL,
          po_received_date TEXT NOT NULL,
          total_value REAL NOT NULL DEFAULT 0,
          advance_pct REAL NOT NULL DEFAULT 0,
          advance_amount REAL NOT NULL DEFAULT 0,
          order_type TEXT DEFAULT 'STANDARD',
          payment_terms TEXT DEFAULT '',
          delivery_date TEXT,
          buyer_name TEXT DEFAULT '',
          amend_no TEXT DEFAULT '',
          last_amend_date TEXT,
          purchase_group TEXT DEFAULT '',
          subject TEXT DEFAULT '',
          ticket_no TEXT DEFAULT '',
          indented_by TEXT DEFAULT '',
          budget_classification TEXT DEFAULT '',
          quote_ref TEXT DEFAULT '',
          delivery_gstin TEXT DEFAULT '',
          taxable_value REAL NOT NULL DEFAULT 0,
          total_gst_value REAL NOT NULL DEFAULT 0,
          grand_total_value REAL NOT NULL DEFAULT 0,
          status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'partially_billed', 'fully_billed', 'closed')),
          source_type TEXT NOT NULL DEFAULT 'manual' CHECK (source_type IN ('pdf', 'csv', 'manual')),
          created_by INTEGER REFERENCES users(id),
          created_at TEXT NOT NULL DEFAULT (datetime('now')),
          updated_at TEXT NOT NULL DEFAULT (datetime('now')),
          deleted_at TEXT
        );

        CREATE TABLE IF NOT EXISTS po_line_items (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          po_id INTEGER NOT NULL REFERENCES pos(id),
          item_no TEXT DEFAULT '',
          hsn_code TEXT DEFAULT '',
          item_code TEXT DEFAULT '',
          item_name TEXT NOT NULL,
          uom TEXT DEFAULT 'EA',
          detailed_text TEXT DEFAULT '',
          qty REAL NOT NULL,
          unit_rate REAL NOT NULL,
          taxable_value REAL NOT NULL,
          gst_pct REAL NOT NULL DEFAULT 18,
          cgst_pct REAL NOT NULL DEFAULT 0,
          sgst_pct REAL NOT NULL DEFAULT 0,
          igst_pct REAL NOT NULL DEFAULT 0,
          total_gst REAL NOT NULL DEFAULT 0,
          total_value REAL NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL DEFAULT (datetime('now')),
          deleted_at TEXT
        );

        CREATE TABLE IF NOT EXISTS po_stores (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          po_id INTEGER NOT NULL REFERENCES pos(id),
          store_id INTEGER NOT NULL REFERENCES stores(id),
          advance_allocated REAL NOT NULL DEFAULT 0,
          store_value REAL NOT NULL DEFAULT 0,
          current_stage INTEGER NOT NULL DEFAULT 1 CHECK (current_stage BETWEEN 1 AND 11),
          stage_1_po_received_date TEXT,
          stage_2_dispatched_date TEXT,
          stage_3_delivered_date TEXT,
          stage_4_assigned_date TEXT,
          stage_5_installed_date TEXT,
          stage_6_report_signed_date TEXT,
          stage_7_live_date TEXT,
          stage_8_invoice_raised_date TEXT,
          stage_9_submitted_date TEXT,
          stage_10_approved_date TEXT,
          stage_11_payment_date TEXT,
          is_on_hold INTEGER NOT NULL DEFAULT 0,
          is_invoiced INTEGER NOT NULL DEFAULT 0,
          admin_override_reason TEXT,
          created_at TEXT NOT NULL DEFAULT (datetime('now')),
          updated_at TEXT NOT NULL DEFAULT (datetime('now')),
          deleted_at TEXT,
          UNIQUE(po_id, store_id)
        );

        CREATE TABLE IF NOT EXISTS shipment_links (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          po_store_id INTEGER NOT NULL REFERENCES po_stores(id),
          shipment_id INTEGER NOT NULL REFERENCES shipments(id),
          link_type TEXT NOT NULL DEFAULT 'primary' CHECK (link_type IN ('primary', 'replacement')),
          linked_by INTEGER REFERENCES users(id),
          linked_at TEXT NOT NULL DEFAULT (datetime('now')),
          notes TEXT DEFAULT '',
          deleted_at TEXT
        );

        CREATE TABLE IF NOT EXISTS installations (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          po_store_id INTEGER NOT NULL UNIQUE REFERENCES po_stores(id),
          installer_type TEXT NOT NULL CHECK (installer_type IN ('third_party_vendor', 'store_manager_assisted', 'bpf_engineer')),
          vendor_id INTEGER REFERENCES vendors(id),
          technician_name TEXT DEFAULT '',
          technician_phone TEXT DEFAULT '',
          bpf_engineer_name TEXT DEFAULT '',
          planned_date TEXT,
          actual_date TEXT,
          vendor_cost REAL NOT NULL DEFAULT 0,
          remarks TEXT DEFAULT '',
          created_at TEXT NOT NULL DEFAULT (datetime('now')),
          updated_at TEXT NOT NULL DEFAULT (datetime('now')),
          deleted_at TEXT
        );

        CREATE TABLE IF NOT EXISTS holds (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          po_store_id INTEGER NOT NULL REFERENCES po_stores(id),
          stage INTEGER NOT NULL,
          reason TEXT NOT NULL,
          owner_side TEXT NOT NULL CHECK (owner_side IN ('BPF', 'client_store', 'vendor', 'courier')),
          start_date TEXT NOT NULL,
          expected_end_date TEXT NOT NULL,
          actual_end_date TEXT,
          notes TEXT DEFAULT '',
          created_by INTEGER REFERENCES users(id),
          created_at TEXT NOT NULL DEFAULT (datetime('now')),
          deleted_at TEXT
        );

        CREATE TABLE IF NOT EXISTS documents (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          po_id INTEGER REFERENCES pos(id),
          po_store_id INTEGER REFERENCES po_stores(id),
          invoice_id INTEGER REFERENCES invoices(id),
          doc_type TEXT NOT NULL CHECK (doc_type IN ('po_pdf', 'install_photo', 'signed_report', 'welcome_eml', 'invoice_pdf', 'merged_pdf')),
          file_name TEXT NOT NULL,
          mime_type TEXT NOT NULL,
          storage_path TEXT NOT NULL,
          gmail_message_link TEXT DEFAULT '',
          uploaded_by INTEGER REFERENCES users(id),
          uploaded_at TEXT NOT NULL DEFAULT (datetime('now')),
          deleted_at TEXT
        );

        CREATE TABLE IF NOT EXISTS invoices (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          zoho_invoice_id TEXT NOT NULL UNIQUE,
          invoice_no TEXT NOT NULL,
          po_id INTEGER REFERENCES pos(id),
          part_no INTEGER,
          invoice_date TEXT NOT NULL,
          taxable_value REAL NOT NULL DEFAULT 0,
          discount REAL NOT NULL DEFAULT 0,
          gst_amount REAL NOT NULL DEFAULT 0,
          total_amount REAL NOT NULL DEFAULT 0,
          less_advance REAL NOT NULL DEFAULT 0,
          balance_amount REAL NOT NULL DEFAULT 0,
          reference_number TEXT DEFAULT '',
          raw_store_codes TEXT DEFAULT '',
          match_status TEXT NOT NULL DEFAULT 'unmatched' CHECK (match_status IN ('matched', 'unmatched', 'conflict')),
          conflict_reason TEXT DEFAULT '',
          submission_date TEXT,
          submission_recipients TEXT DEFAULT '',
          gmail_thread_link TEXT DEFAULT '',
          approved_date TEXT,
          approval_notes TEXT DEFAULT '',
          payment_date TEXT,
          payment_amount REAL,
          payment_ref TEXT DEFAULT '',
          synced_at TEXT NOT NULL DEFAULT (datetime('now')),
          deleted_at TEXT
        );

        CREATE TABLE IF NOT EXISTS invoice_stores (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          invoice_id INTEGER NOT NULL REFERENCES invoices(id),
          po_store_id INTEGER NOT NULL REFERENCES po_stores(id),
          store_allocated_amount REAL NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL DEFAULT (datetime('now')),
          UNIQUE(invoice_id, po_store_id)
        );

        CREATE TABLE IF NOT EXISTS email_templates (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          client_id INTEGER NOT NULL REFERENCES clients(id),
          template_name TEXT NOT NULL,
          sender_mailbox TEXT NOT NULL,
          subject_pattern TEXT NOT NULL,
          to_rules_json TEXT NOT NULL DEFAULT '{}',
          cc_list_json TEXT NOT NULL DEFAULT '[]',
          greeting_text TEXT NOT NULL,
          body_text TEXT NOT NULL,
          table_columns_json TEXT NOT NULL DEFAULT '[]',
          current_invoice_remark TEXT NOT NULL DEFAULT 'Submitted for current billing',
          attachment_rules_json TEXT NOT NULL DEFAULT '{}',
          is_active INTEGER NOT NULL DEFAULT 1,
          created_at TEXT NOT NULL DEFAULT (datetime('now')),
          updated_at TEXT NOT NULL DEFAULT (datetime('now')),
          deleted_at TEXT
        );

        CREATE TABLE IF NOT EXISTS activity_logs (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          actor_user_id INTEGER REFERENCES users(id),
          actor_email TEXT NOT NULL,
          actor_role TEXT NOT NULL,
          entity_type TEXT NOT NULL,
          entity_id TEXT NOT NULL,
          action TEXT NOT NULL,
          field_name TEXT DEFAULT '',
          old_value TEXT DEFAULT '',
          new_value TEXT DEFAULT '',
          metadata_json TEXT NOT NULL DEFAULT '{}',
          created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE INDEX IF NOT EXISTS idx_po_stores_po ON po_stores(po_id);
        CREATE INDEX IF NOT EXISTS idx_po_stores_stage ON po_stores(current_stage);
        CREATE INDEX IF NOT EXISTS idx_shipments_store ON shipments(store_id);
        CREATE INDEX IF NOT EXISTS idx_activity_entity ON activity_logs(entity_type, entity_id);
        CREATE INDEX IF NOT EXISTS idx_otp_email ON otp_codes(email);

        CREATE TABLE IF NOT EXISTS ai_usage_logs (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          provider TEXT NOT NULL DEFAULT 'mistral',
          model TEXT NOT NULL,
          operation TEXT NOT NULL,
          document_name TEXT DEFAULT '',
          temp_pdf_token TEXT DEFAULT '',
          po_id INTEGER REFERENCES pos(id),
          actor_user_id INTEGER REFERENCES users(id),
          actor_email TEXT DEFAULT '',
          pages_processed INTEGER NOT NULL DEFAULT 0,
          prompt_tokens INTEGER NOT NULL DEFAULT 0,
          completion_tokens INTEGER NOT NULL DEFAULT 0,
          total_tokens INTEGER NOT NULL DEFAULT 0,
          doc_size_bytes INTEGER NOT NULL DEFAULT 0,
          estimated_cost_usd REAL NOT NULL DEFAULT 0,
          latency_ms INTEGER NOT NULL DEFAULT 0,
          status TEXT NOT NULL DEFAULT 'success',
          warnings_count INTEGER NOT NULL DEFAULT 0,
          extracted_fields_json TEXT DEFAULT '{}',
          error_message TEXT DEFAULT '',
          created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE INDEX IF NOT EXISTS idx_ai_usage_created ON ai_usage_logs(created_at);
        CREATE INDEX IF NOT EXISTS idx_ai_usage_model ON ai_usage_logs(model);
        """
    )
    _apply_column_migrations(db)


def _apply_column_migrations(db: sqlite3.Connection) -> None:
    """Safely add newly introduced columns onto existing persistent SQLite databases."""
    migrations = [
        ("otp_codes", "attempts", "ALTER TABLE otp_codes ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0"),
        ("invoices", "approved_date", "ALTER TABLE invoices ADD COLUMN approved_date TEXT"),
        ("invoices", "approval_notes", "ALTER TABLE invoices ADD COLUMN approval_notes TEXT DEFAULT ''"),
        ("stores", "gstin", "ALTER TABLE stores ADD COLUMN gstin TEXT NOT NULL DEFAULT ''"),
        ("pos", "order_type", "ALTER TABLE pos ADD COLUMN order_type TEXT DEFAULT 'STANDARD'"),
        ("pos", "payment_terms", "ALTER TABLE pos ADD COLUMN payment_terms TEXT DEFAULT ''"),
        ("pos", "delivery_date", "ALTER TABLE pos ADD COLUMN delivery_date TEXT"),
        ("pos", "buyer_name", "ALTER TABLE pos ADD COLUMN buyer_name TEXT DEFAULT ''"),
        ("pos", "amend_no", "ALTER TABLE pos ADD COLUMN amend_no TEXT DEFAULT ''"),
        ("pos", "last_amend_date", "ALTER TABLE pos ADD COLUMN last_amend_date TEXT"),
        ("pos", "purchase_group", "ALTER TABLE pos ADD COLUMN purchase_group TEXT DEFAULT ''"),
        ("pos", "subject", "ALTER TABLE pos ADD COLUMN subject TEXT DEFAULT ''"),
        ("pos", "ticket_no", "ALTER TABLE pos ADD COLUMN ticket_no TEXT DEFAULT ''"),
        ("pos", "indented_by", "ALTER TABLE pos ADD COLUMN indented_by TEXT DEFAULT ''"),
        ("pos", "budget_classification", "ALTER TABLE pos ADD COLUMN budget_classification TEXT DEFAULT ''"),
        ("pos", "quote_ref", "ALTER TABLE pos ADD COLUMN quote_ref TEXT DEFAULT ''"),
        ("pos", "delivery_gstin", "ALTER TABLE pos ADD COLUMN delivery_gstin TEXT DEFAULT ''"),
        ("pos", "taxable_value", "ALTER TABLE pos ADD COLUMN taxable_value REAL NOT NULL DEFAULT 0"),
        ("pos", "total_gst_value", "ALTER TABLE pos ADD COLUMN total_gst_value REAL NOT NULL DEFAULT 0"),
        ("pos", "grand_total_value", "ALTER TABLE pos ADD COLUMN grand_total_value REAL NOT NULL DEFAULT 0"),
        ("po_line_items", "item_no", "ALTER TABLE po_line_items ADD COLUMN item_no TEXT DEFAULT ''"),
        ("po_line_items", "hsn_code", "ALTER TABLE po_line_items ADD COLUMN hsn_code TEXT DEFAULT ''"),
        ("po_line_items", "item_code", "ALTER TABLE po_line_items ADD COLUMN item_code TEXT DEFAULT ''"),
        ("po_line_items", "uom", "ALTER TABLE po_line_items ADD COLUMN uom TEXT DEFAULT 'EA'"),
        ("po_line_items", "detailed_text", "ALTER TABLE po_line_items ADD COLUMN detailed_text TEXT DEFAULT ''"),
        ("po_line_items", "cgst_pct", "ALTER TABLE po_line_items ADD COLUMN cgst_pct REAL NOT NULL DEFAULT 0"),
        ("po_line_items", "sgst_pct", "ALTER TABLE po_line_items ADD COLUMN sgst_pct REAL NOT NULL DEFAULT 0"),
        ("po_line_items", "igst_pct", "ALTER TABLE po_line_items ADD COLUMN igst_pct REAL NOT NULL DEFAULT 0"),
        ("po_line_items", "total_gst", "ALTER TABLE po_line_items ADD COLUMN total_gst REAL NOT NULL DEFAULT 0"),
        ("po_line_items", "total_value", "ALTER TABLE po_line_items ADD COLUMN total_value REAL NOT NULL DEFAULT 0"),
        ("ai_usage_logs", "extracted_fields_json", "ALTER TABLE ai_usage_logs ADD COLUMN extracted_fields_json TEXT DEFAULT '{}'"),
    ]
    for table, col, ddl in migrations:
        cols = {r["name"] for r in db.execute(f"PRAGMA table_info({table})").fetchall()}
        if col not in cols:
            db.execute(ddl)
