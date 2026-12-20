from datetime import date, timedelta

import pytest

from fcr_agent.schema import RequestDraft
from fcr_agent.tools.submission import get_request, list_requests, submit_request

TODAY = date(2027, 1, 4)

VALID = dict(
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
EVIDENCE = {"median_uplift_pct": 17, "typical_range_pct": [-25, 48], "comparable_weeks": 56}


@pytest.fixture
def db(tmp_path):
    return tmp_path / "requests.duckdb"


def test_submits_valid_confirmed_request(db):
    r = submit_request(RequestDraft(**VALID), confirmed_by_user=True, evidence=EVIDENCE, db_path=db, today=TODAY)
    assert r["submitted"] and r["request_id"] == "FCR-0001"
    saved = get_request("FCR-0001", db_path=db)
    assert saved["request"]["customer_id"] == "C001"
    assert saved["evidence"]["median_uplift_pct"] == 17


def test_ids_increment(db):
    submit_request(VALID, confirmed_by_user=True, db_path=db, today=TODAY)
    r2 = submit_request(VALID, confirmed_by_user=True, db_path=db, today=TODAY)
    assert r2["request_id"] == "FCR-0002"
    assert [x["request_id"] for x in list_requests(db_path=db)] == ["FCR-0001", "FCR-0002"]


def test_refuses_without_user_confirmation(db):
    r = submit_request(VALID, confirmed_by_user=False, db_path=db, today=TODAY)
    assert not r["submitted"] and r["reason"] == "not_confirmed"
    assert list_requests(db_path=db) == []


def test_refuses_incomplete_request(db):
    incomplete = {k: v for k, v in VALID.items() if k != "customer"}
    r = submit_request(incomplete, confirmed_by_user=True, db_path=db, today=TODAY)
    assert not r["submitted"] and r["reason"] == "invalid"
    assert "customer" in r["missing_fields"]
    assert list_requests(db_path=db) == []


def test_refuses_request_inside_frozen_period(db):
    bad = {**VALID, "period_start": TODAY + timedelta(days=5), "period_end": TODAY + timedelta(days=10)}
    r = submit_request(bad, confirmed_by_user=True, db_path=db, today=TODAY)
    assert not r["submitted"]
    assert r["errors"][0]["code"] == "inside_frozen_period"


def test_warnings_are_saved_with_request(db):
    r = submit_request({**VALID, "promo_mechanic": "other"}, confirmed_by_user=True, db_path=db, today=TODAY)
    assert r["submitted"]
    saved = get_request(r["request_id"], db_path=db)
    assert saved["warnings"][0]["code"] == "no_comparable_history"


def test_unknown_request_id_returns_none(db):
    assert get_request("FCR-9999", db_path=db) is None
