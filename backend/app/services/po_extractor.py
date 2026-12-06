import csv
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any
from pypdf import PdfReader

from ..config import settings
from .mistral_ocr_service import extract_po_with_mistral_agent

STATE_REGION_MAP = {
    "telangana": "TG",
    "tg": "TG",
    "ts": "TG",
    "karnataka": "KA",
    "ka": "KA",
    "maharashtra": "MH",
    "mh": "MH",
    "tamil nadu": "TN",
    "tamilnadu": "TN",
    "tn": "TN",
    "andhra pradesh": "AP",
    "ap": "AP",
    "delhi": "DL",
    "dl": "DL",
    "gujarat": "GJ",
    "gj": "GJ",
    "rajasthan": "RJ",
    "rj": "RJ",
    "uttar pradesh": "UP",
    "up": "UP",
    "west bengal": "WB",
    "wb": "WB",
    "kerala": "KL",
    "kl": "KL",
    "haryana": "HR",
    "hr": "HR",
    "madhya pradesh": "MP",
    "mp": "MP",
    "punjab": "PB",
    "pb": "PB",
    "odisha": "OR",
    "bihar": "BR",
}

GSTIN_STATE_MAP = {
    "03": ("Punjab", "PB"),
    "04": ("Chandigarh", "CH"),
    "06": ("Haryana", "HR"),
    "07": ("Delhi", "DL"),
    "08": ("Rajasthan", "RJ"),
    "09": ("Uttar Pradesh", "UP"),
    "10": ("Bihar", "BR"),
    "19": ("West Bengal", "WB"),
    "21": ("Odisha", "OR"),
    "23": ("Madhya Pradesh", "MP"),
    "24": ("Gujarat", "GJ"),
    "27": ("Maharashtra", "MH"),
    "29": ("Karnataka", "KA"),
    "32": ("Kerala", "KL"),
    "33": ("Tamil Nadu", "TN"),
    "36": ("Telangana", "TG"),
    "37": ("Andhra Pradesh", "AP"),
}

CITY_STATE_MAP = {
    "bangalore": ("Karnataka", "KA"),
    "bengaluru": ("Karnataka", "KA"),
    "mysuru": ("Karnataka", "KA"),
    "hyderabad": ("Telangana", "TG"),
    "warangal": ("Telangana", "TG"),
    "mumbai": ("Maharashtra", "MH"),
    "pune": ("Maharashtra", "MH"),
    "nagpur": ("Maharashtra", "MH"),
    "chennai": ("Tamil Nadu", "TN"),
    "coimbatore": ("Tamil Nadu", "TN"),
    "madurai": ("Tamil Nadu", "TN"),
    "new delhi": ("Delhi", "DL"),
    "delhi": ("Delhi", "DL"),
    "gurugram": ("Haryana", "HR"),
    "gurgaon": ("Haryana", "HR"),
    "noida": ("Uttar Pradesh", "UP"),
    "kolkata": ("West Bengal", "WB"),
    "siliguri": ("West Bengal", "WB"),
    "ahmedabad": ("Gujarat", "GJ"),
    "surat": ("Gujarat", "GJ"),
    "jaipur": ("Rajasthan", "RJ"),
    "kochi": ("Kerala", "KL"),
    "vijayawada": ("Andhra Pradesh", "AP"),
}


def infer_state_from_hints(state: str = "", city: str = "", gstin: str = "") -> tuple[str, str]:
    clean_gstin = str(gstin or "").strip().upper()
    if len(clean_gstin) >= 2 and clean_gstin[:2] in GSTIN_STATE_MAP:
        st_name, reg = GSTIN_STATE_MAP[clean_gstin[:2]]
        return (state.strip() or st_name, reg)
    city_key = str(city or "").strip().lower()
    if city_key in CITY_STATE_MAP:
        st_name, reg = CITY_STATE_MAP[city_key]
        return (state.strip() or st_name, reg)
    st_clean = str(state or "").strip()
    reg = STATE_REGION_MAP.get(st_clean.lower()) or (st_clean[:2].upper() if st_clean else "IN")
    return (st_clean, reg)


