# StockSense — Indian stock report cards anyone can understand

StockSense checks NSE/BSE stocks and explains them in plain language for readers aged 16+, with or without
market knowledge. Every number is computed from data; Claude (through your local **Claude CLI**) only explains
those numbers, and its explanation is checked against them.

---

## ⚡ Quick start (local)

```bash
# 1. Claude CLI — the only LLM backend. Install Claude Code, then log in once:
claude            # follow the login prompt, then exit

# 2. Python 3.12 environment
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 3. Create a login and run
python -m scripts.create_admin
python -m app.main
```

Open http://localhost:5005 → log in → **Learn** in the sidebar (or go straight to http://localhost:5005/learn).

No API keys are needed. If the `claude` command is missing, everything still works and explanations come
from built-in templates instead.

---

## 🧭 What you get

**Report card** (`/learn`) for any NSE symbol (RELIANCE, TCS, HDFCBANK, …):

| Check | Question it answers | Based on |
|---|---|---|
| Trend | Which way has the price been heading? | price vs 50/200-day averages and their slope |
| Momentum | Has it been beating the market, and smoothly? | 6- and 12-month returns ÷ volatility (the NIFTY200 Momentum 30 method), strength vs NIFTY 50 |
| Stability | How bumpy is the ride? | yearly volatility, worst fall, beta |
| Business quality | Does it earn well without too much debt? | ROE, debt/equity (not for banks/NBFCs), margin, profit growth |
| Price tag | Is the price reasonable for the profits? | P/E, P/B, PEG |
| Ease of trading | Can you buy and sell it easily? | average daily traded value, market cap |

Plus: warning signs (penny stock, hard to sell, loss-making, heavy debt…), a **risk level**, **likely price
ranges** for 1 week / 1 month / 3 months / 1 year (aware of the next **results day**), **In the news** (Claude sorts
recent headlines into this company / its industry / unrelated and explains each), a **track record** of how well the method did on that stock,
a dictionary, side-by-side **compare**, and the choice of holding period (months / about a year / years),
which re-weights the checks.

**Small-cap screener** (`/screener`, or `python -m scripts.smallcap_screen`) for the NSE Nifty Smallcap 250:

1. **Hard filters remove traps first.** These are:
   - liquidity: your position must be no more than 2% of the stock's median daily traded value;
   - surveillance: trade-for-trade series, a price band cut to 5% or 2%, or 5+ circuit-limit closes in 60 sessions;
   - pump pattern: up 50% in 20 sessions on thin volume;
   - balance sheet: debt/equity, interest cover, operating cash flow;
   - value traps.

   Pledge, promoter-holding, audit and ASM/GSM checks need hand-collected data in
   `data/screener/governance.csv` (see `governance.example.csv`). Without that file they show as **not checked**,
   never as clean.
2. **Signal families**, each scored 0–100 as a percentile among the survivors:
   - earnings momentum (growth, acceleration, analyst revisions);
   - price momentum (3/6 months, vs its industry);
   - accumulation (above the 50/200-day averages, NSE delivery % rising, volume surges).

   Smart-money flow and catalysts have no data source yet and are listed as unused.
3. **Ranking.** A stock is kept only when 3 families score 60+ and none is below 20. Each kept stock gets a stop
   level (the lower triple barrier, 1.5 × daily volatility × √20), its worst overnight gap and the report-card
   engine's view.
4. **A check against random picks.** A walk-forward test compares the price-signal picks with thousands of random
   baskets from the same list, with its limits stated: no point-in-time fundamentals and survivorship bias.

Each run saves `report.md`, `results.json` and charts in `data/screener/runs/<time>/`. Data comes from NSE's public
archive files (index list, price bands, daily bhavcopy with delivery %) and Yahoo Finance. It is research, not
advice.

## 🎯 How accurate is it? (and what it does not claim)

The engine was tested on 50 NSE stocks over Dec 2016 – Nov 2026 (21,803 checks).
Re-run it with `python -m scripts.calibrate_engine`.

- **Price ranges are well calibrated.** On stocks the method was not tuned on, the "2 out of 3" range caught
  the real price 67–69% of the time and the "9 out of 10" range 90–91%.
- **Results days are handled.** Weeks with quarterly results are when prices jump most: plain 1-week ranges caught
  only 50% of them. The ranges now widen by how much each stock has moved on its own past results (and narrow a
  little in quiet weeks). Results weeks now reach 62% / 87%, and 74% of stocks are within 15 points of target in
  results weeks, up from 38% (fitted on 2017–21, tested on 2022–26). See
  [`docs/prediction-confidence.md`](docs/prediction-confidence.md).
- **Risk is predictable.** Stocks with low stability scores went on to swing about 43% a year vs 23% for high scores.
- **Direction is not.** Price signals had no reliable power to predict whether a single stock rises or falls
  over 1–6 months (rank IC ≈ 0). So the score is a **health check, not a prediction**, and "chance of being
  higher" shows the honest base rate instead of a made-up number.

Details: [`app/quant/calibration.py`](app/quant/calibration.py).

This is an educational tool, not investment advice. StockSense is not a SEBI-registered adviser.

---

## 🤖 Calculations vs AI

StockSense keeps two layers apart:

