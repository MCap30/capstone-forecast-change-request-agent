"""lookup_customer: match the requester's wording to a known customer or channel.

The customer list is synthetic (fictional chains), stored in data/reference/customers.csv,
so it can be committed and shown publicly.
"""
from __future__ import annotations

import difflib
import re
from functools import lru_cache
from pathlib import Path

import pandas as pd

REFERENCE_DIR = Path(__file__).resolve().parents[3] / "data" / "reference"
FUZZY_CUTOFF = 0.75
OUTPUT_COLUMNS = ["customer_id", "name", "channel", "region", "store_count"]


@lru_cache(maxsize=1)
def _customers(reference_dir: Path = REFERENCE_DIR) -> pd.DataFrame:
    return pd.read_csv(reference_dir / "customers.csv", dtype={"store_count": "Int64"})


def _normalise(text: str) -> str:
    """Lowercase, replace punctuation with spaces, collapse whitespace."""
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", text.lower()).split())


def _terms(row: pd.Series) -> list[str]:
    aliases = row["aliases"].split("|") if isinstance(row["aliases"], str) else []
    return [_normalise(row["name"])] + [_normalise(a) for a in aliases]


def lookup_customer(query: str, limit: int = 3, customers: pd.DataFrame | None = None) -> dict:
    """Return matching customers, best first.

    Match order: exact name or alias, then name/alias contained in the query
    (e.g. "promo sa chain a next month"), then fuzzy match for typos.
    Never invents a customer: returns found=False with no candidates if nothing matches.
    """
    customers = _customers() if customers is None else customers
    q = _normalise(query)
    if not q:
        return {"found": False, "query": query, "candidates": []}

    exact, contained, fuzzy = [], [], []
    for i, row in customers.iterrows():
        terms = _terms(row)
        if q in terms:
            exact.append(i)
        elif any(len(t) > 2 and re.search(rf"\b{re.escape(t)}\b", q) for t in terms):
            contained.append(i)
        elif difflib.get_close_matches(q, terms, n=1, cutoff=FUZZY_CUTOFF):
            fuzzy.append(i)

    idx = list(dict.fromkeys(exact + contained + fuzzy))[:limit]
    if not idx:
        return {"found": False, "query": query, "candidates": []}

    records = customers.loc[idx, OUTPUT_COLUMNS].astype(object)
    records = records.where(records.notna(), None).to_dict(orient="records")
    return {
        "found": True,
        "query": query,
        "match": "exact" if exact else ("contained" if contained else "fuzzy"),
        "candidates": records,
    }
