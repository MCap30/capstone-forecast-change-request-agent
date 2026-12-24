# Failure case: "adjust" after a claim challenge is treated as accepting the original claim

Status: **root cause identified; fix to be implemented and re-tested** (sections 6-8 completed after the fix).
Source: first run with the real model, 24 Dec 2026 (`docs/evidence/first_run_2026-12-24.md`, observation O3).

## 1. Input
Conversation state before the failing turn:
- Request: promo, GM Cheerios 18 oz, Chain A, 1-14 Feb, 20% price cut, claimed uplift **+80%**.
- The agent had just challenged the claim: comparable promos had a median uplift of +18% (typical range -14% to +57%),
  and asked whether the requester wanted to adjust it.

Failing user message:
```
yes please paki adjust
```

## 2. Expected behaviour
The requester asked to adjust the uplift but gave no new number. The agent must not choose the number itself
(no-fabrication rule), so it should ask for the new value, for example:
> "Sure. What uplift should I use? Comparable promos were between -14% and +57% (median +18%)."

The +80% claim should not be treated as accepted.

## 3. Actual behaviour
```
Agent: Para ma-proseso ang request, paki-bigay po ang inyong pangalan at team (sales, marketing, o key accounts),
pati na rin ang specific na dahilan o ebidensya para sa 80% uplift na inaasahan niyo. Salamat!
```
The agent moved on to the next missing fields and asked for the reason **for the 80% uplift**, i.e. it treated
+80% as the requester's final answer. Had the requester then given a name, team and any reason, a request with
+80% would have reached the summary without a second check.

## 4. Logs and trace evidence
Turn log for the failing turn:
```
[action=ask_missing tools=[] fallback=[] number_guard=False 3838 ms]
```
- `action=ask_missing`: the check step did not route to a claim-related action.
- `tools=[]`: correct; nothing needed looking up.
- Draft after the turn (`/draft`): `impact_value` still 80. The extraction step correctly left it unchanged,
  because the message contained no new number.
- Preceding turn: `action=challenge_claim`, which set `challenged_value = 80` in the state.
- LangSmith trace: the `check` node ran with `challenged_value == impact_value == 80`, so the claim-check
  condition was false and it fell through to the missing-fields branch.

## 5. Root cause
In `agent/graph.py`, the `check` step challenges a claim **once per value**:

```python
and state.get("challenged_value") != draft.impact_value
```

After the challenge, `challenged_value` is set to 80. On the next turn, any message that does not change the
number makes `challenged_value == impact_value`, which the code reads as "the requester stands by +80%".

The design assumed only two possible answers to a challenge:
1. a new number (value changes, so it is checked again), or
2. a justification (value unchanged, so it is accepted with the reason recorded).

It missed a third answer: **"adjust it" without a number**. The state does not record whether the requester
actually responded to the challenge, only which value was challenged.

This is a state-design bug in deterministic code, not a model error. The LLM extraction behaved correctly.

## 6. Fix (planned)
1. Add a `claim_status` field to the agent state: `none` → `challenged` → `adjust_requested` / `justified` / `revised`.
2. Extend the extraction output with one field, `claim_response`: `adjust` | `justify` | `none`, describing how
   the requester answered the challenge.
3. In `check`, when the status is `challenged` or `adjust_requested` and the value is unchanged:
   - `adjust` → new action `ask_new_value`: ask for the number, restating the historical range.
   - `justify` with a reason given → accept, keep the reason, mark the claim `justified` (shown to the planner).
   - `none` → repeat the challenge question once.
4. Add regression tests in `tests/test_agent.py` covering all three answers.

## 7. Result after the fix
_To be completed: re-run the same conversation and the regression tests; paste the new transcript and test output._

## 8. Remaining limitation
_To be completed after the fix._ Expected: classifying the requester's answer still depends on the LLM, so
unusual phrasing (e.g. sarcasm, mixed answers) may be misclassified. Measured by adding challenge-response cases
to the evaluation set.
