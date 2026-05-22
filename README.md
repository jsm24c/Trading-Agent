# Nightshift Trader Brief

A pre-market briefing agent for ES (E-mini S&P 500) and NQ (E-mini Nasdaq-100) futures day traders.

The agent pulls overnight market data, today's US economic calendar, breaking financial news, and Polymarket FOMC odds — then synthesizes a structured Markdown brief. **It never predicts direction.** It surfaces the inputs; the trader decides.

---

## What it does

Every run, the agent:

1. **Pulls the overnight tape** — ES/NQ price + overnight range, VIX, 10Y yield.
2. **Computes HTF levels** — prior day H/L/C, prior week H/L, current week H/L, 20/50-day EMA for both ES and NQ.
3. **Fetches today's US economic events** — filters Finnhub's calendar to medium+ impact only.
4. **Searches overnight news** — last 24 hours from Reuters, Bloomberg, CNBC, FT, WSJ, MarketWatch.
5. **Reads Polymarket FOMC odds** — what retail prediction markets are pricing in for upcoming Fed decisions.
6. **Synthesizes a brief** in a fixed Markdown format.

Sample output:

```
# DAILY BRIEF — Friday, May 22, 2026

## OVERNIGHT TAPE
ES   5921.5  +0.31%   overnight range 5905.0–5928.0
NQ   21447.25  +0.52%   overnight range 21380.0–21475.0
VIX  14.8    10Y  4.31

## HTF LEVELS
ES   PDH 5934  PDL 5898  PWH 5952  PWL 5871  EMA20 5887  EMA50 5847
NQ   PDH 21510  PDL 21320  PWH 21680  PWL 21150  EMA20 21205  EMA50 20890
Currently: ES inside yesterday's range, NQ testing PDH from below.

## TODAY'S SCHEDULED EVENTS (ET)
08:30  Initial Jobless Claims  cons 215  prior 222   [medium]
10:00  Existing Home Sales     cons 4.15 prior 4.20  [medium]

## WHAT'S PRICED IN
- "Fed cuts 25bps in June": 68% implied per Polymarket ($1.2M 24h volume)
- "Fed holds in June": 30% implied per Polymarket

## OVERNIGHT NEWS THAT MATTERS
• BoJ official hinted at faster normalization; JPY +0.4% on the session — reuters.com
• OPEC+ reportedly adding 200k bpd of crude supply next quarter — bloomberg.com

## WHAT TO WATCH
• 08:30 — claims print, thin pre-cash liquidity
• ES key levels: above 5934, below 5898 / 5871
• NQ key levels: above 21510, below 21320 / 21150

## CONTEXT (not advice)
VIX 14.8 implies ~0.6% expected SPX move. Inside-day setup vs PDH/PDL on ES.
```

---

## Architecture

```
                 ┌────────────────────────────────┐
                 │           main.py              │
                 │   (CLI: parses args, prints)   │
                 └──────────────┬─────────────────┘
                                │
                 ┌──────────────▼─────────────────┐
                 │       agent/loop.py            │
                 │  (Gemini tool-use loop)        │
                 └──────────────┬─────────────────┘
                                │
       ┌────────────────────────┼────────────────────────┬───────────────────┐
       ▼                        ▼                        ▼                   ▼
┌─────────────┐         ┌──────────────┐         ┌──────────────┐    ┌──────────────┐
│market_data  │         │  calendar    │         │     news     │    │  polymarket  │
│  (yfinance) │         │  (Finnhub)   │         │   (Tavily)   │    │ (Gamma API)  │
└─────────────┘         └──────────────┘         └──────────────┘    └──────────────┘
```

The loop is classic ReAct:

```python
while not done:
    response = gemini.generate(messages, tools=TOOLS)
    if response has function_call parts:
        for each: execute, append function_response
    else:
        return final text
```

---

## Setup

### 1. Clone & install
```bash
git clone <this repo>
cd nightshift-trader-brief
python -m venv .venv
source .venv/bin/activate    # on Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Get API keys (all free tier)

| Service | Used for | Sign up | Free tier |
|---|---|---|---|
| Google AI Studio | LLM (Gemini 2.5 Flash) | https://aistudio.google.com/apikey | 1500 requests/day |
| Finnhub | Economic calendar | https://finnhub.io | 60 calls/min |
| Tavily | News search | https://tavily.com | 1000 searches/month |
| Polymarket | FOMC odds | — | Public API, no key |

### 3. Configure
```bash
cp .env.example .env
# edit .env with your keys
```

### 4. Run
```bash
python main.py
```

Save to a file:
```bash
python main.py --out briefs/brief_$(date +%Y-%m-%d).md
```

Cheaper/faster runs use the default `gemini-2.5-flash`. For slightly stronger synthesis:
```bash
python main.py --model gemini-2.5-pro
```

---

## Smoke-test individual tools

Each tool file is runnable standalone:

```bash
python -m tools.market_data    # futures snapshot + ES/NQ levels
python -m tools.calendar       # today's US events
python -m tools.news           # overnight financial news
python -m tools.polymarket     # FOMC prediction markets
```

This is the fastest way to debug — if a tool fails on its own, the agent will fail too.

---

## Cost

**$0 to run.** Gemini 2.5 Flash free tier is 1500 requests/day; a brief uses ~6-10 model calls (the agent loop). The other tools (Finnhub, Tavily, Polymarket) are all free-tier or public. One brief per trading day = ~30 API calls/month per provider, well under all free tier caps.

---

## Why no predictions?

Anyone can build a "AI says BUY!" tool. Traders don't trust them, and they shouldn't. This agent's job is to compress 45 minutes of pre-market info gathering into 10 seconds and hand the synthesized inputs to the human, who is the one with edge and accountability.

The "no predictions" rule is enforced two ways:
1. **Prompt-level**: the system prompt has explicit forbidden phrases and section headers are framed as observations (`WHAT TO WATCH`, not `WHAT TO EXPECT`).
2. **Format-level**: the brief has no "outlook" or "bias" section. There's literally no slot for a prediction to live in.

---

## Roadmap

- [ ] Compare Polymarket odds to CME FedWatch (institutional vs retail divergence = signal)
- [ ] Add prior session VWAP and volume profile POC to HTF levels
- [ ] Slack/Discord delivery
- [ ] Cron + email scheduler
- [ ] Backtest harness: did days flagged "thin liquidity near level" actually have wider intraday ranges?

---

## File structure

```
nightshift-trader-brief/
├── README.md
├── requirements.txt
├── .env.example
├── .gitignore
├── main.py                     # CLI entry point
├── agent/
│   ├── __init__.py
│   ├── loop.py                 # the agent loop (tool use)
│   └── prompts.py              # system prompt
└── tools/
    ├── __init__.py
    ├── market_data.py          # yfinance: futures + HTF levels
    ├── calendar.py             # Finnhub: economic calendar
    ├── news.py                 # Tavily: overnight news
    └── polymarket.py           # Polymarket gamma API: FOMC odds
```
