"""
Market data tool.

Pulls ES/NQ futures snapshot + macro context (VIX, 10Y) from yfinance,
and computes higher timeframe levels (PDH/PDL, PWH/PWL, 20/50 EMA).

No API key needed — yfinance scrapes Yahoo Finance.
"""

from __future__ import annotations
import yfinance as yf
import pandas as pd

# Tickers we care about. Symbols are Yahoo Finance futures conventions.
SYMBOLS = {
    "ES": "ES=F",     # E-mini S&P 500 futures
    "NQ": "NQ=F",     # E-mini Nasdaq-100 futures
    "VIX": "^VIX",    # CBOE Volatility Index
    "10Y": "^TNX",    # 10-Year Treasury yield (as percentage * 10)
}


def _safe_round(x, places=2):
    """Round, returning None for NaN/None inputs so JSON serializes cleanly."""
    if x is None:
        return None
    try:
        if pd.isna(x):
            return None
        return round(float(x), places)
    except (TypeError, ValueError):
        return None


def get_futures_snapshot() -> dict:
    """
    Returns latest price, % change vs prior close, and overnight range
    (last ~16 hours of trading) for ES, NQ, VIX, and 10Y.

    Output shape:
    {
        "ES": {"price": 5921.5, "change_pct": 0.31, "overnight_high": 5928.0, "overnight_low": 5905.0},
        ...
    }
    """
    snapshot = {}
    for name, sym in SYMBOLS.items():
        try:
            ticker = yf.Ticker(sym)
            # Hourly bars for the overnight range
            hourly = ticker.history(period="2d", interval="1h")
            # Daily bars for prior close
            daily = ticker.history(period="5d", interval="1d")

            if hourly.empty or daily.empty:
                snapshot[name] = {"error": "no data"}
                continue

            latest_price = hourly["Close"].iloc[-1]
            # Prior trading day close (second to last row)
            prior_close = daily["Close"].iloc[-2] if len(daily) >= 2 else daily["Close"].iloc[-1]
            change_pct = ((latest_price - prior_close) / prior_close) * 100

            # Overnight range = last ~16 hourly bars (covers globex session)
            recent = hourly.tail(16)

            snapshot[name] = {
                "symbol": sym,
                "price": _safe_round(latest_price),
                "change_pct": _safe_round(change_pct),
                "overnight_high": _safe_round(recent["High"].max()),
                "overnight_low": _safe_round(recent["Low"].min()),
            }
        except Exception as e:
            snapshot[name] = {"error": str(e)}
    return snapshot


def get_htf_levels(symbol: str) -> dict:
    """
    Returns higher timeframe levels for a futures symbol.

    Args:
        symbol: Yahoo ticker like 'ES=F' or 'NQ=F'.

    Returns:
        {
            "symbol": "ES=F",
            "PDH": prior day high,
            "PDL": prior day low,
            "PDC": prior day close,
            "PWH": prior week high,
            "PWL": prior week low,
            "CWH": current (in-progress) week high,
            "CWL": current week low,
            "EMA20": 20-day EMA of close,
            "EMA50": 50-day EMA of close,
        }
    """
    try:
        ticker = yf.Ticker(symbol)
        daily = ticker.history(period="120d", interval="1d")
        if daily.empty or len(daily) < 50:
            return {"symbol": symbol, "error": "insufficient daily data"}

        # Prior day = second to last completed bar
        # (last bar may be today's incomplete session)
        prior_day = daily.iloc[-2]

        # Weekly resample. Friday-anchored is the convention for US markets.
        weekly = daily.resample("W-FRI").agg(
            {"High": "max", "Low": "min", "Close": "last"}
        )

        prior_week = weekly.iloc[-2] if len(weekly) >= 2 else None
        current_week = weekly.iloc[-1] if len(weekly) >= 1 else None

        # EMAs on daily closes
        ema20 = daily["Close"].ewm(span=20, adjust=False).mean().iloc[-1]
        ema50 = daily["Close"].ewm(span=50, adjust=False).mean().iloc[-1]

        return {
            "symbol": symbol,
            "PDH": _safe_round(prior_day["High"]),
            "PDL": _safe_round(prior_day["Low"]),
            "PDC": _safe_round(prior_day["Close"]),
            "PWH": _safe_round(prior_week["High"]) if prior_week is not None else None,
            "PWL": _safe_round(prior_week["Low"]) if prior_week is not None else None,
            "CWH": _safe_round(current_week["High"]) if current_week is not None else None,
            "CWL": _safe_round(current_week["Low"]) if current_week is not None else None,
            "EMA20": _safe_round(ema20),
            "EMA50": _safe_round(ema50),
        }
    except Exception as e:
        return {"symbol": symbol, "error": str(e)}


if __name__ == "__main__":
    # Quick smoke test
    import json
    print("Snapshot:")
    print(json.dumps(get_futures_snapshot(), indent=2))
    print("\nES HTF levels:")
    print(json.dumps(get_htf_levels("ES=F"), indent=2))
    print("\nNQ HTF levels:")
    print(json.dumps(get_htf_levels("NQ=F"), indent=2))
