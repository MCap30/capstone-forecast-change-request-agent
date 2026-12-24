"""lookup_product: match the requester's wording to products in the product list.

Product descriptions in the data are abbreviated (e.g. "KELL FROSTED FLAKES", "DIGRN PEPP PIZZA"),
so the requester's words are expanded with a small alias list (data/reference/product_aliases.csv)
and matched token by token against description + pack size.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
PROCESSED_DIR = ROOT / "data" / "processed"
REFERENCE_DIR = ROOT / "data" / "reference"
OUTPUT_COLUMNS = ["upc", "description", "manufacturer", "category", "product_size"]
MIN_SCORE = 0.6  # share of the requester's words that must match a product

STOPWORDS = {
    "the", "a", "an", "of", "for", "and", "pack", "size", "product", "item", "sku",
    "sa", "ng", "yung", "ang", "na", "po", "promo", "our", "my",
}


@lru_cache(maxsize=1)
def _products(processed_dir: Path = PROCESSED_DIR) -> pd.DataFrame:
    return pd.read_csv(processed_dir / "products.csv")


@lru_cache(maxsize=1)
def _aliases(reference_dir: Path = REFERENCE_DIR) -> dict[str, set[str]]:
    df = pd.read_csv(reference_dir / "product_aliases.csv", dtype=str)
    return {row.term: set(row.matches.split("|")) for row in df.itertuples()}


def _tokens(text: str) -> list[str]:
    """Lowercase; split numbers from units ("18oz" -> "18", "oz"); drop punctuation."""
    text = text.lower().replace("'", "")
    return re.findall(r"\d+(?:\.\d+)?|[a-z]+", text)


def _expand(query: str, aliases: dict[str, set[str]]) -> list[set[str]]:
    """Each requester word becomes a set of acceptable spellings. Two-word aliases are joined first."""
    words = [w for w in _tokens(query) if w not in STOPWORDS]
    out, i = [], 0
    while i < len(words):
        pair = f"{words[i]} {words[i + 1]}" if i + 1 < len(words) else None
        if pair and pair in aliases:
            out.append(aliases[pair] | {pair.replace(" ", "")})
            i += 2
            continue
        out.append(aliases.get(words[i], set()) | {words[i]})
        i += 1
    return out


def _word_matches(options: set[str], product_tokens: list[str]) -> bool:
    for opt in options:
        for p in product_tokens:
            if opt == p:
                return True
            # prefix match for abbreviations ("pepperoni" ~ "pepp"); numbers must match exactly
            if not opt[0].isdigit() and len(p) >= 3 and len(opt) >= 3 and (opt.startswith(p) or p.startswith(opt)):
                return True
    return False


def lookup_product(
    query: str,
    limit: int = 3,
    products: pd.DataFrame | None = None,
    aliases: dict[str, set[str]] | None = None,
) -> dict:
    """Return the best-matching products, or found=False. Never invents a product."""
    products = _products() if products is None else products
    aliases = _aliases() if aliases is None else aliases
    query_words = _expand(query, aliases)
    if not query_words:
        return {"found": False, "query": query, "candidates": []}

    scores = []
    for i, row in products.iterrows():
        product_tokens = _tokens(f"{row['description']} {row.get('product_size', '')}")
        matched = sum(_word_matches(opts, product_tokens) for opts in query_words)
        scores.append((matched / len(query_words), i))

    best = max(s for s, _ in scores)
    if best < MIN_SCORE:
        return {"found": False, "query": query, "candidates": []}

    idx = [i for s, i in sorted(scores, key=lambda x: -x[0]) if s == best][:limit]
    records = products.loc[idx, [c for c in OUTPUT_COLUMNS if c in products.columns]].to_dict(orient="records")
    return {
        "found": True,
        "query": query,
        "unique": len(idx) == 1,
        "candidates": records,
    }
