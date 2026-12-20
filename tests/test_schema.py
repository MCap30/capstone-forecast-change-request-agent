from datetime import date

import pytest
from pydantic import ValidationError

from fcr_agent.schema import CORE_FIELDS, FIELD_LABELS, TYPE_FIELDS, RequestDraft, RequestType

COMPLETE_PROMO = dict(
    requester_name="Juan",
    requester_team="sales",
    request_type="promo",
    product="GM Cheerios 18 oz",
    customer="Chain A",
    period_start=date(2027, 2, 1),
    period_end=date(2027, 2, 14),
    impact_direction="increase",
    impact_value=25,
    impact_unit="percent",
    reason="Competitor out of stock",
    confidence="medium",
    promo_mechanic="tpr_only",
    discount_pct=20,
    store_count=40,
)


def test_empty_draft_needs_all_core_fields():
    assert RequestDraft().missing_fields() == CORE_FIELDS


def test_type_specific_fields_added_once_type_known():
    d = RequestDraft(request_type="price_change")
    missing = d.missing_fields()
    assert "old_price" in missing and "new_price" in missing
    assert "promo_mechanic" not in missing


def test_complete_promo_is_complete():
    assert RequestDraft(**COMPLETE_PROMO).is_complete()


def test_one_off_order_has_no_extra_fields():
    data = {k: v for k, v in COMPLETE_PROMO.items() if k not in TYPE_FIELDS[RequestType.promo]}
    data["request_type"] = "one_off_order"
    assert RequestDraft(**data).is_complete()


def test_empty_cannibalisation_list_counts_as_answered():
    d = RequestDraft(request_type="new_product", initial_fill_units=500, cannibalised_products=[])
    assert "cannibalised_products" not in d.missing_fields()


def test_merge_keeps_existing_values():
    d = RequestDraft(product="GM Cheerios", customer="Chain A")
    d2 = d.merge({"customer": None, "period_start": date(2027, 2, 1)})
    assert d2.customer == "Chain A"
    assert d2.period_start == date(2027, 2, 1)


def test_merge_overwrites_with_new_value():
    d = RequestDraft(impact_value=40)
    assert d.merge({"impact_value": 25}).impact_value == 25


def test_end_before_start_rejected():
    with pytest.raises(ValidationError):
        RequestDraft(period_start=date(2027, 2, 14), period_end=date(2027, 2, 1))


def test_merge_that_creates_bad_dates_is_rejected():
    d = RequestDraft(period_start=date(2027, 2, 14))
    with pytest.raises(ValidationError):
        d.merge({"period_end": date(2027, 2, 1)})


@pytest.mark.parametrize("field,value", [("discount_pct", 150), ("impact_value", 0), ("store_count", -3)])
def test_out_of_range_values_rejected(field, value):
    with pytest.raises(ValidationError):
        RequestDraft(**{field: value})


def test_same_old_and_new_price_rejected():
    with pytest.raises(ValidationError):
        RequestDraft(old_price=100, new_price=100)


def test_blank_strings_become_missing():
    d = RequestDraft(requester_name="   ", reason="")
    assert "requester_name" in d.missing_fields() and "reason" in d.missing_fields()


def test_unknown_enum_value_rejected():
    with pytest.raises(ValidationError):
        RequestDraft(request_type="bundle_deal")


def test_every_field_has_a_label():
    all_fields = set(CORE_FIELDS) | {f for fs in TYPE_FIELDS.values() for f in fs}
    assert all_fields <= set(FIELD_LABELS)
