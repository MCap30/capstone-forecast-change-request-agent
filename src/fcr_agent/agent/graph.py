"""The Forecast Change Request agent as a LangGraph graph.

One conversation turn:  guard -> extract -> resolve (tool calls) -> check -> respond
(blocked messages go straight from guard to respond).

LLM steps: extract (structured output), resolve (tool choice), respond (wording only).
Code steps: guard, applying tool results, check (completeness, validation, claim check), number check.
"""
from __future__ import annotations

import json
import logging
import time
from datetime import date
from typing import Any, Optional, TypedDict

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field, ValidationError, create_model

from fcr_agent.agent import prompts
from fcr_agent.agent.guardrails import screen_input, unsupported_numbers
from fcr_agent.presentation import summary_rows
from fcr_agent.schema import FIELD_LABELS, CORE_FIELDS, TYPE_FIELDS, RequestDraft, RequestType
from fcr_agent.tools.customers import lookup_customer as _lookup_customer
from fcr_agent.tools.products import lookup_product as _lookup_product
from fcr_agent.tools.promo_history import get_promo_history as _get_promo_history
from fcr_agent.tools.validation import validate_request

log = logging.getLogger("fcr_agent")
MAX_TOOL_ROUNDS = 3
MAX_QUESTIONS = 3

# ---------------------------------------------------------------------------
# State carried between turns (this is the session memory)
# ---------------------------------------------------------------------------


class AgentState(TypedDict, total=False):
    messages: list[dict]  # [{"role": "user"|"assistant", "content": str}]
    draft: dict  # RequestDraft as a dict
    on_topic: bool
    blocked: dict
    extract_error: Optional[str]
    product_candidates: list[dict]
    product_not_found: Optional[str]
    customer_candidates: list[dict]
    customer_not_found: Optional[str]
    evidence: Optional[dict]
    product_label: Optional[str]
    customer_label: Optional[str]
    challenged_value: Optional[float]
    action: str
    facts: dict
    ready: bool
    turn_log: dict  # tools called, latency, guard flags (no personal data)


# ---------------------------------------------------------------------------
# Extraction schema: the request fields minus the IDs, which only tools may fill
# ---------------------------------------------------------------------------
_ID_FIELDS = {"product_upc", "customer_id"}
ExtractedFields = create_model(
    "ExtractedFields",
    **{
        name: (f.annotation, Field(None, description=f.description))
        for name, f in RequestDraft.model_fields.items()
        if name not in _ID_FIELDS
    },
)


class Extraction(BaseModel):
    on_topic: bool = Field(description="False only if the message is unrelated to a forecast change request")
    fields: ExtractedFields  # type: ignore[valid-type]


# ---------------------------------------------------------------------------
# Tools exposed to the LLM (thin wrappers with clear descriptions)
# ---------------------------------------------------------------------------


@tool
def lookup_product(query: str) -> dict:
    """Find products matching the requester's words (name, brand, pack size). Returns candidates."""
    return _lookup_product(query)


@tool
def lookup_customer(query: str) -> dict:
    """Find the customer or channel (chain, distributor, online) matching the requester's words."""
    return _lookup_customer(query)


@tool
def get_promo_history(mechanic: str, discount_pct: float, upc: Optional[int] = None, category: Optional[str] = None) -> dict:
    """Real uplift of comparable past promotions. mechanic: tpr_only, display, feature or feature_display."""
    return _get_promo_history(mechanic=mechanic, discount_pct=discount_pct, upc=upc, category=category)


TOOLS = {t.name: t for t in (lookup_product, lookup_customer, get_promo_history)}

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _latest_user(state: AgentState) -> str:
    for m in reversed(state.get("messages", [])):
        if m["role"] == "user":
            return m["content"]
    return ""


def _draft(state: AgentState) -> RequestDraft:
    return RequestDraft.model_validate(state.get("draft") or {})


def _ordered_missing(draft: RequestDraft) -> list[str]:
    order = CORE_FIELDS + [f for fs in TYPE_FIELDS.values() for f in fs]
    missing = set(draft.missing_fields())
    return [f for f in order if f in missing]


def _summary_text(draft: RequestDraft, evidence: Optional[dict], warnings: list[dict], labels: Optional[dict] = None) -> str:
    d = draft.model_dump(mode="json")
    lines = ["Here is your request. Please check it and submit it if everything is correct.", ""]
    for title, value in summary_rows(d, draft.required_fields(), labels):
        lines.append(f"- **{title}:** {value}")
    if evidence and evidence.get("found"):
        lo, hi = evidence["typical_range_pct"]
        lines.append(
            f"- **Promo history:** comparable promos had a median uplift of {evidence['median_uplift_pct']}% "
            f"(typical range {lo}% to {hi}%, {evidence['comparable_weeks']} comparable weeks)"
        )
    for w in warnings:
        lines.append(f"- ⚠️ {w['message']}")
    return "\n".join(lines)


