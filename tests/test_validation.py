from datetime import date, timedelta

from fcr_agent.schema import RequestDraft
from fcr_agent.tools.validation import validate_request

TODAY = date(2027, 1, 4)

BASE = dict(
    requester_name="Juan",
    requester_team="sales",
    request_type="promo",
    product="GM Cheerios 18 oz",
    product_upc=1600027528,
    customer="Chain A",
    customer_id="C001",
    period_start=TODAY + timedelta(days=28),
    period_end=TODAY + timedelta(days=41),
    impact_direction="increase",
    impact_value=25,
    impact_unit="percent",
    reason="Competitor out of stock",
    confidence="medium",
    promo_mechanic="tpr_only",
    discount_pct=20,
    store_count=40,
)


def codes(result, kind="errors"):
    return {i["code"] for i in result[kind]}


def check(**overrides):
    return validate_request(RequestDraft(**{**BASE, **overrides}), today=TODAY)


def test_complete_valid_request():
    r = check()
    assert r["valid"] and not r["errors"] and not r["warnings"] and not r["missing_fields"]


def test_missing_fields_make_it_invalid():
    r = validate_request(RequestDraft(product="Cheerios", product_upc=1), today=TODAY)
    assert not r["valid"] and "customer" in r["missing_fields"]


def test_unconfirmed_product_and_customer_are_errors():
    r = check(product_upc=None, customer_id=None)
    assert {"product_not_confirmed", "customer_not_confirmed"} <= codes(r)
    assert not r["valid"]


def test_start_in_past():
    r = check(period_start=TODAY - timedelta(days=3), period_end=TODAY + timedelta(days=5))
    assert "start_in_past" in codes(r)


def test_inside_frozen_period():
    r = check(period_start=TODAY + timedelta(days=7), period_end=TODAY + timedelta(days=20))
    assert "inside_frozen_period" in codes(r)


def test_frozen_boundary_is_allowed():
    r = check(period_start=TODAY + timedelta(days=14), period_end=TODAY + timedelta(days=20))
    assert "inside_frozen_period" not in codes(r)


def test_beyond_horizon():
    r = check(period_start=TODAY + timedelta(days=400), period_end=TODAY + timedelta(days=410))
    assert "beyond_horizon" in codes(r)


def test_long_promo_is_warning_not_error():
    r = check(period_end=BASE["period_start"] + timedelta(days=70))
    assert "long_promo" in codes(r, "warnings") and r["valid"]


def test_promo_with_decrease_warns():
    assert "promo_decrease" in codes(check(impact_direction="decrease"), "warnings")


def test_price_increase_with_demand_increase_warns():
    r = check(request_type="price_change", old_price=100, new_price=110, promo_mechanic=None, discount_pct=None, store_count=None)
    assert "price_up_demand_up" in codes(r, "warnings")


def test_promo_mechanic_without_history_warns():
    assert "no_comparable_history" in codes(check(promo_mechanic="other"), "warnings")


def test_discontinuation_last_order_after_start_is_error():
    r = check(
        request_type="discontinuation",
        impact_direction="decrease",
        last_order_date=BASE["period_start"] + timedelta(days=3),
        remaining_stock_plan="Sell through",
    )
    assert "last_order_after_start" in codes(r)


def test_dict_input_with_bad_value_returns_errors_not_exception():
    r = validate_request({"discount_pct": 150}, today=TODAY)
    assert not r["valid"] and r["errors"][0]["code"] == "invalid_value"
