# Data notes

## Source
dunnhumby *Breakfast at the Frat*: weekly unit sales for 58 products (55 with sales) in 4 categories
(bag snacks/pretzels, cold cereal, frozen pizza, oral hygiene) across 77 stores, Jan 2009 to Jan 2012.
Promotion flags: FEATURE (in-store circular), DISPLAY (in-store display), TPR_ONLY (price cut only).
Licence: dunnhumby website terms; research and non-commercial use. Raw data is never committed.
Permission for public display of aggregated statistics requested from sourcefiles@dunnhumby.com.

## Promotion mechanic (one per store-week)
| Flags | Mechanic |
|---|---|
| FEATURE and DISPLAY | feature_display |
| FEATURE only | feature |
| DISPLAY only | display |
| TPR_ONLY | tpr_only |
| none | none (normal week) |

## Uplift
- Discount = 1 - PRICE / BASE_PRICE, clipped to 0..1.
- Baseline = median units in the store-product's non-promotion weeks.
- Store-products with a baseline below 2 units are excluded (too noisy).
- Uplift = units in promo week / baseline - 1.
- Rows with missing PRICE or BASE_PRICE are dropped (23 and 185 rows of 524,950).

## promo_history.csv
Aggregated by product x mechanic x discount band, plus a category-level fallback.
Columns: median uplift, 25th and 75th percentile (typical range), number of comparable weeks and store-weeks.
The agent uses product level when there are at least 8 comparable weeks, otherwise category level,
and reports "no comparable history" rather than guessing.

## Known limitations
- US retail scan data used as a stand-in for a manufacturer's demand plan.
- Store-week uplift is noisy; the typical range (25th-75th percentile) is reported with the median.
- Baseline does not adjust for seasonality or trend.
- Mechanics outside the data (e.g. buy-one-take-one, bundles) have no history.
