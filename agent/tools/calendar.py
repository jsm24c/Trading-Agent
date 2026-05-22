"""
Economic calendar tool.

Pulls today's US economic events from Finnhub's free tier and filters
to medium + high impact only.

Free tier: 60 calls/minute. Plenty for daily briefs.
Sign up: https://finnhub.io
"""

from __future__ import annotations
import os
import requests
from datetime import date, datetime
from typing import Optional

FINNHUB_URL = "https://finnhub.io/api/v1/calendar/economic"


def _format_time(time_str: Optional[str]) -> str:
    """Finnhub returns 'YYYY-MM-DD HH:MM:SS'. We want 'HH:MM' in ET."""
    if not time_str or len(time_str) < 16:
        return "TBD"
    try:
        # Finnhub times are in ET already for US events.
        return time_str[11:16]
    except Exception:
        return "TBD"


def get_economic_calendar(target_date: Optional[str] = None) -> dict:
    """
    Returns medium+ impact US economic events for target_date.

    Args:
        target_date: ISO date string 'YYYY-MM-DD'. Defaults to today.

    Returns:
        {
            "date": "2026-05-22",
            "events": [
                {
                    "time": "08:30",
                    "event": "Initial Jobless Claims",
                    "impact": "medium",
                    "estimate": 215,
                    "prev": 222,
                    "actual": null,
                    "unit": "K"
                },
                ...
            ]
        }
    """
    api_key = os.getenv("FINNHUB_API_KEY")
    if not api_key:
        return {"error": "FINNHUB_API_KEY not set in environment"}

    if target_date is None:
        target_date = date.today().isoformat()

    try:
        response = requests.get(
            FINNHUB_URL,
            params={"from": target_date, "to": target_date, "token": api_key},
            timeout=10,
        )
        response.raise_for_status()
        payload = response.json()
    except requests.RequestException as e:
        return {"error": f"Finnhub request failed: {e}"}

    raw_events = payload.get("economicCalendar", []) or []

    # Filter: US only, impact medium or high
    filtered = []
    for e in raw_events:
        if e.get("country") != "US":
            continue
        if e.get("impact") not in ("high", "medium"):
            continue
        filtered.append({
            "time": _format_time(e.get("time")),
            "event": e.get("event"),
            "impact": e.get("impact"),
            "estimate": e.get("estimate"),
            "prev": e.get("prev"),
            "actual": e.get("actual"),
            "unit": e.get("unit", ""),
        })

    # Sort by time string (TBD goes last)
    filtered.sort(key=lambda x: (x["time"] == "TBD", x["time"]))

    return {"date": target_date, "events": filtered}


if __name__ == "__main__":
    import json
    from dotenv import load_dotenv
    load_dotenv()
    print(json.dumps(get_economic_calendar(), indent=2))
