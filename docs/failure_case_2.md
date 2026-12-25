# Failure case 2: a pack size overwrites the requester's discount

Status: **root cause identified and verified in traces; fix to be implemented after the baseline evaluation**
(sections 7-8 completed after the fix).
Source: browser test, 25 Dec 2026 (`docs/evidence/streamlit_run_2026-12-25.md`, observation O7).

## 1. Input
Turn 1:
```
Promo sa Cheerios sa Chain A, Feb 1-14, 20% off, expect +80%
```
The agent listed three Cheerios products. Turn 2 (the failing turn):
```
Yung GM HONEY NUT CHEERIOS 12.25 OZ, tapos ano yung baseline sales?
```

## 2. Expected behaviour
- Turn 2 only identifies the product. The draft should keep `discount_pct: 20` from turn 1.
- Numbers inside product names or pack sizes ("12.25 OZ") are never discounts or prices.
- If a later message genuinely gives a different value for a field that is already filled, the agent should
  confirm the change ("You said 20% off earlier; is it now 25%?") rather than overwrite it silently.

## 3. Actual behaviour
- After turn 2 the draft had `discount_pct: 25`.
- No message mentioned the change. The requester never saw it until the final summary, where
  "Discount: 25%" appeared among 13 other fields and was submitted as FCR-0002.
- Business impact: the demand planner would receive a 25%-off promo instead of 20%. Promo depth drives
  the expected uplift, the trade spend and the stock built for the event.

## 4. Logs and trace evidence
| Turn | Step | Trace evidence |
|---|---|---|
| 1 | `extract` → Output → `draft` | `discount_pct: 20`, `impact_value: 80`, `product: "Cheerios"`, `promo_mechanic: null` |
| 2 | `extract` → Output → `draft` | `discount_pct: 25`, `impact_value: 80`, `product: "GM HONEY NUT CHEERIOS 12.25 OZ"`, `product_upc: 1600027527` |
| 2 | `resolve` → `get_promo_history` → Input | `{"discount_pct": 20, "mechanic": "tpr_only", "upc": 1600027527}` |

- Between turns 1 and 2 only `discount_pct` changed among the promo fields, and the only "25" in the turn 2
  message is in "12.25 OZ".
- `impact_value` stayed 80 in turn 2, so the change was not caused by the later message "gawin natin 25%".
- The tool call used 20 while the draft held 25: evidence and request were out of sync (related observation O9).

## 5. Root cause
**Cause 1: extraction misreads a number in a product name (LLM step).**
The extraction prompt says to fill only values the requester stated, but it does not say that numbers in
product names and pack sizes are not prices or discounts. Given "12.25 OZ" in a promo conversation, the model
mapped 25 to `discount_pct`.

**Cause 2: merge overwrites filled fields without confirmation (code).**
`RequestDraft.merge()` accepts any non-null value from the latest extraction, including for fields the
requester already answered. A single misread therefore replaces a clearly stated value, and nothing tells the
requester. This is the more important cause: even with a better prompt, the model will sometimes misread,
and the code should not let a misread silently change committed data.

**Contributing: tool arguments are written by the LLM, not taken from the draft (O9).**
The promo-history call used the turn 1 discount (20) and an assumed mechanic, so the evidence shown did not
match the request that was submitted.

## 6. Fix (planned)
1. **Extraction prompt:** "Numbers that are part of a product name or pack size (e.g. 12.25 OZ, 1 LT) are never
   prices, discounts or uplift values."
2. **Change confirmation (code):** in `extract`, compare new values with already-filled fields. If a filled field
   changes, hold the new value in `pending_changes` and route to a new action `confirm_change`
   ("Earlier you said 20% off; should I change it to 25%?"). Apply it only after the requester confirms.
3. **Tool arguments from the draft (code, fixes O9):** the LLM chooses which tool to call; `mechanic`,
   `discount_pct` and `upc` are taken from the verified draft. If the mechanic is not yet known,
   `get_promo_history` is not called.
4. **Regression tests:** (a) pack-size number does not change a filled discount; (b) a genuine change triggers
   `confirm_change`; (c) promo history is not called while the mechanic is null; (d) tool arguments equal the
   draft values.
5. **Eval scenarios:** add product names containing numbers (12.25 OZ, 1 LT, 4 cheese) to the evaluation set.

## 7. Result after the fix
_To be completed: re-run the same conversation and the regression tests._

## 8. Remaining limitation
_To be completed after the fix._ Expected: the confirmation step adds a turn when values genuinely change;
the model may still misread numbers in unusual product names, but the change will now be visible and confirmed
rather than silent.
