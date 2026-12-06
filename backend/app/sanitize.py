from typing import Any

FINANCIAL_KEYS = {
    "total_value",
    "advance_pct",
    "advance_amount",
    "advance_allocated",
    "store_value",
    "unit_rate",
    "taxable_value",
    "discount",
    "gst_amount",
    "total_amount",
    "less_advance",
    "balance_amount",
    "payment_amount",
    "store_allocated_amount",
    "vendor_cost",
    "standard_rate",
    "value_billed",
    "value_remaining",
    "total_gst_value",
    "grand_total_value",
    "total_gst",
    "cgst_val",
    "sgst_val",
    "igst_val",
}


def can_role_see_financials(role: str) -> bool:
    return role in {"admin", "accounts", "management"}


def sanitize_financial_data(payload: Any, role: str) -> Any:
    """Recursively strips financial fields to None for operations and support roles."""
    if can_role_see_financials(role) or payload is None:
        return payload

    if isinstance(payload, list):
        return [sanitize_financial_data(item, role) for item in payload]

    if isinstance(payload, dict):
        out: dict[str, Any] = {}
        for k, v in payload.items():
            if k in FINANCIAL_KEYS:
                out[k] = None
            else:
                out[k] = sanitize_financial_data(v, role)
        return out

    return payload
