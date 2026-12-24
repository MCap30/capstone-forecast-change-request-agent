"""Chat with the agent in the terminal.

    python -m fcr_agent.cli

Commands: /submit  /draft  /reset  /quit
Needs OPENAI_API_KEY in .env. If LANGSMITH_API_KEY and LANGSMITH_TRACING=true are set,
every turn is traced in LangSmith automatically.
"""
from __future__ import annotations

import json
import logging

from dotenv import load_dotenv

from fcr_agent.agent.graph import build_graph, run_turn
from fcr_agent.agent.llm import get_llm
from fcr_agent.tools.submission import submit_request


def main() -> None:
    load_dotenv()
    logging.basicConfig(level=logging.WARNING)
    graph = build_graph(get_llm())
    state: dict = {}
    print("Forecast Change Request Agent. Describe your forecast change. Commands: /submit /draft /reset /quit\n")

    while True:
        try:
            text = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            continue
        if text == "/quit":
            break
        if text == "/reset":
            state = {}
            print("(new request)\n")
            continue
        if text == "/draft":
            print(json.dumps(state.get("draft", {}), indent=2, default=str), "\n")
            continue
        if text == "/submit":
            if not state.get("ready"):
                print("(not ready: the request is not complete yet)\n")
                continue
            result = submit_request(state["draft"], confirmed_by_user=True, evidence=state.get("evidence"))
            if result["submitted"]:
                print(f"Submitted as {result['request_id']}. The demand planner will review it.\n")
                state = {}
            else:
                print(f"Not submitted: {result['message']}\n")
            continue

        state = run_turn(graph, state, text)
        log = state.get("turn_log", {})
        print(f"\nAgent: {state['messages'][-1]['content']}")
        print(
            f"  [action={log.get('action')} tools={log.get('tools')} fallback={log.get('fallback_tools')} "
            f"number_guard={log.get('number_guard_triggered')} {log.get('latency_ms')} ms]\n"
        )


if __name__ == "__main__":
    main()
