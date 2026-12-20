"""Build the processed tables the agent's tools read.

Input : dunnhumby "Breakfast at the Frat" workbook (kept in data/raw/, never committed).
Output: data/processed/products.csv
        data/processed/promo_history.csv   (aggregated uplift statistics only)

Usage:
    python -m fcr_agent.data_prep --xlsx data/raw/dunnhumby_-_Breakfast_at_the_Frat.xlsx
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

MECHANICS = ["tpr_only", "display", "feature", "feature_display"]
DISCOUNT_BINS = [-0.001, 0.05, 0.15, 0.25, 0.35, 1.0]
DISCOUNT_BANDS = ["0-5%", "5-15%", "15-25%", "25-35%", "35%+"]
MIN_BASELINE_UNITS = 2  # store-products selling less than this per normal week are too noisy


def load_workbook(xlsx: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Read transactions and products. The first row of each sheet is a title, so header=1."""
    tx = pd.read_excel(xlsx, "dh Transaction Data", header=1)
    products = pd.read_excel(xlsx, "dh Products Lookup", header=1)
    tx.columns = tx.columns.str.lower()
    products.columns = products.columns.str.lower()
    return tx, products


def classify_mechanic(tx: pd.DataFrame) -> pd.Series:
    """Map the FEATURE / DISPLAY / TPR_ONLY flags to one promo mechanic per row."""
    return pd.Series(
        np.select(
            [
                (tx.feature == 1) & (tx.display == 1),
                tx.feature == 1,
                tx.display == 1,
                tx.tpr_only == 1,
            ],
            ["feature_display", "feature", "display", "tpr_only"],
            default="none",
        ),
        index=tx.index,
    )


def add_uplift(tx: pd.DataFrame) -> pd.DataFrame:
    """Uplift = units in a promo week vs the store-product's median non-promo week."""
    tx = tx.dropna(subset=["price", "base_price"]).copy()
    tx["mechanic"] = classify_mechanic(tx)
    tx["discount"] = (1 - tx.price / tx.base_price).clip(lower=0, upper=1)

    baseline = (
        tx[tx.mechanic == "none"]
        .groupby(["upc", "store_num"])["units"]
        .median()
        .rename("baseline_units")
    )
    tx = tx.join(baseline, on=["upc", "store_num"])
    tx = tx[tx.baseline_units >= MIN_BASELINE_UNITS]
    tx["uplift"] = tx.units / tx.baseline_units - 1
    tx["discount_band"] = pd.cut(tx.discount, DISCOUNT_BINS, labels=DISCOUNT_BANDS)
    return tx


def summarise(promo: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    g = promo.groupby(keys, observed=True)
    out = g.agg(
        n_store_weeks=("uplift", "size"),
        n_weeks=("week_end_date", "nunique"),
        median_uplift=("uplift", "median"),
        p25_uplift=("uplift", lambda s: s.quantile(0.25)),
        p75_uplift=("uplift", lambda s: s.quantile(0.75)),
        median_discount=("discount", "median"),
    ).reset_index()
    for c in ["median_uplift", "p25_uplift", "p75_uplift", "median_discount"]:
        out[c] = out[c].round(3)
    return out


def build_promo_history(tx: pd.DataFrame, products: pd.DataFrame) -> pd.DataFrame:
    """Two levels: product-level rows, plus category-level rows used as a fallback."""
    tx = add_uplift(tx)
    promo = tx[tx.mechanic != "none"].merge(
        products[["upc", "category"]], on="upc", how="left"
    )
    by_product = summarise(promo, ["upc", "category", "mechanic", "discount_band"])
    by_product.insert(0, "level", "product")
    by_category = summarise(promo, ["category", "mechanic", "discount_band"])
    by_category.insert(0, "level", "category")
    by_category.insert(1, "upc", pd.NA)
    return pd.concat([by_product, by_category], ignore_index=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--xlsx", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=Path("data/processed"))
    args = ap.parse_args()

    tx, products = load_workbook(args.xlsx)
    args.out.mkdir(parents=True, exist_ok=True)
    products.to_csv(args.out / "products.csv", index=False)
    history = build_promo_history(tx, products)
    history.to_csv(args.out / "promo_history.csv", index=False)
    print(f"products: {len(products)} rows; promo_history: {len(history)} rows -> {args.out}")


if __name__ == "__main__":
    main()
