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
**Turn log (CLI):**
```
[action=ask_missing tools=[] fallback=[] number_guard=False 3838 ms]
```

**LangSmith trace of the failing turn** (3.84 s; steps guard → extract → resolve → check → respond):

| Step | Time | What the trace shows | Screenshot |
|---|---|---|---|
| `extract` | 1.35 s (LLM) | Output: `on_topic: true` and the draft. No new uplift value, which is correct, since the message contained no number | `evidence/langsmith_extract_output.png` |
| `resolve` | 1.14 s (LLM) | No tool calls; correct, nothing needed looking up | - |
| `check` | 0.00 s (code) | Input: the full conversation, including the challenge in the previous turn. Output: `action: ask_missing`, missing = your name, your team, the reason or evidence for the change; `ready: false` | `evidence/langsmith_check_input.png`, `evidence/langsmith_check_output.png` |
| `respond` | 1.33 s (LLM) | Asked for name, team and the reason "for the 80% uplift" | - |

The `check` step routed to `ask_missing` instead of a claim-related action, confirming the requester's
"adjust" was never handled.

## 5. Root cause
There are two causes, one in each half of the design.

**Cause 1: the state cannot tell "adjust" from "accept" (code, `check` step).**
In `agent/graph.py`, a claim is challenged once per value:

```python
and state.get("challenged_value") != draft.impact_value
```

After the challenge, `challenged_value` is 80. On the next turn, any message that leaves the number unchanged
makes `challenged_value == impact_value`, which the code reads as "the requester stands by +80%".
The design assumed only two answers to a challenge (a new number, or a justification) and missed a third:
**"adjust it" without a number**. The state records which value was challenged, not how the requester answered.

**Cause 2: the extraction step cannot see the question being answered (context, `extract` step).**
By design, `extract` receives only the latest user message and the current draft. It never sees the agent's
previous message ("Gusto niyo po bang i-adjust ito…?"). So "yes please paki adjust" arrives with no context
about *what* to adjust, and the extraction has no way to report that the requester wants to change the uplift.
Short replies such as "yes", "adjust" or "the 18 oz one" depend on the previous question to make sense.

The LLM behaved correctly given what it was shown: no number was stated, so none was extracted.
Both causes are design gaps in what the code tracks and what context the model receives.

## 6. Fix (planned)
1. **Context:** pass the agent's last message to `extract` alongside the latest user message.
2. **Extraction output:** add `claim_response`: `adjust` | `justify` | `none`, describing how the requester
   answered a challenge.
3. **State:** add `claim_status`: `none` → `challenged` → `adjust_requested` / `justified` / `revised`.
4. **Routing in `check`** when a challenge is open and the value is unchanged:
   - `adjust` → new action `ask_new_value`: ask for the number, restating the historical range.
   - `justify` with a reason → accept, keep the reason, mark the claim `justified` (shown to the planner).
   - `none` → repeat the challenge question once.
5. **Regression tests** in `tests/test_agent.py` for all three answers, plus re-running the original conversation.

## 7. Result after the fix
_To be completed: re-run the same conversation and the regression tests; paste the new transcript and test output._

## 8. Remaining limitation
_To be completed after the fix._ Expected: classifying the requester's answer still depends on the LLM, so
unusual phrasing (e.g. sarcasm, mixed answers) may be misclassified. Measured by adding challenge-response cases
to the evaluation set.
