"""The forecast change request template.

RequestDraft is filled step by step during the conversation, so every field is optional.
Completeness is decided in code (missing_fields), never by the LLM.
"""
from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class RequestType(str, Enum):
    promo = "promo"
    price_change = "price_change"
    listing_change = "listing_change"  # retailer starts or stops selling the product
    new_product = "new_product"
    discontinuation = "discontinuation"
    one_off_order = "one_off_order"


class Team(str, Enum):
    sales = "sales"
    marketing = "marketing"
    key_accounts = "key_accounts"


class Direction(str, Enum):
    increase = "increase"
    decrease = "decrease"


class ImpactUnit(str, Enum):
    percent = "percent"
    cases = "cases"


class Confidence(str, Enum):
    high = "high"
    medium = "medium"
    low = "low"


class PromoMechanic(str, Enum):
    tpr_only = "tpr_only"  # price cut only
    display = "display"  # in-store display
    feature = "feature"  # advertised in circular / flyer
    feature_display = "feature_display"  # advertised and on display
    other = "other"  # e.g. bundle, buy-one-take-one: no comparable history


# ---------------------------------------------------------------------------
# Which fields each request type needs
# ---------------------------------------------------------------------------
CORE_FIELDS = [
    "requester_name",
    "requester_team",
    "request_type",
    "product",
    "customer",
    "period_start",
    "period_end",
    "impact_direction",
    "impact_value",
    "impact_unit",
    "reason",
    "confidence",
]

TYPE_FIELDS: dict[RequestType, list[str]] = {
    RequestType.promo: ["promo_mechanic", "discount_pct", "store_count"],
    RequestType.price_change: ["old_price", "new_price"],
    RequestType.listing_change: ["store_count", "ramp_up_weeks"],
    RequestType.new_product: ["initial_fill_units", "cannibalised_products"],
    RequestType.discontinuation: ["last_order_date", "remaining_stock_plan"],
    RequestType.one_off_order: [],
}

# Plain-language labels the agent uses when asking for missing information
FIELD_LABELS: dict[str, str] = {
    "requester_name": "your name",
    "requester_team": "your team (sales, marketing or key accounts)",
    "request_type": "the type of change (promo, price change, listing gain/loss, new product, discontinuation or one-off order)",
    "product": "the product (name and pack size)",
    "customer": "the customer or channel (e.g. which chain)",
    "period_start": "the start date",
    "period_end": "the end date",
    "impact_direction": "whether demand goes up or down",
    "impact_value": "how much demand changes",
    "impact_unit": "whether the change is in % or in cases",
    "reason": "the reason or evidence for the change",
    "confidence": "how confident you are (high, medium or low)",
    "promo_mechanic": "the promo mechanic (price cut only, display, feature/ad, or feature + display)",
    "discount_pct": "the discount depth in %",
    "store_count": "how many stores are involved",
    "old_price": "the current price",
    "new_price": "the new price",
    "ramp_up_weeks": "how many weeks until full distribution",
    "initial_fill_units": "the initial stock fill quantity",
    "cannibalised_products": "which existing products may lose sales (or 'none')",
    "last_order_date": "the last order date",
    "remaining_stock_plan": "the plan for remaining stock",
}


class RequestDraft(BaseModel):
    """A forecast change request being prepared. All fields optional until submission."""

    model_config = ConfigDict(use_enum_values=False, validate_assignment=True)

    # --- core: who -----------------------------------------------------------
    requester_name: Optional[str] = Field(None, description="Name of the person making the request")
    requester_team: Optional[Team] = Field(None, description="Requester's team")

    # --- core: what ----------------------------------------------------------
    request_type: Optional[RequestType] = Field(None, description="Type of forecast change")
    product: Optional[str] = Field(None, description="Product as the requester described it")
    product_upc: Optional[int] = Field(None, description="Product code resolved by lookup_product; never guessed")
    customer: Optional[str] = Field(None, description="Customer or channel as the requester described it")
    customer_id: Optional[str] = Field(None, description="Customer ID resolved by lookup_customer; never guessed")

    # --- core: when ----------------------------------------------------------
    period_start: Optional[date] = Field(None, description="First day of the change (launch or effective date for those types)")
    period_end: Optional[date] = Field(None, description="Last day of the change")

    # --- core: how much ------------------------------------------------------
    impact_direction: Optional[Direction] = None
    impact_value: Optional[float] = Field(None, gt=0, description="Size of the change, positive number")
    impact_unit: Optional[ImpactUnit] = None

    # --- core: why and how sure ----------------------------------------------
    reason: Optional[str] = Field(None, description="Reason or evidence given by the requester")
    confidence: Optional[Confidence] = None

    # --- promo ----------------------------------------------------------------
    promo_mechanic: Optional[PromoMechanic] = None
    discount_pct: Optional[float] = Field(None, ge=0, le=100, description="Price cut in percent")
    store_count: Optional[int] = Field(None, gt=0)

    # --- price change -----------------------------------------------------------
    old_price: Optional[float] = Field(None, gt=0)
    new_price: Optional[float] = Field(None, gt=0)

    # --- listing change ---------------------------------------------------------
    ramp_up_weeks: Optional[int] = Field(None, ge=0)

    # --- new product ------------------------------------------------------------
    initial_fill_units: Optional[int] = Field(None, gt=0)
    cannibalised_products: Optional[list[str]] = Field(
        None, description="Existing products that may lose sales; empty list means none"
    )

    # --- discontinuation --------------------------------------------------------
    last_order_date: Optional[date] = None
    remaining_stock_plan: Optional[str] = None

    # ------------------------------------------------------------------------
    @field_validator("requester_name", "product", "customer", "reason", "remaining_stock_plan")
    @classmethod
    def _strip_blank(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        v = v.strip()
        return v or None

    @model_validator(mode="after")
    def _check_consistency(self) -> "RequestDraft":
        if self.period_start and self.period_end and self.period_end < self.period_start:
            raise ValueError("period_end is before period_start")
        if self.old_price and self.new_price and self.old_price == self.new_price:
            raise ValueError("new_price is the same as old_price")
        return self

    # ------------------------------------------------------------------------
    def required_fields(self) -> list[str]:
        """Core fields, plus the type-specific fields once the type is known."""
        if self.request_type is None:
            return list(CORE_FIELDS)
        return CORE_FIELDS + TYPE_FIELDS[RequestType(self.request_type)]

    def missing_fields(self) -> list[str]:
        missing = []
        for name in self.required_fields():
            value = getattr(self, name)
            # an empty list for cannibalised_products is a valid answer ("none")
            if value is None:
                missing.append(name)
        return missing

    def missing_labels(self) -> list[str]:
        return [FIELD_LABELS[f] for f in self.missing_fields()]

    def is_complete(self) -> bool:
        return not self.missing_fields()

    def merge(self, update: "RequestDraft | dict") -> "RequestDraft":
        """Apply newly extracted values without erasing what is already known.

        None values in the update are ignored, so a turn that does not mention a
        field never clears it. Returns a new, re-validated draft.
        """
        data = update.model_dump(exclude_none=True) if isinstance(update, RequestDraft) else {
            k: v for k, v in update.items() if v is not None
        }
        merged = self.model_dump()
        merged.update(data)
        return RequestDraft.model_validate(merged)
