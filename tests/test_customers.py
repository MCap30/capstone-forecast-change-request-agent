import pytest

from fcr_agent.tools.customers import lookup_customer


@pytest.mark.parametrize("query", ["Chain A Supermarket", "chain a", "CHAIN A", "Chain-A"])
def test_exact_name_or_alias(query):
    r = lookup_customer(query)
    assert r["found"] and r["match"] == "exact"
    assert r["candidates"][0]["customer_id"] == "C001"


def test_customer_mentioned_inside_a_sentence():
    r = lookup_customer("promo sa chain d next month")
    assert r["found"] and r["match"] == "contained"
    assert r["candidates"][0]["customer_id"] == "C004"


def test_typo_matches_fuzzily():
    r = lookup_customer("Chain B Hypermarkt")
    assert r["found"] and r["candidates"][0]["customer_id"] == "C002"


def test_channel_alias():
    r = lookup_customer("online")
    assert r["found"] and r["candidates"][0]["customer_id"] == "C007"


def test_unknown_customer_is_not_invented():
    r = lookup_customer("Walmart")
    assert not r["found"] and r["candidates"] == []


def test_blank_query():
    assert not lookup_customer("   ")["found"]


def test_missing_store_count_returned_as_none():
    r = lookup_customer("Online Marketplace X")
    assert r["candidates"][0]["store_count"] is None


def test_short_alias_not_matched_inside_words():
    # "ca" / "cc" are aliases; they must not match inside ordinary words like "cancel"
    r = lookup_customer("please cancel")
    assert not r["found"]
