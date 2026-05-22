"""
The agent loop — Gemini version.

Same ReAct pattern as before:

    while not done:
        response = gemini.generate(messages, tools=TOOLS)
        if response has function_call parts:
            execute them, append function_response parts
        else:
            return final text

Gemini's tool-use protocol differs from Anthropic's in a few specifics:
  - Tools are declared via types.FunctionDeclaration, not raw JSON schemas.
  - The model returns `function_call` parts inside content.parts.
  - You send tool results back as `function_response` parts with role="user".
  - The system prompt goes in GenerateContentConfig.system_instruction.

Free tier on gemini-2.5-flash: 15 RPM, 1500 RPD. More than enough for
one brief per trading day.
"""

from __future__ import annotations
import json
import os
from typing import Any

from google import genai
from google.genai import types

from tools import market_data, calendar as econ_calendar, news, polymarket
from agent.prompts import build_system_prompt


# Instantiate lazily so unit tests don't require a key
_client: genai.Client | None = None


def _get_client() -> genai.Client:
    global _client
    if _client is None:
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError(
                "GEMINI_API_KEY not set. Get one free at "
                "https://aistudio.google.com/apikey"
            )
        _client = genai.Client(api_key=api_key)
    return _client


# ---------------------------------------------------------------------------
# Tool declarations.
#
# Each FunctionDeclaration mirrors the tool signature. The `description`
# field is what the model reads to decide when to call the tool — write it
# like an API doc.
# ---------------------------------------------------------------------------
TOOL_DECLARATIONS = [
    types.FunctionDeclaration(
        name="get_futures_snapshot",
        description=(
            "Returns current price, % change vs prior close, and overnight "
            "range (high/low over last ~16 hours) for ES (E-mini S&P 500), "
            "NQ (E-mini Nasdaq-100), VIX, and 10Y Treasury yield. Call once "
            "at the start of every brief."
        ),
        parameters=types.Schema(
            type=types.Type.OBJECT,
            properties={},
        ),
    ),
    types.FunctionDeclaration(
        name="get_htf_levels",
        description=(
            "Returns higher timeframe reference levels for a futures symbol: "
            "prior day H/L/C, prior week H/L, current week H/L, 20-day EMA, "
            "50-day EMA. Call twice per brief, once for ES=F and once for NQ=F."
        ),
        parameters=types.Schema(
            type=types.Type.OBJECT,
            properties={
                "symbol": types.Schema(
                    type=types.Type.STRING,
                    description="Yahoo Finance ticker. Use 'ES=F' or 'NQ=F'.",
                ),
            },
            required=["symbol"],
        ),
    ),
    types.FunctionDeclaration(
        name="get_economic_calendar",
        description=(
            "Returns today's US economic events filtered to medium and high "
            "impact only (FOMC, CPI, PPI, NFP, PCE, retail sales, ISM, "
            "jobless claims, GDP, Fed speakers). Times in ET."
        ),
        parameters=types.Schema(type=types.Type.OBJECT, properties={}),
    ),
    types.FunctionDeclaration(
        name="get_overnight_news",
        description=(
            "Searches the last 24 hours of financial news from trusted "
            "sources (Reuters, Bloomberg, CNBC, FT, WSJ, MarketWatch). "
            "Use a focused query, or omit query for broad macro sweep."
        ),
        parameters=types.Schema(
            type=types.Type.OBJECT,
            properties={
                "query": types.Schema(
                    type=types.Type.STRING,
                    description="Search query. Optional — defaults to broad macro.",
                ),
            },
        ),
    ),
    types.FunctionDeclaration(
        name="get_polymarket_fomc_odds",
        description=(
            "Returns live Polymarket prediction-market odds for upcoming "
            "Fed decisions (rate cuts, hikes, holds). Implied probabilities "
            "are derived from market prices. Tells the brief what's already "
            "priced in by retail prediction markets."
        ),
        parameters=types.Schema(type=types.Type.OBJECT, properties={}),
    ),
]

TOOLS = [types.Tool(function_declarations=TOOL_DECLARATIONS)]


# ---------------------------------------------------------------------------
# Tool execution dispatch.
# ---------------------------------------------------------------------------
def execute_tool(name: str, args: dict) -> dict:
    """Route a function_call to the matching Python function."""
    try:
        if name == "get_futures_snapshot":
            return market_data.get_futures_snapshot()
        if name == "get_htf_levels":
            return market_data.get_htf_levels(args["symbol"])
        if name == "get_economic_calendar":
            return econ_calendar.get_economic_calendar()
        if name == "get_overnight_news":
            return news.get_overnight_news(query=args.get("query"))
        if name == "get_polymarket_fomc_odds":
            return polymarket.get_fomc_odds()
        return {"error": f"unknown tool: {name}"}
    except Exception as e:
        # Never let a tool exception crash the loop — return the error so
        # the model can decide what to do with the gap.
        return {"error": f"{type(e).__name__}: {e}"}


def _coerce_args(raw: Any) -> dict:
    """Convert Gemini's function_call.args (a MapField) into a plain dict."""
    if raw is None:
        return {}
    try:
        return dict(raw)
    except (TypeError, ValueError):
        return {}


# ---------------------------------------------------------------------------
# Main loop.
# ---------------------------------------------------------------------------
def run_brief(
    model: str = "gemini-2.5-flash",
    max_iterations: int = 12,
    verbose: bool = True,
) -> str:
    """
    Run the agent loop and return the final Markdown brief.

    Args:
        model: Gemini model string. Defaults to gemini-2.5-flash (free tier).
               Use 'gemini-2.5-pro' for slightly stronger synthesis.
        max_iterations: Safety cap on tool-use rounds.
        verbose: Print tool calls as they happen.
    """
    client = _get_client()
    system_prompt = build_system_prompt()

    config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        tools=TOOLS,
        temperature=0.3,  # low — we want consistent, factual output
    )

    # Conversation history. Gemini uses Content objects with role + parts.
    contents: list[types.Content] = [
        types.Content(
            role="user",
            parts=[types.Part.from_text(
                text="Produce today's pre-market brief for ES and NQ traders. "
                     "Use all relevant tools, then return only the final brief."
            )],
        )
    ]

    for iteration in range(max_iterations):
        response = client.models.generate_content(
            model=model,
            contents=contents,
            config=config,
        )

        # Gemini's response has candidates[0].content.parts.
        # Each part can be text, function_call, or function_response.
        candidate = response.candidates[0]
        parts = candidate.content.parts or []

        # Pull out any function_call parts
        function_calls = [p.function_call for p in parts if p.function_call]

        # Termination: no more tool calls means the model is done
        if not function_calls:
            text_chunks = [p.text for p in parts if getattr(p, "text", None)]
            return "\n".join(text_chunks).strip()

        # Echo the model's response back into the conversation
        contents.append(candidate.content)

        # Execute each function call and collect the responses
        response_parts = []
        for fc in function_calls:
            args = _coerce_args(fc.args)
            if verbose:
                print(f"  [{iteration + 1}] → {fc.name}({json.dumps(args)})")
            result = execute_tool(fc.name, args)
            response_parts.append(
                types.Part.from_function_response(
                    name=fc.name,
                    # Gemini expects the response wrapped in a dict so it can
                    # carry arbitrary structured data. We put it under "result".
                    response={"result": result},
                )
            )

        contents.append(types.Content(role="user", parts=response_parts))

    return "[ERROR] Brief generation exceeded max_iterations."
