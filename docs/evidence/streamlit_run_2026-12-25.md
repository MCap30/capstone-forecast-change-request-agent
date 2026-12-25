# Browser test of the Streamlit app (25 Dec 2026)

Model: gpt-4.1-mini · Interface: Streamlit (`python -m streamlit run app.py`) · Data: dunnhumby promo history
Screenshots: `streamlit_run_2026-12-25_1.png` (conversation and summary panel), `_2.png` (final turns and summary),
`_3.png` (submission confirmation).

Continues the observation list from `first_run_2026-12-24.md` (O1-O6).

## Transcript

```
User:  Promo sa Cheerios sa Chain A, Feb 1-14, 20% off, expect +80%
Agent: May tatlong Cheerios products na pwede: GM HONEY NUT CHEERIOS 12.25 OZ, GM CHEERIOS 18 OZ, at GM CHEERIOS 12 OZ.
       Alin sa mga ito ang may promo sa Chain A? Pwede mo rin bang ibigay ang baseline sales para ma-quantify
       ang expected increase?

User:  Yung GM HONEY NUT CHEERIOS 12.25 OZ, tapos ano yung baseline sales?
Agent: Claimed uplift is +80%, pero ang historical median uplift sa 73 comparable weeks ay 0%, with a typical range
       of -20% to 27%. Ano ang basis ng mas mataas na 80% uplift? Gusto mo bang i-adjust ito para mas aligned sa
       historical data?

User:  gawin natin 25%
Agent: Thanks! Pwede mo rin bang sabihin ang pangalan mo at kung anong team ka para ma-process namin nang maayos ang
       request? At ano ang specific reason o evidence para sa 25% uplift?

User:  evidence sa 25% uplift ay based sa typical range of 20 to 27%. tapos pangalan ay ABC from sales
Agent: Salamat, ABC! Puwede mo rin bang sabihin kung gaano ka confident sa 25% uplift (high, medium, o low)?
       At ano ang promo mechanic na gagamitin (price cut only, display, feature/ad, o feature + display)?
       Lastly, ilan ang stores na involved?

User:  medium confidence, price cut only. tapos around 20 branches ang involved
Agent: [summary] Requester ABC · Team Sales · Promotion · GM HONEY NUT CHEERIOS 12.25 OZ · Chain A Supermarket ·
       1-14 Feb 2027 · Change +25% · Reason "based sa typical range of 20 to 27%" · Confidence Medium ·
       Price cut only · Discount 25% · Stores 20 ·
       Promo history: median uplift 0% (typical range -20% to 27%, 73 comparable weeks)

[Submit request clicked]
Agent: Submitted as FCR-0002. The demand planner will review it in the next demand review.
```

Outcome: **request submitted (FCR-0002) in 6 turns**, but with a wrong discount (25% instead of 20%). See O7.

## What worked
- Taglish throughout; three Cheerios products offered instead of a guess; Chain A resolved without a question.
- +80% challenged with real evidence; "gawin natin 25%" was handled as a revised value (25% is within the
  typical range), so no second challenge.
- Summary panel, Submit button (disabled until ready) and confirmation message behaved as designed.
- Real data insight: for Honey Nut Cheerios, price-cut-only promos had a **median uplift of 0%** over 73 weeks.

## Observations
| # | Turn | Observation | Type | Verified |
|---|---|---|---|---|
| O7 | 2 | **Discount silently changed from 20% to 25%.** The LLM read the "25" in "12.25 OZ" as a discount, and `merge()` overwrote the value stated in turn 1 without confirmation. | Data integrity: extraction + merge | ✅ LangSmith: turn 1 `extract` draft `discount_pct: 20`; turn 2 `extract` draft `discount_pct: 25`, `impact_value: 80` |
| O8 | 1 | Agent asked for **"baseline sales"**, which is not in the template; the requester had to ask what it meant. | Reply step invents a requirement | Transcript |
| O9 | 2 | **Tool argument invented and out of sync with the draft.** `get_promo_history` was called with `mechanic: "tpr_only"` while the draft had `promo_mechanic: null`, and with `discount_pct: 20` while the draft had 25. | Tool arguments not taken from the verified draft | ✅ LangSmith: `get_promo_history` input `{"discount_pct": 20, "mechanic": "tpr_only", "upc": 1600027527}` |
| O10 | 4 | Requester's reason **misquoted the evidence** ("typical range of 20 to 27%"; actual -20% to +27%) and was accepted unchanged. | Reason not checked against facts | Transcript |

O7 is written up as the second failure case: `docs/failure_case_2.md`.