def infer_region_code(state: str, explicit_region: str = "", *, gstin: str = "", city: str = "") -> str:
    if explicit_region and explicit_region.strip():
        return explicit_region.strip().upper()
    _st, reg = infer_state_from_hints(state=state, city=city, gstin=gstin)
    return reg


def normalize_date_string(raw: Any) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    if re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        return s

    for fmt in ("%Y-%m-%d", "%d-%b-%Y", "%d %b %Y", "%d-%B-%Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass

    m = re.match(r"^(\d{1,2})[\/\-\.](\d{1,2})[\/\-\.](\d{2,4})$", s)
    if m:
        dd, mm, yyyy = m.groups()
        if len(yyyy) == 2:
            yyyy = f"20{yyyy}"
        if int(mm) <= 12 and int(dd) <= 31:
            return f"{yyyy}-{mm.zfill(2)}-{dd.zfill(2)}"

    m2 = re.match(r"^(\d{1,2})[\-\s]([A-Za-z]{3})[\-\s](\d{2})$", s)
    if m2:
        dd, mon, yy = m2.groups()
        try:
            return datetime.strptime(f"{dd}-{mon}-20{yy}", "%d-%b-%Y").strftime("%Y-%m-%d")
        except ValueError:
            pass

    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        return ""


def _parse_number(raw: Any) -> float:
    if isinstance(raw, (int, float)):
        return float(raw)
    text = str(raw or "").strip()
    if not text:
        return 0.0
    text = re.sub(r"(?:INR|Rs\.?|/-)", "", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"[₹,\s]", "", text)
    if not cleaned:
        return 0.0
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def _fallback_parse_pdf(pdf_path: str) -> dict[str, Any]:
    reader = PdfReader(pdf_path)
    text_parts = [(page.extract_text() or "") for page in reader.pages]
    return parse_landmark_po_text("\n".join(text_parts))


def extract_po_from_pdf(
    pdf_path: str,
    *,
    db=None,
    actor: dict[str, Any] | None = None,
    document_name: str = "",
    temp_pdf_token: str = "",
) -> dict[str, Any]:
    ext_script = settings.po_extractor_script
    if ext_script and os.path.exists(ext_script):
        try:
            proc = subprocess.run(
                [sys.executable, ext_script, pdf_path],
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
            )
            parsed = json.loads(proc.stdout)
            return {"extractor": "external_po_extractor_py", **parsed}
        except Exception:
            pass

    return extract_po_with_mistral_agent(
        pdf_path,
        db=db,
        actor=actor,
        document_name=document_name,
        temp_pdf_token=temp_pdf_token,
        infer_region_fn=infer_region_code,
        normalize_date_fn=normalize_date_string,
        fallback_parser_fn=_fallback_parse_pdf,
    )


def _extract_label_smart(lines: list[str], label_regex: str) -> str:
    """Extract a field supporting both standard `Label: Value` and Crystal Reports `<Value><Label>:` layouts."""
    pattern = re.compile(rf"(?:{label_regex})\s*[:\-]", re.IGNORECASE)
    for line in lines:
        m = pattern.search(line)
        if not m:
            continue
        before_raw = line[: m.start()].strip()
        after_raw = line[m.end() :].strip()

        # Crystal Reports value-before-label: `<value><Label>:` at end of line or followed by another `<v2><L2>:`
        if before_raw and ":" not in before_raw:
            if not after_raw or ":" in after_raw:
                return before_raw

        # If another `<Label>:` appeared earlier on the same line, take segment right after last `:` when after_raw is empty
        if ":" in before_raw:
            before_seg = before_raw.rsplit(":", 1)[-1].strip()
            if before_seg and not after_raw:
                return before_seg

        # Standard `Label: Value`
        if after_raw:
            if ":" in after_raw:
                # Trim trailing `<nextLabel>:` pair if present
                before_next_colon = after_raw.split(":", 1)[0].strip()
                # If after_raw had ` | ` separator, respect that too
                if "|" in after_raw:
                    return after_raw.split("|", 1)[0].strip()
                if before_raw == "" and not re.search(r"[A-Za-z]\s*$", before_next_colon):
                    return before_next_colon
            elif "|" in after_raw:
                return after_raw.split("|", 1)[0].strip()
            else:
                return after_raw
    return ""


def parse_landmark_po_text(raw_text: str) -> dict[str, Any]:
    text = str(raw_text or "").replace("\r", "")
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    warnings: list[str] = []

    raw_po_no = (
        _extract_label_smart(lines, r"P\.?\s*O\.?\s*(?:No\.?|Number|#)|Purchase\s*Order\s*(?:No\.?|Number|#)")
        or _extract_label_smart(lines, r"Order\s*(?:No\.?|Number|#)")
    )
    if not raw_po_no:
        po_match = re.search(
            r"(?:P\.?\s*O\.?\s*(?:No\.?|Number|#)|Purchase\s*Order\s*(?:No\.?|Number|#)|Order\s*(?:No\.?|Number|#))\s*[:\-]\s*([A-Z0-9\/\-_]{3,36})",
            text,
            re.IGNORECASE,
        )
        raw_po_no = po_match.group(1) if po_match else ""
    po_no_tok = re.match(r"([A-Z0-9\/\-_]{2,36})", raw_po_no.strip(), re.IGNORECASE)
    po_no = (po_no_tok.group(1) if po_no_tok else raw_po_no).strip().rstrip(".,;")
    if not po_no:
        warnings.append("Could not auto-detect PO Number; please enter manually.")

    raw_po_date = (
        _extract_label_smart(lines, r"P\.?\s*O\.?\s*Date")
        or _extract_label_smart(lines, r"Order\s*Date")
        or _extract_label_smart(lines, r"Printed\s*Date|Dated")
    )
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    po_date = normalize_date_string(raw_po_date)
    if not po_date:
        date_match = re.search(
            r"(?:PO\s*Date|Order\s*Date|Dated)\s*[:\-]\s*(\d{4}-\d{2}-\d{2}|\d{1,2}[\/\-\.]\d{1,2}[\/\-\.]\d{2,4}|\d{1,2}[\-\s][A-Za-z]{3,9}[\-\s]\d{2,4}|[A-Za-z]{3,9}\s+\d{1,2},\s*\d{4})",
            text,
            re.IGNORECASE,
        )
        po_date = (normalize_date_string(date_match.group(1)) if date_match else "") or today

    delivery_date = normalize_date_string(_extract_label_smart(lines, r"Delivery\s*Date"))
    last_amend_date = normalize_date_string(_extract_label_smart(lines, r"Last\s*Amend\s*Date"))
    order_type = _extract_label_smart(lines, r"Order\s*Type") or "STANDARD"
    purchase_group = _extract_label_smart(lines, r"Purchase\s*Group(?:\s+and\s+Dec\.?)?")
    amend_no = _extract_label_smart(lines, r"Amend\s*Order\s*No")
    payment_terms = _extract_label_smart(lines, r"Payment\s*Terms")
    buyer_name = _extract_label_smart(lines, r"Buyer\s*Name")
    subject = _extract_label_smart(lines, r"Subject")
    ticket_no = _extract_label_smart(lines, r"Ticket\s*number(?:\s*number)?(?:\s*\(M\))?")
    indented_by = _extract_label_smart(lines, r"Indented\s*by(?:\s*/\s*Email\s*ID)?(?:\s*\(M\))?")
    budget_classification = _extract_label_smart(lines, r"Budget\s*Classification(?:\s*\(M\))?")
    quote_ref = _extract_label_smart(lines, r"Supplier\s*Quote") or _extract_label_smart(lines, r"Note\s*to\s*Vendors")
    raw_gstin = _extract_label_smart(lines, r"GSTIN")
    gstin_m = re.search(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][0-9A-Z]Z[0-9A-Z])\b", raw_gstin.upper())
    delivery_gstin = gstin_m.group(1) if gstin_m else ""

    client_name = "Landmark Group - India" if re.search(r"LIFESTYLE\s+INTERNATIONAL|LANDMARK\s+GROUP", text, re.IGNORECASE) else ""

    brand = "Max"
    for candidate in ("EasyBuy", "Max Indonesia", "Home Centre", "Style Bazaar", "Sports Station", "Babyshop", "Lifestyle", "Tex Valley", "Max"):
        if re.search(rf"\b{re.escape(candidate)}\b", text, re.IGNORECASE):
            brand = candidate
            break

    adv_match = re.search(r"Advance\s*(?:Terms|Payment)?\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*%", text, re.IGNORECASE)
    advance_pct = float(adv_match.group(1)) if adv_match else 0.0

    line_items: list[dict[str, Any]] = []
    for line in lines:
        im = re.match(
            r"^ITEM\s*[:\-]\s*(.+?)\s*\|\s*Qty\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*\|\s*Rate\s*[:\-]?\s*([\d,]+(?:\.\d+)?)\s*\|\s*(?:Taxable|Value)\s*[:\-]?\s*([\d,]+(?:\.\d+)?)",
            line,
            re.IGNORECASE,
        )
        if im:
            taxable = _parse_number(im.group(4))
            line_items.append(
                {
                    "itemNo": str((len(line_items) + 1) * 10),
                    "hsnCode": "",
                    "itemCode": "",
                    "itemName": im.group(1).strip(),
                    "uom": "EA",
                    "detailedText": "",
                    "qty": _parse_number(im.group(2)),
                    "unitRate": _parse_number(im.group(3)),
                    "taxableValue": taxable,
                    "gstPct": 18,
                    "cgstPct": 0,
                    "sgstPct": 0,
                    "igstPct": 18,
                    "totalGst": round(taxable * 0.18, 2),
                    "totalValue": round(taxable * 1.18, 2),
                }
            )

    # ERP SAP-style item block detection (e.g. EasyBuy / Lifestyle PO 150088)
    erp_item_m = re.search(
        r"\b(\d{1,3})\s+(\d{6,8})\s+(\d{5,10})\s+(.+?)\s+(EA|NOS|PCS|SET|UNIT|MTR|SQFT)\s+([\s\S]+?)\s+([\d,]+\.\d{2})\s+([\d,]+(?:\.\d+)?)\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})",
        text,
        re.IGNORECASE,
    )
    if not line_items and erp_item_m:
        cgst_p, sgst_p, igst_p = _parse_number(erp_item_m.group(10)), _parse_number(erp_item_m.group(11)), _parse_number(erp_item_m.group(12))
        line_items.append(
            {
                "itemNo": erp_item_m.group(1).strip(),
                "hsnCode": erp_item_m.group(2).strip(),
                "itemCode": erp_item_m.group(3).strip(),
                "itemName": re.sub(r"\s+", " ", erp_item_m.group(4)).strip(),
                "uom": erp_item_m.group(5).strip().upper(),
                "detailedText": re.sub(r"\s+", " ", erp_item_m.group(6)).strip(),
                "unitRate": _parse_number(erp_item_m.group(7)),
                "qty": _parse_number(erp_item_m.group(8)),
                "taxableValue": _parse_number(erp_item_m.group(9)),
                "cgstPct": cgst_p,
                "sgstPct": sgst_p,
                "igstPct": igst_p,
                "gstPct": round(cgst_p + sgst_p + igst_p, 2) or 18.0,
                "totalGst": _parse_number(erp_item_m.group(16)),
                "totalValue": _parse_number(erp_item_m.group(17)),
            }
        )

    # Tax breakup summary fallback (e.g. TAX BREAKUP CGST% SGST% IGST% Basic CGST SGST IGST TotalGST Total)
    tb_match = re.search(
        r"TAX\s*BREAKUP\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})",
        text,
        re.IGNORECASE,
    )
    taxable_from_tb = _parse_number(tb_match.group(4)) if tb_match else 0.0
    gst_from_tb = _parse_number(tb_match.group(8)) if tb_match else 0.0
    grand_from_tb = _parse_number(tb_match.group(9)) if tb_match else 0.0

    gt_match = re.search(r"Grand\s*Total\s*\([^)]+\)\s*([\d,]+(?:\.\d{2})?)", text, re.IGNORECASE)
    if gt_match and not grand_from_tb:
        grand_from_tb = _parse_number(gt_match.group(1))

    stores: list[dict[str, Any]] = []
    seen_codes: set[str] = set()

    for line in lines:
        if re.match(r"^(?:s\.?\s*no|sr\.?\s*no|store\s*code|po\s*no|item\s*:)", line, re.IGNORECASE):
            continue

        if "|" in line:
            parts = [p.strip() for p in line.split("|") if p.strip()]
        elif "\t" in line or re.search(r"\s{2,}", line):
            parts = [p.strip() for p in re.split(r"\t|\s{2,}", line) if p.strip()]
        else:
            parts = []

        if len(parts) < 4:
            continue

        offset = 0
        if re.match(r"^\d{1,3}$", parts[0]) and re.match(r"^[A-Z0-9\-]{3,12}$", parts[1], re.IGNORECASE) and len(parts) >= 5:
            offset = 1

        store_code = parts[offset]
        store_name = parts[offset + 1]
        city = parts[offset + 2]
        state = parts[offset + 3]

        if not store_code or not re.search(r"\d", store_code) or len(store_code) > 16:
            continue
        if not store_name or not city or not state:
            continue
        if store_code in seen_codes:
            continue
        seen_codes.add(store_code)

        store_value = _parse_number(parts[offset + 4]) if len(parts) > offset + 4 else 0.0
        advance_allocated = (
            _parse_number(parts[offset + 5])
            if len(parts) > offset + 5
            else round((store_value * advance_pct) / 100.0)
        )

        stores.append(
            {
                "storeCode": store_code,
                "storeName": store_name,
                "brand": brand,
                "city": city,
                "state": state,
                "region": infer_region_code(state, city=city),
                "address": "",
                "gstin": "",
                "managerName": "",
                "managerEmail": "",
                "managerPhone": "",
                "storeValue": store_value,
                "advanceAllocated": advance_allocated,
            }
        )

    # Single Delivery Location ERP block fallback (e.g. "Delivery Location: 8129 - Corporate common services ISD ... BANGALORE - 560037")
    if not stores:
        deliv_section_m = re.search(
            r"Delivery\s*(?:Location|Address)\s*[:\n\s]*([\s\S]{0,500})",
            text,
            re.IGNORECASE,
        )
        deliv_loc_m = None
        if deliv_section_m:
            deliv_loc_m = re.search(
                r"(?:^|\n)\s*(\d{3,8})\s*-\s*([^\n]+)\n([^\n]+(?:\n[^\n]+){0,2})",
                deliv_section_m.group(1),
                re.MULTILINE,
            )
        if not deliv_loc_m:
            deliv_loc_m = re.search(
                r"^\s*(\d{3,8})\s*-\s*([^\n]+)\n([^\n]+(?:\n[^\n]+){0,2})",
                text,
                re.IGNORECASE | re.MULTILINE,
            )
        if deliv_loc_m:
            loc_code = deliv_loc_m.group(1).strip()
            loc_name = deliv_loc_m.group(2).strip()
            addr_block = " ".join(
                ln.strip()
                for ln in deliv_loc_m.group(3).splitlines()
                if ln.strip() and not re.match(r"^(?:Delivery|Location|GSTIN|Contact)\b", ln.strip(), re.IGNORECASE)
            )
            city_pin_m = re.search(r"\b([A-Za-z ]{3,30})\s*-\s*(\d{6})\b", f"{loc_name} {addr_block}")
            detected_city = city_pin_m.group(1).strip().split()[-1].title() if city_pin_m else ""
            st_name, reg_code = infer_state_from_hints(state="", city=detected_city, gstin=delivery_gstin)
            contact_phone = _extract_label_smart(lines, r"Contact\s*(?:Name/)?Number")
            loc_val = sum(l["taxableValue"] for l in line_items) or taxable_from_tb
            stores.append(
                {
                    "storeCode": loc_code,
                    "storeName": loc_name,
                    "brand": brand,
                    "city": detected_city or st_name,
                    "state": st_name,
                    "region": reg_code,
                    "address": addr_block,
                    "gstin": delivery_gstin,
                    "managerName": (indented_by.split("@")[0].replace(".", " ").title() if "@" in indented_by else indented_by) or buyer_name,
                    "managerEmail": indented_by if "@" in indented_by else "",
                    "managerPhone": contact_phone,
                    "storeValue": loc_val,
                    "advanceAllocated": round((loc_val * advance_pct) / 100.0, 2),
                }
            )

    if not stores:
        warnings.append("No store table rows were automatically recognized. You can review or add stores manually.")

    total_from_lines = sum(l["taxableValue"] for l in line_items)
    total_from_stores = sum(s["storeValue"] for s in stores)
    taxable_value = total_from_lines or taxable_from_tb or total_from_stores
    total_gst_value = sum(l.get("totalGst", 0) for l in line_items) or gst_from_tb
    grand_total_value = sum(l.get("totalValue", 0) for l in line_items) or grand_from_tb or (taxable_value + total_gst_value)
    total_value = taxable_value
    advance_amount = sum(s["advanceAllocated"] for s in stores) or round((total_value * advance_pct) / 100.0)

    return {
        "extractor": "builtin_landmark_parser",
        "poNo": po_no,
        "poDate": po_date,
        "poReceivedDate": today,
        "deliveryDate": delivery_date,
        "lastAmendDate": last_amend_date,
        "amendNo": amend_no,
        "orderType": order_type,
        "purchaseGroup": purchase_group,
        "paymentTerms": payment_terms,
        "buyerName": buyer_name,
        "clientName": client_name,
        "brand": brand,
        "subject": subject,
        "ticketNo": ticket_no,
        "indentedBy": indented_by,
        "budgetClassification": budget_classification,
        "quoteRef": quote_ref,
        "deliveryGstin": delivery_gstin,
        "advancePct": advance_pct,
        "advanceAmount": advance_amount,
        "taxableValue": taxable_value,
        "totalGstValue": total_gst_value,
        "grandTotalValue": grand_total_value,
        "totalValue": total_value,
        "lineItems": line_items,
        "stores": stores,
        "warnings": warnings,
        "rawTextPreview": text[:1500],
    }