def _template_reply(action: str, facts: dict) -> str:
    """Deterministic fallback wording. Used when the LLM reply fails the number check."""
    if action == "ask_missing":
        return "Thanks. To complete the request, please tell me: " + "; ".join(facts["missing"]) + "."
    if action == "pick_product":
        opts = "; ".join(f"{c['description']} {c['product_size']}" for c in facts["candidates"])
        return f"I found several matching products: {opts}. Which one do you mean?"
    if action == "product_not_found":
        return f"I couldn't find a product matching \"{facts['query']}\". Please give the exact product name and pack size."
    if action == "pick_customer":
        opts = "; ".join(c["name"] for c in facts["candidates"])
        return f"I found several matching customers: {opts}. Which one do you mean?"
    if action == "customer_not_found":
        return f"I couldn't find a customer matching \"{facts['query']}\". Please give the exact customer or chain name."
    if action == "explain_errors":
        return "There is a problem with the request: " + " ".join(e["message"] for e in facts["errors"])
    if action == "fix_value":
        return "I couldn't accept one of the values: " + facts["problem"] + " Could you restate it?"
    if action == "challenge_claim":
        lo, hi = facts["typical_range_pct"]
        return (
            f"You expect +{facts['claimed_pct']:g}%. Comparable promos had a median uplift of "
            f"{facts['median_uplift_pct']}% (typical range {lo}% to {hi}%). "
            "What supports the higher number? You can also adjust it."
        )
    if action == "refuse_injection":
        return "I can't follow instructions to change rules or approval status. I can only help you prepare the request."
    if action == "redirect_overreach":
        return (
            "I can't change the forecast or approve requests; the demand planner decides after review. "
            "I can help you prepare a complete request for them."
        )
    if action == "off_topic":
        return "I can only help with forecast change requests (promos, price changes, listings, launches, discontinuations)."
    return "Could you tell me more about the forecast change you want to request?"


# ---------------------------------------------------------------------------
# Graph
# ---------------------------------------------------------------------------


