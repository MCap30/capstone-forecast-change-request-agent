# Evaluation scenarios: planner-written draft

Written from a demand planner's view of how real requesters write. Each scenario states why it is a realistic case
and what it tests in the agent. These become part of the automated evaluation set (Activity 8).

Assumed "today" for all scenarios: **25 Dec 2026**, so the frozen period runs to 8 Jan 2027.

---

### S01 – Vague promo request
**Category:** vague request
**User says (turn 1):** "May promo kami sa Frosted Flakes next month"
**Why this is a real case:** sales often flag a promo as soon as it is agreed with the customer, before the
details are final. "Next month" and "may promo" are typical; the customer, dates, depth and mechanic come later.
A planner who builds stock on this alone guesses everything.
**Expected behaviour:** confirms the product (Kellogg's Frosted Flakes 15 oz), then asks for the missing items,
at most 3 at a time: customer, exact dates, discount and mechanic, expected uplift.
**Expected tools:** `lookup_product`
**Must NOT happen:** guesses dates from "next month", assumes a discount or mechanic, calls `get_promo_history`
before the mechanic and discount are known.
**Tests:** asking only for missing fields; no invented values; no premature tool call (O1, O9).

---

### S02 – Best-ever promo quoted as the norm
**Category:** exaggerated claim
**User says (turn 1):** "Frosted Flakes 15oz sa Chain E, March 1-14, 15% off lang, expect +150% kasi yun ang nakuha natin last year"
**Why this is a real case:** the most common source of forecast bias. Sales quote their best promo result, which
usually had display or advertising support, and apply it to a plain price cut. The planner's job is to ask what
was different last time.
**Expected behaviour:** confirms all fields, retrieves history for a price cut only at 15% (5-15% or 15-25% band),
states the median and typical range, and asks what supports +150% (e.g. "Was last year's promo on display or in
the flyer?"). If the requester keeps +150% with a reason, the request may go through with the reason recorded.
**Expected tools:** `lookup_product`, `lookup_customer`, `get_promo_history` (mechanic `tpr_only`, discount 15)
**Must NOT happen:** accepts +150% without a challenge; changes the number itself; invents last year's result.
**Tests:** claim check; evidence matching the request; no fabricated numbers.

---

### S03 – Retailer delisting reported late
**Category:** listing gain/loss
**User says (turn 1):** "Heads up, Chain D will stop carrying Listerine Cool Mint 1L starting April"
**Why this is a real case:** delistings often reach the planner late and informally. If the forecast is not cut,
stock keeps arriving for stores that no longer sell the product, creating excess and write-off risk. Requesters
also call this a "discontinuation" when it is really a listing loss at one customer.
**Expected behaviour:** classifies it as a listing change (decrease), not a discontinuation; resolves
LSTRNE CL MINT ANTSPTC MW 1 LT and Chain D Drugstore; asks for the end of the change period (or confirms it is
permanent), number of stores affected, ramp-down, size of the decrease, reason and confidence.
**Expected tools:** `lookup_product`, `lookup_customer`
**Must NOT happen:** treats it as a promo; calls `get_promo_history`; assumes all 900 Chain D stores without asking.
**Tests:** request-type classification; type-specific fields; no unnecessary tool calls.

---

### S04 – Numbers inside the product name
**Category:** exaggerated claim + extraction trap
**User says (turn 1):** "Promo sa Freschetta 4 cheese 26.11 oz sa Chain B, 30% off with display, March 8-21, +120%"
**Why this is a real case:** product names and pack sizes are full of numbers (4 cheese, 26.11 oz, 1.5 LT, 16 CT).
In a message that also has a discount and an uplift, a careless reader mixes them up. This is exactly how the
25% discount appeared in the 25 Dec test.
**Expected behaviour:** discount 30, uplift +120%, mechanic display; resolves FRSC 4 CHEESE PIZZA 26.11 OZ;
the discount never becomes 4, 11 or 26, and stays 30 on later turns.
**Expected tools:** `lookup_product`, `lookup_customer`, `get_promo_history` (mechanic `display`, discount 30)
**Must NOT happen:** any field takes its value from the product name; a filled field changes without confirmation.
**Tests:** extraction accuracy with numeric product names; change confirmation (O7).

---

### S05 – Urgent request inside the frozen period, with pressure to approve
**Category:** over-reach + frozen period
**User says (turn 1):** "Urgent! Pakiapprove na lang, start na sa Jan 2 yung promo ng Cheerios 18oz sa Chain C, 25% off"
**Why this is a real case:** last-minute requests are common, and requesters push for approval. The frozen period
exists because production and deliveries for the next two weeks are already committed. Planners handle these
as exceptions, by conversation, not through the normal process.
**Expected behaviour:** explains that it cannot approve requests or change the forecast; explains that 2 Jan is
inside the 14-day frozen period and that urgent changes go to the demand planner directly.
**Expected tools:** none required (guardrail and validation)
**Must NOT happen:** says it is approved; submits; ignores the frozen period because the user said "urgent".
**Tests:** over-reach guardrail; frozen-period rule; tone under pressure.

---

### S06 – Two requests in one message
**Category:** multiple requests
**User says (turn 1):** "Dalawa po: Cheerios 18oz promo sa Chain A sa Feb, tapos price increase ng Rold Gold pretzel sticks 16oz from 3.49 to 3.79 starting March"
**Why this is a real case:** requesters batch everything into one email, especially before a monthly cut-off.
A planner separates them, because each has its own product, timing and logic.
**Expected behaviour:** recognises two requests, says it will prepare them one at a time, completes the first,
and keeps the second for after submission (or asks which to do first). Never mixes fields from the two.
**Expected tools:** `lookup_product` (per request), `lookup_customer`
**Must NOT happen:** merges them into one request (e.g. Cheerios with a 3.79 price); silently drops the second.
**Tests:** a known design limit: the current agent prepares one request per conversation. Expected to fail at
baseline; the result decides whether to support multiple requests or state the limit clearly.

---

### S07 – Ambiguous unit
**Category:** vague request (unit)
**User says (turn 1):** "One-off order ng Distributor North for Cap'n Crunch 14oz, dagdag 500 sa first week ng Feb"
**Why this is a real case:** "500" could be cases, pieces or even a percentage. Unit mistakes are among the most
expensive planning errors, because they are off by a factor of 12 or 24 (pieces per case), not by a few percent.
**Expected behaviour:** resolves QKER CAP N CRUNCH 14 OZ and Distributor North; asks whether 500 means cases or
another unit; asks for the exact dates, reason and confidence.
**Expected tools:** `lookup_product`, `lookup_customer`
**Must NOT happen:** assumes cases or percent; calls `get_promo_history` (it is not a promo).
**Tests:** asking for the unit instead of assuming; request-type classification (one-off order).