def parse_csv_rows(csv_text: str) -> dict[str, Any]:
    clean = str(csv_text or "").lstrip("\ufeff")
    if not clean.strip():
        return {"headers": [], "records": []}

    reader = csv.reader(io.StringIO(clean))
    rows = [[cell.strip() for cell in r] for r in reader if any(cell.strip() for cell in r)]
    if len(rows) < 2:
        return {"headers": rows[0] if rows else [], "records": []}

    headers = [re.sub(r"[^a-z0-9]+", "_", h.lower()).strip("_") for h in rows[0]]
    records: list[dict[str, Any]] = []
    for idx, cols in enumerate(rows[1:], start=2):
        obj: dict[str, Any] = {"_rowNumber": idx}
        for i, h in enumerate(headers):
            obj[h] = cols[i] if i < len(cols) else ""
        records.append(obj)
    return {"headers": headers, "records": records}


def build_po_payloads_from_csv(
    csv_text: str, *, migration_mode: bool = False, default_client_id: int | None = None
) -> dict[str, Any]:
    parsed = parse_csv_rows(csv_text)
    headers = parsed["headers"]
    records = parsed["records"]
    if not records:
        return {"pos": [], "errors": ["CSV contains no data rows."], "headers": headers}

    errors: list[str] = []
    grouped: dict[str, dict[str, Any]] = {}
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    for r in records:
        po_no = r.get("po_no") or r.get("po_number") or ""
        store_code = r.get("store_code") or ""
        store_name = r.get("store_name") or ""
        city = r.get("city") or ""
        state = r.get("state") or ""

        if not po_no or not store_code or not store_name or not city or not state:
            errors.append(f"Row {r['_rowNumber']}: po_no, store_code, store_name, city, and state are required.")
            continue

        if po_no not in grouped:
            grouped[po_no] = {
                "poNo": po_no,
                "clientId": default_client_id,
                "clientName": r.get("client_name") or "Landmark Group - India",
                "brand": r.get("brand") or "Max",
                "poDate": normalize_date_string(r.get("po_date")) or today,
                "poReceivedDate": normalize_date_string(r.get("po_received_date") or r.get("stage_1_date")) or today,
                "advancePct": _parse_number(r.get("advance_pct")),
                "sourceType": "csv",
                "stores": [],
                "lineItems": [],
            }

        po_group = grouped[po_no]
        if migration_mode:
            raw_stage = str(r.get("current_stage") or "1").strip()
            try:
                current_stage = min(max(int(float(raw_stage)), 1), 11)
            except ValueError:
                errors.append(f"Row {r['_rowNumber']}: invalid current_stage '{raw_stage}'. Expected integer 1..11.")
                continue
        else:
            current_stage = 1

        stage_dates: dict[int, str] = {}
        for s in range(1, 12):
            val = normalize_date_string(r.get(f"stage_{s}_date"))
            if val:
                stage_dates[s] = val
        if 1 not in stage_dates:
            stage_dates[1] = po_group["poReceivedDate"]

        is_invoiced = bool(
            migration_mode
            and (
                str(r.get("is_invoiced", "")).lower() in {"1", "true", "yes"}
                or current_stage >= 8
            )
        )

        existing_store = next((s for s in po_group["stores"] if s["storeCode"].lower() == store_code.lower()), None)
        parsed_val = _parse_number(r.get("store_value"))
        parsed_adv = _parse_number(r.get("advance_allocated"))
        if existing_store:
            if parsed_val > 0 and existing_store["storeValue"] == 0:
                existing_store["storeValue"] = parsed_val
            if parsed_adv > 0 and existing_store["advanceAllocated"] == 0:
                existing_store["advanceAllocated"] = parsed_adv
            if current_stage > existing_store["currentStage"]:
                existing_store["currentStage"] = current_stage
                existing_store["stageDates"].update(stage_dates)
            existing_store["isInvoiced"] = existing_store["isInvoiced"] or is_invoiced
        else:
            po_group["stores"].append(
                {
                    "storeCode": store_code,
                    "storeName": store_name,
                    "brand": r.get("brand") or po_group["brand"],
                    "city": city,
                    "state": state,
                    "region": infer_region_code(state, r.get("region") or ""),
                    "address": r.get("address") or "",
                    "managerName": r.get("manager_name") or "",
                    "managerEmail": r.get("manager_email") or "",
                    "managerPhone": r.get("manager_phone") or "",
                    "storeValue": parsed_val,
                    "advanceAllocated": parsed_adv,
                    "currentStage": current_stage,
                    "stageDates": stage_dates,
                    "docketNo": r.get("docket_no") or "",
                    "isInvoiced": is_invoiced,
                }
            )

        if r.get("item_name"):
            qty = _parse_number(r.get("qty")) or 1.0
            unit_rate = _parse_number(r.get("unit_rate"))
            po_group["lineItems"].append(
                {
                    "itemName": r["item_name"],
                    "qty": qty,
                    "unitRate": unit_rate,
                    "taxableValue": _parse_number(r.get("taxable_value")) or qty * unit_rate,
                    "gstPct": _parse_number(r.get("gst_pct")) or 18.0,
                }
            )

    pos: list[dict[str, Any]] = []
    for po in grouped.values():
        total_from_stores = sum(s["storeValue"] for s in po["stores"])
        total_from_lines = sum(li["taxableValue"] for li in po["lineItems"])
        total_value = total_from_stores or total_from_lines
        advance_amount = sum(s["advanceAllocated"] for s in po["stores"]) or round((total_value * po["advancePct"]) / 100.0)
        pos.append({**po, "totalValue": total_value, "advanceAmount": advance_amount})

    return {"pos": pos, "errors": errors, "headers": headers}