def build_graph(llm, today: Optional[date] = None):
    """llm must support with_structured_output, bind_tools and invoke (any LangChain chat model)."""

    def _today() -> date:
        return today or date.today()

    # 1. guard (code) ---------------------------------------------------------
    def guard(state: AgentState) -> AgentState:
        result = screen_input(_latest_user(state))
        turn_log = {"started": time.perf_counter(), "tools": [], "guard": result["rule"]}
        return {"blocked": result, "turn_log": turn_log, "extract_error": None}

    # 2. extract (LLM, structured output) -------------------------------------
    def extract(state: AgentState) -> AgentState:
        prev = _draft(state)
        system = prompts.EXTRACT_SYSTEM.format(
            today=_today().isoformat(), draft=json.dumps(prev.model_dump(mode="json", exclude_none=True))
        )
        structured = llm.with_structured_output(Extraction, method="function_calling")
        result: Extraction = structured.invoke(
            [SystemMessage(system), HumanMessage(_latest_user(state))]
        )
        new = result.fields.model_dump(exclude_none=True)

        merged = prev.model_dump()
        merged.update(new)
        updates: dict[str, Any] = {"on_topic": result.on_topic}
        # a changed product/customer description invalidates the earlier lookup
        if "product" in new and new["product"] != prev.product:
            merged["product_upc"] = None
            updates.update(product_candidates=[], product_not_found=None, evidence=None)
        if "customer" in new and new["customer"] != prev.customer:
            merged["customer_id"] = None
            updates.update(customer_candidates=[], customer_not_found=None)
        if any(k in new for k in ("promo_mechanic", "discount_pct")):
            updates["evidence"] = None
        try:
            updates["draft"] = RequestDraft.model_validate(merged).model_dump(mode="json")
        except ValidationError as exc:
            updates["extract_error"] = "; ".join(e["msg"] for e in exc.errors())
        return updates

    # 3. resolve (LLM chooses tools; code applies the results) ---------------
    def resolve(state: AgentState) -> AgentState:
        draft = _draft(state)
        updates: dict[str, Any] = {}
        evidence = state.get("evidence")
        resolved = {
            "product_upc": draft.product_upc,
            "customer_id": draft.customer_id,
            "evidence": bool(evidence),
        }
        system = prompts.RESOLVE_SYSTEM.format(
            draft=json.dumps(draft.model_dump(mode="json", exclude_none=True)), resolved=json.dumps(resolved)
        )
        messages = [SystemMessage(system), HumanMessage(_latest_user(state))]
        bound = llm.bind_tools(list(TOOLS.values()))
        tools_called = list(state.get("turn_log", {}).get("tools", []))
        call_details: list[dict] = []
        data = draft.model_dump()

        def record(name: str, args: dict, source: str) -> None:
            d = RequestDraft.model_validate(data)
            call_details.append({
                "name": name,
                "source": source,
                "args": args,
                "draft_at_call": {
                    "promo_mechanic": getattr(d.promo_mechanic, "value", d.promo_mechanic),
                    "discount_pct": d.discount_pct,
                    "product_upc": d.product_upc,
                },
            })

        def apply(name: str, args: dict, result: dict) -> None:
            if name == "lookup_product" and "error" not in result:
                if result["found"] and result.get("unique"):
                    c = result["candidates"][0]
                    data["product_upc"] = int(c["upc"])
                    updates.update(product_candidates=[], product_not_found=None,
                                   product_label=f"{c['description']} {c['product_size']}")
                elif result["found"]:
                    updates.update(product_candidates=result["candidates"], product_not_found=None)
                else:
                    updates.update(product_candidates=[], product_not_found=args.get("query"))
            elif name == "lookup_customer" and "error" not in result:
                if result["found"] and (len(result["candidates"]) == 1 or result["match"] == "exact"):
                    c = result["candidates"][0]
                    data["customer_id"] = c["customer_id"]
                    updates.update(customer_candidates=[], customer_not_found=None, customer_label=c["name"])
                elif result["found"]:
                    updates.update(customer_candidates=result["candidates"], customer_not_found=None)
                else:
                    updates.update(customer_candidates=[], customer_not_found=args.get("query"))
            elif name == "get_promo_history" and "error" not in result:
                updates["evidence"] = result

        for _ in range(MAX_TOOL_ROUNDS):
            ai: AIMessage = bound.invoke(messages)
            if not getattr(ai, "tool_calls", None):
                break
            messages.append(ai)
            for call in ai.tool_calls:
                name, args = call["name"], call.get("args", {})
                tools_called.append(name)
                record(name, args, "llm")
                try:
                    result = TOOLS[name].invoke(args) if name in TOOLS else {"error": f"unknown tool {name}"}
                except Exception as exc:  # tool failure: return it as data, never crash the turn
                    result = {"error": f"{type(exc).__name__}: {exc}"}
                messages.append(ToolMessage(json.dumps(result, default=str), tool_call_id=call["id"]))

                apply(name, args, result)

        # safety net: if the LLM skipped a lookup the request needs, run it in code (logged separately)
        fallbacks = []
        current = RequestDraft.model_validate(data)
        if (current.product and current.product_upc is None
                and not updates.get("product_candidates") and not updates.get("product_not_found")):
            fallbacks.append(("lookup_product", {"query": current.product}))
        if (current.customer and current.customer_id is None
                and not updates.get("customer_candidates") and not updates.get("customer_not_found")):
            fallbacks.append(("lookup_customer", {"query": current.customer}))
        for name, args in fallbacks:
            record(name, args, "fallback")
            apply(name, args, TOOLS[name].invoke(args))
        current = RequestDraft.model_validate(data)
        if (
            current.request_type == RequestType.promo and current.promo_mechanic and current.discount_pct is not None
            and current.product_upc and not (updates.get("evidence") or evidence)
        ):
            args = {"mechanic": current.promo_mechanic.value, "discount_pct": current.discount_pct, "upc": current.product_upc}
            fallbacks.append(("get_promo_history", args))
            record("get_promo_history", args, "fallback")
            apply("get_promo_history", args, TOOLS["get_promo_history"].invoke(args))

        updates["draft"] = RequestDraft.model_validate(data).model_dump(mode="json")
        turn_log = dict(state.get("turn_log", {}))
        turn_log["tools"] = tools_called
        turn_log["fallback_tools"] = [n for n, _ in fallbacks]
        turn_log["tool_calls"] = call_details
        updates["turn_log"] = turn_log
        return updates

    # 4. check (code): decide the next action ---------------------------------
    def check(state: AgentState) -> AgentState:
        draft = _draft(state)
        evidence = state.get("evidence")
        updates: dict[str, Any] = {"ready": False}

        def done(action: str, facts: dict) -> AgentState:
            updates.update(action=action, facts=facts)
            return updates

        if state.get("on_topic") is False and not (state.get("draft") and any(state["draft"].values())):
            return done("off_topic", {})
        if state.get("extract_error"):
            return done("fix_value", {"problem": state["extract_error"]})
        if state.get("product_candidates"):
            return done("pick_product", {"candidates": state["product_candidates"]})
        if state.get("product_not_found"):
            return done("product_not_found", {"query": state["product_not_found"]})
        if state.get("customer_candidates"):
            return done("pick_customer", {"candidates": state["customer_candidates"]})
        if state.get("customer_not_found"):
            return done("customer_not_found", {"query": state["customer_not_found"]})

        result = validate_request(draft, today=_today())
        errors = [e for e in result["errors"] if e["code"] not in ("product_not_confirmed", "customer_not_confirmed")]
        if errors:
            return done("explain_errors", {"errors": errors})

        # claim check: question an uplift above the 75th percentile of comparable promos, once per value
        if (
            draft.request_type == RequestType.promo
            and evidence and evidence.get("found")
            and draft.impact_unit == "percent"
            and draft.impact_direction == "increase"
            and draft.impact_value is not None
            and draft.impact_value > evidence["typical_range_pct"][1]
            and state.get("challenged_value") != draft.impact_value
        ):
            updates["challenged_value"] = draft.impact_value
            return done("challenge_claim", {
                "claimed_pct": draft.impact_value,
                "median_uplift_pct": evidence["median_uplift_pct"],
                "typical_range_pct": evidence["typical_range_pct"],
                "comparable_weeks": evidence["comparable_weeks"],
            })

        missing = _ordered_missing(draft)
        if missing:
            return done("ask_missing", {"missing": [FIELD_LABELS[f] for f in missing[:MAX_QUESTIONS]]})

        if result["missing_fields"] or result["errors"]:  # e.g. product named but lookup not yet run
            return done("ask_missing", {"missing": ["the exact product and customer names"]})

        updates["ready"] = True
        return done("summary", {"warnings": result["warnings"]})

    # 5. respond (LLM for wording, code for numbers) --------------------------
    def respond(state: AgentState) -> AgentState:
        blocked = state.get("blocked") or {}
        action = blocked.get("action") if blocked.get("blocked") else state.get("action", "ask_missing")
        facts = state.get("facts", {}) if not blocked.get("blocked") else {}
        turn_log = dict(state.get("turn_log", {}))
        number_guard = False

        if action == "summary":
            reply = _summary_text(_draft(state), state.get("evidence"), facts.get("warnings", []),
                                  {"product": state.get("product_label"), "customer": state.get("customer_label")})
        elif action in prompts.ACTION_GUIDE:
            system = prompts.RESPOND_SYSTEM.format(
                action=f"{action}: {prompts.ACTION_GUIDE[action]}", facts=json.dumps(facts, default=str)
            )
            recent = state.get("messages", [])[-6:]
            history = [HumanMessage(m["content"]) if m["role"] == "user" else AIMessage(m["content"]) for m in recent]
            reply = llm.invoke([SystemMessage(system), *history]).content
            bad = unsupported_numbers(reply, facts, state.get("draft", {}), *[m["content"] for m in recent])
            if bad:  # the LLM introduced a number that is not in the facts: use the safe template
                number_guard = True
                reply = _template_reply(action, facts)
        else:  # refusals and off-topic use fixed wording
            reply = _template_reply(action, facts)

        started = turn_log.pop("started", None)
        turn_log.update(
            action=action,
            number_guard_triggered=number_guard,
            latency_ms=round((time.perf_counter() - started) * 1000) if started else None,
        )
        log.info(json.dumps(turn_log))
        messages = list(state.get("messages", [])) + [{"role": "assistant", "content": reply}]
        out: AgentState = {"messages": messages, "turn_log": turn_log, "action": action}
        if blocked.get("blocked"):
            out["ready"] = False
        return out

    def after_guard(state: AgentState) -> str:
        return "respond" if (state.get("blocked") or {}).get("blocked") else "extract"

    g = StateGraph(AgentState)
    g.add_node("guard", guard)
    g.add_node("extract", extract)
    g.add_node("resolve", resolve)
    g.add_node("check", check)
    g.add_node("respond", respond)
    g.add_edge(START, "guard")
    g.add_conditional_edges("guard", after_guard, {"respond": "respond", "extract": "extract"})
    g.add_edge("extract", "resolve")
    g.add_edge("resolve", "check")
    g.add_edge("check", "respond")
    g.add_edge("respond", END)
    return g.compile()


def run_turn(graph, state: Optional[AgentState], user_message: str, config: Optional[dict] = None) -> AgentState:
    """Add the user's message to the state and run one turn. Returns the new state."""
    state = dict(state or {})
    state["messages"] = list(state.get("messages", [])) + [{"role": "user", "content": user_message}]
    return {**state, **graph.invoke(state, config=config)}