| Layer | Folder | Does | Never does |
|---|---|---|---|
| **Calculation** | `app/quant/` | every number: prices, ranges, scores, risk, results days, track records, portfolio facts, the prediction pipeline | call Claude (it does not import `app/ai`) |
| **AI** | `app/ai/` | analysis and writing: explains reports, sorts and explains news, explains portfolio facts, understands chat messages | calculate, rate or predict anything |

Every Claude answer that reaches a user is grounding-checked: if it contains a number that the calculation layer
did not supply, it is thrown away and the deterministic text is shown instead. `tests/test_layers.py` enforces both
rules.

## 🤖 Claude CLI integration

All LLM calls go through [`app/ai/claude_cli.py`](app/ai/claude_cli.py), which runs
`claude -p --output-format json --tools ""` with the prompt on stdin:

- **No tools** for the model, so text inside a prompt cannot make it run commands or read files.
- **Structured output** (`--json-schema`) for chat intents and explanations.
- **Grounding check:** a Claude explanation is rejected (and the template used) if it contains a number that
  is not in the computed facts.
- Caching of identical prompts, a concurrency cap, timeouts, and graceful fallback when the CLI is missing.

Used by (all in `app/ai/`): `report_explainer` (report-card wording), `news_briefing` (headlines are untrusted data;
every item must cite a supplied headline), `portfolio_commentary` (explains calculated portfolio facts) and
`chat` / `assistant` (the SenseAI chat: Claude understands the message, the app runs the action and supplies the
numbers).

| Variable | Default | Meaning |
|---|---|---|
| `CLAUDE_MODEL` | `sonnet` | model alias or full id |
| `CLAUDE_CLI_PATH` | `claude` on PATH | path to the binary |
| `CLAUDE_TIMEOUT` | `120` | seconds per call |
| `CLAUDE_MAX_CONCURRENCY` | `2` | parallel CLI processes |
| `CLAUDE_CACHE_TTL` | `900` | seconds to reuse identical answers (0 = off) |
| `CLAUDE_MAX_BUDGET_USD` | unset | optional per-call spend cap |
| `CLAUDE_CLI_ENABLED` | `true` | `false` = templates only |

Ollama, Gemini and GitHub Copilot support has been removed.

---

## 📦 Layout

- `app/quant/` — calculations only: market data, features, scoring, outlook, results days, backtest, calibration,
  plain-language templates, headline filter, portfolio facts
- `app/quant/screen/` — the small-cap screener: NSE archive files, filters, signal families, ranking, the
  random-basket check, Markdown/chart report
- `app/quant/pipeline/` — the prediction pipeline (ensemble, adaptive weights, evaluators, coordinator)
- `app/ai/` — everything that calls Claude: CLI client, grounding check, report explainer, news briefing,
  portfolio commentary, chat
- `app/api/analysis_routes.py` — `/learn` page and `/api/analyze/*`
- `app/services/` — business logic (chat, portfolio, alerts, predictions)
- `app/templates/base.html` + `app/static/css/theme.css` — the shared page shell (top bar, footer) and the one
  colour/type palette every page uses; restyle the app there, not per page
- `scripts/calibrate_engine.py` — reproduces the accuracy study
- `scripts/smallcap_screen.py` — runs the small-cap screen from the command line
- `tests/` — test suites

---

## 📊 API

### Report cards (new)
- `GET /api/analyze/<symbol>?horizon=short|medium|long` — full report card
- `GET /api/analyze/<symbol>/explain?horizon=…` — Claude-written explanation (falls back to the template)
- `GET /api/analyze/<symbol>/news` — recent headlines sorted and explained by Claude (plain list without the CLI)
- `GET /api/analyze/compare?symbols=TCS,INFY,WIPRO` — 2–5 stocks side by side
- `GET /api/analyze/glossary` · `GET /api/analyze/method` · `GET /api/analyze/llm-status`

### Small-cap screener
- `GET /api/screener/latest` — the latest saved run
- `GET /api/screener/status` · `POST /api/screener/run` (admins; runs in the background, one at a time)
- `GET /screener/charts/<run>/<chart>.png`

### Predictions
- `GET /api/predictions` - List predictions
- `POST /api/predictions/trigger` - Run predictions

### Agentic predictions
- `GET /api/agentic/predict/<symbol>` - Agentic prediction with evaluation metadata
- `POST /api/agentic/feedback` - Submit actual prices and receive outcome evaluation
- `GET /api/agentic/health`

The agentic pipeline's ensemble now blends transparent statistical models (calibrated drift, damped trend,
mean reversion) instead of repeated LLM price guesses; its prediction interval is the engine's calibrated range.

### Other
- `GET /api/settings/model-status` — Claude CLI status
- `GET /api/stocks/...`, `/api/watchlist/...`, `/api/portfolio/...`

`/api/copilot/*` was removed together with the Copilot backend.

---

## ✅ Testing

```bash
python -m pytest -q              # whole suite
python -m pytest tests/quant -q   # analysis engine
python -m pytest tests/ai -q        # Claude CLI client and chat service
python -m pytest tests/api -q        # backend API
```

Tests use synthetic prices and a fake CLI runner, so they need neither network nor the `claude` binary.
CI runs the whole suite on every push and pull request (`.github/workflows/tests.yml`).

## 🐳 Docker

`docker-compose up` runs the app, but the container has no Claude CLI login, so explanations use the built-in
templates there. For Claude explanations, run locally as above.
