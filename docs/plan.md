# StockSense — Agent Context Plan

> This document is a reference for Claude Sonnet (and other AI agents) working on the StockSense repository.
> It summarises the project structure, conventions, key subsystems, and guardrails needed to make safe, well-scoped changes.

---

## 1. What Is StockSense?

StockSense is a **Flask-based AI-powered stock prediction platform** focused on Indian equity markets (NSE/BSE).  
It combines:

- Results-day-aware price ranges and a Claude-sorted news briefing (see `docs/prediction-confidence.md`)
- A calibrated analysis engine (`app/quant/`) that turns a ticker into a beginner-friendly report card
- LLM explanations via the **local Claude CLI** (`claude -p`), the only LLM backend (`app/ai/claude_cli.py`)
- A multi-agent prediction pipeline with pre-serve and post-outcome evaluator agents
- Real-time WebSocket price streaming (Flask-SocketIO, threading mode)
- Portfolio management, per-stock track records, alert notifications, watchlists, and a premium analytics dashboard
- SQLite as the sole persistent store (WAL mode, pooled via `DatabaseSessionManager`)

Run: `python -m app.main` → http://localhost:5005

---

## 2. Directory Map

```
stocksense/
├── app/
│   ├── main.py                  # Flask app factory, blueprint registration, SocketIO setup
│   ├── config_settings.py       # App config
│   ├── quant/                   # Calculations only (no AI): engine, results days, portfolio facts, templates
│   │   └── pipeline/            # Prediction pipeline (see §5)
│   ├── ai/                      # Everything that calls Claude: client, grounding, explainer, news, portfolio, chat
│   ├── api/                     # Blueprint route handlers (see §4)
│   ├── db/                      # SQLite session manager, schema, migrations, DB services
│   ├── features/                # Feature engineering pipeline
│   ├── models/                  # forecast_model.predict_with_details (engine-backed, legacy shape)
│   ├── services/                # Business-logic services (see §6)
│   ├── static/                  # CSS / JS / images
│   ├── templates/               # Jinja2 HTML templates
│   └── utils/                   # Shared utilities (yfinance, disk monitor, websocket manager, …)
├── scripts/                     # DB init/schema, scheduled jobs, ops tooling
├── tests/
│   ├── api/                     # Backend API route tests
│   ├── pipeline/                # Prediction pipeline unit tests
│   ├── quant/                   # Engine and results days
│   ├── ai/                      # Claude CLI client, grounding, explainer, news, portfolio commentary, chat
│   ├── test_layers.py           # Enforces: app/quant never imports app/ai; every Claude call is grounding-checked
│   ├── ui/                      # UI endpoint smoke tests
│   └── conftest.py              # Shared fixtures (FakeSessionManager, test SQLite DB)
├── Agent.md                     # Detailed agent mission and guardrails (read this too)
├── README.md                    # Quick-start and API reference
├── requirements.txt
├── docker-compose.yml / Dockerfile
└── plan.md                      # ← this file
```

---

## 3. Database Layer

| Concept | Detail |
|---------|--------|
| Engine | SQLite (WAL mode, connection pool) |
| Session manager | `app/db/session_manager.DatabaseSessionManager` — obtained via `get_session_manager()` |
| Query helpers | `fetch_one()` / `fetch_all()` on the session object |
| Migrations | SQL files in `app/db/migrations/` — executed at startup via `sqlite3.connect().executescript()` using `CREATE TABLE IF NOT EXISTS` (idempotent) |
| DB file | `app/db/stock_predictions.db` |
| DB services | `app/db/services/` — thin query wrappers: `alert_service`, `chat_service`, `prediction_service`, `stock_quote_service`, `user_service`, `watchlist_service` |

> **Testing note:** `conftest.py` supplies a `_FakeSessionManager` wrapping a test SQLite DB.  
> New services using `get_session_manager()` must be patched **in the session_manager module AND in the service module itself**.

---

## 4. API Blueprints

