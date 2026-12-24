"""Friendly labels and values for showing a request to people (summary, UI, planner note)."""
from __future__ import annotations

from datetime import date
from typing import Any

FIELD_TITLES = {
    "requester_name": "Requester",
    "requester_team": "Team",
    "request_type": "Request type",
    "product": "Product",
    "customer": "Customer",
    "period_start": "Start",
    "period_end": "End",
    "impact_direction": "Direction",
    "impact_value": "Change",
    "impact_unit": "Unit",
    "reason": "Reason",
    "confidence": "Confidence",
    "promo_mechanic": "Promo mechanic",
    "discount_pct": "Discount",
    "store_count": "Stores",
    "old_price": "Current price",
    "new_price": "New price",
    "ramp_up_weeks": "Ramp-up",
    "initial_fill_units": "Initial stock fill",
    "cannibalised_products": "May take sales from",
    "last_order_date": "Last order date",
    "remaining_stock_plan": "Remaining stock plan",
}

VALUE_NAMES = {
    "promo": "Promotion",
    "price_change": "Price change",
    "listing_change": "Listing gain/loss",
    "new_product": "New product launch",
    "discontinuation": "Discontinuation",
    "one_off_order": "One-off order",
    "sales": "Sales",
    "marketing": "Marketing",
    "key_accounts": "Key accounts",
    "increase": "Increase",
    "decrease": "Decrease",
    "high": "High",
    "medium": "Medium",
    "low": "Low",
    "tpr_only": "Price cut only",
    "display": "In-store display",
    "feature": "Feature (ad)",
    "feature_display": "Feature + display",
    "other": "Other (no comparable history)",
}


def _num(x: float) -> str:
    return f"{x:g}"


def format_value(field: str, value: Any, draft: dict | None = None) -> str:
    draft = draft or {}
    if value is None:
        return "—"
    if hasattr(value, "value"):  # enum
        value = value.value
    if isinstance(value, list):
        return ", ".join(value) or "None"
    if isinstance(value, date) or (isinstance(value, str) and len(value) == 10 and value[4] == "-"):
        d = value if isinstance(value, date) else date.fromisoformat(value)
        return f"{d.day} {d:%b %Y}"
    if field == "impact_value":
        unit = getattr(draft.get("impact_unit"), "value", draft.get("impact_unit"))
        direction = getattr(draft.get("impact_direction"), "value", draft.get("impact_direction"))
        sign = "-" if direction == "decrease" else "+"
        return f"{sign}{_num(value)}%" if unit == "percent" else f"{sign}{_num(value)} cases"
    if field == "discount_pct":
        return f"{_num(value)}%"
    if field == "ramp_up_weeks":
        return f"{value} weeks"
    if isinstance(value, float):
        return _num(value)
    return VALUE_NAMES.get(str(value), str(value))


def summary_rows(draft: dict, required: list[str], labels: dict | None = None) -> list[tuple[str, str]]:
    """(title, value) pairs for the required fields. Direction and unit are folded into 'Change'."""
    labels = labels or {}
    rows = []
    for f in required:
        if f in ("impact_direction", "impact_unit"):
            continue
        value = labels.get(f) or draft.get(f)
        rows.append((FIELD_TITLES.get(f, f), format_value(f, value, draft)))
    return rows
