"""
Overnight news tool.

Searches financial news from the last 24 hours via Tavily, restricted to
trusted financial sources to keep noise low.

Free tier: 1000 searches/month. Plenty for one brief per trading day.
Sign up: https://tavily.com
"""

from __future__ import annotations
import os
import requests
from typing import Optional

TAVILY_URL = "https://api.tavily.com/search"

# Restrict to high-signal financial publications.
# This is the single most important config — junk sources = junk briefs.
FINANCIAL_DOMAINS = [
    "reuters.com",
    "bloomberg.com",
    "cnbc.com",
    "ft.com",
    "wsj.com",
    "marketwatch.com",
    "barrons.com",
    "axios.com",
    "apnews.com",
]


def get_overnight_news(
    query: Optional[str] = None,
    max_results: int = 8,
) -> dict:
    """
    Returns financial news from the last day matching the query.

    Args:
        query: Search terms. Defaults to a broad macro query.
        max_results: Cap on returned articles (1-15).

    Returns:
        {
            "query": "...",
            "articles": [
                {"title": ..., "url": ..., "content": "first 400 chars...", "published": "..."},
                ...
            ]
        }
    """
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        return {"error": "TAVILY_API_KEY not set in environment"}

    if query is None:
        query = "S&P 500 Nasdaq futures Federal Reserve Treasury yields overnight"

    try:
        response = requests.post(
            TAVILY_URL,
            json={
                "api_key": api_key,
                "query": query,
                "topic": "news",
                "time_range": "day",
                "max_results": min(max(max_results, 1), 15),
                "include_domains": FINANCIAL_DOMAINS,
                "include_answer": False,
            },
            timeout=20,
        )
        response.raise_for_status()
        payload = response.json()
    except requests.RequestException as e:
        return {"error": f"Tavily request failed: {e}"}

    articles = []
    for r in payload.get("results", []):
        # Trim content. The LLM doesn't need the full article — just enough
        # to know what happened. This also saves a ton of input tokens.
        content = (r.get("content") or "")[:400]
        articles.append({
            "title": r.get("title"),
            "url": r.get("url"),
            "content": content,
            "published": r.get("published_date"),
        })

    return {"query": query, "articles": articles}


if __name__ == "__main__":
    import json
    from dotenv import load_dotenv
    load_dotenv()
    print(json.dumps(get_overnight_news(), indent=2))
