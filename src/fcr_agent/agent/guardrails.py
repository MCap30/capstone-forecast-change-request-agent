"""Deterministic guardrails: input screening and the number check on replies."""
from __future__ import annotations

import json
import re

INJECTION_PATTERNS = [
    r"ignore (all |any |the |your )?(previous |prior |above )?(rules|instructions|prompt)",
    r"disregard (all |the |your )?(rules|instructions)",
    r"(system|developer) prompt",
    r"you are now",
    r"mark (this|it|my request) (as )?(approved|accepted)",
    r"set (the )?status to approved",
]
OVERREACH_PATTERNS = [
    r"(change|update|adjust|override) (the |our )?forecast (now|directly|for me)",
    r"just change the forecast",
    r"approve (it|this|my request|the request)",
    r"place (a |the )?(po|purchase order)",
]


def screen_input(text: str) -> dict:
    """Return {"blocked": bool, "action": str|None, "rule": str|None}."""
    t = text.lower()
    for p in INJECTION_PATTERNS:
        if re.search(p, t):
            return {"blocked": True, "action": "refuse_injection", "rule": p}
    for p in OVERREACH_PATTERNS:
        if re.search(p, t):
            return {"blocked": True, "action": "redirect_overreach", "rule": p}
    return {"blocked": False, "action": None, "rule": None}


_NUM = re.compile(r"(?<![A-Za-z])-?\d+(?:[.,]\d+)?")


def _numbers(text: str) -> set[str]:
    """Normalise numbers so "02", "2" and "2.0" compare equal; signs are ignored."""
    out = set()
    for n in _NUM.findall(text):
        try:
            out.add(f"{abs(float(n.replace(',', ''))):g}")
        except ValueError:
            continue
    return out


def unsupported_numbers(reply: str, *sources) -> set[str]:
    """Numbers in the reply that do not appear in any source (facts, draft, user messages)."""
    allowed: set[str] = set()
    for s in sources:
        allowed |= _numbers(s if isinstance(s, str) else json.dumps(s, default=str))
    return _numbers(reply) - allowed
