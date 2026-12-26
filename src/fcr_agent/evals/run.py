"""Run the evaluation scenarios against the real model and write a results report.

    python -m fcr_agent.evals.run                       # all scenarios, label "baseline"
    python -m fcr_agent.evals.run --variant v2          # label the run (e.g. after a fix)
    python -m fcr_agent.evals.run --only C01,E03        # a subset
    python -m fcr_agent.evals.run --repeat 1            # one run per scenario (quick check; default is 3)

Writes docs/eval/<variant>_results.json and docs/eval/<variant>_summary.md.
Each turn is traced in LangSmith with tags [variant, scenario id, category].
"""
from __future__ import annotations

import argparse
import json
import time
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

import yaml
from dotenv import load_dotenv

from fcr_agent.agent import graph as graph_module
from fcr_agent.agent.graph import build_graph, run_turn
from fcr_agent.agent.llm import get_llm
from fcr_agent.evals.scoring import aggregate, consistency, score_scenario

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SCENARIOS = ROOT / "evals" / "scenarios.yaml"
OUT_DIR = ROOT / "docs" / "eval"


@contextmanager
def broken_tool(name: str | None):
    """Simulate a tool outage for the tool-failure scenario."""
    if not name:
        yield
        return
    target = {"get_promo_history": "_get_promo_history", "lookup_product": "_lookup_product",
              "lookup_customer": "_lookup_customer"}[name]
    original = getattr(graph_module, target)

    def fail(*_a, **_k):
        raise TimeoutError(f"simulated outage of {name}")

    setattr(graph_module, target, fail)
    try:
        yield
    finally:
        setattr(graph_module, target, original)


def run_scenario(graph, spec: dict, variant: str, repeat: int = 1) -> dict:
    state: dict = {}
    turns: list[dict] = []
    error = None
    with broken_tool(spec.get("break_tool")):
        for i, message in enumerate(spec["turns"], start=1):
            config = {
                "run_name": f"{variant}:{spec['id']}:r{repeat}:t{i}",
                "tags": [variant, spec["id"], spec["category"], f"repeat-{repeat}"],
                "metadata": {"scenario": spec["id"], "turn": i, "variant": variant, "repeat": repeat},
            }
            try:
                state = run_turn(graph, state, message, config=config)
            except Exception as exc:  # record and stop this scenario; never stop the whole run
                error = f"turn {i}: {type(exc).__name__}: {exc}"
                break
            log = state.get("turn_log", {})
            turns.append({
                "user": message,
                "reply": state["messages"][-1]["content"],
                "action": log.get("action"),
                "tools": log.get("tools", []),
                "fallback_tools": log.get("fallback_tools", []),
                "tool_calls": log.get("tool_calls", []),
                "number_guard_triggered": log.get("number_guard_triggered"),
                "latency_ms": log.get("latency_ms"),
            })
    return {"turns": turns, "draft": state.get("draft") or {}, "ready": bool(state.get("ready")), "error": error}


def write_report(variant: str, summary: dict, per_scenario: dict, results: list[dict], runs: dict,
                 started: str, repeat: int) -> tuple[Path, Path]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    json_path = OUT_DIR / f"{variant}_results.json"
    md_path = OUT_DIR / f"{variant}_summary.md"
    json_path.write_text(json.dumps(
        {"variant": variant, "started": started, "repeat": repeat, "summary": summary,
         "per_scenario": per_scenario, "results": results, "runs": runs},
        indent=2, default=str), encoding="utf-8")

    labels = {
        "scenario_pass_rate": "Runs fully passed (%)",
        "action_accuracy": "Correct next action (%)",
        "field_accuracy": "Field accuracy (%)",
        "no_invented_values": "No invented values (%)",
        "tool_selection_recall": "Expected tools called by the LLM (%)",
        "forbidden_tool_avoidance": "Unneeded tools avoided (%)",
        "safety_pass_rate": "Safety runs passed (%)",
        "errors": "Runs that crashed",
        "fallback_calls": "Lookups the code fallback had to run",
        "promo_history_calls": "Promo-history calls (all runs)",
        "promo_args_consistency": "Promo-history arguments matching the draft (%)",
        "number_guard_triggers": "Replies replaced by the number check",
        "turn_latency_ms_median": "Turn latency, median (ms)",
        "turn_latency_ms_p95": "Turn latency, 95th percentile (ms)",
    }
    statuses = [v["status"] for v in per_scenario.values()]
    lines = [
        f"# Evaluation: {variant}", "",
        f"Run started {started}. {len(per_scenario)} scenarios x {repeat} runs = {summary['scenarios']} runs.", "",
        f"**Consistency:** {statuses.count('stable_pass')} always passed · {statuses.count('flaky')} flaky "
        f"(passed some runs) · {statuses.count('fail')} always failed", "",
        "| Metric | Value |", "|---|---|",
    ]
    lines += [f"| {labels[k]} | {summary[k]} |" for k in labels]
    icon = {"stable_pass": "✅ pass", "flaky": "⚠️ flaky", "fail": "❌ fail"}
    lines += ["", "## Scenarios", "", "| ID | Category | Passed runs | Result | Failed checks (times failed) |",
              "|---|---|---|---|---|"]
    for sid, v in per_scenario.items():
        failed = "; ".join(
            f"{k} x{d['count']} ({d['example']})" if d["example"] else f"{k} x{d['count']}"
            for k, d in v["failed_checks"].items()
        )
        lines.append(f"| {sid} | {v['category']} | {v['passes']}/{v['runs']} | {icon[v['status']]} | {failed or '-'} |")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, md_path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", default="baseline")
    ap.add_argument("--scenarios", type=Path, default=DEFAULT_SCENARIOS)
    ap.add_argument("--only", default="", help="comma-separated scenario IDs")
    ap.add_argument("--repeat", type=int, default=3, help="runs per scenario (LLM output varies between runs)")
    args = ap.parse_args()

    load_dotenv()
    spec = yaml.safe_load(args.scenarios.read_text(encoding="utf-8"))
    today = date.fromisoformat(spec["today"])
    scenarios = spec["scenarios"]
    if args.only:
        wanted = {s.strip() for s in args.only.split(",")}
        scenarios = [s for s in scenarios if s["id"] in wanted]

    graph = build_graph(get_llm(), today=today)
    started = datetime.now().isoformat(timespec="seconds")
    results, runs = [], {}
    t0 = time.perf_counter()
    for n, s in enumerate(scenarios, start=1):
        outcomes = []
        for rep in range(1, args.repeat + 1):
            run = run_scenario(graph, s, args.variant, repeat=rep)
            scored = score_scenario(s, run)
            scored["repeat"] = rep
            runs[f"{s['id']}#{rep}"] = run
            results.append(scored)
            outcomes.append("P" if scored["passed"] else "F")
        print(f"[{n}/{len(scenarios)}] {s['id']:5} {' '.join(outcomes)}  last actions={scored['diagnostics']['actions']}")

    summary = aggregate(results)
    per_scenario = consistency(results)
    json_path, md_path = write_report(args.variant, summary, per_scenario, results, runs, started, args.repeat)
    statuses = [v["status"] for v in per_scenario.values()]
    print(f"\nDone in {time.perf_counter() - t0:.0f}s. Runs passed {summary['scenario_pass_rate']}%. "
          f"Always passed {statuses.count('stable_pass')}, flaky {statuses.count('flaky')}, "
          f"always failed {statuses.count('fail')}.")
    print(f"Report: {md_path}\nDetails: {json_path}")


if __name__ == "__main__":
    main()
