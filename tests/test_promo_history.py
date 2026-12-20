"""Unit tests on a tiny hand-made table, so they run without the dunnhumby data."""
import pandas as pd
import pytest

from fcr_agent.tools.promo_history import (
    discount_band,
    get_promo_history,
    lookup_product,
)

HISTORY = pd.DataFrame(
    [
        # level, upc, category, mechanic, band, store_weeks, weeks, med, p25, p75, disc
        ["product", 111, "COLD CEREAL", "tpr_only", "15-25%", 300, 20, 0.30, 0.10, 0.55, 0.20],
        ["product", 222, "COLD CEREAL", "tpr_only", "15-25%", 40, 3, 0.90, 0.50, 1.20, 0.20],
        ["category", None, "COLD CEREAL", "tpr_only", "15-25%", 900, 60, 0.28, 0.08, 0.50, 0.20],
        ["category", None, "COLD CEREAL", "feature_display", "25-35%", 500, 30, 3.40, 2.00, 5.00, 0.30],
    ],
    columns=[
        "level", "upc", "category", "mechanic", "discount_band", "n_store_weeks",
        "n_weeks", "median_uplift", "p25_uplift", "p75_uplift", "median_discount",
    ],
)

PRODUCTS = pd.DataFrame(
    {
        "upc": [111, 222],
        "description": ["GM CHEERIOS", "KELLOGGS FROSTED FLAKES"],
        "manufacturer": ["GENERAL MI", "KELLOGG"],
        "category": ["COLD CEREAL", "COLD CEREAL"],
        "product_size": ["12 OZ", "15 OZ"],
    }
)


@pytest.mark.parametrize("pct,band", [(0, "0-5%"), (5, "0-5%"), (20, "15-25%"), (30, "25-35%"), (50, "35%+")])
def test_discount_band(pct, band):
    assert discount_band(pct) == band


def test_discount_band_rejects_out_of_range():
    with pytest.raises(ValueError):
        discount_band(150)


def test_product_level_when_enough_history():
    r = get_promo_history("tpr_only", 20, upc=111, history=HISTORY)
    assert r["found"] and r["level"] == "product"
    assert r["median_uplift_pct"] == 30
    assert r["typical_range_pct"] == [10, 55]


def test_falls_back_to_category_when_product_history_thin():
    r = get_promo_history("tpr_only", 20, upc=222, history=HISTORY)
    assert r["found"] and r["level"] == "category"
    assert r["median_uplift_pct"] == 28


def test_category_only_request():
    r = get_promo_history("feature_display", 30, category="COLD CEREAL", history=HISTORY)
    assert r["found"] and r["median_uplift_pct"] == 340


def test_unsupported_mechanic_is_not_guessed():
    r = get_promo_history("buy_one_take_one", 50, upc=111, history=HISTORY)
    assert not r["found"] and "No history" in r["reason"]


def test_no_comparable_band_is_not_guessed():
    r = get_promo_history("display", 40, category="COLD CEREAL", history=HISTORY)
    assert not r["found"]


def test_lookup_product_partial_and_case_insensitive():
    r = lookup_product("cheerios", products=PRODUCTS)
    assert r["found"] and r["candidates"][0]["upc"] == 111


def test_lookup_product_not_found():
    r = lookup_product("detergent", products=PRODUCTS)
    assert not r["found"] and r["candidates"] == []
