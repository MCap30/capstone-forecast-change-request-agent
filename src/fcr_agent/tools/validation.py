"""validate_request: business-rule checks on a RequestDraft before submission.

Errors block submission. Warnings are shown to the requester but do not block.
All checks are deterministic code, so results are repeatable and testable.
"""
from __future__ import annotations

from datetime import date, timedelta

from pydantic import ValidationError

from fcr_agent.schema import Direction, PromoMechanic, RequestDraft, RequestType

FROZEN_DAYS = 14  # near-term plan is locked; changes inside this window go to the planner directly
HORIZON_DAYS = 365  # requests beyond this are too far ahead for the demand plan
MAX_PROMO_DAYS = 56  # promos longer than 8 weeks are unusual; flagged, not blocked


def _issue(code: str, message: str, field: str | None = None) -> dict:
    return {"code": code, "field": field, "message": message}


def validate_request(draft: RequestDraft | dict, today: date | None = None) -> dict:
    """Check a request against the template and planning rules.

    Returns {"valid", "errors", "warnings", "missing_fields"}; valid is True only
    when there are no errors and no missing fields.
    """
    today = today or date.today()
    errors: list[dict] = []
    warnings: list[dict] = []

    if isinstance(draft, dict):
        try:
            draft = RequestDraft.model_validate(draft)
        except ValidationError as exc:
            for e in exc.errors():
                field = ".".join(str(p) for p in e["loc"]) or None
                errors.append(_issue("invalid_value", e["msg"], field))
            return {"valid": False, "errors": errors, "warnings": [], "missing_fields": []}

    missing = draft.missing_fields()
    rtype = RequestType(draft.request_type) if draft.request_type else None

    # --- entities must be confirmed by the lookup tools, never guessed ----------
    if draft.product and draft.product_upc is None:
        errors.append(_issue("product_not_confirmed", "Product has not been confirmed with lookup_product.", "product"))
    if draft.customer and draft.customer_id is None:
        errors.append(_issue("customer_not_confirmed", "Customer has not been confirmed with lookup_customer.", "customer"))

    # --- timing ------------------------------------------------------------------
    if draft.period_start:
        if draft.period_start < today:
            errors.append(_issue("start_in_past", "The start date is in the past; requests must be for a future period.", "period_start"))
        elif draft.period_start < today + timedelta(days=FROZEN_DAYS):
            errors.append(_issue(
                "inside_frozen_period",
                f"The start date is within the {FROZEN_DAYS}-day frozen period. Contact the demand planner directly for urgent changes.",
                "period_start",
            ))
        elif draft.period_start > today + timedelta(days=HORIZON_DAYS):
            errors.append(_issue("beyond_horizon", "The start date is more than 12 months ahead, beyond the planning horizon.", "period_start"))

    if (
        rtype == RequestType.promo
        and draft.period_start
        and draft.period_end
        and (draft.period_end - draft.period_start).days > MAX_PROMO_DAYS
    ):
        warnings.append(_issue("long_promo", "This promo runs longer than 8 weeks. Please confirm the dates.", "period_end"))

    # --- direction sense checks (warnings) --------------------------------------
    direction = Direction(draft.impact_direction) if draft.impact_direction else None
    if rtype == RequestType.promo and direction == Direction.decrease:
        warnings.append(_issue("promo_decrease", "Promotions usually increase demand, but a decrease was entered.", "impact_direction"))
    if rtype == RequestType.discontinuation and direction == Direction.increase:
        warnings.append(_issue("discontinuation_increase", "A discontinuation usually decreases demand, but an increase was entered.", "impact_direction"))
    if rtype == RequestType.price_change and draft.old_price and draft.new_price and direction:
        price_up = draft.new_price > draft.old_price
        if price_up and direction == Direction.increase:
            warnings.append(_issue("price_up_demand_up", "A price increase usually reduces demand, but an increase was entered.", "impact_direction"))
        if not price_up and direction == Direction.decrease:
            warnings.append(_issue("price_down_demand_down", "A price decrease usually raises demand, but a decrease was entered.", "impact_direction"))

    # --- type-specific consistency ----------------------------------------------
    if rtype == RequestType.promo and draft.promo_mechanic == PromoMechanic.other:
        warnings.append(_issue("no_comparable_history", "There is no promo history for this mechanic, so the claim cannot be checked against past results.", "promo_mechanic"))
    if rtype == RequestType.discontinuation and draft.last_order_date and draft.period_start and draft.last_order_date > draft.period_start:
        errors.append(_issue("last_order_after_start", "The last order date is after the discontinuation start date.", "last_order_date"))

    return {
        "valid": not errors and not missing,
        "errors": errors,
        "warnings": warnings,
        "missing_fields": missing,
    }