| Blueprint | Mount | Purpose |
|-----------|-------|---------|
| `auth_bp` | `/` | Login / logout / registration |
| `alpha_vantage_bp` | `/api/av` | yfinance-based market data (Alpha Vantage routes preserved for compatibility) |
| `analysis_bp` | `/learn` + `/api/analyze` | Report card page, report/explain/compare/glossary/method/llm-status |
| `screener_bp` | `/screener` + `/api/screener` | Small-cap screener page, latest run, status, admin-only background run, charts |
| `prediction_bp` | `/api/predictions` | Standard ML predictions |
| `agentic_api` | `/api/agentic` | Agentic predict, feedback, performance, health |
| `stock_bp` | `/api/stocks` | Stock search and info |
| `watchlist_bp` | `/api/watchlist` | User watchlists |
| `notification_bp` | `/api/notifications` | In-app notifications |
| `dashboard_bp` | `/api/dashboard` | Standard dashboard data |
| `premium_dashboard_bp` | `/premium` + `/api/dashboard/*` | Premium analytics dashboard (10 endpoints) |
| `portfolio_bp` | `/api/portfolio` | Portfolio CRUD, XLSX/CSV import, P&L |
| `settings_bp` | `/api/settings` | User settings / onboarding |
| `price_stream_bp` | `/api/price-stream` | WebSocket price subscriptions |
| `system_bp` | `/api/system` | System status, background worker control |
| `chat_bp` | `/api/chat` | Chat history |

Route to page: root `/` → redirects authenticated users to `/premium` (premium dashboard).

---

## 5. Agentic Pipeline (`app/quant/pipeline/`)

```
PredictionCoordinator
  ├── DataEnrichmentAgent      — enriches raw price data with features
  ├── EnsembleAgent            — runs ML ensemble prediction
  ├── PredictionEvaluatorAgent — pre-serve quality gate (score, action)
  │     actions: proceed | proceed_with_caution | shadow_only | block_prediction
  ├── AdaptiveLearningAgent    — learns from past errors
  └── OutcomeEvaluatorAgent    — post-outcome scoring after actual prices arrive
```

Base classes: `BaseAgent`, `BaseEvaluativeAgent`.  
Chat-specific agent: `ChatAgent` (uses `LLMChatService`).

`EnsembleAgent` blends calibrated drift, damped trend and mean-reversion models from the analysis engine (no LLM price guesses).

Agentic API response fields: `evaluation.score`, `evaluation.score_pct`, `evaluation.action`, `serving_action`.

---

## 6. Services (`app/services/`)

| Service | Responsibility |
|---------|---------------|
| `auth_service` | User auth (Flask-Login) |
| `prediction_service` | Core ML prediction orchestration |
| `portfolio_service` | Holdings, transactions, XLSX/CSV import, P&L (CRUD) |
| `portfolio_analysis_service` | Analytics on portfolio data |
| `alert_service` | Alert creation, evaluation, notification dispatch |
| `background_worker` | Scheduled background tasks (predictions, alerts) |
| `price_streamer` | WebSocket price streaming via yfinance |
| `nse_securities_service` | NSE securities data |
| `digest_service` | Daily digest generation |
| `user_settings_service` | User preference persistence |
| `worker_config` | Background worker configuration helpers |

---

## 7. Key Conventions

### Stock Symbols
Indian stocks use Yahoo Finance / yfinance format:  
- **NSE**: `SYMBOL.NS` (e.g. `RELIANCE.NS`)  
- **BSE**: `SYMBOL.BO` (e.g. `RELIANCE.BO`)

### Templates
Reference static assets via `{{ url_for('static', filename=...) }}` — never hard-code `/static/` paths.

### Concurrency
Flask-SocketIO is configured with `async_mode='threading'` (not asyncio/eventlet/gevent).

### Security Headers
Set on every response via `@app.after_request set_security_headers`: `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`.

### Secret / Config
`SECRET_KEY` must come from the `SECRET_KEY` environment variable in production.  
Cookie flags (`REMEMBER_COOKIE_SECURE`, `SESSION_COOKIE_SECURE`) are controlled via the `COOKIE_SECURE` env var.

