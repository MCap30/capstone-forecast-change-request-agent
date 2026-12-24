"""Streamlit chat app for the Forecast Change Request Agent.

    streamlit run app.py
"""
from __future__ import annotations

import os

import streamlit as st
from dotenv import load_dotenv

from fcr_agent.agent.graph import build_graph, run_turn
from fcr_agent.agent.llm import get_llm
from fcr_agent.presentation import summary_rows
from fcr_agent.schema import RequestDraft
from fcr_agent.tools.submission import list_requests, submit_request

load_dotenv()
st.set_page_config(page_title="Forecast Change Request Agent", page_icon="📦", layout="wide")

WELCOME = (
    "Hi! Tell me about the forecast change you want to request: a promo, price change, listing gain or loss, "
    "new product, discontinuation or one-off order. English, Filipino or Taglish is fine.\n\n"
    "Example: *Promo sa Cheerios 18 oz sa Chain A, Feb 1-14, 20% off, expect +40%*"
)


@st.cache_resource
def get_graph():
    return build_graph(get_llm())


def new_request() -> None:
    st.session_state.agent = {}
    st.session_state.chat = [{"role": "assistant", "content": WELCOME}]
    st.session_state.submitted = None


if "agent" not in st.session_state:
    new_request()

if not os.getenv("OPENAI_API_KEY"):
    st.error("OPENAI_API_KEY is not set. Add it to `.env` (local) or to the Space secrets (deployed).")
    st.stop()

st.title("📦 Forecast Change Request Agent")
st.caption(
    "Prepares a complete, evidence-checked forecast change request for the demand planner. "
    "It does not change forecasts or approve requests."
)

chat_col, panel_col = st.columns([3, 2], gap="large")

# ---------------------------------------------------------------- chat
with chat_col:
    for m in st.session_state.chat:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])

    if prompt := st.chat_input("Describe your forecast change…"):
        st.session_state.chat.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
        with st.chat_message("assistant"):
            with st.spinner("Checking…"):
                try:
                    st.session_state.agent = run_turn(get_graph(), st.session_state.agent, prompt)
                    reply = st.session_state.agent["messages"][-1]["content"]
                except Exception as exc:  # keep the app alive; show a plain message, log the detail
                    reply = "Sorry, something went wrong while processing that. Please try again."
                    st.session_state.last_error = f"{type(exc).__name__}: {exc}"
            st.markdown(reply)
        st.session_state.chat.append({"role": "assistant", "content": reply})
        st.rerun()

# ---------------------------------------------------------------- request panel
with panel_col:
    state = st.session_state.agent
    draft_dict = state.get("draft") or {}
    draft = RequestDraft.model_validate(draft_dict)

    st.subheader("Request summary")
    if st.session_state.submitted:
        st.success(f"Submitted as **{st.session_state.submitted}**. The demand planner will review it.")

    labels = {"product": state.get("product_label"), "customer": state.get("customer_label")}
    rows = summary_rows(draft.model_dump(mode="json"), draft.required_fields(), labels)
    st.table({"Field": [r[0] for r in rows], "Value": [r[1] for r in rows]})

    evidence = state.get("evidence")
    if evidence and evidence.get("found"):
        lo, hi = evidence["typical_range_pct"]
        st.info(
            f"**Promo history** ({evidence['level']} level): median uplift **{evidence['median_uplift_pct']}%**, "
            f"typical range {lo}% to {hi}%, {evidence['comparable_weeks']} comparable weeks."
        )
    elif evidence:
        st.warning(evidence.get("reason", "No comparable promo history."))

    for w in (state.get("facts") or {}).get("warnings", []):
        st.warning(w["message"])

    missing = draft.missing_labels()
    if missing and not st.session_state.submitted:
        st.caption("Still needed: " + "; ".join(missing))

    ready = bool(state.get("ready")) and not st.session_state.submitted
    if st.button("✅ Submit request", type="primary", disabled=not ready, width="stretch"):
        result = submit_request(draft_dict, confirmed_by_user=True, evidence=evidence)
        if result["submitted"]:
            st.session_state.submitted = result["request_id"]
            st.session_state.chat.append({
                "role": "assistant",
                "content": f"Submitted as **{result['request_id']}**. The demand planner will review it in the next demand review.",
            })
        else:
            st.error(result["message"])
        st.rerun()

    st.button("➕ New request", on_click=new_request, width="stretch")

    with st.expander("Turn details (for testing)"):
        log = state.get("turn_log") or {}
        st.write({
            "action": log.get("action"),
            "tools": log.get("tools"),
            "fallback_tools": log.get("fallback_tools"),
            "number_guard_triggered": log.get("number_guard_triggered"),
            "latency_ms": log.get("latency_ms"),
        })
        if st.session_state.get("last_error"):
            st.code(st.session_state.last_error)

    with st.expander("Submitted requests"):
        reqs = list_requests()
        if reqs:
            st.dataframe(reqs, width="stretch", hide_index=True)
        else:
            st.caption("None yet.")
