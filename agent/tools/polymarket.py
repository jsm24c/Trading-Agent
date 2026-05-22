"""
Polymarket prediction market tool.

Pulls live odds from Polymarket's public gamma API. No auth required.

Gamma API docs (community-documented):
  GET https://gamma-api.polymarket.com/markets

The trick with Polymarket is that market matching is messy — a single FOMC
meeting can have multiple related markets ("25bp cut", "50bp cut", "hold")
with slightly different question phrasings. We search broadly, filter
client-side, and rank by liquidity.
"""

from __future__ import annotations
import json
import requests
from typing import Optional

GAMMA_BASE = "https://gamma-api.polymarket.com"


def _parse_json_field(value):
    """
    Polymarket returns some fields as JSON-encoded strings rather than arrays.
    Example: outcomes = '["Yes", "No"]', outcomePrices = '["0.68", "0.32"]'.
    This helper handles both cases safely.
    """
    if value is None:
        return None
    if isinstance(value, (list, dict)):
        return value
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (json.JSONDecodeError, ValueError):
            return value
    return value


def search_markets(keyword: str, limit: int = 50) -> list[dict]:
    """
    Search active Polymarket markets containing a keyword in the question.

    Args:
        keyword: Term to filter on (case-insensitive substring match).
        limit: How many markets to pull from the API before filtering.

    Returns:
        List of matching market dicts, ranked by volume descending.
    """
    try:
        response = requests.get(
            f"{GAMMA_BASE}/markets",
            params={
                "active": "true",
                "closed": "false",
                "limit": limit,
                "order": "volume24hr",
                "ascending": "false",
            },
            timeout=15,
        )
        response.raise_for_status()
        all_markets = response.json()
    except requests.RequestException as e:
        return [{"error": f"Polymarket request failed: {e}"}]

    if not isinstance(all_markets, list):
        return []

    keyword_lower = keyword.lower()
    matches = []
    for m in all_markets:
        question = (m.get("question") or "").lower()
        slug = (m.get("slug") or "").lower()
        if keyword_lower in question or keyword_lower in slug:
            matches.append(m)

    # Format the matches into something the LLM can read.
    formatted = []
    for m in matches:
        outcomes = _parse_json_field(m.get("outcomes"))
        prices = _parse_json_field(m.get("outcomePrices"))

        # Pair outcomes with their implied probabilities
        odds = []
        if isinstance(outcomes, list) and isinstance(prices, list):
            for outcome, price in zip(outcomes, prices):
                try:
                    pct = round(float(price) * 100, 1)
                except (TypeError, ValueError):
                    pct = None
                odds.append({"outcome": outcome, "implied_pct": pct})

        formatted.append({
            "question": m.get("question"),
            "end_date": m.get("endDate"),
            "volume_24h": m.get("volume24hr"),
            "liquidity": m.get("liquidity"),
            "odds": odds,
            "url": f"https://polymarket.com/event/{m.get('slug', '')}" if m.get("slug") else None,
        })

    return formatted


def get_fomc_odds() -> dict:
    """
    Returns Polymarket markets related to upcoming Fed decisions.

    Searches for several common FOMC-related keywords and dedupes the
    results. The LLM gets a small set of the most relevant markets.
    """
    keywords = ["fed", "fomc", "interest rate", "rate cut", "rate hike"]
    seen_questions = set()
    combined = []

    for kw in keywords:
        results = search_markets(kw, limit=50)
        for r in results:
            q = r.get("question")
            if not q or q in seen_questions:
                continue
            seen_questions.add(q)
            combined.append(r)

    # Rank by 24h volume (more volume = more reliable price signal)
    def _vol(m):
        try:
            return float(m.get("volume_24h") or 0)
        except (TypeError, ValueError):
            return 0
    combined.sort(key=_vol, reverse=True)

    # Cap to top 6 — that's plenty for the brief
    return {"markets": combined[:6]}


if __name__ == "__main__":
    print(json.dumps(get_fomc_odds(), indent=2, default=str))