### CORS
Controlled via `CORS_ALLOWED_ORIGINS` env var (comma-separated). Defaults to same-origin only.

---

## 8. LLM / Model Support

The **local Claude CLI** is the only LLM backend (Ollama, Gemini and Copilot were removed).

- Client: `app/ai/claude_cli.py` → `get_claude_cli().complete(...)` / `.complete_json(prompt, schema, system=...)`
- Runs `claude -p --output-format json --tools "" --no-session-persistence ...`, prompt on stdin, from an empty temp dir.
- Configure with `CLAUDE_MODEL`, `CLAUDE_CLI_PATH`, `CLAUDE_TIMEOUT`, `CLAUDE_MAX_CONCURRENCY`, `CLAUDE_CACHE_TTL`,
  `CLAUDE_MAX_BUDGET_USD`, `CLAUDE_CLI_ENABLED`.
- Rule: **numbers come from `app/quant`, never from the LLM.** `app/quant` must not import `app/ai`. LLM text that
  mentions numbers must pass `app.ai.grounding.ungrounded_numbers()`; otherwise fall back to the template.
  `tests/test_layers.py` enforces this.
- Every LLM feature must work (with templates) when the CLI is missing.
- Tests use `tests/helpers.FakeRunner` + `set_claude_cli(...)`; never call the real CLI in tests.

## 8a. Analysis engine

`app/quant/engine.analyze(symbol, horizon)` → report card. Calibration constants live in
`app/quant/calibration.py` and are regenerated with `python -m scripts.calibrate_engine`. Findings: ranges are
well calibrated, risk is predictable, direction is not — so the score is a health check, not a prediction.

## 8b. Small-cap screener

`app/quant/screen/run.run_screen()` → JSON result; `app/quant/screen/report.write()` saves it with a Markdown
report and charts under `data/screener/runs/`. The steps run in this order, so fundamentals are only downloaded for
stocks that pass the cheap price checks:

1. NSE index list
2. price filters: liquidity, surveillance, pump pattern
3. fundamentals
4. governance, balance-sheet and value-trap filters
5. signal families
6. agreement and ranking
7. stops and the engine view
8. the price-only random-basket check

Rules:
- A filter whose data is missing returns `unknown`, which never removes a stock but is always reported.
- A family with no data source (flows, catalysts) is listed as unused, never scored zero.
- Yahoo fundamentals are not point-in-time, so the backtest uses price families only.

## 9. Testing

```bash
# All tests
python -m pytest tests/ -q

# By category
python -m pytest tests/api -q        # backend API route tests
python -m pytest tests/pipeline -q     # evaluative agent unit tests
python -m pytest tests/ui -q         # UI endpoint smoke tests
python -m pytest tests/quant -q   # analysis engine, results days, news briefing
python -m pytest tests/ai -q        # Claude CLI client and chat service
```

Key fixture: `conftest.py` provides a `_FakeSessionManager` and a temp SQLite DB auto-used across all tests.

---

## 10. Agent Guardrails (summary from `Agent.md`)

1. **Small, scoped changes** — no broad refactors unless explicitly requested.
2. **Preserve API contracts** — paths, response keys, and status codes must not change without approval.
3. **No hardcoded secrets or credentials.**
4. **Leakage prevention** — time-aware splits; no random shuffle for time-series; fit scalers on train only.
5. **Reproducibility** — deterministic seeds, pinned data ranges, versioned artifacts.
6. **Backtesting** — walk-forward validation; realistic assumptions (latency, fees, slippage).
7. **Metrics** — report MAE, RMSE, directional accuracy, Sharpe/Sortino, max drawdown, sample size, and evaluation horizon.
8. **Deployment** — go/no-go checklist: metrics met, leakage checks passed, backtest complete, data quality green.

See `Agent.md` for the full handoff template and detailed guardrails.

---

## 11. Quick Reference — Start the App

```bash
# Install dependencies
pip install -r requirements.txt

# Log in to the Claude CLI once (optional — templates are used without it)
claude

# Run StockSense
python -m app.main
# → http://localhost:5005
```

Docker:
```bash
docker-compose up
```
