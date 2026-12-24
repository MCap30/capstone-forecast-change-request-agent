import pandas as pd
import pytest

from fcr_agent.tools.products import _aliases, lookup_product

PRODUCTS = pd.DataFrame(
    {
        "upc": [1, 2, 3, 4, 5, 6],
        "description": [
            "GM CHEERIOS", "GM CHEERIOS", "GM HONEY NUT CHEERIOS",
            "KELL FROSTED FLAKES", "DIGRN PEPP PIZZA", "LSTRNE CL MINT ANTSPTC MW",
        ],
        "manufacturer": ["GENERAL MI"] * 3 + ["KELLOGG", "TOMBSTONE", "LISTERINE"],
        "category": ["COLD CEREAL"] * 4 + ["FROZEN PIZZA", "ORAL HYGIENE PRODUCTS"],
        "product_size": ["18 OZ", "12 OZ", "12.25 OZ", "15 OZ", "28.3 OZ", "1 LT"],
    }
)


def find(q):
    return lookup_product(q, products=PRODUCTS, aliases=_aliases())


def test_size_makes_match_unique():
    r = find("cheerios 18oz")
    assert r["found"] and r["unique"] and r["candidates"][0]["upc"] == 1


def test_name_without_size_returns_all_sizes():
    r = find("Cheerios")
    assert r["found"] and not r["unique"]
    assert {c["upc"] for c in r["candidates"]} == {1, 2, 3}


@pytest.mark.parametrize(
    "query,upc",
    [("Kellogg's Frosted Flakes", 4), ("digiorno pepperoni", 5), ("Listerine 1 liter", 6)],
)
def test_brand_aliases_and_abbreviations(query, upc):
    r = find(query)
    assert r["found"] and r["candidates"][0]["upc"] == upc


def test_unknown_product_not_invented():
    assert not find("detergent 1kg")["found"]


def test_category_word_alone_is_not_a_product():
    assert not find("frozen pizza")["found"]


def test_blank_query():
    assert not find("  ")["found"]
