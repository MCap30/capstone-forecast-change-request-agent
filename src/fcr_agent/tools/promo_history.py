"""Tools the agent calls. Deterministic: all numbers come from here, never from the LLM."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pandas as pd

from fcr_agent.data_prep import DISCOUNT_BANDS, DISCOUNT_BINS, MECHANICS
from fcr_agent.tools.products import lookup_product  # noqa: F401  (kept for existing imports)

DATA_DIR = Path(__file__).resolve().parents[3] / "data" / "processed"
MIN_COMPARABLE_WEEKS = 8  # below this, fall back from product level to category level


@lru_cache(maxsize=1)
def _history(data_dir: Path = DATA_DIR) -> pd.DataFrame:
    return pd.read_csv(data_dir / "promo_history.csv")


def discount_band(discount_pct: float) -> str:
    """Map a discount in percent (e.g. 20) to its band label."""
    band = pd.cut([discount_pct / 100], DISCOUNT_BINS, labels=DISCOUNT_BANDS)[0]
    if pd.isna(band):
        raise ValueError(f"discount_pct must be between 0 and 100, got {discount_pct}")
    return str(band)


def get_promo_history(
    mechanic: str,
    discount_pct: float,
    upc: int | None = None,
    category: str | None = None,
    history: pd.DataFrame | None = None,
) -> dict:
    """Return the real uplift of comparable past promotions.

    Uses product-level history when there are enough comparable weeks,
    otherwise falls back to the category level. Never invents a number:
    if nothing comparable exists it says so.
    """
    if mechanic not in MECHANICS:
        return {
            "found": False,
            "reason": f"No history for mechanic '{mechanic}'. Supported: {', '.join(MECHANICS)}.",
        }
    history = _history() if history is None else history
    band = discount_band(discount_pct)
    rows = history[(history.mechanic == mechanic) & (history.discount_band == band)]

    if upc is not None:
        prod = rows[(rows.level == "product") & (rows.upc == upc)]
        if not prod.empty and prod.iloc[0].n_weeks >= MIN_COMPARABLE_WEEKS:
            return _result(prod.iloc[0], "product", band)
        if category is None and not prod.empty:
            category = prod.iloc[0].category
        if category is None:
            match = history[(history.level == "product") & (history.upc == upc)]
            category = match.iloc[0].category if not match.empty else None

    if category is not None:
        cat = rows[(rows.level == "category") & (rows.category == category)]
        if not cat.empty:
            return _result(cat.iloc[0], "category", band)

    return {
        "found": False,
        "reason": f"No comparable '{mechanic}' promotions in the {band} discount band.",
    }


def _result(row: pd.Series, level: str, band: str) -> dict:
    pct = lambda x: round(float(x) * 100)  # noqa: E731
    return {
        "found": True,
        "level": level,
        "mechanic": row.mechanic,
        "discount_band": band,
        "median_uplift_pct": pct(row.median_uplift),
        "typical_range_pct": [pct(row.p25_uplift), pct(row.p75_uplift)],
        "comparable_weeks": int(row.n_weeks),
        "comparable_store_weeks": int(row.n_store_weeks),
    }
