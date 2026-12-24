"""LLM factory. Reads OPENAI_API_KEY and OPENAI_MODEL from the environment (.env)."""
from __future__ import annotations

import os

from dotenv import load_dotenv


def get_llm(temperature: float = 0.0):
    load_dotenv()
    from langchain_openai import ChatOpenAI  # imported here so tests run without the package configured

    return ChatOpenAI(
        model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
        temperature=temperature,
        timeout=30,
        max_retries=2,
    )
