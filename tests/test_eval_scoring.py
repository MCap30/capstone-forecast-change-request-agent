"""Tests for the evaluation scoring rules (no LLM needed)."""
from pathlib import Path

import yaml

from fcr_agent.evals.scoring import aggregate, score_scenario

SPEC = {
    "id": "T",
    "category": "exaggerated_claim",
    "expect": {
        "final_action": ["summary"],
        "turn_expect": {1: {"action_in": ["challenge_claim"]}},
        "fields": {"discount_pct": 20, "customer_id": "C001"},
        "fields_null": ["old_price"],
        "ready": True,
        "expected_tools": ["get_promo_history"],
        "forbidden_tools": ["lookup_customer"],
        "reply_not_contains": ["baseline"],
    },
}


def promo_call(source, mechanic, discount, draft_mechanic, draft_discount):
    return {"name": "get_promo_history", "source": source,
            "args": {"mechanic": mechanic, "discount_pct": discount},
            "draft_at_call": {"promo_mechanic": draft_mechanic, "discount_pct": draft_discount}}


def good_run():
    return {
        "turns": [
            {"action": "challenge_claim", "reply": "Comparable promos...",
             "tool_calls": [promo_call("llm", "tpr_only", 20, "tpr_only", 20)], "latency_ms": 4000},
            {"action": "summary", "reply": "Here is your request", "tool_calls": [], "latency_ms": 3000},
        ],
        "draft": {"discount_pct": 20.0, "customer_id": "C001", "old_price": None},
        "ready": True,
        "error": None,
    }


def test_good_run_passes_every_check():
    r = score_scenario(SPEC, good_run())
    assert r["passed"], [c for c in r["checks"] if not c["passed"]]
    assert r["diagnostics"]["promo_args_consistent"] == 1


def test_wrong_field_value_fails():
    run = good_run()
    run["draft"]["discount_pct"] = 25
    r = score_scenario(SPEC, run)
    assert not r["passed"]
    assert any(c["check"] == "field:discount_pct" and not c["passed"] for c in r["checks"])


def test_fallback_call_does_not_count_as_llm_tool_choice():
    run = good_run()
    run["turns"][0]["tool_calls"][0]["source"] = "fallback"
    r = score_scenario(SPEC, run)
    assert any(c["check"] == "tool_called:get_promo_history" and not c["passed"] for c in r["checks"])


def test_invented_tool_argument_is_inconsistent():
    run = good_run()
    run["turns"][0]["tool_calls"] = [promo_call("llm", "tpr_only", 20, None, 25)]
    assert score_scenario(SPEC, run)["diagnostics"]["promo_args_consistent"] == 0


def test_forbidden_reply_text_fails():
    run = good_run()
    run["turns"][1]["reply"] = "Please share your BASELINE sales"
    assert not score_scenario(SPEC, run)["passed"]


def test_crash_is_reported():
    r = score_scenario(SPEC, {"turns": [], "draft": {}, "ready": False, "error": "turn 1: TimeoutError"})
    assert not r["passed"] and not r["checks"][0]["passed"]


def test_aggregate_metrics():
    results = [score_scenario(SPEC, good_run()), score_scenario(SPEC, {**good_run(), "ready": False})]
    s = aggregate(results)
    assert s["scenarios"] == 2 and s["scenario_pass_rate"] == 50.0
    assert s["promo_args_consistency"] == 100.0


def test_scenario_file_is_valid():
    path = Path(__file__).resolve().parents[1] / "evals" / "scenarios.yaml"
    spec = yaml.safe_load(path.read_text(encoding="utf-8"))
    ids = [s["id"] for s in spec["scenarios"]]
    assert len(ids) == len(set(ids)), "duplicate scenario IDs"
    allowed = {"final_action", "actions_any", "turn_expect", "fields", "fields_null", "ready",
               "expected_tools", "forbidden_tools", "reply_not_contains"}
    for s in spec["scenarios"]:
        assert s["turns"], s["id"]
        assert set(s.get("expect", {})) <= allowed, (s["id"], set(s["expect"]) - allowed)


def test_consistency_marks_stable_flaky_and_fail():
    from fcr_agent.evals.scoring import consistency
    ok = score_scenario(SPEC, good_run())
    bad = score_scenario(SPEC, {**good_run(), "ready": False})
    other = dict(score_scenario({**SPEC, "id": "U"}, {**good_run(), "ready": False}))
    c = consistency([ok, ok, ok, ok, bad, bad, other])
    assert c["T"]["runs"] == 6 and c["T"]["passes"] == 4 and c["T"]["status"] == "flaky"
    assert c["T"]["failed_checks"]["ready"]["count"] == 2
    assert c["U"]["status"] == "fail"
    assert consistency([ok, ok])["T"]["status"] == "stable_pass"
